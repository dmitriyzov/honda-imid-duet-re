// console.h -- the bridge's log and commands over Bluetooth LE as well as USB serial.
//
// A standard "Nordic UART Service" (NUS) on the same NimBLE server the iPhone already connects
// to, so ready-made apps can talk to it: Bluefruit Connect (Adafruit) -> UART, or nRF Connect.
// From a Mac: tools/duet/bridge_console.py.
//
//   Console.printf(...)   prints to USB serial AND queues the text, line by line, for every
//                         subscribed Bluetooth console. The last CONSOLE_BACKLOG lines are
//                         replayed to a console when it subscribes.
//   console_take(cmd)     the next command line typed into a Bluetooth console, if any.
//   console_poll()        call every loop(): sends the queued lines.
//
// Security: commands are accepted, and the log is sent, only on ENCRYPTED links, i.e. from
// devices bonded with the bridge. New bonds are accepted only in the pairing window (ams.h).
//
// Threading: Console is for loop() context only. NimBLE callbacks keep using Serial directly;
// the write callback only queues bytes.

#pragma once
#include <Arduino.h>
#include <NimBLEDevice.h>
#include <string>

#define CONSOLE_BACKLOG 40
#define CONSOLE_MAX_PEERS 4

namespace console_impl {

static const NimBLEUUID NUS_SVC("6E400001-B5A3-F393-E0A9-E50E24DCCA9E");
static const NimBLEUUID NUS_RX ("6E400002-B5A3-F393-E0A9-E50E24DCCA9E");   // console -> bridge
static const NimBLEUUID NUS_TX ("6E400003-B5A3-F393-E0A9-E50E24DCCA9E");   // bridge -> console

static NimBLECharacteristic* tx = nullptr;
static NimBLEServer* server = nullptr;
static QueueHandle_t rxq;

// Subscribed consoles (connection handles); written from the NimBLE task, read in loop().
static volatile uint16_t subs[CONSOLE_MAX_PEERS] = { 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF };
static volatile bool newSubscriber = false;

// The log: a ring of finished lines; `written` counts every line ever finished.
static std::string ring[CONSOLE_BACKLOG];
static uint32_t written = 0, sent = 0;

static void setSub(uint16_t h, bool on) {
  for (int i = 0; i < CONSOLE_MAX_PEERS; i++) if (subs[i] == h) subs[i] = 0xFFFF;
  if (!on) return;
  for (int i = 0; i < CONSOLE_MAX_PEERS; i++) if (subs[i] == 0xFFFF) { subs[i] = h; break; }
  newSubscriber = true;
}

class RxCB : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& ci) override {
    if (!ci.isEncrypted()) return;                         // bonded devices only
    std::string v = c->getValue();
    size_t start = 0;                                      // one command per line; an app that
    while (start <= v.size()) {                            // sends no newline sends one command
      size_t nl = v.find_first_of("\r\n", start);
      std::string line = v.substr(start, nl == std::string::npos ? std::string::npos : nl - start);
      if (!line.empty()) {
        std::string* p = new std::string(line);
        if (xQueueSend(rxq, &p, 0) != pdTRUE) delete p;
      }
      if (nl == std::string::npos) break;
      start = nl + 1;
    }
  }
};

class TxCB : public NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic*, NimBLEConnInfo& ci, uint16_t subValue) override {
    setSub(ci.getConnHandle(), subValue != 0 && ci.isEncrypted());
  }
};

} // namespace console_impl

class ConsoleOut : public Print {
 public:
  size_t write(uint8_t c) override {
    Serial.write(c);
    if (c == '\r') return 1;
    if (c == '\n') { finish(); return 1; }
    if (cur.size() < 240) cur += (char)c;
    return 1;
  }
  size_t write(const uint8_t* b, size_t n) override {
    for (size_t i = 0; i < n; i++) write(b[i]);
    return n;
  }
 private:
  std::string cur;
  void finish() {
    using namespace console_impl;
    ring[written % CONSOLE_BACKLOG] = cur;
    written++;
    cur.clear();
  }
};

static ConsoleOut Console;

// Create the NUS service on `srv`. Call before advertising starts.
static void console_begin(NimBLEServer* srv) {
  using namespace console_impl;
  server = srv;
  rxq = xQueueCreate(8, sizeof(std::string*));
  NimBLEService* s = srv->createService(NUS_SVC);
  NimBLECharacteristic* rx = s->createCharacteristic(
      NUS_RX, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR | NIMBLE_PROPERTY::WRITE_ENC);
  rx->setCallbacks(new RxCB());
  tx = s->createCharacteristic(NUS_TX, NIMBLE_PROPERTY::NOTIFY | NIMBLE_PROPERTY::READ_ENC);
  tx->setCallbacks(new TxCB());
  s->start();
}

static void console_disconnected(uint16_t h) { console_impl::setSub(h, false); }

static bool console_take(std::string& cmd) {
  using namespace console_impl;
  std::string* p;
  if (!rxq || xQueueReceive(rxq, &p, 0) != pdTRUE) return false;
  cmd = *p; delete p;
  return true;
}

// Send queued lines to every subscribed console, at most 8 lines per call.
static void console_poll() {
  using namespace console_impl;
  if (!tx || !server) return;
  bool any = false;
  for (int i = 0; i < CONSOLE_MAX_PEERS; i++) if (subs[i] != 0xFFFF) any = true;
  if (!any) { sent = written; return; }                    // nobody listening: drop
  if (newSubscriber) {                                     // replay the backlog
    newSubscriber = false;
    sent = written > CONSOLE_BACKLOG ? written - CONSOLE_BACKLOG : 0;
  }
  if (written - sent > CONSOLE_BACKLOG) sent = written - CONSOLE_BACKLOG;   // overrun
  for (int k = 0; k < 8 && sent < written; k++, sent++) {
    std::string line = ring[sent % CONSOLE_BACKLOG] + "\n";
    for (int i = 0; i < CONSOLE_MAX_PEERS; i++) {
      uint16_t h = subs[i];
      if (h == 0xFFFF) continue;
      uint16_t mtu = server->getPeerMTU(h);
      size_t chunk = mtu > 23 ? mtu - 3 : 20;
      if (chunk > 180) chunk = 180;
      for (size_t off = 0; off < line.size(); off += chunk)
        tx->notify((const uint8_t*)line.data() + off, std::min(chunk, line.size() - off), h);
    }
  }
}
