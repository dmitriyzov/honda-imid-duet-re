// iPhone -> 2012-14 Honda iMID bridge.
//
// Reads the iPhone's now-playing over Bluetooth LE (Apple Media Service, ams.h) and draws it on
// the iMID over DUET as the iPod source (duet_tx.h): iPod icon, UTF-16 title / album / artist
// (32 characters each), "<n> of <m>" counter and progress bar. No head-unit patch, no GA-Net.
// AMS was measured working with wired CarPlay running (2026-12-17, bridge/README.md).
//
// Behaviour:
//   * No album from the app (YouTube, YouTube Music): the album line shows the app's name.
//   * Track change: waits SETTLE_MS after the last title/album/artist update (the phone sends
//     a song's fields within ~30 ms, album last), then sends the minimal iPod track change
//     (boundary status + the three fields, ~0.2 s; duet_tx.h), one frame per loop() pass. A newer
//     skip abandons it and starts over at once. The boundary status is what blanks the screen.
//   * While a track is showing: one status frame per second (elapsed, counter, progress bar).
//     Paused = the bar stops. Counter = the phone's queue position when the app gives one,
//     else "1 of 1"; no duration = full bar ("unknown"), per the owner's display policy.
//   * No phone for PHONE_LOST_MS (or never connected): the idle keep-alive pair every ~5 s,
//     which leaves the iMID on its clock screen. The status and the keep-alive are never mixed.
//   * Clock: the iPhone's local time over Bluetooth (Current Time Service, in ams.h), sent as
//     the clock tick inside every idle group, and in one idle group right after the phone
//     connects (before the first track). The iMID keeps time itself in between, so a time
//     change notified mid-track (DST) lands at the next idle group or reconnect.
//
// Commands -- USB serial (115200) or the Bluetooth console (console.h; Bluefruit Connect > UART,
// nRF Connect, or tools/duet/bridge_console.py on a Mac):
//   p state   t Title|Album|Artist fake track   r re-register AMS   o open pairing 3 min
//   f forget all bonds (opens pairing)   h help
// New devices can bond only in the pairing window: 3 min after power-up, or after 'o' / 'f'.
//
// WIRING -- the signal names are the HEAD UNIT's point of view, so they do NOT cross:
//   ESP32 TX (GPIO17) -> DUET_TX   (iMID A29 / radio B5)   via a 3.3 V -> 5 V level shifter
//   ESP32 RX (GPIO16) <- DUET_RX   (iMID A13 / radio B4)   OPTIONAL; if used, shift 5 V -> 3.3 V
//   GND               -> bare chassis (SH_DUET B15 floats once the radio is gone)
// The DUET_TX line idles at 5.1 V on this car: the level shifter is required, not optional.
//
// DUET_CONT (A30 / B14) must be ENERGISED or the iMID ignores everything: jumper harness A24
// (ACC ~12 V) to B14, as the radio did. NEVER to a GPIO -- it is a static ~12 V line.
//
// Needs: ESP32 board package, library NimBLE-Arduino 2.x (built with 2.5.2).
// Frame builders are checked against the Python encoder by tools/duet/check_duet_tx_h.py.

#include "duet_tx.h"
#include "ams.h"

static const char* BLE_NAME       = "CRV-iMID";
static const int   PIN_DUET_TX    = 17;
static const int   PIN_DUET_RX    = 16;
static const uint32_t SETTLE_MS     = 80;      // quiet time after the last field; measured gap <= 29 ms
static const uint32_t PHONE_LOST_MS = 15000;   // keep the last track up through short dropouts
static const uint32_t KEEPALIVE_MS  = 4992;    // the HDCC's measured idle period

HardwareSerial Duet(2);

void duet_put(const uint8_t *buf, size_t n) {
  Duet.write(buf, n);
  Duet.flush();
}


// ---- iMID receive side: count ACKs, ACK its frames (optional; the HDCC never answers) ----------
static unsigned long acks = 0, rx_frames = 0, tx_tracks = 0;

static void service_rx() {
  static uint8_t buf[128];
  static size_t n = 0;
  static bool in_frame = false, saw_dle = false;
  while (Duet.available()) {
    uint8_t b = Duet.read();
    if (!in_frame) {
      if (b == 0x06) { acks++; continue; }
      if (saw_dle && b == DUET_STX) { in_frame = true; n = 0; saw_dle = false; continue; }
      saw_dle = (b == DUET_DLE);
      continue;
    }
    if (saw_dle) {
      saw_dle = false;
      if (b == DUET_DLE) { if (n < sizeof buf) buf[n++] = DUET_DLE; continue; }
      if (b == DUET_ETX) {
        unsigned long t0 = micros();
        while (!Duet.available() && micros() - t0 < 3000) { }
        if (!Duet.available()) { in_frame = false; n = 0; continue; }
        uint8_t ck = Duet.read();
        rx_frames++;
        if (ck == duet_cksum(buf, n)) { uint8_t ack = 0x06; duet_put(&ack, 1); }
        in_frame = false; n = 0;
        continue;
      }
      in_frame = false; n = 0;
      continue;
    }
    if (b == DUET_DLE) { saw_dle = true; continue; }
    if (n < sizeof buf) buf[n++] = b; else { in_frame = false; n = 0; }
  }
}

