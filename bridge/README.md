# The bridge

The DUET side is finished and verified. The **metadata source is decided**: patch the head
unit so CarPlay's now-playing is emitted on the existing **CD (or USB) external-display
path**, so the iMID renders it as if a CD were playing. The accepted cost is a CD icon
instead of cover art — artwork never leaves the HU on any bus anyway, so no approach gets it
without emulating an iPod on the iMID's own port.

That makes the bridge's input the *existing, already-working* CD/USB metadata path rather
than anything CarPlay-specific, which is what the firmware work in the sibling
**honda-sasanqua-re** repo delivers. Nothing below blocks on CarPlay any more.

- [`esp32-duet-tx/duet_tx.h`](esp32-duet-tx/duet_tx.h) — portable C99 frame builder.
  Byte-for-byte identical to captured head-unit frames (checked by
  [`../tools/duet/duet_encode.py`](../tools/duet/duet_encode.py), 39 checks).
- [`esp32-duet-tx/esp32-duet-tx.ino`](esp32-duet-tx/esp32-duet-tx.ino) — flashable
  ESP32 sketch, for the permanent in-car install.
- [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py) — **run this first.** It drives
  the line from a laptop through a plain USB-TTL serial adapter, so no microcontroller is
  needed to answer the open questions. Four modes, from an exact HDCC replica up to a
  full head-unit
  imitation; the ACK responder runs in all of them.

**You do not need an ESP32 to test.** DUET is ordinary 19,200 **8E1** serial, so a $5 USB-TTL
adapter plus `duet_send.py` does everything the sketch does, with a prompt instead of a
firmware flash. The ESP32 only earns its place in the finished install, where the bridge has
to run standalone in the car and read the head unit's bus for itself.

## Wiring

| ESP32 | iMID 32P | note |
|---|---|---|
| TX (GPIO17) | `DUET_RX` A13 | level-shift 3.3 V → 5 V if frames are not latched |
| RX (GPIO16) | `DUET_TX` A29 | **required, not optional** — the iMID polls at power-up and must be ACKed |
| GND | GND | required |
| — | `DUET_CONT` A30 | **never connect.** Static ~12 V enable, not data |

The sketch ACKs every well-formed frame the iMID sends. That is the handshake: the iMID is the
link initiator and repeats its op-`0xd4` poll every ~320 ms until something answers.

## Why the input side is the CD path, and not B_CAN-during-CarPlay

Worth recording so it is not re-litigated: a bridge that simply listens on B_CAN while CarPlay
plays would hear nothing. Per the sibling repo's static analysis
(`docs/notes/CarPlay_Metadata_Findings.txt`, `docs/notes/DESIGN-CarPlay-to-iMID.txt`), CD,
radio, iPod, USB and Bluetooth sources hand track text to the V850 sub-CPU, which builds the
B_CAN meter frames — but CarPlay hands it only a 3-byte status
(`DIPO_IMID_STATUS_APPS`), and the sub-CPU maps CarPlay to display state 11, which drops track
text. The iAP2 `NowPlayingUpdate` payload is received and queued in `NEventWatcher.exe`, but no
path from there to the B_CAN sender has been found.

Hence the chosen plan: make CarPlay *report as CD or USB* upstream, and the metadata arrives on
a path that already works. The deployment gate for modified firmware is tracked in the sibling
repo.

## Looking like a CD source

**This is now settled.** A capture that switches CD → AM → FM shows that the source is not a
mode byte at all: each source has its own opcode family, and **byte 2 of the `op 0x30` status
frame is the selector** (`0x03` disc, `0x01` tuner). To be a CD as far as the iMID is
concerned, speak the disc family — in this order:

1. `0b 32 40 00 00 00 00 00 00 36 00 00` (the disc indicator) before any text,
2. a `29 30 03 …` status frame — **byte 2 = `0x03` is what selects the CD renderer**,
3. the three text frames with types `0x41` Title / `0x40` Album / `0x42` Artist.

