# DUET and the 2012–14 iMID — the bridge

**Goal.** Get CarPlay "Now Playing" text onto the user's *installed* 2012–14 iMID. That
iMID is kept because it hosts the front-camera video input (used for tight-space parking);
the newer display-audio iMID can't take that video. The old iMID receives now-playing over
**DUET**, and the new head unit has no DUET at all, so a small translator writes DUET for it.
It reads now-playing **straight from the iPhone over Bluetooth LE**, not from the head unit.

> **How the metadata gets in (2026-12-17).** The ESP32 pairs with the iPhone and reads Apple's
> public **Apple Media Service**: title, album, artist, play state, position, queue count, and
> the phone's clock via the Current Time Service. Measured on the owner's phone, including with
> wired CarPlay running. It writes the DUET **iPod** family (iPod icon, UTF-16 text, no cover
> art). The head unit is not involved: CarPlay hands its sub-CPU only a 3-byte "Apps" status,
> and its GA-Net text goes only to devices announcing a display ID, which the old iMID side
> does not (both MEASURED). The head-unit patch route (honda-sasanqua-re
> `DESIGN-Output-CarPlay-As-iPod.txt`) is parked.

Confidence markers: **Verified** / **Inferred** / **Open**.

> **The protocol is decoded.** Everything below is the plan around it; the wire format
> itself — physical layer, framing, payload, checksum, worked examples — is in
> [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).

## Which bus carries now-playing — **Verified by ablation**

Settled by a physical ablation on the working stock-HU + iMID pair:

- Unplug **GA-Net** (`GA_BUS±`) → titles keep working and updating.
- Unplug **both B_CAN** wires → titles keep working.
- Unplug **DUET_RX** → the title blanks on the next track change; re-plug → it returns.

**Now-playing is on DUET.** The earlier "handshake only", "~350 kbit/s PWM", and "GA-Net by
elimination" readings were all wrong and are retired. DUET is plain **async serial, 19,200
baud 8E1 (even parity), idle high** (base bit ≈ 52 µs), DLE/STX/ETX framed, ASCII payload. ("DUET" is a
harness/signal name — it appears in **zero** head-unit firmware strings.)

## Two separate buses on the iMID connector — **Verified** (pinout)

An earlier theory held "DUET" was just another name for GA-Net/IEBus. The service-manual
pinout refutes it. On the iMID 32P connector, `DUET_RX` (A13), `DUET_TX` (A29) and
`DUET_CONT` (A30) are distinct pins from `GA_BUS−` (A11) / `GA_BUS+` (A27): two different
buses on the same connector.

- **DUET** — 3-wire single-ended link: `RX` + `TX` + a separate static `CONT` enable. The
  **now-playing carrier.** `DUET_CONT` is ~12 V tied to ACC (a wake/enable, **not** data —
  do not feed it to a 5 V logic analyzer).
- **GA-Net** — Honda's IEBus (`GA_BUS±`). Present on the connector but **not** the
  now-playing path here (ablation above).

DUET is **not a model-year feature**. It tracks whether the head unit has **its own screen**:

| iMID variant | `A13` / `A29` / `A30` |
|---|---|
| 2013, **without** navigation | `DUET_RX` / `DUET_TX` / `DUET_CONT` |
| 2013, **with** navigation | **Not Used** |
| 2015, with **normal audio** | `DUET_RX` / `DUET_TX` / `DUET_CONT` |
| 2015, with **display audio** | **Not Used** |

A 2013 nav car already had no DUET; a 2015 non-display car still has it. Screenless radio →
DUET, and the iMID is that radio's entire front panel. Head unit with its own screen → the
iMID drops to GA-Net and B_CAN, and loses its USB port and its analog audio pins at the same
time. `NAVI_15.pdf`, the 2015-16 display-audio head unit's own connector list, contains the
word DUET **zero** times. Honda did not move a big job onto a slower bus — the job shrank.

Full pinout: [../reference/duet-pinout.csv](../reference/duet-pinout.csv).

## Bridge architecture

`<metadata source>` → **ESP32** (or similar) → `DUET` (to the old iMID).

- **DUET side — built and verified.** [../bridge/](../bridge/) holds a portable C99 frame
  builder and a flashable ESP32 sketch; both reproduce captured head-unit frames byte for
  byte. The link is **symmetric**: both sides send framed messages and both ACK with `0x06`,
  and the **iMID is the initiator** — it polls with op `0xd4` every ~320 ms at power-up until
  something answers. The bridge **should** reply `0x06` to the iMID's frames, and the sketch
  does — but it is not a gate: the Metra HDCC never answers, and the iMID polled 414 times and
  worked anyway. Replying just stops the polling.
