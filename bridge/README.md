# The bridge

The DUET side is **finished, and proven on the car**: title, artist, album, a track counter
and a progress bar were driven onto a 2012-14 iMID from a laptop on 2026-11-22.

**Masquerade as iPod, not as CD.** The iPod/USB family is decoded and works with nothing
plugged into the iMID's own USB port, so the CD icon this project long treated as an accepted
cost is **not** a cost any more. You get an iPod icon and UTF-16 text (accents, Cyrillic), at
32 characters per field instead of 64. The disc family remains as a fallback.

Cover art stays out of reach **for this bridge**, because it is not on DUET — measured, not
assumed. Whether it crosses some *other* bus is open: the 2015-16 owner's manual shows the same
artwork tile on the iMID in touchscreen cars, where the iMID has no USB port and no DUET at all,
so there it must arrive over GA-Net or B_CAN. DUET and B_CAN are both eliminated by test as of
2026-12-04; see [../reference/ga-net.md](../reference/ga-net.md).

**Track changes: one boundary status, then the text (bench-measured 2026-12-25).** The stock
head unit blanks all three fields and sends the new text ~3.3 s later. That is not needed: the
boundary status ("changing" flag) alone blanks the iMID, the blank holds until text arrives, and
each field appears as soon as it is sent. See "Fast skip" below and
[../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).

The **metadata source is the iPhone itself**, read over Bluetooth LE (Apple Media Service);
see "Chosen metadata source" below. The head unit is not involved and needs no patch.

Why not the head unit: the 2015-16 display-audio head unit has **no DUET pins at all**
(`NAVI_15.pdf`). Its now-playing text goes out on **GA-Net**, and only to devices that
announce themselves as a display, which the old iMID side does not (MEASURED 2026-12-17,
firmware + capture; [../reference/ga-net.md](../reference/ga-net.md)). B_CAN carries its
clock (`0x16F97D54`), not text. Both are documented as dead ends for text, not as the plan.