Nothing else distinguishes the CD source on this link, and there is no tuner field that has to
be suppressed — simply never sending `op 0x51`/`op 0xdf` is enough. The encoder already emits
exactly this. See the source section of the protocol reference for the evidence.

## The test session, in order

1. **Set the adapter's jumper to 5 V** — `DUET_TX` measured 5.1 V idle. No divider needed.
2. Wire TX → `A13`, RX → `A29`, GND → `SH_DUET`/chassis. **Leave `DUET_CONT` (A30) alone** — it
   must stay energised or the iMID will not say a word — and make sure nothing else is driving
   `A13` at the same time as the adapter.
3. `--mode hdcc` (run it with plain `python3`, **not** `python3 -I` — isolated mode hides the
   user site-packages where pyserial lives, and reports it as missing). This is a byte-exact replica of a shipping product, so it *must* work. The
   iMID should start ACKing within a few seconds. **If it does not, stop** — the problem is
   wiring, grounding or logic level, and no amount of protocol work will fix it.
4. `--mode text`, and type a track. This answers the last real question: does now-playing text
   need anything beyond the two keep-alives?
5. If text does not appear, escalate: `--mode disc`, then `--mode full`.
6. Once text works, run `--mode text` four times toggling `--time` and `--no-ack` to find which
   lever controls the clock (see below).

## What a real product gets away with

The best evidence for how little the bridge has to do comes from capturing a **Metra HDCC-01**
with the stock head unit unplugged. In 67 seconds it sent **20 frames, of three types**:

| Frame | Len | Cadence | Content |
|---|---|---|---|
| `10 30 00 00 00 00 00 ff ff 00 …` | 17 | every ~4.99 s | fixed |
| `71 60 00 0b 00 00 ff ff 00 …` | 114 | ~200 ms later | fixed |
| `05 3a <state> <hh> <mm> <ap>` | 6 | on time change | the clock |

No status frame, no disc indicator, no `0x06` ACKs — and the iMID powered up, showed a clock and
ran its menus. So:

- **Presence costs two fixed frames every ~5 s.** The encoder emits both already, byte-for-byte
  (checksums `0x33` and `0xf6`).
- **The clock is one frame.** `op 0x3a` carries hour, minute and AM/PM; no menu interaction is
  needed. `clock_tick()` in the encoder builds it.
- **Answering the iMID's poll is optional.** The HDCC never answers; the iMID polled 414 times
  and worked anyway. Reply anyway — it is one byte and it quiets the line — but do not treat a
  missing ACK as the reason something does not work.
- **Group timing is loose.** The stock HU packs its beacon into ~40 ms, the HDCC spaces two
  frames 200 ms apart. Don't bother replicating the stock timing precisely.

## Use the iPod family — no CD icon needed

**The CD-icon compromise is off.** The iPod/USB family is decoded and proven on the car: source
byte `0x06` with `op 0x50` sub-type `0x06` text in **UTF-16BE**. The iMID shows an **iPod icon**,
renders accented and Cyrillic text, and does all of it with **nothing plugged into its own USB
port** — which settles the one risk the design notes flagged as sharp.

What works, driven from the laptop and verified on screen: title, album, artist, a "*n* of *m*"
track count, and a smooth progress bar. `--mode disc` remains as a fallback; it is Latin-1 only
and shows a CD icon.

Four things to get right, all found on the car:

- **Byte 31 is BCD percent, and must never be 0.** It is not a 0–255 scale — binary makes the
  bar sweep to the end and jump backwards as the nibbles roll past 9 — and `0x00` draws a
  **full** bar, so a track starting at 0% looks finished. Clamp to 1–99.
- **Byte 30 bit `0x40`** must be set or the count is replaced by "Push SELECT for Song List".
- **Byte 7 must be `0x02`**: at `0x00` the iMID blanks every text field and shows only the icon.
- **Send the clear-then-populate burst only on a real track change**, never on a timer, or the
  text flickers.