- **Input side** — the iPhone over Bluetooth LE (Apple Media Service + Current Time Service),
  [../bridge/esp32-duet-tx/ams.h](../bridge/esp32-duet-tx/ams.h). Built, and run against the
  owner's phone with CarPlay active. No head-unit change, no GA-Net hardware.
- The camera path is untouched (separate analog video into the iMID); the bridge only
  *adds* now-playing and is fully reversible (unplug it).

## Keeping the link alive — **largely answered**

Two things turned out to be true that were guesses before:

- **The handshake exists and the bridge is part of it.** The iMID initiates, polling with an
  op-`0xd4` frame every ~320 ms until answered; the captured head unit ACKs those five polls
  and only then starts transmitting. Replying `0x06` to the iMID's frames is one byte and is
  not optional.
- **The "HU present" signal is the idle beacon, not the `29 30` frame.** The HU sends a
  5-frame group every ~5.15 s while nothing plays, and the ~1 s `29 30` media status *instead*
  while something does — the two never overlap. `29 30` is absent for all 35 s of the key-on
  capture. The beacon carries the minute, which is what makes the iMID treat the HU as the
  clock's owner and defer its own clock menu (the two-menu behaviour owners report).

Whether the bridge must emit either one before the iMID accepts now-playing is still **Open**,
and is the first thing the bench session should settle. If it does, the beacon is the cheap
option: five fixed frames with only the minute varying.

## Which source family the bridge sends — **Verified: iPod**

An early inference held that the iMID, which hosts iPod/USB itself, would have no DUET path
for externally fed iPod text, so the bridge would have to pose as a CD. **That was wrong.** The
iPod/USB family (`op 0x30` byte 2 = `0x06`, `op 0x50` sub-type `0x06`, UTF-16BE) was decoded
and driven on the car: the iMID shows it with an iPod icon, accented and Cyrillic text, a track
counter and a progress bar, with its own USB port empty. The bridge sends the iPod family; the
disc (CD) family stays available as a fallback. See
[../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md) ("iPod source").

## Artwork is out of reach — **still true, but the reasoning was wrong**

Conclusion unchanged: the best the bridge can do is **rich text**. The *reason* has been
corrected — see below. Direct measurement: the whole DUET link runs at **59–137 bytes/second**
across every capture, 3–7% of what 19200 baud allows, and the largest frame on it is 114 bytes
(`op 0x60`, mostly zeros). A thumbnail JPEG is kilobytes and would appear as an unmistakable
sustained burst. There is none, in any capture. **Artwork is not on DUET**, full stop.

**Where artwork comes from is narrowing, and two of the three buses are now out.** The starting
tension was this:

- On a **one-display** car (this one) the iMID is the **USB host**. Honda's pin table gives it
  connector **B (5P)**: `B1` USB GND, `B2` USB DATA+, `B3` USB DATA-, `B4` **USB VBUS, "Outputs
  power source for USB device"**, `B5` USB SH. It can pull artwork over iAP itself and draw it
  locally, with no bus involved at all.
- But the 2015-16 owner's manual shows the **same artwork tile on the iMID** under "models with
  touchscreen" as under "models with one display" — and on a touchscreen car the iMID has **no
  USB port and no DUET**. There, artwork can only have arrived over **GA-Net** (`A11`/`A27`) or
  **B_CAN** (`A15`/`A31`).

So "only the USB host can display artwork" is **not** a safe inference. Two of the three
candidate buses have since been eliminated by test:

- **DUET — eliminated by measurement (2026-12-04).** `ipod track switches.csv` and
  `ipod track switches 2.csv` cover an **iPod source across five track changes**, exactly when
  artwork must transfer. Walking the byte stream and marking frame membership gives **zero bytes
  outside a known message** in either file. Largest payload 71 B; 68.8 and 72.5 B/s sustained.
  That rules out artwork arriving in a format this decoder would skip over — which the earlier
  CD-traffic argument did **not**.
- **B_CAN — eliminated by ablation.** Those same captures were taken with **B_CAN
  disconnected**, with skips initiated from both the head unit and the phone. Artwork still
  appeared.

What is left is **GA-Net** (`A11`/`A27`), or **no bus at all** — the iMID drawing a tile it
pulled from the phone over its own USB port.

A third measurement bears on it. **Disconnect the DUET pair and the iMID shows nothing
audio-related whatever** — not stale text, not the old tile, nothing. Reconnect and the previous
screen returns **instantly, artwork included**, until the next refresh. Two things follow: the
tile is **cached inside the iMID**, since nothing could have re-sent it that fast; and the audio
screen is **entirely head-unit-directed**, even though the iMID is the thing playing the music.
The iMID will not draw a now-playing screen on its own authority — not even for a source it owns
and already has every byte of.

