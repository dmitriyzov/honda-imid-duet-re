// ams.h -- Apple Media Service client: the iPhone's now-playing over Bluetooth LE.
//
// The ESP32 is the GATT peripheral that advertises a solicitation for AMS; the iPhone connects
// (pair once from Settings > Bluetooth), and the ESP32 then acts as GATT client of the AMS
// server on the phone over that same connection. Protocol: Apple's public "Apple Media
// Service" specification. Measured 2026-12-17 on the owner's iPhone, including with wired
// CarPlay running (bridge/README.md).
//
// Use:  ams_begin("name") in setup(); ams_poll() every loop(); read `ams`.
// Callbacks only queue bytes; every GATT request runs from ams_poll(), because blocking
// GATT calls inside a NimBLE callback deadlock the host task.
//
// Needs NimBLE-Arduino 2.x (built with 2.5.2).

#pragma once
#include <NimBLEDevice.h>
#include <string>

struct AmsState {
  bool        connected = false;      // encrypted link up and AMS subscribed
  std::string app, title, artist, album;
  float       duration = 0;           // seconds, 0 = unknown
  int         playState = -1;         // 0 paused, 1 playing, 2 rewinding, 3 fast-forwarding
  float       rate = 0, elapsedAt = 0;
  uint32_t    elapsedStampMs = 0;
  int         queueIndex = -1;        // zero-based (Apple spec); -1 = unknown
  int         queueCount = 0;         // 0 = unknown
  uint32_t    trackGen = 0;           // bumps on any title/artist/album change
  uint32_t    lastTrackFieldMs = 0;   // when the last of those arrived
  uint32_t    lastSeenMs = 0;         // last time the link was up
  bool        injected = false;       // a fake track typed on the serial port is showing

  float elapsedNow() const {          // Apple's formula: elapsed + (now - received) * rate
    float e = elapsedAt + rate * (millis() - elapsedStampMs) / 1000.0f;
    return e < 0 ? 0 : e;
  }
};

static AmsState ams;
static bool ams_verbose = true;       // print every update to Serial

// ---- internals ------------------------------------------------------------------------------
namespace ams_impl {

static const NimBLEUUID SVC   ("89D3502B-0F36-433A-8EF4-C502AD55F8DC");
static const NimBLEUUID UPD   ("2F7CABCE-808D-411F-9A0C-BB92BA96C102");   // entity update
static const NimBLEUUID ATTR  ("C6B2F38C-23AB-46D8-A6AB-A3A870BBD5D7");   // entity attribute

enum : uint8_t { ENT_PLAYER = 0, ENT_QUEUE = 1, ENT_TRACK = 2 };
enum : uint8_t { PL_NAME = 0, PL_PLAYBACK_INFO = 1 };
enum : uint8_t { Q_INDEX = 0, Q_COUNT = 1 };
enum : uint8_t { TR_ARTIST = 0, TR_ALBUM = 1, TR_TITLE = 2, TR_DURATION = 3 };

struct Update { uint8_t ent, attr, flags; std::string value; uint32_t rxMs; };
static QueueHandle_t queue;
static volatile bool     linkUp = false;
static volatile uint16_t conn = 0xFFFF;
static bool subscribed = false;
static NimBLERemoteCharacteristic* chAttr = nullptr;

class ServerCB : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer*, NimBLEConnInfo& ci) override {
    conn = ci.getConnHandle();
    NimBLEDevice::startSecurity(ci.getConnHandle());    // AMS refuses unencrypted links
  }
  void onDisconnect(NimBLEServer*, NimBLEConnInfo&, int reason) override {
    if (ams_verbose) Serial.printf("[ble] disconnected, reason 0x%02x\n", reason);
    linkUp = false; conn = 0xFFFF;
    NimBLEDevice::startAdvertising();                   // a 0x208 timeout otherwise left us dark
  }
  void onAuthenticationComplete(NimBLEConnInfo& ci) override {
    if (ci.isEncrypted()) linkUp = true;
    else if (ams_verbose) Serial.println("[ble] pairing FAILED -- forget the device on the phone, 'f' here");
  }
};

