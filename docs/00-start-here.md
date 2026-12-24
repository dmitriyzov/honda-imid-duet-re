# Start here

An index by what you're trying to do, not by what we happened to look at.

## "I want to send Now Playing text to the 2012–14 iMID"

1. [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md) —
   the **decoded** wire protocol: physical layer, DLE/STX/ETX framing, the payload, the
   type byte, the checksum, worked examples. This is the thing you implement.
2. [01-duet-imid-bridge.md](01-duet-imid-bridge.md) — the bridge plan end to end: which
   wire, what else is on the bus, the handshake and ACK rules, the presence beacon, and the open
   question (does the iMID need the HU's periodic traffic before it accepts text).
3. [../bridge/README.md](../bridge/README.md) — the built bridge (portable C99 + ESP32
   sketch): now-playing and the clock from the iPhone over Bluetooth LE, written as the
   iPod-family DUET messages. Parts and wiring diagram: [../bridge/PARTS.md](../bridge/PARTS.md).
4. [../tools/duet/duet_decode.py](../tools/duet/duet_decode.py) — feed it a Saleae CSV and
   it prints each frame decoded and checksum-checked. It **deglitches first**; an unfiltered
   decode of these captures is wrong in ways that look right.
5. [../tools/duet/duet_encode.py](../tools/duet/duet_encode.py) — the inverse. Run it with no
   arguments and it self-tests against frames captured from the real head unit.
6. [../tools/duet/duet_send.py](../tools/duet/duet_send.py) — actually drives the iMID, from a
   laptop through a USB-TTL adapter. **No microcontroller needed to test**; this is the tool
   that answers the remaining open questions.
7. [../tools/duet/duet_sweep.py](../tools/duet/duet_sweep.py) — re-audits a whole folder of
   captures on every channel: checksums, the length rule, the 8E1 parity/stop bits, and
   anything the classifier cannot name. Run it after any decoder change; a clean run is the
   evidence behind the frame tables. Currently **1,122/1,123 frames, 0 unclassified**.

## "I want to wire up a capture"

1. [../reference/duet-pinout.csv](../reference/duet-pinout.csv) — iMID 32P + radio 20P pins,
   wire colours, roles.
2. [notes/DUET-Bench-Bringup-Checklist.txt](notes/DUET-Bench-Bringup-Checklist.txt) — bench
   power pins, voltage safety (DUET_CONT is static ~12 V — don't feed it to a 5 V analyzer).
3. **Capturing GA-Net instead?** That is a different bus with a different rig, and a plain
   logic analyzer sees *nothing* on it. Start at
   [notes/GA-Net-HANDOFF.txt](notes/GA-Net-HANDOFF.txt) for the turnkey procedure, with
   [../reference/ga-net.md](../reference/ga-net.md) for the pins, the front end and the frame
   format, then decode with [../tools/iebus/](../tools/iebus/). Captured and decoded on the
   car 2026-12-17 (stock radio: track text; display-audio HU: no text to the old iMID), then
   **parked**: the bridge no longer needs GA-Net.

## "I want to understand the hardware"

- [notes/StockRadio-Hardware-IDs.txt](notes/StockRadio-Hardware-IDs.txt) — the 39100-T0A
  radio chips; the V850ES/SJ3 is the DUET source / dump target.
- [notes/iMID-JCI-QNX-Findings.txt](notes/iMID-JCI-QNX-Findings.txt) — the iMID is a JCI
  SH7761 / QNX / ETFS unit; how its firmware can (reportedly) be obtained.

## "I want the receiver-side route"

The iMID firmware holds the DUET *parser*. Static analysis of it could confirm the exact
accepted fields and the presence handshake without more hardware captures. See the iMID
firmware section in [01-duet-imid-bridge.md](01-duet-imid-bridge.md).

## "I want to know what is NOT known"

- An explicit "HU present" **bit** (vs. the heartbeat's mere presence) — needs a
  HU-unplugged capture to diff.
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
- **Why the iMID's clock menu cannot be unlocked** from DUET, when the Metra HDCC manages it.
  Harmless in practice: the bridge sets the clock itself.
- ~~What populates "Push SELECT for Song List"~~ — **closed as a non-goal, 2026-11-25.** The
  lead was good (`op 0x60` is a 114-byte list-shaped frame the stock HU never fills), but that
  screen is opened with **SELECT on the head unit**, and the CarPlay unit has no such button
  and no DUET pins. The fallback text is harmless too: it is what the iMID draws instead of the
  track count, and the bridge always sends a count.
**Decided, not open (2026-12-17):** the metadata source is **the iPhone itself, over Bluetooth
LE** (Apple Media Service, plus Current Time Service for the clock), measured working with
wired CarPlay running. No head-unit patch and no GA-Net hardware. The bridge writes the
**iPod/USB family** (iPod icon, UTF-16 text). Cover art remains out of reach: AMS carries
none. The earlier plan (make CarPlay report as CD/iPod upstream and read the head unit's
output) is parked in the sibling
[honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re) repo. See
[../bridge/README.md](../bridge/README.md).

**Solved since the last pass:** the payload pad length (71 bytes), the frame **length/opcode**
structure, and the **handshake** — the iMID initiates, and answering its poll with `0x06` is
worth doing but is *not* required (the Metra HDCC never answers and the iMID works anyway).

**Solved by `Saleae Logic captures/iMid, cd, fm, clock.csv`** (a narrated 98 s run through CD,
AM, FM and a clock adjustment):
- **The clock, completely.** byte 9 = hour (BCD, 12-hour), byte 10 = minute (BCD), byte 7 =
  AM/PM (`01`/`02`), byte 6 low nibble = selected field. The hour-sweep capture asked for above
  is the one that was taken, and it confirmed byte 9 outright.
- **How the iMID knows the source — and it is not a mode byte.** Each source speaks its own
  opcode family, selected by byte 2 of the `op 0x30` status frame (`0x03` disc, `0x01` tuner).
  `op 0x32` byte 2 is only a disc indicator. Both of the hypotheses recorded earlier were
  wrong about the mechanism, but the CD-masquerade recipe they both predicted is correct.
- The tuner frames, incidentally: `op 0xdf` frequency (24-bit kHz), `op 0x51` preset labels.

**Solved at the bench, 2026-11-22 — the DUET side now works end to end.** The line is **8E1**,
not 8N1 (an 8N1 transmitter is silently ignored); drive `DUET_TX` and listen on `DUET_RX` (the
labels are the *head unit's* point of view); never send the idle beacon while a source plays;
and text is only accepted inside a track-change sequence. The **iPod/USB family** was decoded
from `iPhone vs USB.csv` and is now the default masquerade.

**Solved by `Saleae Logic captures/iMid, HDCC - changing clock.csv`** (stock HU unplugged, a
Metra HDCC-01 driving the line):
- **The minimum viable head unit.** The HDCC holds the link with **two fixed frames every ~5 s**
  (`10 30`, `71 60`) plus `op 0x3a` when the time changes. No status frame, no disc indicator,
  no ACKs, 20 frames in 67 s. The encoder already emits all of them byte-for-byte.
- **`op 0x3a` carries the whole time** (hour / minute / AM-PM), and setting the iMID clock needs
  nothing but that frame. This corrects the old "minute tick" reading, in which I had called
  bytes 3 and 5 constants without checking them against the other captures.
- **Answering the iMID's poll is optional.** The HDCC never does, and the iMID polled 414 times
  and worked fine.

## How to read these documents

Findings are marked **Verified** (checked against a capture, with the bytes given),
**Inferred** (reasoned, not directly confirmed), or **Open** (not known). Keep those
markers honest.
