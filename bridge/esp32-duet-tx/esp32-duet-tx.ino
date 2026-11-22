// CarPlay -> 2012-14 iMID bridge, DUET transmit side.
//
// What this does today: drives the iMID's DUET_RX line with now-playing frames at
// 19200 8E1 (EVEN parity). The frame builder is duet_tx.h, verified byte-for-byte against captured
// head-unit frames. That half is done and testable on its own.
//
// What it does NOT do yet: get the metadata. See bridge/README.md -- the CarPlay
// source on the 2015-16 head unit emits only a 3-byte "Apps" status, no track text,
// so there is nothing to read off B_CAN while CarPlay is playing. Until that is
// solved upstream, use MODE_SERIAL to prove out the DUET side, or MODE_BCAN with a
// Bluetooth/USB/CD source, which the head unit does describe on B_CAN.
//
// The link is SYMMETRIC: both sides send DLE/STX/ETX frames and both ACK with 0x06.
// At power-up the iMID polls with an op-0xd4 frame until something transmits. ACKing those
// polls is OPTIONAL -- a Metra HDCC never answers and the iMID works anyway -- but this
// sketch does it, because it stops the polling and keeps a capture readable.
//
// WIRING -- the signal names are the HEAD UNIT's point of view, so they do NOT cross:
//   ESP32 TX  -> DUET_TX   (iMID A29 / radio B5)   the head unit transmits here
//   ESP32 RX  <- DUET_RX   (iMID A13 / radio B4)   the iMID transmits here
//   GND       -> SH_DUET (B15) or chassis
// Wiring it by label alone inverts this and nothing works. Verified on the car 2026-11-22.
//
// LEVELS: the line measured 5.1 V idle on this car, so a 3.3 V ESP32 pin MUST be level
// shifted to 5 V -- this is not optional.
//
// DUET_CONT (A30 / B14) must be ENERGISED or the iMID never transmits at all and ignores
// everything sent to it -- it is driven by the head unit, not by the car, so with the radio
// removed the bridge must supply ACC-switched ~12 V to it (harness A24 is that ACC feed).
// NEVER connect it to a GPIO: it is a static ~12 V line and will destroy a 3.3 V pin.

// NOTE: tools/duet/duet_send.py is the reference implementation and is ahead of this
// sketch -- it speaks the iPod/USB family (iPod icon, UTF-16 text, track counter, progress
// bar), which is the preferred masquerade. duet_tx.h now has those builders too
// (duet_send_ipod_field / duet_send_ipod_status); this sketch still drives the disc family.

#include "duet_tx.h"

// ---- pick how metadata arrives -------------------------------------------------
#define MODE_SERIAL 1     // type "Title|Artist|Album" into the USB serial monitor
#define MODE_BCAN   0     // read the head unit's B_CAN meter frames (see bridge/README.md)

static const int PIN_DUET_TX = 17;   // -> DUET_TX  (iMID A29 / radio B5), via level shifter
static const int PIN_DUET_RX = 16;   // <- DUET_RX  (iMID A13 / radio B4)

#define SEND_HEARTBEAT 1  // REQUIRED, not optional. Settled on the car: now-playing text
                          // sent on its own is ACKed and then silently discarded. The iMID
                          // only accepts text that arrives inside a track-change sequence,
                          // with the ~1 s op-0x30 status frame present.
                          // The status and the idle beacon are MUTUALLY EXCLUSIVE: send the
                          // beacon only when nothing is playing, or the display flips to the
                          // clock and back once per beacon.

HardwareSerial Duet(2);

void duet_put(const uint8_t *buf, size_t n) {
  Duet.write(buf, n);
  Duet.flush();
}

static void dly(unsigned ms) { delay(ms); }

void setup() {
  Serial.begin(115200);
  // SERIAL_8E1 -- EVEN parity, idle high, no inversion. The line is NOT 8N1: frames
  // sent without the parity bit are structurally invalid and the iMID ignores them.
  Duet.begin(DUET_BAUD, SERIAL_8E1, PIN_DUET_RX, PIN_DUET_TX);
  Serial.println(F("DUET TX ready. Send: Title|Artist|Album"));
}

// Read the iMID's wire: count its ACKs, and ACK its own frames back.
// The iMID's power-up poll (op 0xd4) must be answered or the link may not come up.
static unsigned long acks = 0, rx_frames = 0;

static void service_rx() {
  static uint8_t buf[128];
  static size_t n = 0;
  static bool in_frame = false, saw_dle = false;

  while (Duet.available()) {
    uint8_t b = Duet.read();

    if (!in_frame) {
      if (b == 0x06) { acks++; continue; }            // plain ACK from the iMID
      if (saw_dle && b == DUET_STX) { in_frame = true; n = 0; saw_dle = false; continue; }
      saw_dle = (b == DUET_DLE);
      continue;
    }

    if (saw_dle) {                                     // previous byte was 0x10
      saw_dle = false;
      if (b == DUET_DLE) { if (n < sizeof buf) buf[n++] = DUET_DLE; continue; }  // unstuff
      if (b == DUET_ETX) {                             // frame done; next byte is its checksum
        unsigned long t0 = micros();                   // ~0.5 ms behind; don't spin forever
        while (!Duet.available() && micros() - t0 < 3000) { }
        if (!Duet.available()) { in_frame = false; n = 0; continue; }
        uint8_t ck = Duet.read();
        rx_frames++;
        if (ck == duet_cksum(buf, n)) {
          uint8_t ack = 0x06;                          // this is the handshake
          duet_put(&ack, 1);
        }
        in_frame = false; n = 0;
        continue;
      }
      in_frame = false; n = 0;                         // malformed -- resync
      continue;
    }

    if (b == DUET_DLE) { saw_dle = true; continue; }
    if (n < sizeof buf) buf[n++] = b; else { in_frame = false; n = 0; }
  }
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
  service_rx();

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
      Serial.printf("sent: %s / %s / %s   (iMID acks: %lu, iMID frames: %lu)\n",
                    title.c_str(), artist.c_str(), album.c_str(), acks, rx_frames);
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