static void onUpdate(NimBLERemoteCharacteristic*, uint8_t* d, size_t n, bool) {
  if (n < 3) return;
  Update* u = new Update{ d[0], d[1], d[2], std::string((const char*)d + 3, n - 3), millis() };
  if (xQueueSend(queue, &u, 0) != pdTRUE) delete u;
}

static bool subscribe() {
  NimBLEClient* c = NimBLEDevice::getServer()->getClient(conn);
  if (!c) return false;
  NimBLERemoteService* s = c->getService(SVC);
  if (!s) return false;
  NimBLERemoteCharacteristic* u = s->getCharacteristic(UPD);
  chAttr = s->getCharacteristic(ATTR);
  if (!u || !u->subscribe(true, onUpdate, true)) return false;
  const uint8_t p[] = { ENT_PLAYER, PL_NAME, PL_PLAYBACK_INFO };
  const uint8_t q[] = { ENT_QUEUE, Q_INDEX, Q_COUNT };
  const uint8_t t[] = { ENT_TRACK, TR_ARTIST, TR_ALBUM, TR_TITLE, TR_DURATION };
  u->writeValue(p, sizeof p, true);    // may be refused (0xA0) with no player: not fatal
  u->writeValue(q, sizeof q, true);
  u->writeValue(t, sizeof t, true);
  return true;
}

// Probe: does the iPhone offer the Bluetooth "Current Time Service" (0x1805) on this link?
// Reads Current Time (0x2A2B: year u16 LE, month, day, h, m, s, weekday, 1/256 s, reason)
// and Local Time Information (0x2A0F: time zone in 15-min steps, DST offset) and prints them.
static void probeCurrentTime() {
  NimBLEClient* c = NimBLEDevice::getServer()->getClient(conn);
  if (!c) return;
  NimBLERemoteService* s = c->getService(NimBLEUUID((uint16_t)0x1805));
  if (!s) { Serial.println("[cts] the phone does NOT offer Current Time Service"); return; }
  NimBLERemoteCharacteristic* ct = s->getCharacteristic(NimBLEUUID((uint16_t)0x2A2B));
  if (!ct) { Serial.println("[cts] service present, Current Time characteristic missing"); return; }
  NimBLEAttValue v = ct->readValue();
  const uint8_t* d = v.data();
  if (v.length() >= 7) {
    Serial.printf("[cts] phone time %04u-%02u-%02u %02u:%02u:%02u (weekday %u, %u bytes:",
                  d[0] | (d[1] << 8), d[2], d[3], d[4], d[5], d[6],
                  v.length() > 7 ? d[7] : 0, (unsigned)v.length());
    for (size_t i = 0; i < v.length(); i++) Serial.printf(" %02x", d[i]);
    Serial.println(")");
  } else {
    Serial.printf("[cts] Current Time read returned %u bytes\n", (unsigned)v.length());
  }
  NimBLERemoteCharacteristic* lt = s->getCharacteristic(NimBLEUUID((uint16_t)0x2A0F));
  if (lt) {
    NimBLEAttValue w = lt->readValue();
    if (w.length() >= 2)
      Serial.printf("[cts] time zone %+d min, DST +%u min\n", (int8_t)w.data()[0] * 15,
                    w.data()[1] == 255 ? 0 : w.data()[1] * 15);
  }
  Serial.printf("[cts] notify supported: %d\n", ct->canNotify());
}

static std::string readFull(uint8_t ent, uint8_t attr, const std::string& fallback) {
  if (!chAttr) return fallback;
  const uint8_t req[] = { ent, attr };
  if (!chAttr->writeValue(req, sizeof req, true)) return fallback;
  NimBLEAttValue v = chAttr->readValue();
  return v.length() ? std::string((const char*)v.data(), v.length()) : fallback;
}