### Display policy for the CAN→DUET layer — decided, not derived

Two cases the car's data will not always cover. These are **product decisions**, chosen
deliberately; the protocol permits either:

| Missing input | What to send | Why |
|---|---|---|
| **No track count / position** | `track=1, total=1`, count **shown** | Better than a misleading "n of n", and better than the "Push SELECT for Song List" placeholder, which invites a press that does nothing. |
| **No duration or progress** | `percent=0` → **full bar** | `0x00` means "position unknown" to the iMID and draws a full bar. The iMID never draws a convincingly empty bar, so a full one is the better default than a misleadingly precise empty one. |

Consequence in the builder: **`percent=0` is reserved for "unknown"**. A track genuinely at the
start must pass `1`, not `0`. `duet_send.py` floors its computed percentage at 1 for exactly
this reason.

### Running it

```
python3 tools/duet/duet_send.py --port /dev/cu.usbserial-XXXX --total 12 --duration 200
```

Then type `Title|Artist|Album`. `--total` is optional: without it the display reads "1 of 1",
per the policy above.

⚠ **Only one process may hold the serial port.** A second one interleaves bytes mid-frame and
the display flickers between the audio screen and "Audio Off" — which looks like a protocol
fault and is not. `pkill -f duet_send.py` first if unsure.

## The clock: the bridge owns it