// ---- what the iMID is showing -------------------------------------------------------------------
static bool        showing = false;            // a track is on screen (status frames flowing)
static uint32_t    handledGen = 0;
static std::string sentTitle, sentAlbum, sentArtist;

static void counter(unsigned& track, unsigned& total) {
  if (ams.queueCount > 0 && ams.queueIndex >= 0) {
    track = (unsigned)ams.queueIndex + 1;      // AMS index is zero-based
    total = (unsigned)ams.queueCount;
    if (track > 9999) track = 9999;            // 4 BCD digits on the wire
    if (total > 9999) total = 9999;
  } else {
    track = 0; total = 0;                      // duet_tx shows "1 of 1"
  }
}

static unsigned percentNow() {
  if (ams.duration <= 0) return 0;             // 0 = full bar = "unknown" (display policy)
  float p = 100.0f * ams.elapsedNow() / ams.duration;
  if (p < 1) p = 1;                            // a real position never sends 0
  if (p > 99) p = 99;
  return (unsigned)p;
}

// The track-change sequence runs one frame per loop() pass (duet_ipod_track_step), so BLE
// updates keep flowing and a newer skip restarts it at once. The minimal sequence (2026-12-25
// bench) takes ~0.2 s; the title is on the wire ~30 ms after the skip.
static int         seqStep = -1;               // -1 = no sequence in flight
static uint32_t    seqDue = 0;
static std::string seqTitle, seqAlbum, seqArtist;
static unsigned    seqTrack = 0, seqTotal = 0;

// The album line: the album, or the app's name when the app gives no album (YouTube and
// YouTube Music usually send none), so the middle line says where the sound comes from.
static std::string albumLine() {
  uint16_t u[DUET_IPOD_MAX_CHARS];               // an album of nothing but emoji is empty too
  return duet_utf8_to_utf16(ams.album.c_str(), u, DUET_IPOD_MAX_CHARS) ? ams.album : ams.app;
}

static void sendTrack() {
  counter(seqTrack, seqTotal);
  if (seqStep >= 0) Console.printf("%8lu [duet] abandoning \"%s\" at step %d\n", millis(),
                                  seqTitle.c_str(), seqStep);
  seqTitle = ams.title; seqAlbum = albumLine(); seqArtist = ams.artist;
  Console.printf("%8lu [duet] track: %s | %s | %s  (%u of %u)\n", millis(), seqTitle.c_str(),
                seqAlbum.c_str(), seqArtist.c_str(), seqTotal ? seqTrack : 1,
                seqTotal ? seqTotal : 1);
  seqStep = 0; seqDue = millis();
  sentTitle = ams.title; sentAlbum = ams.album; sentArtist = ams.artist;
  showing = true;
  tx_tracks++;
}

// The phone's shuffle/repeat (AMS) -> the iMID's play-mode icons (status byte 17). Repeat ALL
// has no icon (byte-17 sweep 2026-12-27), so it shows nothing, like repeat off. NOTE: iOS
// reports both as 0 whatever the Music app is set to (measured), so in practice no icon shows.
static void updatePlaymode() {
  uint8_t m = 0;
  if (ams.shuffleMode == 1 || ams.shuffleMode == 2) m |= 0x10;
  if (ams.repeatMode == 1) m |= 0x01;
  if (m != duet_ipod_playmode)
    Console.printf("%8lu [duet] play mode: shuffle %d repeat %d -> byte 17 = %02x\n", millis(),
                   ams.shuffleMode, ams.repeatMode, m);
  duet_ipod_playmode = m;
}

static void runSequence() {
  updatePlaymode();
  if (seqStep < 0 || (int32_t)(millis() - seqDue) < 0) return;
  unsigned pause = duet_ipod_track_step(seqStep, seqTitle.c_str(), seqAlbum.c_str(),
                                        seqArtist.c_str(), seqTrack, seqTotal);
  seqDue = millis() + pause;
  if (seqStep == DUET_IPOD_TITLE_STEP) Console.printf("%8lu [duet] title on the wire\n", millis());
  if (++seqStep >= DUET_IPOD_TRACK_STEPS) seqStep = -1;
}

