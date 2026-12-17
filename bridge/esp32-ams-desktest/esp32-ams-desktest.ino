// esp32-ams-desktest -- print the iPhone's now-playing over Bluetooth LE (Apple Media Service)
// =============================================================================================
// DESK TEST for bridge option 1: the ESP32 reads title/artist/album/time straight from the
// iPhone, so the head unit, GA-Net and any firmware patch are out of the loop. This sketch only
// PRINTS what it receives to the Serial Monitor (115200). It does not drive DUET yet.
//
// What it proves, in order:
//   1. Desk: the phone pairs, and song changes in Apple Music / Spotify / etc. are printed.
//   2. Car (ESP32 still powered by the laptop's USB, no car wiring): with CarPlay running,
//      the songs CarPlay plays are printed too. That step is what turns "AMS works during
//      CarPlay" from INFERRED into MEASURED.
//
// Needs: any ESP32 with Bluetooth LE (plain ESP32, S3, C3), the "esp32" board package, and the
// library NimBLE-Arduino 2.x (built and checked with 2.5.2; install it from the Library Manager).
//
// Pairing: open Settings > Bluetooth on the iPhone, tap "CRV-iMID" under Other Devices, accept
// "Pair". The ESP32 remembers the bond; afterwards the phone reconnects by itself while the
// ESP32 is advertising. To start over: type 'f' in the Serial Monitor (forgets all bonds) AND
// "Forget This Device" on the iPhone.
//
// Protocol: Apple's public "Apple Media Service" specification. The ESP32 is the GATT
// PERIPHERAL that advertises a solicitation for the AMS service; the iPhone connects to it, and
// then the ESP32 acts as GATT CLIENT of the AMS server on the phone, over the same connection.

#include <NimBLEDevice.h>

static const char* DEVICE_NAME = "CRV-iMID";

// ---- AMS UUIDs (Apple spec) ----------------------------------------------------------------
static const NimBLEUUID AMS_SERVICE ("89D3502B-0F36-433A-8EF4-C502AD55F8DC");
static const NimBLEUUID AMS_REMOTE  ("9B3C81D8-57B1-4A8A-B8DF-0E56F7CA51C2"); // remote command (unused here)
static const NimBLEUUID AMS_UPDATE  ("2F7CABCE-808D-411F-9A0C-BB92BA96C102"); // entity update
static const NimBLEUUID AMS_ATTR    ("C6B2F38C-23AB-46D8-A6AB-A3A870BBD5D7"); // entity attribute

// Entity / attribute IDs (Apple spec)
enum : uint8_t { ENT_PLAYER = 0, ENT_QUEUE = 1, ENT_TRACK = 2 };
enum : uint8_t { PL_NAME = 0, PL_PLAYBACK_INFO = 1, PL_VOLUME = 2 };
enum : uint8_t { Q_INDEX = 0, Q_COUNT = 1, Q_SHUFFLE = 2, Q_REPEAT = 3 };
enum : uint8_t { TR_ARTIST = 0, TR_ALBUM = 1, TR_TITLE = 2, TR_DURATION = 3 };
static const uint8_t FLAG_TRUNCATED = 0x01;

// ---- state shared between the BLE task (callbacks) and loop() -------------------------------
// Callbacks only copy bytes into this queue; all printing and every GATT request happen in
// loop(), because blocking GATT calls inside a NimBLE callback deadlock the host task.
struct Update { uint8_t ent, attr, flags; std::string value; };
static QueueHandle_t updates;
static volatile bool     linkUp   = false;   // connected AND encrypted
static volatile uint16_t connHandle = 0xFFFF;
static bool              amsReady = false;   // subscribed on this connection
static NimBLEClient*     client   = nullptr;
static NimBLERemoteCharacteristic* chAttr = nullptr;

// What we know right now (filled from updates)
static std::string title, artist, album, player;
static float  duration = 0, elapsedAt = 0, rate = 0;
static int    state = -1;                     // 0 paused, 1 playing, 2 rewinding, 3 fast-forwarding
static uint32_t elapsedStampMs = 0;
static std::string qIndex, qCount;

// ---- helpers --------------------------------------------------------------------------------
static size_t utf16Units(const std::string& s) {       // DUET iPod fields hold 32 UTF-16 units
  size_t n = 0;
  for (size_t i = 0; i < s.size(); ) {
    uint8_t c = s[i];
    size_t len = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : 4;
    n += (len == 4) ? 2 : 1;                           // 4-byte UTF-8 = surrogate pair
    i += len;
  }
  return n;
}

static void fmtTime(float s, char* out, size_t n) {
  if (s < 0) s = 0;
  int t = (int)s;
  snprintf(out, n, "%d:%02d", t / 60, t % 60);
}