- [`esp32-duet-tx/esp32-duet-tx.ino`](esp32-duet-tx/esp32-duet-tx.ino) — **the bridge**
  for the permanent in-car install: iPhone now-playing over Bluetooth LE ([`ams.h`](esp32-duet-tx/ams.h))
  -> iPod-family DUET ([`duet_tx.h`](esp32-duet-tx/duet_tx.h)). Waits 80 ms for the phone's
  fields to settle, sends the minimal track-change sequence (~0.2 s), then a status frame each
  second (counter from the phone's queue position, progress bar from elapsed/duration), and
  falls back to the idle keep-alive 15 s after the phone disappears. Serial `t Title|Album|Artist`
  shows a fake track for bench tests. Logic run against the phone 2026-12-17; **not yet run
  into the iMID** — first car test pending.
- [`esp32-duet-tx/duet_tx.h`](esp32-duet-tx/duet_tx.h) — portable C99 frame builder, iPod and
  disc families. Checked byte-for-byte against the Python encoder (itself checked against
  captured head-unit frames) by [`../tools/duet/check_duet_tx_h.py`](../tools/duet/check_duet_tx_h.py):
  43 frames incl. Cyrillic, emoji, the minimal track change and the full fallback.
- [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py) — **run this first.** It drives
  the line from a laptop through a plain USB-TTL serial adapter, so no microcontroller is
  needed. `--mode play` drives now-playing; `--mode hdcc` is a byte-exact HDCC replica used to
  prove wiring before anything else.

**You do not need an ESP32 to test.** DUET is ordinary 19,200 **8E1** serial, so a $5 USB-TTL
adapter plus `duet_send.py` does everything the sketch does, with a prompt instead of a
firmware flash. The ESP32 earns its place in the finished install, where the bridge runs
standalone in the car and reads the iPhone over Bluetooth.

## Chosen metadata source (2026-12-17): the iPhone itself, over Bluetooth LE

The display-audio head unit sends GA-Net text only to devices that declare a display ID, and
the old iMID side does not (MEASURED: firmware + capture, see
[../reference/ga-net.md](../reference/ga-net.md)). So the bridge does not read the head unit
at all: the ESP32 pairs with the iPhone and reads now-playing through Apple's public **Apple
Media Service (AMS)**: title, artist, album, duration, play state, elapsed time, and queue
position when the app supplies it. No head-unit patch, no GA-Net hardware, no flashing.
Limit: only what the phone plays (not FM/XM/CD).

- [`esp32-ams-desktest/esp32-ams-desktest.ino`](esp32-ams-desktest/esp32-ams-desktest.ino)
  — desk test. Prints what the phone reports to the Serial Monitor (115200); it does not
  drive DUET yet. Needs NimBLE-Arduino 2.x (built with 2.5.2, ESP32 core 3.3.7). Pair from
  the iPhone: Settings > Bluetooth > Other Devices > `CRV-iMID`.

Desk test MEASURED 2026-12-17 (iPhone 15 Pro, Apple Music then YouTube, phone only, no car):
pairing + bonding work; every skip delivered artist, album, title, duration, play state with
elapsed time, and queue position (`144 of 2252` from Apple Music; empty from YouTube).
Accented text arrived intact, and values longer than one notification arrived complete.
Lessons for the bridge:
- On a skip the title arrives BEFORE the album, and the play state flips to paused (`0,0.0`)
  and back to playing. The bridge has to wait for the fields to settle before it writes DUET,
  which also matches the head unit's blank-then-send behaviour above.
- Fields often exceed the iMID's 32 characters (YouTube titles ~100) and must be cut to fit.
- The queue position can feed the iMID's track counter when the app provides it.

CarPlay test MEASURED 2026-12-17 (in the car, wired CarPlay running, ESP32 on laptop USB):
AMS reported every CarPlay track change (Apple Music, queue 145 -> 148 of 2252), Cyrillic
included ("Лето", "Ты не верь слезам"), and the link stayed up the whole time. So the
iPhone's now-playing reaches the bridge without any head-unit patch.

### Artwork: AMS has none; an online lookup is the known workaround (not built)

AMS defines no artwork attribute (track attributes are artist, album, title, duration only).
The Apple Watch shows cover art, but it talks to the iPhone over Apple's private, encrypted
companion link, not AMS, so it is not a route an accessory can copy, and sniffing it shows
only encrypted payloads.

The known way to get art on an ESP32 AMS client is to fetch it from the internet using the
AMS text, as Moddable's 2018 demo does
([moddable.com/blog/ams-client](https://moddable.com/blog/ams-client), section "Very
cool... but what about the album art?"):

1. Search the iTunes Search API (no key) by album:
   `https://itunes.apple.com/search?media=music&entity=album&attribute=albumTerm&term=<album>&limit=4`
2. Take `artworkUrl100` from the matching result; editing the `100x100` in the URL asks for
   a larger size.
3. Download the JPEG over HTTPS.

MEASURED 2026-12-18: the endpoint still answers. A search for "Computer World" returned
Kraftwerk's album with an `artworkUrl100` link, and also a same-named single by another
artist, so a real client must match the artist too, not the album alone.

Costs in the car: the ESP32 needs internet (join the iPhone's Personal Hotspot over Wi-Fi
alongside the BLE link; Moddable reports only ~80 KB RAM left for their app on an
ESP-WROOM-32), it covers catalog music only (not YouTube or podcasts), and it uses a little
mobile data per track. **Not built:** the bridge has no known way to put an image on the old
iMID (see "Album artwork" in [../README.md](../README.md)), so a fetched cover would have
nowhere to go. Revisit only if an image path to the iMID turns up.

## Fast skip: the minimal sequence is now the default (bench-measured 2026-12-25)

The owner skips through songs to read titles, about one skip every 0.5 s. The head unit's own
sequence blanks the lines and sends the title only ~1 s later, so at that pace the iMID showed
blank lines until skipping stopped (bridge log, 2026-12-17). The desk-bench test settled it.
Each `--seq` below was a five-song burst, filmed on a phone:

| `--seq` | what it sends | per track | blank → title | result |
|---|---|---|---|---|
| `full` | the head unit's sequence | ~1.0 s | — | every title |
| `nopause` | same minus the 480 ms pause | 0.87 s | 0.56–0.63 s | every title |
| `short` | 1 status, blank, 1 status, text | 0.4 s | 0.20–0.28 s | every title |
| `minimal` | 1 boundary status, then the text | 0.2 s | **0.03–0.07 s** | every title, no leftovers |

The boundary status blanks all three lines by itself, and the blank holds while the text is
late (2.5 s tested). Each field can arrive on its own and appears without a redraw.

`duet_tx.h` now sends `minimal` by default: `duet_ipod_track_step`, 4 steps. The proven head-unit
sequence is kept as `duet_ipod_track_step_full`, the fallback if the car behaves differently.
Still OPEN: confirmation on the car itself. Details are in
[../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md), "Fast-skip
sequences on the desk bench".

## First full-chain bench test (2026-12-26): iPhone → ESP32 → SparkFun → iMID

ESP32 DevKit + SparkFun BOB-12009, wired as `wiring-bench.svg` and powered from the laptop's
USB. iMID on the bench supply. Apple Music on the owner's iPhone.

- **Works.** "Hotel California / Hotel California / Eagles, 6 of 2251" appeared. Ten skips
  followed, forwards and back, and the owner saw each one change "almost instantly". The log:
  - phone title → track sent: **~0.1 s** (the 80 ms settle);
  - title on the wire: ~0.07 s later;
  - 10 tracks, 126 iMID ACKs, 93 AMS notifications, no errors.
- A burst of three titles in 290 ms during a fast skip collapsed to the final one, as designed.
- The clock was set from the phone's time (9:13 PM).
- Cyrillic titles were sent; whether the iMID drew them is not yet reported.
- **The SparkFun channel-1 drive (passive 10 kΩ pull-up) is fine** on the bench iMID, and
  channel 2 returns the iMID's ACKs to GPIO16. The car's harness is still to be tried.

Two faults found on the way:
1. **No ground between the bridge and the iMID.** Only the short frames (keep-alives, clock) were
   ACKed, 9 of 9. The long status/text frames got 2 ACKs out of ~95, and the screen showed
   nothing, with a brief flash of the iPod screen while probing. The fix is ESP32/SparkFun GND
   to iMID A10 GND, the one shared ground. The same lesson as 2026-11-25: check the ground
   before suspecting the protocol.
2. **Phone time lookup broke AMS.** The sketch looked up the phone's Current Time Service after
   the AMS objects. The phone's burst stopped after the first track attribute (artist only, so
   no title and no track). When the lookup sat between the AMS lookup and the subscribe, not a
   single notification arrived. Looking up the time service first fixed it (`ams.h`
   `subscribe()`). INFERRED cause: a later service discovery invalidates the earlier remote
   characteristic objects in NimBLE-Arduino 2.x.
   Added with the fix:
   - `p` now prints the raw AMS notification count;
   - serial `r` re-registers for AMS updates;
   - a fallback reads the title directly when only the artist arrived.

## Bluetooth console: log and commands without a cable (built 2026-12-26, NOT yet run)

`console.h` adds a standard Nordic UART Service to the bridge's Bluetooth server, beside the
iPhone's AMS link. The log and the commands are the same as on USB serial:
`p` state · `t Title|Album|Artist` fake track · `r` re-register AMS · `o` open pairing ·
`f` forget all bonds · `x N HH` force byte N of the iPod status frame to hex HH on every
status frame (`x N -` releases it, `x -` releases all; a bench-experiment hook, off by default) ·
`s` toggle symbol stripping (bench hook; on by default, and after every reboot) · `c H:MM a|p`
send one time frame alone (bench) · `h` help.

**What the iMID draws for symbols (MEASURED on the bench, 2026-12-27, stripping off with `s`):**
it has no glyph for any of them, and it draws **one dot per UTF-16 code unit**:

| Sent | iMID shows |
|---|---|
| `♩ ♪ ♫ ♬` (U+2669-266C, Misc Symbols) and `❄` (U+2744) | one dot each |
| `🎵 🎶 🎸` (outside the BMP, sent as surrogate pairs) | two dots each, not combined |

So the stripping rule in `duet_tx.h` stays as it is, music notes included.

**Shuffle / repeat icons (2026-12-27).** The bridge subscribes to the phone's AMS shuffle and
repeat modes and maps them to status byte 17 (`0x10` shuffle, `0x01` repeat one; repeat all has
no icon on the iMID). MEASURED on this iPhone: iOS reports both as `0` at registration and never
sends an update, and a direct read also returns `0`, with shuffle ON and repeat ONE set in the
Music app. So the icons stay off in practice. Also seen: with shuffle on, the phone stops sending
the queue position and count, so the counter falls back to "1 of 1".

Flashed 2026-12-27 and used over USB serial for the artwork experiment below. The Bluetooth
side of the console has still not been run.

- **From the iPhone:** the free *Bluefruit Connect* app (Adafruit) → CRV-iMID → UART, or
  *nRF Connect*. The phone is already bonded.
- **From a Mac:** `python3 tools/duet/bridge_console.py` (needs `pip install --user bleak`).
- **Only bonded devices.** Commands and log go over encrypted links only. A device that was not
  bonded before may pair only in the **pairing window**: 3 minutes after power-up, or after
  `o` / `f`. Outside it, a new bond is deleted and the link dropped.
- **Several connections.** The bridge keeps advertising while connected, up to 3 links: the
  iPhone plus consoles. AMS stays on the first connection. A peer that shows no AMS service for
  ~10 s (a Mac) becomes "console only", and the iPhone takes the AMS role.
- OPEN until it runs:
  - whether iOS lets Bluefruit use the link the system already has open to the bridge;
  - whether a Mac console disturbs AMS timing.

## Wiring

Parts for the permanent install, with a one-picture circuit: [PARTS.md](PARTS.md).

The signal names are the **head unit's** point of view, so they do **not** cross. Wiring by
label alone inverts this and nothing works.

| ESP32 | goes to | note |
|---|---|---|
| TX (GPIO17) | **`DUET_TX`** — iMID A29 / radio B5 | the head unit's output; drive this. **Level-shift 3.3 V → 5 V** — the line measured 5.1 V idle, so this is required, not conditional |
| RX (GPIO16) | **`DUET_RX`** — iMID A13 / radio B4 | the iMID's output. **Optional — leave it unconnected.** Reception is never required (the HDCC never listens). If you do connect it, **level-shift 5 V → 3.3 V**: ESP32 pins are not 5 V tolerant, and this line was measured at **8.2 V** with its reference floating |
| GND | **bare chassis** | **mandatory.** `SH_DUET` B15 works *only while the radio is plugged in* — the radio is what grounds it. With no radio it floats. |
| — | `DUET_CONT` A30 / B14 | **must be ENERGISED**, but **never to a GPIO** — static ~12 V. See below |

**`DUET_CONT` is not optional.** Without it the iMID never transmits and ignores everything
sent to it. It is driven by the head unit, not by the car, so once the stock radio is gone the
bridge must supply ACC-switched ~12 V to it — harness **`A24`** is that ACC feed, and a jumper
`A24` → `B14` reproduces exactly what the radio does.

Also: only one thing may drive `DUET_TX`. With the stock radio still fitted, unplug its `B5`
conductor so the bridge is the sole transmitter.

**ACKing the iMID is optional.** It polls with op `0xd4` at power-up; a Metra HDCC never
answers and the iMID works regardless. The sketch answers anyway — it stops the polling and
keeps a capture readable — but a missing ACK is never the reason something does not work.

## Why the head unit needs a patch for CarPlay

Worth recording so it is not re-litigated: a bridge that simply listens to the head unit while
CarPlay plays would hear no track text on any bus. Per the sibling repo
(`docs/notes/CarPlay_Metadata_Findings.txt`, `docs/notes/DESIGN-Output-CarPlay-As-iPod.txt`),
CD, radio, iPod, USB and Bluetooth sources hand track text to the V850 sub-CPU, which sends it
out over GA-Net — but CarPlay hands it only a 3-byte status (`DIPO_IMID_STATUS_APPS`), and the
sub-CPU maps CarPlay to a display state that drops track text.

Hence the plan: make CarPlay *report as iPod* upstream, so its metadata arrives on a path that
already works. The deployment gate for modified firmware is tracked in the sibling repo.

## Looking like a CD source — the fallback

Superseded by the iPod family above; keep this for `--family disc`.

**This is settled.** A capture that switches CD → AM → FM shows that the source is not a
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
2. Wire TX → `A29`, RX → `A13`, GND → **bare chassis**. **Leave `DUET_CONT` (A30) alone** — it
   must stay energised or the iMID will not say a word — and make sure nothing else is driving
   `A29` at the same time as the adapter.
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
7:11 AM and watching the display change. The bridge therefore **needs a time source**.

**Chosen 2026-12-17: the iPhone's time, over the same Bluetooth link.** The phone offers the
standard Current Time Service; on the owner's iPhone it returned correct local time (to the
second) with the time zone, and notifies changes (MEASURED). `ams.h` reads it on every connect;
the bridge sends it as the clock tick in each idle group, in one idle group right after the
phone connects (before the first track), and **during playback as the time frame alone, at
every change of the phone's minute**, as the stock radio does. No extra hardware.

MEASURED on the bench 2026-12-27: the iMID **does** take the time frame on its own while a track
is showing. A deliberate `7:11 AM` (console `c 7:11 a`) changed the clock with the title and album
staying on screen, and the next minute-change frame put it back to 8:47 exactly when the phone's
minute rolled over. Before this fix the bridge set the clock only once per connection, and the
iMID ran about a minute behind the phone. The earlier note here, "the iMID only takes the time
inside the idle group", was an untested assumption and was wrong.
The head unit's B_CAN clock (`0x16F97D54`, decoder in honda-sasanqua-re
`tools/can/hu_time_16f97d54.py`) stays a fallback; it would need a CAN transceiver, and the one
capture carried the HU's unset boot default (2013-01-01).