static void sendStatus() {
  updatePlaymode();
  unsigned track, total;
  counter(track, total);
  if (!total) { track = 1; total = 1; }
  duet_send_ipod_status((unsigned)ams.elapsedNow(), track, total, 1, percentNow(), 0);
}

// The idle keep-alive group, as proven on the car with duet_send.py (2026-11-22): keep-alive 1,
// the clock tick when the phone's time is known (the stock HU puts it +14 ms after keep-alive 1;
// a 7:11 AM test set the iMID's clock this way), then keep-alive 2 200 ms after keep-alive 1.
// Sent ONLY while no track is showing: mixed with the status it flips the display to the clock.
static void idleGroup() {
  unsigned hh, mm; bool pm;
  duet_send_keepalive1();
  if (ams.timeNow(hh, mm, pm)) {
    delay(14);
    duet_send_time((uint8_t)hh, (uint8_t)mm, pm);
    Console.printf("%8lu [duet] idle group, clock %u:%02u %s\n", millis(), hh, mm, pm ? "PM" : "AM");
    delay(186);
  } else {
    delay(200);
  }
  duet_send_keepalive2();
}

static void printState() {
  unsigned track, total;
  counter(track, total);
  Console.printf("phone %s, app \"%s\", state %d, %s / %s / %s, %.0f of %.0f s, queue %d/%d, "
                "showing %d, tracks sent %lu, iMID acks %lu, iMID frames %lu, AMS notifications %lu, "
                "shuffle %d repeat %d\n",
                ams.connected ? "connected" : "absent", ams.app.c_str(), ams.playState,
                ams.title.c_str(), ams.album.c_str(), ams.artist.c_str(), ams.elapsedNow(),
                ams.duration, ams.queueIndex, ams.queueCount, showing, tx_tracks, acks, rx_frames,
                (unsigned long)ams_notify_count(), ams.shuffleMode, ams.repeatMode);
}

static const char* HELP =
  "commands: p state | t Title|Album|Artist fake track | r re-register AMS | "
  "o open pairing 3 min | f forget all bonds | x N HH force status byte N | x N - release | "
  "x - release all | s toggle symbol stripping (bench) | c H:MM a|p send one time frame | h help";

// 'x' = bench experiment: force iPod-status byte N (2..31) to hex value HH on every status frame.
static void forceByte(String s) {
  s.trim();
  if (s == "-") {
    memset(duet_status_force_on, 0, sizeof duet_status_force_on);
    Console.println("status bytes: all released");
    return;
  }
  int sp = s.indexOf(' ');
  int n = (sp < 0 ? s : s.substring(0, sp)).toInt();
  String v = sp < 0 ? "" : s.substring(sp + 1);
  v.trim();
  if (n < 2 || n > 31 || v.isEmpty()) { Console.println("usage: x N HH | x N - | x -"); return; }
  if (v == "-") duet_status_force_on[n] = 0;
  else { duet_status_force_val[n] = (uint8_t)strtoul(v.c_str(), nullptr, 16); duet_status_force_on[n] = 1; }
  Console.print("status bytes forced:");
  for (int i = 2; i < 32; i++)
    if (duet_status_force_on[i]) Console.printf(" [%d]=%02x", i, duet_status_force_val[i]);
  Console.println();
  if (showing) sendStatus();
}

static void command(String line) {
  line.trim();
  if (line.isEmpty()) return;
  Console.printf("> %s\n", line.c_str());
  if (line == "p") printState();
  else if (line == "h" || line == "?") Console.println(HELP);
  else if (line == "f") { ams_forget_bonds(); Console.println("bonds deleted; pairing open 3 min"); }
  else if (line == "o") { ams_open_pairing(180000); Console.println("pairing open for 3 min"); }
  else if (line == "r") Console.printf("re-register: %s\n", ams_reregister() ? "ok" : "failed");
  else if (line == "x" || line.startsWith("x ")) forceByte(line.substring(1));
  else if (line.startsWith("c ")) {           // bench: one standalone time frame, e.g. "c 7:11 a"
    int h = 0, m = 0; char ap = 'a';
    if (sscanf(line.c_str() + 2, "%d:%d %c", &h, &m, &ap) >= 2 && h >= 1 && h <= 12 && m >= 0 && m < 60) {
      duet_send_time((uint8_t)h, (uint8_t)m, ap == 'p' || ap == 'P');
      Console.printf("sent time %d:%02d %s alone\n", h, m, (ap == 'p' || ap == 'P') ? "PM" : "AM");
    } else Console.println("usage: c H:MM [a|p]");
  }
  else if (line == "s") {
    duet_keep_symbols = !duet_keep_symbols;
    Console.printf("symbol stripping %s\n", duet_keep_symbols ? "OFF (bench: everything sent, emoji as surrogate pairs)" : "ON");
  }
  else if (line.startsWith("t ")) {
    String s = line.substring(2);
    int a = s.indexOf('|'), b = a < 0 ? -1 : s.indexOf('|', a + 1);
    String title  = a < 0 ? s : s.substring(0, a);
    String album  = a < 0 ? "" : s.substring(a + 1, b < 0 ? s.length() : b);
    String artist = b < 0 ? "" : s.substring(b + 1);
    ams_inject(title.c_str(), album.c_str(), artist.c_str());
  }
  else Console.printf("unknown command; %s\n", HELP);
}

