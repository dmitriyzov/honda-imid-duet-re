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
#include "console.h"

struct AmsState {
  bool        connected = false;      // encrypted link up and AMS subscribed
  std::string app, title, artist, album;
  float       duration = 0;           // seconds, 0 = unknown
  int         playState = -1;         // 0 paused, 1 playing, 2 rewinding, 3 fast-forwarding
  float       rate = 0, elapsedAt = 0;
  uint32_t    elapsedStampMs = 0;
  int         queueIndex = -1;        // zero-based (Apple spec); -1 = unknown
  int         queueCount = 0;         // 0 = unknown
  int         shuffleMode = -1;       // AMS: 0 off, 1 one, 2 all; -1 = unknown
  int         repeatMode = -1;        // AMS: 0 off, 1 one, 2 all; -1 = unknown
  uint32_t    trackGen = 0;           // bumps on any title/artist/album change
  uint32_t    lastTrackFieldMs = 0;   // when the last of those arrived
  uint32_t    lastSeenMs = 0;         // last time the link was up
  bool        injected = false;       // a fake track typed on the serial port is showing
  volatile bool     timeValid = false;  // phone time known (Current Time Service)
  volatile uint32_t secOfDay = 0;       // phone's local time of day at timeStampMs
  volatile uint32_t timeStampMs = 0;
  volatile uint32_t timeGen = 0;        // bumps on every read/notification

  // Local time now, from the last phone reading plus the ESP32's own clock.
  bool timeNow(unsigned& hh12, unsigned& mm, bool& pm) const {
    if (!timeValid) return false;
    uint32_t t = (secOfDay + (millis() - timeStampMs) / 1000u) % 86400u;
    unsigned h = t / 3600u;
    mm = t / 60u % 60u; pm = h >= 12; hh12 = h % 12u ? h % 12u : 12u;
    return true;
  }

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
enum : uint8_t { Q_INDEX = 0, Q_COUNT = 1, Q_SHUFFLE = 2, Q_REPEAT = 3 };
enum : uint8_t { TR_ARTIST = 0, TR_ALBUM = 1, TR_TITLE = 2, TR_DURATION = 3 };

struct Update { uint8_t ent, attr, flags; std::string value; uint32_t rxMs; };
static QueueHandle_t queue;
static volatile bool     linkUp = false;
static volatile uint16_t conn = 0xFFFF;
static bool subscribed = false;
static NimBLERemoteCharacteristic* chAttr = nullptr;
static NimBLERemoteCharacteristic* chUpd = nullptr;
static void readTime();

// ---- several connections: the iPhone (AMS) plus Bluetooth consoles (console.h) -------------
// `conn` is the one connection used for AMS: the first one, or later the first encrypted peer
// that has not failed AMS. A peer that never shows the AMS service (a Mac console, an app on
// another phone) is marked non-AMS and stays connected as a console only.
struct Peer { uint16_t h; bool wasBonded; bool nonAms; };
// Link events from the NimBLE callbacks, printed later from ams_poll() (Console is loop-only).
struct LinkEvent { uint8_t kind; uint16_t h; int reason; };    // 0 disconnect, 1 pair failed, 2 refused
static QueueHandle_t events;
static void linkEvent(uint8_t kind, uint16_t h, int reason) {
  LinkEvent e{ kind, h, reason };
  if (events) xQueueSend(events, &e, 0);
}
static Peer peers[CONSOLE_MAX_PEERS] = { {0xFFFF}, {0xFFFF}, {0xFFFF}, {0xFFFF} };
static Peer* peer(uint16_t h, bool add) {
  for (auto& p : peers) if (p.h == h) return &p;
  if (add) for (auto& p : peers) if (p.h == 0xFFFF) { p = { h, false, false }; return &p; }
  return nullptr;
}

// Pairing window: a device that was NOT bonded before may bond only while this is open: for
// PAIR_WINDOW_MS after power-up, and again after 'f' (forget) or 'o' (open). Outside it, a new
// bond is deleted and the link dropped, so a stranger cannot pair and use the console.
static const uint32_t PAIR_WINDOW_MS = 180000;
static volatile uint32_t pairOpenUntil = PAIR_WINDOW_MS;
static bool pairWindowOpen() { return (int32_t)(pairOpenUntil - millis()) > 0; }

class ServerCB : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer* s, NimBLEConnInfo& ci) override {
    uint16_t h = ci.getConnHandle();
    Peer* p = peer(h, true);
    if (p) p->wasBonded = NimBLEDevice::isBonded(ci.getIdAddress());
    if (conn == 0xFFFF) conn = h;                       // first comer is the AMS candidate
    NimBLEDevice::startSecurity(h);                     // AMS and the console need encryption
    if (s->getConnectedCount() < CONFIG_BT_NIMBLE_MAX_CONNECTIONS)
      NimBLEDevice::startAdvertising();                 // stay visible for a console
  }
  void onDisconnect(NimBLEServer*, NimBLEConnInfo& ci, int reason) override {
    uint16_t h = ci.getConnHandle();
    linkEvent(0, h, reason);
    if (Peer* p = peer(h, false)) p->h = 0xFFFF;
    console_disconnected(h);
    if (h == conn) { linkUp = false; conn = 0xFFFF; }
    NimBLEDevice::startAdvertising();                   // a 0x208 timeout otherwise left us dark
  }
  void onAuthenticationComplete(NimBLEConnInfo& ci) override {
    uint16_t h = ci.getConnHandle();
    if (!ci.isEncrypted()) {
      linkEvent(1, h, 0);
      return;
    }
    Peer* p = peer(h, false);
    if (p && !p->wasBonded && !pairWindowOpen()) {
      linkEvent(2, h, 0);
      NimBLEDevice::deleteBond(ci.getIdAddress());
      NimBLEDevice::getServer()->disconnect(h);
      return;
    }
    if (h == conn) linkUp = true;
  }
};