**Send the time message and the iMID follows it** — verified by pushing a deliberately wrong
7:11 AM and watching the display change. The bridge therefore **needs a time source** (the
car's clock off B_CAN, or a small RTC); it cannot leave the job to the iMID.

The iMID's own clock menu stays **frozen** either way — with the time message, without it, and
across a power cycle. That is also how the car behaves with its stock radio, so it is normal
rather than a problem. The Metra HDCC somehow leaves that menu editable; we could not reproduce
it over DUET and it is unexplained.

<details><summary>The superseded plan (kept so it is not re-derived)</summary>

## The clock is a design choice, not a problem to solve

Comparing three setups on the car (nothing on DUET / Metra HDCC / stock HU) shows the iMID lets
you edit its clock **only** when a live peer is present *and* that peer does not advertise the
time. So:

- **Omit the time message** → *probably* the iMID keeps its own clock and the owner sets it from
  the steering wheel, so **the bridge needs no time source at all.** Preferred, but see below.
- **Send the time message every beacon** → the bridge owns the clock and must source the time.

⚠ **Which lever actually controls it is not settled.** Two differences between the HDCC (clock
editable) and the stock HU (clock locked) each explain it, and every capture fits both: the HU
**advertises the time** in each keep-alive cycle and the HDCC does not, *and* the HU **ACKs** the
iMID while the HDCC never does. More HDCC captures cannot separate them — it does both the same
way every time.

So test it with this bridge on the first run. Send the two keep-alives, then toggle the time
message and the ACK responder independently and check the iMID's clock menu in each of the four
combinations. The two mixed rows tell you which lever matters, and either answer is the one the
build needs.

**`DUET_CONT` — measured and settled.** ACC on with nothing connected: `A30` reads **0 V**
(with a head unit it reads ~12 V). So the head unit drives it; the car's ignition does not.
**The permanent bridge must supply ACC-switched ~12 V to iMID `A30`.**

**Where to get the 12 V:** the radio's power connector has **`ConnA` pin `A24` = ACC, switched
12 V**. That is the radio's own ACC feed, and the radio passes it to `B14` as `DUET_CONT`
(measured ~10 V at key on, ~12 V at ACC). So a jumper from harness **`A24` → `B14`** reproduces
exactly what the radio does, and is what both the bench test and the permanent install need
whenever the radio is unplugged.

⚠ **If you unplug the stock radio to reach the harness, you remove `DUET_CONT` with it** and
the iMID goes completely silent — no polls, nothing to receive, and nothing you transmit is
acted on. This looks identical to a wiring fault. Measure `B14` before debugging anything else.

**For bench testing you can avoid the jumper entirely.** Leave the stock radio plugged in so it
keeps asserting `DUET_CONT`, and disconnect only the **`DUET_RX` conductor (radio `B4` → iMID
`A13`)** so the adapter is the only thing driving the iMID's input. The adapter's RX can share
`A29` with the radio — listening does not conflict. With no HU and no HDCC the iMID never even
brings up its DUET transmitter — 67 s of capture, zero frames, one wire flat idle-high — and
`DUET_CONT` is the likely enable. Never probe or drive it: static ~12 V.

## Bench-session traps (learned the hard way, 2026-11-22)

- **A floating adapter RX input looks exactly like a working link.** An unconnected FTDI input
  picks up noise and emits structured, repeating garbage at a plausible rate, and the RX LED
  blinks convincingly. 6750 bytes arrived this way with **zero** valid frames. Always check the
  frame count, never the LED. A quick confirmation: re-listen at several baud rates — real
  traffic frames cleanly at exactly one of them, noise frames at none.
- **The loopback jumper the board ships with is not a defect**, but leaving it on while wired to
  the car ties your TX output to the iMID's TX output. Remove it before connecting, and use it
  beforehand to prove the adapter.
- **`python3 -I` hides pyserial** (isolated mode drops user site-packages). Use plain `python3`.
- **Use `/dev/cu.*`, never `/dev/tty.*`** — the `tty` device blocks on open and the program
  hangs before transmitting anything, which looks like "nothing happened".
- **Driving a wire proves only that you drive it**, not that it reaches the far end. A line that
  dips when you transmit may still be open at the iMID.
- **Both DUET wires idle at 5 V once `DUET_CONT` is asserted**, so idle voltage cannot tell them
  apart in a live system. It only works with `DUET_CONT` off, where the iMID's output reads 5 V
  and its input reads 0 V.

## Still unknown on the DUET side

Exactly one thing: **whether now-playing text needs anything beyond the two presence frames.**
The HDCC can't tell us, because it has no metadata and sends no text. Specifically:

- whether the `29 30 03` status frame must be present before text is accepted, and
- whether the clear-then-populate burst matters or a bare populated frame will do.

Answered by one session with [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py) and a
USB-TTL adapter — no microcontroller required. Everything else on the DUET side is decoded.

## The USB-TTL adapter

**In use: DSD TECH SH-U09C2** — genuine FTDI FT232RL with a **1.8 / 3.3 / 5 V jumper that
switches VCCIO**, i.e. the actual logic level of `TXD`/`RXD`, not just a power rail. That is
the property that matters here, and it makes the wiring simpler than the alternatives:

- Set to **5 V**, `TXD` swings a true 5 V *and* `RXD` becomes 5 V-tolerant. **No divider, no
  series resistor** — both directions are handled by the jumper.
- Set to **3.3 V**, likewise correct if the DUET line turns out to be 3.3 V.
- Ignore the 1.8 V position entirely.
- FT232RL is normally driverless on macOS; the port appears as `/dev/tty.usbserial-XXXXXXXX`.
  (CP210x and CH340 boards usually need a vendor driver, and a plain CP2102 has `TXD`/`RXD`
  fixed at 3.3 V with no level jumper at all — its "3.3V"/"5V" pins are power rails.)

⚠ **The board ships with a second jumper across `RX` and `TX` — a loopback.** Remove it before
connecting anything to the car. Left on it shorts the adapter's TX output to the iMID's TX
output (two drivers on one net, which can damage either side), and it makes the adapter receive
its own frames — which prints `iMID ->` lines that look exactly like success.

**Use it once first, though.** With the loopback jumper on and **USB only** — nothing wired to
the car — run `--mode hdcc`. Your own keep-alives should come back as `iMID ->` lines every
~5 s. That exercises the driver, the port, pyserial, the DLE framing and the checksums in one
go, so that afterwards any failure in the car is wiring or logic level rather than software.

**Set the level jumper before plugging anything into the car**, then confirm with a multimeter that
the adapter's `TXD` idles at the voltage you selected. Leave the adapter's `VCC` pin
unconnected — only `TXD`, `RXD` and `GND` are used.

Which position? **5 V — measured.** `DUET_TX` idles at **5.1 V** on this car (and does so from
key-in onward, holding for ~45 s after key-out). If `--mode hdcc` then
shows nothing, treat it as a level, ground or wiring problem rather than a protocol one.

## The test session, in order

1. **Set the adapter's jumper to 5 V** — `DUET_TX` measured 5.1 V idle. No divider needed.
2. Wire TX → `A13`, RX → `A29`, GND → `SH_DUET`/chassis. **Leave `DUET_CONT` (A30) alone** — it
   must stay energised or the iMID will not say a word — and make sure nothing else is driving
   `A13` at the same time as the adapter.
3. `--mode hdcc` (run it with plain `python3`, **not** `python3 -I` — isolated mode hides the
   user site-packages where pyserial lives, and reports it as missing). This is a byte-exact replica of a shipping product, so it *must* work. The
   iMID should start ACKing within a few seconds. **If it does not, stop** — the problem is
   wiring, grounding or logic level, and no amount of protocol work will fix it.
4. `--mode text`, and type a track. This answers the last real question: does now-playing text
   need anything beyond the two keep-alives?
5. If text does not appear, escalate: `--mode disc`, then `--mode full`.
6. Once text works, run `--mode text` four times toggling `--time` and `--no-ack` to find which
   lever controls the clock (see below).

## What a real product gets away with

The best evidence for how little the bridge has to do comes from capturing a **Metra HDCC-01**
with the stock head unit unplugged. In 67 seconds it sent **20 frames, of three types**:

| Frame | Len | Cadence | Content |
|---|---|---|---|
| `10 30 00 00 00 00 00 ff ff 00 …` | 17 | every ~4.99 s | fixed |
| `71 60 00 0b 00 00 ff ff 00 …` | 114 | ~200 ms later | fixed |
| `05 3a <state> <hh> <mm> <ap>` | 6 | on time change | the clock |

No status frame, no disc indicator, no `0x06` ACKs — and the iMID powered up, showed a clock and
ran its menus. So:

- **Presence costs two fixed frames every ~5 s.** The encoder emits both already, byte-for-byte
  (checksums `0x33` and `0xf6`).
- **The clock is one frame.** `op 0x3a` carries hour, minute and AM/PM; no menu interaction is
  needed. `clock_tick()` in the encoder builds it.
- **Answering the iMID's poll is optional.** The HDCC never answers; the iMID polled 414 times
  and worked anyway. Reply anyway — it is one byte and it quiets the line — but do not treat a
  missing ACK as the reason something does not work.
- **Group timing is loose.** The stock HU packs its beacon into ~40 ms, the HDCC spaces two
  frames 200 ms apart. Don't bother replicating the stock timing precisely.

## Use the iPod family — no CD icon needed

**The CD-icon compromise is off.** The iPod/USB family is decoded and proven on the car: source
byte `0x06` with `op 0x50` sub-type `0x06` text in **UTF-16BE**. The iMID shows an **iPod icon**,
renders accented and Cyrillic text, and does all of it with **nothing plugged into its own USB
port** — which settles the one risk the design notes flagged as sharp.

What works, driven from the laptop and verified on screen: title, album, artist, a "*n* of *m*"
track count, and a smooth progress bar. `--mode disc` remains as a fallback; it is Latin-1 only
and shows a CD icon.

Four things to get right, all found on the car:

- **Byte 31 is BCD percent, and must never be 0.** It is not a 0–255 scale — binary makes the
  bar sweep to the end and jump backwards as the nibbles roll past 9 — and `0x00` draws a
  **full** bar, so a track starting at 0% looks finished. Clamp to 1–99.
- **Byte 30 bit `0x40`** must be set or the count is replaced by "Push SELECT for Song List".
- **Byte 7 must be `0x02`**: at `0x00` the iMID blanks every text field and shows only the icon.
- **Send the clear-then-populate burst only on a real track change**, never on a timer, or the
  text flickers.

### Display policy for the CAN→DUET layer — decided, not derived

Two cases the car's data will not always cover. These are **product decisions**, chosen
deliberately; the protocol permits either:

| Missing input | What to send | Why |
|---|---|---|
| **No track count / position** | `track=1, total=1`, count **shown** | Better than a misleading "n of n", and better than the "Push SELECT for Song List" placeholder, which invites a press that does nothing. |
| **No duration or progress** | `percent=0` → **full bar** | `0x00` means "position unknown" to the iMID and draws a full bar. The iMID never draws a convincingly empty bar, so a full one is the better default than a misleadingly precise empty one. |

Consequence in the builder: **`percent=0` is reserved for "unknown"**. A track genuinely at the
start must pass `1`, not `0`. `duet_send.py` floors its computed percentage at 1 for exactly
this reason.

### Running it

```
python3 tools/duet/duet_send.py --port /dev/cu.usbserial-XXXX --total 12 --duration 200
```

Then type `Title|Artist|Album`. `--total` is optional: without it the display reads "1 of 1",
per the policy above.

⚠ **Only one process may hold the serial port.** A second one interleaves bytes mid-frame and
the display flickers between the audio screen and "Audio Off" — which looks like a protocol
fault and is not. `pkill -f duet_send.py` first if unsure.

## The clock: the bridge owns it

**Send the time message and the iMID follows it** — verified by pushing a deliberately wrong
7:11 AM and watching the display change. The bridge therefore **needs a time source** (the
car's clock off B_CAN, or a small RTC); it cannot leave the job to the iMID.

The iMID's own clock menu stays **frozen** either way — with the time message, without it, and
across a power cycle. That is also how the car behaves with its stock radio, so it is normal
rather than a problem. The Metra HDCC somehow leaves that menu editable; we could not reproduce
it over DUET and it is unexplained.

<details><summary>The superseded plan (kept so it is not re-derived)</summary>

## The clock is a design choice, not a problem to solve

Comparing three setups on the car (nothing on DUET / Metra HDCC / stock HU) shows the iMID lets
you edit its clock **only** when a live peer is present *and* that peer does not advertise the
time. So:

- **Omit the time message** → *probably* the iMID keeps its own clock and the owner sets it from
  the steering wheel, so **the bridge needs no time source at all.** Preferred, but see below.
- **Send the time message every beacon** → the bridge owns the clock and must source the time.

⚠ **Which lever actually controls it is not settled.** Two differences between the HDCC (clock
editable) and the stock HU (clock locked) each explain it, and every capture fits both: the HU
**advertises the time** in each keep-alive cycle and the HDCC does not, *and* the HU **ACKs** the
iMID while the HDCC never does. More HDCC captures cannot separate them — it does both the same
way every time.

So test it with this bridge on the first run. Send the two keep-alives, then toggle the time
message and the ACK responder independently and check the iMID's clock menu in each of the four
combinations. The two mixed rows tell you which lever matters, and either answer is the one the
build needs.

**`DUET_CONT` — measured and settled.** ACC on with nothing connected: `A30` reads **0 V**
(with a head unit it reads ~12 V). So the head unit drives it; the car's ignition does not.
**The permanent bridge must supply ACC-switched ~12 V to iMID `A30`.**

**Where to get the 12 V:** the radio's power connector has **`ConnA` pin `A24` = ACC, switched
12 V**. That is the radio's own ACC feed, and the radio passes it to `B14` as `DUET_CONT`
(measured ~10 V at key on, ~12 V at ACC). So a jumper from harness **`A24` → `B14`** reproduces
exactly what the radio does, and is what both the bench test and the permanent install need
whenever the radio is unplugged.

⚠ **If you unplug the stock radio to reach the harness, you remove `DUET_CONT` with it** and
the iMID goes completely silent — no polls, nothing to receive, and nothing you transmit is
acted on. This looks identical to a wiring fault. Measure `B14` before debugging anything else.

**For bench testing you can avoid the jumper entirely.** Leave the stock radio plugged in so it
keeps asserting `DUET_CONT`, and disconnect only the **`DUET_RX` conductor (radio `B4` → iMID
`A13`)** so the adapter is the only thing driving the iMID's input. The adapter's RX can share
`A29` with the radio — listening does not conflict. With no HU and no HDCC the iMID never even
brings up its DUET transmitter — 67 s of capture, zero frames, one wire flat idle-high — and
`DUET_CONT` is the likely enable. Never probe or drive it: static ~12 V.

## Bench-session traps (learned the hard way, 2026-11-22)

- **A floating adapter RX input looks exactly like a working link.** An unconnected FTDI input
  picks up noise and emits structured, repeating garbage at a plausible rate, and the RX LED
  blinks convincingly. 6750 bytes arrived this way with **zero** valid frames. Always check the
  frame count, never the LED. A quick confirmation: re-listen at several baud rates — real
  traffic frames cleanly at exactly one of them, noise frames at none.
- **The loopback jumper the board ships with is not a defect**, but leaving it on while wired to
  the car ties your TX output to the iMID's TX output. Remove it before connecting, and use it
  beforehand to prove the adapter.
- **`python3 -I` hides pyserial** (isolated mode drops user site-packages). Use plain `python3`.
- **Use `/dev/cu.*`, never `/dev/tty.*`** — the `tty` device blocks on open and the program
  hangs before transmitting anything, which looks like "nothing happened".
- **Driving a wire proves only that you drive it**, not that it reaches the far end. A line that
  dips when you transmit may still be open at the iMID.
- **Both DUET wires idle at 5 V once `DUET_CONT` is asserted**, so idle voltage cannot tell them
  apart in a live system. It only works with `DUET_CONT` off, where the iMID's output reads 5 V
  and its input reads 0 V.

## Still unknown on the DUET side

Exactly one thing: **whether now-playing text needs anything beyond the two presence frames.**
The HDCC can't tell us, because it has no metadata and sends no text. Specifically:

- whether the `29 30 03` status frame must be present before text is accepted, and
- whether the clear-then-populate burst matters or a bare populated frame will do.

Answered by one session with [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py) and a
USB-TTL adapter — no microcontroller required. Everything else on the DUET side is decoded.

## Choosing the USB-TTL adapter

The jumper is the part that matters, and it is easy to buy the wrong board:

- On the common **CP2102** boards, the `3.3V` and `5V` pins are **power rails, not a logic-level
  selector** — `TXD`/`RXD` are fixed at 3.3 V. Workable, but `RXD` is not 5 V-tolerant
  (absolute max VDD+0.3 ≈ 3.6 V), so if the iMID drives 5 V it needs a divider (10 k from the
  iMID, 20 k to ground) or at least a 1–10 kΩ series resistor.
- An **FT232RL** board with a `3.3V/5V` jumper really does switch VCCIO, so TX swings a true
  5 V and RXD becomes 5 V-tolerant. It is also driverless on macOS, where CP210x and CH340
  both want a vendor driver.

**Measure first.** Key on, multimeter on the stock HU's `DUET_TX`: DUET idles high, so it reads
~3.3 V or ~5 V. At 3.3 V a plain CP2102 is fine as-is. At 5 V, use the FTDI board or add the
divider — and treat "`--mode hdcc` shows nothing" as a level or wiring problem, not a protocol
one.
