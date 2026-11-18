// CarPlay -> 2012-14 iMID bridge, DUET transmit side.
//
// What this does today: drives the iMID's DUET_RX line with now-playing frames at
// 19200 8N1. The frame builder is duet_tx.h, verified byte-for-byte against captured
// head-unit frames. That half is done and testable on its own.
//
// What it does NOT do yet: get the metadata. See bridge/README.md -- the CarPlay
// source on the 2015-16 head unit emits only a 3-byte "Apps" status, no track text,
// so there is nothing to read off B_CAN while CarPlay is playing. Until that is
// solved upstream, use MODE_SERIAL to prove out the DUET side, or MODE_BCAN with a
// Bluetooth/USB/CD source, which the head unit does describe on B_CAN.
//
// Wiring: ESP32 TX pin -> iMID DUET_RX (A13). Common ground with the iMID.
// DUET idles HIGH and the iMID's receiver is 5 V-tolerant TTL-ish, but LEVEL-SHIFT
// 3.3 V -> 5 V if the iMID does not latch frames. NEVER connect DUET_CONT (A30): it
// is a static ~12 V enable and will destroy a 3.3 V pin.
// The iMID ACKs each frame with 0x06 on DUET_TX (A29). Reading it is optional.

#include "duet_tx.h"

// ---- pick how metadata arrives -------------------------------------------------
#define MODE_SERIAL 1     // type "Title|Artist|Album" into the USB serial monitor
#define MODE_BCAN   0     // read the head unit's B_CAN meter frames (see bridge/README.md)

static const int PIN_DUET_TX = 17;   // -> iMID DUET_RX
static const int PIN_DUET_RX = 16;   // <- iMID DUET_TX (ACK, optional)

#define SEND_HEARTBEAT 0  // UNTESTED: whether the iMID requires the HU's 29 30 frame
                          // before it will accept now-playing. Try 0 first.

HardwareSerial Duet(2);

void duet_put(const uint8_t *buf, size_t n) {
  Duet.write(buf, n);
  Duet.flush();
}

static void dly(unsigned ms) { delay(ms); }

void setup() {
  Serial.begin(115200);
  // SERIAL_8N1, idle high, no inversion -- matches the captured line.
  Duet.begin(DUET_BAUD, SERIAL_8N1, PIN_DUET_RX, PIN_DUET_TX);
  Serial.println(F("DUET TX ready. Send: Title|Artist|Album"));
}

// Count the iMID's ACKs so you can tell whether it is listening at all.
static unsigned long acks = 0;
static void drain_acks() {
  while (Duet.available()) if (Duet.read() == 0x06) acks++;
}

#if SEND_HEARTBEAT
// The HU's ~1 s status frame, replayed verbatim from great-duet-capture.csv with the
// track index (byte 11) and elapsed seconds (byte 14) filled in. Bytes 35-37 are the
// field list 41 40 42 -- the types this source offers.
static void send_heartbeat(uint8_t track, uint8_t elapsed) {
  static uint8_t p[42] = {
    0x29,0x30,0x03,0x00,0x01,0x00,0x00,0x05,0xff,0xff,0xff,0x03,0xff,0xf0,0x00,
    0x00,0x00,0x00,0x12,0x00,0x71,0x34,0xff,0xff,0x00,0x00,0x00,0x00,0x00,0x00,
    0x00,0xff,0xff,0x08,0x00,0x41,0x40,0x42,0x00,0x00,0x00,0xf0 };
  uint8_t f[DUET_FRAME_MAX];
  p[11] = track; p[14] = elapsed;
  duet_put(f, duet_wrap(p, sizeof p, f));
}
#endif

void loop() {
  drain_acks();

#if SEND_HEARTBEAT
  static unsigned long last_hb = 0;
  static uint8_t elapsed = 0;
  if (millis() - last_hb >= 1000) { last_hb = millis(); send_heartbeat(1, elapsed++); }
#endif

#if MODE_SERIAL
  if (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length()) {
      int a = line.indexOf('|'), b = line.indexOf('|', a + 1);
      String title  = a < 0 ? line : line.substring(0, a);
      String artist = a < 0 ? ""   : line.substring(a + 1, b < 0 ? line.length() : b);
      String album  = b < 0 ? ""   : line.substring(b + 1);
      duet_send_track(title.c_str(), artist.c_str(), album.c_str(), dly);
      Serial.printf("sent: %s / %s / %s   (acks so far: %lu)\n",
                    title.c_str(), artist.c_str(), album.c_str(), acks);
    }
  }
#endif

#if MODE_BCAN
  // Metadata source not implemented. The B_CAN meter message classes
  // (CANMsg_BCAN_METER_NAVI_RMD, CANMsg_BCAN_MET_CUSTOM) are identified but their
  // byte semantics are not decoded -- see honda-sasanqua-re docs/07-resona-extdisp.md.
  // Decode them, then call duet_send_track() on change. B_CAN is 125 kbit/s.
  #error "MODE_BCAN: no decoded B_CAN metadata frames yet -- see bridge/README.md"
#endif
}