static const char* stateName(int s) {
  switch (s) { case 0: return "paused"; case 1: return "playing";
               case 2: return "rewinding"; case 3: return "fast-forwarding"; }
  return "?";
}

static float elapsedNow() {        // the phone sends elapsed only on changes; extrapolate
  return elapsedAt + rate * (millis() - elapsedStampMs) / 1000.0f;
}

// ---- BLE callbacks --------------------------------------------------------------------------
class ServerCB : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer*, NimBLEConnInfo& ci) override {
    Serial.printf("[ble] phone connected (%s), asking for encryption...\n",
                  ci.getAddress().toString().c_str());
    connHandle = ci.getConnHandle();
    NimBLEDevice::startSecurity(ci.getConnHandle());   // AMS refuses unencrypted links
  }
  void onDisconnect(NimBLEServer*, NimBLEConnInfo&, int reason) override {
    Serial.printf("[ble] disconnected, reason 0x%02x -- advertising again\n", reason);
    linkUp = false; connHandle = 0xFFFF;
    NimBLEDevice::startAdvertising();                  // belt and braces next to advertiseOnDisconnect
  }
  void onAuthenticationComplete(NimBLEConnInfo& ci) override {
    if (ci.isEncrypted()) {
      Serial.printf("[ble] encrypted, bonded=%d\n", ci.isBonded());
      linkUp = true;
    } else {
      Serial.println("[ble] pairing FAILED -- on the iPhone, Forget This Device, then type 'f' here");
    }
  }
};

static void onEntityUpdate(NimBLERemoteCharacteristic*, uint8_t* d, size_t n, bool) {
  if (n < 3) return;
  Update* u = new Update{ d[0], d[1], d[2], std::string((const char*)d + 3, n - 3) };
  if (xQueueSend(updates, &u, 0) != pdTRUE) delete u;
}

// ---- AMS setup on a fresh encrypted link (runs in loop) ------------------------------------
static bool subscribeAms() {
  NimBLEServer* srv = NimBLEDevice::getServer();
  client = srv->getClient(connHandle);                 // client role on the phone's connection
  if (!client) { Serial.println("[ams] no client object"); return false; }

  NimBLERemoteService* svc = client->getService(AMS_SERVICE);
  if (!svc) {
    Serial.println("[ams] the phone does not offer AMS on this link (yet) -- will retry");
    return false;
  }
  NimBLERemoteCharacteristic* chUpd = svc->getCharacteristic(AMS_UPDATE);
  chAttr = svc->getCharacteristic(AMS_ATTR);
  if (!chUpd) { Serial.println("[ams] entity-update characteristic missing"); return false; }

  if (!chUpd->subscribe(true, onEntityUpdate, true)) {
    Serial.println("[ams] subscribe failed -- will retry");
    return false;
  }
  // Register interest. One write per entity: EntityID followed by the attribute IDs.
  const uint8_t regPlayer[] = { ENT_PLAYER, PL_NAME, PL_PLAYBACK_INFO };
  const uint8_t regQueue[]  = { ENT_QUEUE,  Q_INDEX, Q_COUNT };
  const uint8_t regTrack[]  = { ENT_TRACK,  TR_ARTIST, TR_ALBUM, TR_TITLE, TR_DURATION };
  bool ok = chUpd->writeValue(regPlayer, sizeof regPlayer, true)
         && chUpd->writeValue(regQueue,  sizeof regQueue,  true)
         && chUpd->writeValue(regTrack,  sizeof regTrack,  true);
  // A write can fail with 0xA0 "Invalid State" when no media app is active; the phone then
  // sends updates once something plays, so a failure here is reported, not fatal.
  Serial.printf("[ams] subscribed, registration %s\n", ok ? "accepted" : "REFUSED (no player yet?)");
  return true;
}

// Values longer than one notification arrive with the Truncated flag; fetch the full string.
static std::string readFull(uint8_t ent, uint8_t attr, const std::string& fallback) {
  if (!chAttr) return fallback;
  const uint8_t req[] = { ent, attr };
  if (!chAttr->writeValue(req, sizeof req, true)) return fallback;
  NimBLEAttValue v = chAttr->readValue();
  return v.length() ? std::string((const char*)v.data(), v.length()) : fallback;
}