The iMID's own clock menu stays **frozen** either way — with the time message, without it, and
across a power cycle. That is also how the car behaves with its stock radio, so it is normal
rather than a problem. The Metra HDCC somehow leaves that menu editable; we could not reproduce
it over DUET and it is unexplained.

<details><summary>The superseded plan (kept so it is not re-derived)</summary>

## The clock is a design choice, not a problem to solve

Comparing three setups on the car (nothing on DUET / Metra HDCC / stock HU) shows the iMID lets
you edit its clock **only** when a live peer is present *and* that peer does not advertise the
time. So:

- **Omit the time message** → the iMID keeps whatever time it has, but **you cannot set it**:
  its own clock menu was frozen in every configuration tested on the car, with the time message
  and without it. So omitting the message does not buy the bridge out of needing a clock.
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
keeps asserting `DUET_CONT`, and disconnect only the **`DUET_TX` conductor (radio `B5` → iMID
`A29`)** so the adapter is the only thing driving the iMID's input. The adapter's RX can share
`A13` with the radio — listening does not conflict. With no HU and no HDCC the iMID never even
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

## Still open on the DUET side

The old question here — whether text needs more than the two presence frames — is **answered:
yes.** Text alone is ACKed and silently discarded. It must arrive inside a track-change
sequence, and the status frame must be present. See the protocol reference.