// Commands from USB serial and from Bluetooth consoles (console.h): the same set.
static void commands() {
  if (Serial.available()) command(Serial.readStringUntil('\n'));
  std::string c;
  while (console_take(c)) command(String(c.c_str()));
}

void setup() {
  Serial.begin(115200);
  delay(300);
  // SERIAL_8E1 -- EVEN parity. 8N1 frames are silently ignored by the iMID.
  Duet.begin(DUET_BAUD, SERIAL_8E1, PIN_DUET_RX, PIN_DUET_TX);
  ams_begin(BLE_NAME);
  Console.printf("\niPhone -> iMID bridge. Pair \"%s\" in the iPhone's Bluetooth settings.\n", BLE_NAME);
  Console.println(HELP);
  Console.println("Bluetooth console: Nordic UART (Bluefruit Connect > UART), bonded devices only");
}

void loop() {
  ams_poll();
  service_rx();
  commands();
  console_poll();

  const uint32_t now = millis();
  const bool phonePresent = ams.connected || ams.injected || (ams.lastSeenMs &&
                            now - ams.lastSeenMs < PHONE_LOST_MS);

  // Phone time arrived (or changed) while nothing is on screen: one idle group carrying it,
  // before the first track -- the stock head unit does the same at power-up. The iMID only
  // takes the time inside the idle group, and runs its own clock in between.
  static uint32_t clockGen = 0;
  if (!showing && seqStep < 0 && ams.timeValid && clockGen != ams.timeGen) {
    clockGen = ams.timeGen;
    idleGroup();
  }

  // While a track shows: the time frame ALONE (no keep-alives, which would flip the screen to
  // the clock) the moment the phone's minute changes -- what the stock radio does in the iPod
  // captures (e.g. 12:03 -> 12:04 at t=29.1 in "iMid, stock HU, USB music.csv"). Sending it at
  // the rollover also keeps the iMID's minute in step with the phone's seconds.
  static int lastMinute = -1;
  if (showing && seqStep < 0) {
    unsigned hh, mm; bool pm;
    if (ams.timeNow(hh, mm, pm)) {
      int key = (int)(hh * 60 + mm + (pm ? 720 : 0));
      if (key != lastMinute) {
        if (lastMinute >= 0) {
          duet_send_time((uint8_t)hh, (uint8_t)mm, pm);
          Console.printf("%8lu [duet] clock %u:%02u %s (minute change, during playback)\n",
                         millis(), hh, mm, pm ? "PM" : "AM");
        }
        lastMinute = key;
      }
    }
  }

  // A track change, once the fields have settled.
  if (phonePresent && ams.trackGen != handledGen && now - ams.lastTrackFieldMs >= SETTLE_MS) {
    handledGen = ams.trackGen;
    bool changed = ams.title != sentTitle || ams.album != sentAlbum || ams.artist != sentArtist;
    if (!ams.title.empty() && (changed || !showing)) sendTrack();
  }

  // Phone gone for good: drop back to the idle keep-alive (iMID shows its clock).
  if (!phonePresent && showing) {
    Console.println("[duet] phone gone -> idle");
    showing = false;
    sentTitle.clear(); sentAlbum.clear(); sentArtist.clear();
  }
  // Reconnected with the same track still playing: show it again.
  if (phonePresent && !showing && !ams.title.empty() && now - ams.lastTrackFieldMs >= SETTLE_MS)
    sendTrack();

  runSequence();

  static uint32_t lastStatus = 0, lastKeep = 0;
  if (seqStep >= 0) {
    lastStatus = now;              // no periodic status mid-sequence (it would carry stale data)
  } else if (showing) {
    if (now - lastStatus >= 1000) { lastStatus = now; sendStatus(); }
  } else if (now - lastKeep >= KEEPALIVE_MS) {
    lastKeep = now;
    idleGroup();
  }
  delay(5);
}