That is what keeps local rendering alive as the answer: the head unit can own the **screen**
while the iMID owns the **image**.

**The test that ends this needs no new hardware.** Ablation is not sniffing. Pull GA-Net at
`A11`/`A27`, play from the iMID's own USB, and skip to a track whose art has not been shown yet.
Tile still appears → artwork is local and the hunt is over. A comparator front-end is only needed
*after* that, if the answer turns out to be "GA-Net carries it" and the bytes need decoding. See
[../reference/ga-net.md](../reference/ga-net.md).

Out of scope for the DUET bridge either way: whatever the path is, it is not DUET.

### Bench test 2026-12-27: real iPhone on the iMID's USB, bridge on DUET, no head unit

MEASURED (owner, by eye; bridge log in the non-repo analysis folder):
- **The iMID drives the phone with no head unit present.** The phone charges, its audio route
  becomes "Dock Connector" (the speaker goes silent), playback pauses on connect, and the iMID
  holds the phone's play modes: shuffle snaps back to off and repeat back to "all" within about
  0.5 s of any change made on the phone.
- **No artwork, in any of these variants**, each held for 20 s and across a skip to a track whose
  art had not been shown:
  - the bridge's normal frames;
  - status byte 30 forced to `00`, the stock radio's value in the artwork captures. The
    "n of m" counter did not change either, so with a device attached the iMID ignored the
    byte-30 `0x40` bit the empty-port sweep had read;
  - with byte 17 = `10` added (the stock frames' shuffle byte; the icon appeared and
    disappeared on command);
  - byte 28 = `81`, the stock skip marker, held for 10 s.
- Control (the forced bytes do arrive): byte 7 = `00` blanked the screen to the iPod icon, as
  documented.

Reading (INFERRED):
- The iMID's own iPod player runs independently of DUET. DUET only draws the screen.
- None of the DUET differences from the stock frames turns artwork on. The remaining candidate
  is the head unit's GA-Net traffic (on the car the Sasanqua HU enumerates `0x132` and sends it
  class `40` page `0x22`, see [../reference/ga-net.md](../reference/ga-net.md)), or something
  not yet seen.
- Next: the same test in the car, with the iPhone on the iMID's USB port and a GA-Net capture
  of `A11`/`A27` `GA BUS`.

## iPod text IS driven over DUET by the HU — **Verified 2026-11-19**

PITFALL: it is tempting to treat iPod and USB as "iMID-owned" sources whose text the iMID
generates itself, so that iPod-family frames sent over DUET would be ignored. The captures
**falsify that**.

With an iPhone on the port, `op 0x30` byte 2 = `0x06` and three `op 0x50` sub-`0x06` text frames
carrying UTF-16BE are sent **by the head unit**, on the HU→iMID wire, and the iMID renders them
(visually confirmed through `∞` and Cyrillic). Direction is not in doubt:

| wire | opcodes | who |
|---|---|---|
| Channel 0 | `0xd4` only (415 frames) | iMID → HU (the poll) |
| Channel 1 | `0x30` `0x32` `0x3a` `0x3b` `0x50` `0x60` | **HU → iMID** |

and in `iMid, HDCC - changing clock.csv` — stock HU *unplugged*, HDCC-01 driving the line —
Channel 1 carries only the HDCC's 20 frames. The head unit is the source of that wire.

Direction is settled *within each capture*, with no cross-capture assumption: Channel 0 carries
**only ACKs** — exactly one `0x06` per frame on Channel 1, 151-for-151 in `Russian songs.csv`
and 61-for-61 in `iPhone vs USB.csv`. Channel 1 originates; Channel 0 acknowledges. The clock
tick `op 0x3a`, which the HU owns, is on Channel 1 too.

### Scope of this correction — it is narrower than first written

The first draft of this section said "the iMID does NOT own the iPod source". **That overshot.**
What the captures prove is only that **the HU transmits iPod-family now-playing text over DUET
and the iMID renders it**. They say nothing about who hosts the Apple device.

Evidence that the **iMID does** host it — now from Honda, not from inference:
- the iMID's connector **B (5P)** is a USB port whose `B4 USB VBUS` **outputs** power to the
  device. That is a host port, stated in the service manual;
- `A8`/`A9`/`A24`/`A25` (GA AUDIO L/R ±) **output** sound from the iMID to the radio, so the
  iMID is a player in its own right, not just a screen;
- the iMID sent **no data at all** on DUET during these captures, only ACKs.

