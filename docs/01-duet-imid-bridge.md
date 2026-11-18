# DUET and the 2012–14 iMID — the bridge

**Goal.** Get CarPlay "Now Playing" text onto the user's *installed* 2012–14 iMID. That
iMID is kept because it hosts the front-camera video input (used for tight-space parking);
the newer B_CAN iMID can't take that video. The old iMID receives now-playing over **DUET**,
so a small translator sits between the new head unit and it.

> **Correction to the original premise.** The plan assumed the 2015–16 head unit emits
> now-playing on B_CAN and the bridge merely forwards it. That holds for **CD, radio, iPod,
> USB and Bluetooth** — but **not for CarPlay**, which hands the sub-CPU a 3-byte status
> (`DIPO_IMID_STATUS_APPS`) and no track text. So the DUET side is finished while the *input*
> side is the open problem. [../bridge/README.md](../bridge/README.md) lays out the three ways
> out and recommends one.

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
baud 8N1, idle high** (base bit ≈ 52 µs), DLE/STX/ETX framed, ASCII payload. ("DUET" is a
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

Only the **no-navigation** iMID variant carries DUET *and* the camera pins; nav-equipped
cars leave `DUET_*` and the camera pins Not Used and feed the iMID over GA-Net/B_CAN. This
confirms DUET is specifically the base/no-screen-radio audio-display link.

Full pinout: [../reference/duet-pinout.csv](../reference/duet-pinout.csv).

## Bridge architecture

`<metadata source>` → **ESP32** (or similar) → `DUET` (to the old iMID).

- **DUET side — built and verified.** [../bridge/](../bridge/) holds a portable C99 frame
  builder and a flashable ESP32 sketch; both reproduce captured head-unit frames byte for
  byte. The bridge is the *sender*; the iMID ACKs each frame with `0x06` on its own wire, and
  **nothing must be answered** to keep the link alive.
- **Input side — open, and the real remaining work.** B_CAN carries now-playing for
  CD/radio/iPod/USB/BT but *not* for CarPlay; making CarPlay emit it needs the sibling repo's
  sub-CPU patch (`honda-sasanqua-re` `docs/07-resona-extdisp.md`,
  `docs/notes/DESIGN-CarPlay-to-iMID.txt`), whose deployment is unsolved. The alternative is
  to take metadata from the phone over Bluetooth AVRCP and skip the head unit entirely.
  Options and recommendation: [../bridge/README.md](../bridge/README.md).
- The camera path is untouched (separate analog video into the iMID); the bridge only
  *adds* now-playing and is fully reversible (unplug it).

## Keeping the link alive — the presence heartbeat — **Partly decoded**

The HU sends a `29 30 …` status frame every ~1.0 s while connected. Its continuous
presence is the de-facto **"HU present"** signal: the iMID defers its own clock-adjust menu
while it flows (explaining the two clock menus owners report). Whether the bridge must emit
this heartbeat for the iMID to accept injected now-playing is **Open** — likely yes, by
analogy with the Metra HDCC needing `DUET_CONT` tied to ACC. No explicit present-*bit*
string was found in an always-present capture; isolating one needs a HU-unplugged diff.

## Masquerade as a HU-fed source — **Inferred**

The old iMID **hosts iPod/USB itself** (it generates that now-playing internally), so it
likely has no DUET receive-path for externally-fed iPod/USB. The sources it *displays from
DUET* are the **HU-fed** ones: CD, Radio, probably BT. So the bridge should masquerade as a
HU-fed source — **CD-Text is the top target** (title/artist/album, the exact fields we
need). The decoded now-playing frames captured so far were a CD source, which supports this.

## Artwork is out of reach — **Verified reasoning**

Cover art never leaves the HU on any bus, and the iMID's artwork/progress screen is local
to its own iPod hosting. The best the bridge can do is **rich text**. Artwork would require
emulating an iPod on the iMID's own USB/iAP port — a separate, much larger project.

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

1. **Where the metadata comes from** — the critical path now. See
   [../bridge/README.md](../bridge/README.md).
2. **Does the iMID accept injected frames bare?** i.e. without the `29 30` heartbeat, and
   without the clear-then-populate burst. One bench session with the ESP32 sketch in
   `MODE_SERIAL` answers both, and tells us whether the heartbeat must be synthesised.
3. **The clock-set hour byte** — inferred as byte 9 but never observed changing. Settled by a
   capture that *sweeps the hour by several hours*, not by a capture at a known time.
4. **An explicit "HU present" bit** vs. the heartbeat's mere presence — needs a HU-unplugged
   diff. Likely moot if (2) says the iMID accepts frames bare.