static void printNowPlaying(const char* why) {
  char el[12], du[12];
  fmtTime(elapsedNow(), el, sizeof el);
  fmtTime(duration, du, sizeof du);
  Serial.printf("\n=== %s ===\n", why);
  Serial.printf("  app    : %s\n", player.c_str());
  Serial.printf("  state  : %s (rate %.2f)\n", stateName(state), rate);
  Serial.printf("  title  : %s  [%u/32 UTF-16]\n", title.c_str(),  (unsigned)utf16Units(title));
  Serial.printf("  artist : %s  [%u/32]\n",        artist.c_str(), (unsigned)utf16Units(artist));
  Serial.printf("  album  : %s  [%u/32]\n",        album.c_str(),  (unsigned)utf16Units(album));
  Serial.printf("  time   : %s / %s\n", el, du);
  Serial.printf("  queue  : %s of %s\n",
                qIndex.empty() ? "?" : qIndex.c_str(), qCount.empty() ? "?" : qCount.c_str());
}

static void handle(Update* u) {
  std::string v = u->value;
  if (u->flags & FLAG_TRUNCATED) v = readFull(u->ent, u->attr, v);
  Serial.printf("[upd] entity %u attr %u%s: \"%s\"\n", u->ent, u->attr,
                (u->flags & FLAG_TRUNCATED) ? " (was truncated)" : "", v.c_str());

  bool trackChanged = false;
  if (u->ent == ENT_PLAYER) {
    if (u->attr == PL_NAME) player = v;
    if (u->attr == PL_PLAYBACK_INFO) {                 // "state,rate,elapsed"; may be empty
      int s = -1; float r = 0, e = 0;
      if (sscanf(v.c_str(), "%d,%f,%f", &s, &r, &e) >= 1) {
        state = s; rate = r; elapsedAt = e; elapsedStampMs = millis();
      }
    }
  } else if (u->ent == ENT_QUEUE) {
    if (u->attr == Q_INDEX) qIndex = v;
    if (u->attr == Q_COUNT) qCount = v;
  } else if (u->ent == ENT_TRACK) {
    if (u->attr == TR_ARTIST)   artist = v;
    if (u->attr == TR_ALBUM)    album  = v;
    if (u->attr == TR_TITLE)  { title  = v; trackChanged = true; }
    if (u->attr == TR_DURATION) duration = atof(v.c_str());
  }
  if (trackChanged) printNowPlaying("track");
}

// ---- Arduino --------------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\nesp32-ams-desktest: iPhone now-playing over Apple Media Service");
  updates = xQueueCreate(32, sizeof(Update*));

  NimBLEDevice::init(DEVICE_NAME);
  NimBLEDevice::setMTU(185);                    // fewer truncated values
  NimBLEDevice::setSecurityAuth(true, false, true);   // bond, no PIN (Just Works), secure conn.
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);

  NimBLEServer* srv = NimBLEDevice::createServer();
  srv->setCallbacks(new ServerCB());
  srv->advertiseOnDisconnect(true);

  // Advertise "I want to use AMS" (128-bit service solicitation, AD type 0x15). iOS lists the
  // accessory under Settings > Bluetooth because of this. UUID bytes go little-endian.
  uint8_t sol[18] = { 17, 0x15 };
  const uint8_t* le = AMS_SERVICE.getValue();   // NimBLE stores 128-bit UUIDs little-endian
  memcpy(sol + 2, le, 16);
  NimBLEAdvertisementData adv;
  adv.setFlags(BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP);
  adv.addData(sol, sizeof sol);
  NimBLEAdvertisementData scan;
  scan.setName(DEVICE_NAME);

  NimBLEAdvertising* a = NimBLEDevice::getAdvertising();
  a->setAdvertisementData(adv);
  a->setScanResponseData(scan);
  a->start();
  Serial.printf("[ble] advertising -- iPhone: Settings > Bluetooth > Other Devices > %s\n",
                DEVICE_NAME);
  Serial.println("      Serial commands: 'p' = print now-playing, 'f' = forget all bonds");
}

void loop() {
  // Bring AMS up once per encrypted connection (retry every 2 s if the phone isn't ready).
  static uint32_t lastTry = 0;
  if (linkUp && !amsReady && millis() - lastTry > 2000) {
    lastTry = millis();
    amsReady = subscribeAms();
  }
  if (!linkUp && amsReady) { amsReady = false; client = nullptr; chAttr = nullptr; }

  // Heartbeat every 30 s while nobody is connected, so a log shows whether we are advertising.
  static uint32_t lastBeat = 0;
  if (connHandle == 0xFFFF && millis() - lastBeat > 30000) {
    lastBeat = millis();
    bool adv = NimBLEDevice::getAdvertising()->isAdvertising();
    Serial.printf("[ble] waiting for the phone, advertising=%d\n", adv);
    if (!adv) NimBLEDevice::startAdvertising();
  }

  Update* u;
  while (xQueueReceive(updates, &u, 0) == pdTRUE) { handle(u); delete u; }

  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'p') printNowPlaying("now");
    if (c == 'f') { NimBLEDevice::deleteAllBonds(); Serial.println("[ble] all bonds deleted"); }
  }
  delay(10);
}