So for an iMID-owned source, the metadata has to reach the head unit over some *other* bus, and
the head unit then re-broadcasts it on DUET as the system's display authority. **That bus is
GA-Net — MEASURED 2026-12-17.** A capture on the stock radio with the iPhone on the iMID's USB
shows `0x132` (inferred: the iMID's USB side) sending title, album, artist, genre and composer to
the radio (`0x100`) as UTF-16 class-`0x60` messages on every track change. Format:
[../reference/ga-net.md](../reference/ga-net.md), "Measured on the car". The CD ablation is not
contradicted: a CD is a head-unit-owned source, so its text never needs GA-Net.

### Consequence for the bridge — viable, with one sharp open risk

Masquerading as iPod is viable: the iMID demonstrably renders iPod-family DUET frames. The trade
against CD is 32 characters per field instead of 64, bought with UTF-16BE and correct
accented/Cyrillic rendering.

✅ **TESTED 2026-11-22 — the risk did not materialise.** iPod-family frames were driven onto the
iMID with **nothing attached to its USB port**, and it rendered title, album and artist (with
Cyrillic), a track counter and a progress bar. The iMID does **not** gate its iPod screen on a
locally present device. The paragraph below is kept as the record of the concern.

~~**UNTESTED, and it matters:**~~ in every capture the iPhone was attached to the iMID's own port.
We have therefore only ever seen the iMID render iPod text *while it also had the device*. The
bridge scenario is the opposite — **nothing on the iMID's USB port**. If the iMID gates its iPod
screen on a locally-present device, DUET iPod frames could be ignored in exactly the configuration
the bridge needs. That is the surviving remnant of the old "may be ignored" worry, now sharpened
to a single testable question.

Mitigation, now unnecessary: fall back to the CD family (`--family disc`), Latin-1 only. The
bench test proposed here was run and passed, so iPod is the default.

## The Metra HDCC / AXHN-1 — a working CAN→DUET reference

The user's prior install used a Metra **HDCC** (now **AXHN-1**): an STM32-based CAN→DUET
module that makes the iMID's factory clock settable. It is a **known-good DUET transmitter
the iMID obeys** — the same architecture we're building, and *analyzable* (ARM). It does
clock + chimes + SWC retention, **not** media metadata, so it gives the protocol foundation
(framing/handshake/addressing + control/clock frames) but not the now-playing frames — and
those we now have from the capture anyway. Dumping its STM32 over SWD (if readout protection
is off) would still be a useful cross-check of the control/clock side.

## The iMID firmware — a receiver-side decode route — **Reported (Accord), Inferred for CR-V**

A 9th-gen Accord teardown reports the iMID is a **Johnson Controls** unit: **Renesas SH7761
(SH-4, 400 MHz)**, **QNX**, **ETFS** filesystem, **Adobe Flash + XML** GUI — not a small MCU
and not Windows CE. Its firmware is reportedly obtainable via the Honda HFL/HDS updater,
which caches JCI packages locally (`C:\JohnsonControlsIncBRT\UpdatePackages`). The firmware
holds the **DUET parser**, so static analysis could confirm the exact accepted fields and
the presence handshake without more captures. SH-4 means SH-4 tooling applies; QNX binaries
are ELF. Caveat: this is the *Accord* iMID — the CR-V 2012–14 unit being the same JCI/
SH7761/QNX hardware is likely but **unconfirmed** (verify by part number / updater coverage
/ teardown). Details: [notes/iMID-JCI-QNX-Findings.txt](notes/iMID-JCI-QNX-Findings.txt).

## Bench status — **Open**

The stock 39100-T0A radio powers up on the bench (B+/ACC/GND on Audio Unit Connector A)
with the mechanism alive, but **will not enter play mode** (most likely a security/B_CAN
enable-lock, possibly compounded by a supply brown-out on CD spin-up). So capturing fresh
now-playing frames *on the bench* may not be possible — but the in-car capture already gave
the full decode, so this is no longer blocking. See
[notes/DUET-Bench-Bringup-Checklist.txt](notes/DUET-Bench-Bringup-Checklist.txt).

## Open items

**Closed since the last pass:** the payload pad length (exactly **71 bytes**) and the
clock-set **minute** encoding (**BCD**, cross-confirmed against the `05 3a` minute frames).
Both are in [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).

Still open, in priority order:

1. **Does the iMID accept injected frames bare?** i.e. without the HU's periodic traffic (the
   ~5.15 s idle beacon group or the ~1 s media status) and without the clear-then-populate
   burst. One bench session with the ESP32 sketch in `MODE_SERIAL` answers all of it.
3. **The clock-set hour byte** — inferred as byte 9 but never observed changing. Settled by a
   capture that *sweeps the hour by several hours*, not by a capture at a known time.
4. **An explicit "HU present" bit** — likely moot. The presence signal turned out to be the
   *beacon group's* continued arrival, and a HU-unplugged diff would now only confirm that.