static volatile uint32_t notifyCount = 0;     // raw Entity Update notifications received

static void onUpdate(NimBLERemoteCharacteristic*, uint8_t* d, size_t n, bool) {
  notifyCount++;
  if (n < 3) return;
  Update* u = new Update{ d[0], d[1], d[2], std::string((const char*)d + 3, n - 3), millis() };
  if (xQueueSend(queue, &u, 0) != pdTRUE) delete u;
}

static bool subscribe() {
  NimBLEClient* c = NimBLEDevice::getServer()->getClient(conn);
  if (!c) return false;
  // Phone time FIRST, before any AMS lookup. 2026-12-26 bench: discovering the time service
  // (0x1805) AFTER the AMS objects were looked up left AMS silent -- notifications stopped right
  // after the first burst when it ran after the Entity Update writes, and none arrived at all
  // when it ran between the AMS lookup and the subscribe. INFERRED: a later service discovery
  // invalidates the earlier remote-characteristic objects in NimBLE-Arduino.
  readTime();
  NimBLERemoteService* s = c->getService(SVC);
  if (!s) return false;
  NimBLERemoteCharacteristic* u = s->getCharacteristic(UPD);
  chAttr = s->getCharacteristic(ATTR);
  if (!u) return false;
  if (!u->subscribe(true, onUpdate, true)) return false;
  chUpd = u;
  const uint8_t p[] = { ENT_PLAYER, PL_NAME, PL_PLAYBACK_INFO };
  const uint8_t q[] = { ENT_QUEUE, Q_INDEX, Q_COUNT, Q_SHUFFLE, Q_REPEAT };
  const uint8_t t[] = { ENT_TRACK, TR_ARTIST, TR_ALBUM, TR_TITLE, TR_DURATION };
  u->writeValue(p, sizeof p, true);    // may be refused (0xA0) with no player: not fatal
  u->writeValue(q, sizeof q, true);
  u->writeValue(t, sizeof t, true);
  return true;
}

// Phone time: the iPhone's Bluetooth "Current Time Service" (0x1805), measured on the owner's
// phone 2026-12-17 (correct local time, zone -300 min, notify supported). Current Time 0x2A2B =
// year u16 LE, month, day, hour, minute, second, weekday, 1/256 s, adjust reason. Read once
// per connection, then the phone notifies changes (manual change, time zone, DST).
static void takeTime(const uint8_t* d, size_t n) {
  if (n < 7 || d[4] > 23 || d[5] > 59 || d[6] > 59) return;
  ams.secOfDay = d[4] * 3600u + d[5] * 60u + d[6];
  ams.timeStampMs = millis();
  ams.timeValid = true;
}