static void apply(Update* u) {
  std::string v = u->value;
  if (u->flags & 0x01) v = readFull(u->ent, u->attr, v);   // Truncated flag
  // t = ms since boot when the notification ARRIVED (stamped in the BLE callback), so the gaps
  // between fields are the phone's own spacing, not loop() latency.
  if (ams_verbose) Serial.printf("%8lu [upd] entity %u attr %u: \"%s\"\n", (unsigned long)u->rxMs,
                                 u->ent, u->attr, v.c_str());
  auto track = [&](std::string& f) {
    if (f != v) { f = v; ams.trackGen++; }
    ams.lastTrackFieldMs = millis();
  };
  switch (u->ent) {
    case ENT_PLAYER:
      if (u->attr == PL_NAME) ams.app = v;
      if (u->attr == PL_PLAYBACK_INFO) {                   // "state,rate,elapsed"
        int s = -1; float r = 0, e = 0;
        if (sscanf(v.c_str(), "%d,%f,%f", &s, &r, &e) >= 1) {
          ams.playState = s; ams.rate = r; ams.elapsedAt = e; ams.elapsedStampMs = millis();
        }
      }
      break;
    case ENT_QUEUE:
      if (u->attr == Q_INDEX) ams.queueIndex = v.empty() ? -1 : atoi(v.c_str());
      if (u->attr == Q_COUNT) ams.queueCount = v.empty() ? 0 : atoi(v.c_str());
      break;
    case ENT_TRACK:
      if (u->attr == TR_TITLE)    track(ams.title);
      if (u->attr == TR_ARTIST)   track(ams.artist);
      if (u->attr == TR_ALBUM)    track(ams.album);
      if (u->attr == TR_DURATION) ams.duration = (float)atof(v.c_str());
      break;
  }
}

} // namespace ams_impl

// ---- API --------------------------------------------------------------------------------------
static void ams_begin(const char* name) {
  using namespace ams_impl;
  queue = xQueueCreate(32, sizeof(Update*));
  NimBLEDevice::init(name);
  NimBLEDevice::setMTU(185);
  NimBLEDevice::setSecurityAuth(true, false, true);          // bond, Just Works, secure conn.
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  NimBLEServer* srv = NimBLEDevice::createServer();
  srv->setCallbacks(new ServerCB());
  srv->advertiseOnDisconnect(true);

  uint8_t sol[18] = { 17, 0x15 };                            // 128-bit service solicitation
  memcpy(sol + 2, SVC.getValue(), 16);                       // little-endian, as NimBLE stores it
  NimBLEAdvertisementData adv, scan;
  adv.setFlags(BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP);
  adv.addData(sol, sizeof sol);
  scan.setName(name);
  NimBLEAdvertising* a = NimBLEDevice::getAdvertising();
  a->setAdvertisementData(adv);
  a->setScanResponseData(scan);
  a->start();
}

static void ams_poll() {
  using namespace ams_impl;
  static uint32_t lastTry = 0, lastBeat = 0;
  if (linkUp && !subscribed && millis() - lastTry > 2000) {
    lastTry = millis();
    subscribed = subscribe();
    if (ams_verbose) Serial.printf("[ams] %s\n", subscribed ? "subscribed" : "not ready, retrying");
    if (subscribed) probeCurrentTime();
  }
  if (!linkUp && subscribed) { subscribed = false; chAttr = nullptr; }
  ams.connected = linkUp && subscribed;
  if (ams.connected) { ams.lastSeenMs = millis(); ams.injected = false; }

  if (conn == 0xFFFF && millis() - lastBeat > 30000) {       // keep advertising while alone
    lastBeat = millis();
    if (!NimBLEDevice::getAdvertising()->isAdvertising()) NimBLEDevice::startAdvertising();
  }

  Update* u;
  while (xQueueReceive(queue, &u, 0) == pdTRUE) { apply(u); delete u; }
}

static void ams_forget_bonds() { NimBLEDevice::deleteAllBonds(); }

// Test hook: feed a fake track through the same path the phone uses.
static void ams_inject(const std::string& title, const std::string& album, const std::string& artist) {
  ams.title = title; ams.album = album; ams.artist = artist;
  ams.duration = 200; ams.playState = 1; ams.rate = 1; ams.elapsedAt = 0;
  ams.elapsedStampMs = millis(); ams.queueIndex = -1; ams.queueCount = 0;
  ams.trackGen++; ams.lastTrackFieldMs = millis(); ams.lastSeenMs = millis();
  ams.injected = true;
}