What remains:

- ~~Rendering needs more than DUET~~ — **SOLVED 2026-11-25, and the answer is no.** The iMID
  renders with the radio **completely removed**. The requirement is only:
  **`DUET_CONT` energised from ACC**, **`DUET_TX` driven**, and **ground on BARE CHASSIS**.
  Every "the radio's Connector A must be present" result was a **grounding artifact**:
  the adapter had been grounded to `B15` `SH_DUET`, which the *radio* grounds. Plug the radio
  in and `B15` is a ground; pull the radio out and it is a floating wire, so the adapter loses
  its reference and nothing arrives — while the display stays lit, because `DUET_CONT` is a
  separate pin. The old conclusion tracked the radio because the radio was supplying the
  ground, not because it was supplying anything over a bus.
  **Consequence for the install: ground the bridge to chassis. Never to `B15`.**
- **The iMID's clock menu cannot be unlocked** from DUET. Unexplained; the HDCC manages it
  somehow. Harmless — the bridge sets the clock instead.
- **No numeric elapsed time** appears in iPod mode. The progress bar may simply replace it;
  not proven either way.
- **Fast skipping** — fixed on the bench (minimal sequence, see "Fast skip" above), and seen
  working end to end with the phone on 2026-12-26. Confirm in the car.
- **The phone's clock on the iMID** — seen on the bench iMID 2026-12-26 (set at connect, in an
  idle group).
  Whether the clock tick is accepted while a track is showing is untested; the bridge only
  sends it in idle groups, as the stock radio does.
- **Shuffle / repeat** — the phone sends both modes, but how (or whether) DUET carries them is
  unknown: nothing captured mentions them. Find out by recording the stock radio with an iPod
  while toggling them, or by sweeping the unexplained iPod-status bytes (`tools/duet/duet_sweep.py`).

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
  ⚠ Use the **`/dev/cu.*`** name, never `/dev/tty.*`: the `tty` device blocks on open and the
  program hangs before transmitting, which looks exactly like a dead link.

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