static void onTime(NimBLERemoteCharacteristic*, uint8_t* d, size_t n, bool) {
  takeTime(d, n);
  ams.timeGen++;
}

static void readTime() {
  NimBLEClient* c = NimBLEDevice::getServer()->getClient(conn);
  if (!c) return;
  NimBLERemoteService* s = c->getService(NimBLEUUID((uint16_t)0x1805));
  NimBLERemoteCharacteristic* ct = s ? s->getCharacteristic(NimBLEUUID((uint16_t)0x2A2B)) : nullptr;
  if (!ct) { if (ams_verbose) Console.println("[time] phone offers no Current Time Service"); return; }
  NimBLEAttValue v = ct->readValue();
  takeTime(v.data(), v.length());
  ams.timeGen++;
  if (ct->canNotify()) ct->subscribe(true, onTime, true);
  if (ams_verbose && ams.timeValid)
    Console.printf("[time] phone says %02u:%02u:%02u\n", ams.secOfDay / 3600,
                  ams.secOfDay / 60 % 60, ams.secOfDay % 60);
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
  if (ams_verbose) Console.printf("%8lu [upd] entity %u attr %u: \"%s\"\n", (unsigned long)u->rxMs,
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
      if (u->attr == Q_SHUFFLE) ams.shuffleMode = v.empty() ? -1 : atoi(v.c_str());
      if (u->attr == Q_REPEAT)  ams.repeatMode  = v.empty() ? -1 : atoi(v.c_str());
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
  events = xQueueCreate(8, sizeof(LinkEvent));
  NimBLEDevice::init(name);
  NimBLEDevice::setMTU(185);
  NimBLEDevice::setSecurityAuth(true, false, true);          // bond, Just Works, secure conn.
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  NimBLEServer* srv = NimBLEDevice::createServer();
  srv->setCallbacks(new ServerCB());
  srv->advertiseOnDisconnect(true);
  console_begin(srv);                                        // Bluetooth console (console.h)

  uint8_t sol[18] = { 17, 0x15 };                            // 128-bit service solicitation
  memcpy(sol + 2, SVC.getValue(), 16);                       // little-endian, as NimBLE stores it
  NimBLEAdvertisementData adv, scan;
  adv.setFlags(BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP);
  adv.addData(sol, sizeof sol);
  scan.setName(name);
  scan.addServiceUUID(console_impl::NUS_SVC);                // so console apps list the bridge
  NimBLEAdvertising* a = NimBLEDevice::getAdvertising();
  a->setAdvertisementData(adv);
  a->setScanResponseData(scan);
  a->start();
}

static void ams_poll() {
  using namespace ams_impl;
  static uint32_t lastTry = 0, lastBeat = 0;
  static int fails = 0;
  LinkEvent e;
  while (events && xQueueReceive(events, &e, 0) == pdTRUE) {
    if (!ams_verbose) continue;
    if (e.kind == 0) Console.printf("[ble] disconnected 0x%04x, reason 0x%02x\n", e.h, e.reason);
    if (e.kind == 1) Console.println("[ble] pairing FAILED -- forget the device on the phone, 'f' here");
    if (e.kind == 2) Console.println("[ble] new device refused: pairing window closed "
                                     "(send 'o' from a paired console, or power-cycle)");
  }
  // No AMS candidate (the last one left, or failed): take the first encrypted peer not yet
  // marked non-AMS -- e.g. the iPhone, connected while a Mac console held the first slot.
  if (conn == 0xFFFF) {
    for (auto& p : peers) {
      if (p.h == 0xFFFF || p.nonAms) continue;
      if (NimBLEDevice::getServer()->getPeerInfoByHandle(p.h).isEncrypted()) {
        conn = p.h; linkUp = true; fails = 0; break;
      }
    }
  }
  if (linkUp && !subscribed && millis() - lastTry > 2000) {
    lastTry = millis();
    subscribed = subscribe();
    if (ams_verbose) Console.printf("[ams] %s\n", subscribed ? "subscribed" : "not ready, retrying");
    if (subscribed) fails = 0;
    else if (++fails >= 5) {                                 // ~10 s with no AMS service on it
      if (ams_verbose) Console.printf("[ams] peer 0x%04x has no AMS: console only\n", conn);
      if (Peer* p = peer(conn, false)) p->nonAms = true;
      conn = 0xFFFF; linkUp = false; fails = 0;
    }
  }
  if (!linkUp && subscribed) { subscribed = false; chAttr = nullptr; chUpd = nullptr; }
  ams.connected = linkUp && subscribed;
  if (ams.connected) { ams.lastSeenMs = millis(); ams.injected = false; }

  if (conn == 0xFFFF && millis() - lastBeat > 30000) {       // keep advertising while alone
    lastBeat = millis();
    if (!NimBLEDevice::getAdvertising()->isAdvertising()) NimBLEDevice::startAdvertising();
  }

  Update* u;
  while (xQueueReceive(queue, &u, 0) == pdTRUE) { apply(u); delete u; }

  // Shuffle/repeat: iOS reports them once at registration and never updates them, and both
  // the registration value and a direct Entity Attribute read stay "0" with shuffle ON and
  // repeat ONE set in the Music app (MEASURED 2026-12-27). So no polling; the mapping in the
  // sketch shows the icons only if a future iOS reports real values.

  // Fallback: a track with an artist but no title, 3 s after the last field -> ask for the
  // title and album directly (Entity Attribute read), at most every 5 s.
  static uint32_t lastAsk = 0;
  if (ams.connected && chAttr && ams.title.empty() && !ams.artist.empty() &&
      millis() - ams.lastTrackFieldMs > 3000 && millis() - lastAsk > 5000) {
    lastAsk = millis();
    std::string t = readFull(ENT_TRACK, TR_TITLE, ""), al = readFull(ENT_TRACK, TR_ALBUM, "");
    if (ams_verbose) Console.printf("[ams] direct read: title \"%s\", album \"%s\"\n", t.c_str(), al.c_str());
    if (!t.empty()) {
      ams.title = t; if (!al.empty()) ams.album = al;
      ams.trackGen++; ams.lastTrackFieldMs = millis();
    }
  }
}

// Write the three Entity Update registrations again (serial 'r'): the phone answers with the
// current values, which shows whether notifications still flow on this connection.
static bool ams_reregister() {
  using namespace ams_impl;
  if (!chUpd) return false;
  const uint8_t p[] = { ENT_PLAYER, PL_NAME, PL_PLAYBACK_INFO };
  const uint8_t q[] = { ENT_QUEUE, Q_INDEX, Q_COUNT, Q_SHUFFLE, Q_REPEAT };
  const uint8_t t[] = { ENT_TRACK, TR_ARTIST, TR_ALBUM, TR_TITLE, TR_DURATION };
  bool ok = chUpd->writeValue(p, sizeof p, true);
  ok = chUpd->writeValue(q, sizeof q, true) && ok;
  ok = chUpd->writeValue(t, sizeof t, true) && ok;
  return ok;
}

static uint32_t ams_notify_count() { return ams_impl::notifyCount; }

static void ams_forget_bonds() {
  NimBLEDevice::deleteAllBonds();
  ams_impl::pairOpenUntil = millis() + ams_impl::PAIR_WINDOW_MS;   // re-pairing must be possible
}

// Let a new device bond for the next `ms` (serial / console 'o').
static void ams_open_pairing(uint32_t ms) { ams_impl::pairOpenUntil = millis() + ms; }
static bool ams_pairing_open() { return ams_impl::pairWindowOpen(); }

// Test hook: feed a fake track through the same path the phone uses.
static void ams_inject(const std::string& title, const std::string& album, const std::string& artist) {
  ams.title = title; ams.album = album; ams.artist = artist;
  ams.duration = 200; ams.playState = 1; ams.rate = 1; ams.elapsedAt = 0;
  ams.elapsedStampMs = millis(); ams.queueIndex = -1; ams.queueCount = 0; ams.shuffleMode = -1; ams.repeatMode = -1;
  ams.trackGen++; ams.lastTrackFieldMs = millis(); ams.lastSeenMs = millis();
  ams.injected = true;
}
