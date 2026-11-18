# DUET now-playing protocol — **DECODED & checksum-verified** (2026-11-18)

How the Honda head unit sends **Title / Album / Artist** to the 2012–14 iMID over the **DUET**
line. Decoded from a logic-analyzer capture of the proven combo (stock HU playing a CD, iMID
showing the text), with known track titles as the crib. Confidence: **Verified** (payload is
plain ASCII matching the crib; checksum formula matches 11/11 cleanly-decoded frames).

Source capture: `great-duet-capture.csv` (two DUET wires; the busy one = HU→iMID). Tracks played:
"The Legacy of Atlantis" → "Gnosis" → "Windborn", album "Songs of Power", artist "Imperial Age".

## Physical layer
- **Async serial UART, 19,200 baud, 8 data bits, no parity, 1 stop (8N1), idle HIGH.**
  (Base bit time ≈ 52.08 µs. NOT the ~350 kbit/s PWM from an older forum capture — that was a
  different unit.)
- Carried on the DUET data wire from the HU to the iMID (the one that, when unplugged, blanks
  the title on the next track change). DUET_CONT is a separate static ~12 V enable — not data.

## Framing (DLE / STX / ETX)
```
10 02   <payload...>   10 03   <checksum>
DLE STX                DLE ETX
```
- A `0x10` byte **inside the payload is byte-stuffed** as `10 10` (emit two 0x10; receiver
  collapses back to one). `10 02` and `10 03` are the only unescaped control sequences.
- The checksum byte follows `10 03`.

## Payload
```
46 50 03 01 00   <type>   [04 <ASCII text>]   <00 zero-padding>
```
- `46 50 03 01 00` — fixed 5-byte header on every now-playing frame. (`46 50` = "FP"; the rest
  constant. Role not fully pinned; treat as a literal prefix.)
- `<type>` — field selector:
  - `0x41` = **Title**
  - `0x40` = **Album**
  - `0x42` = **Artist**
- `04` — present when the field has text; then the **ASCII string** (not null-terminated inside
  the field; the string runs until the `00` padding).
- **zero-padding** fills the payload to a fixed length (the HU pads with `00`). Exact padded
  length not yet pinned; the iMID appears to read the text up to the first `00`. For a bridge,
  start by sending `header + type + 04 + text`, then pad with `00` to the observed length if the
  iMID is picky.
- An **empty frame** = `46 50 03 01 00 <type>` + padding, **no `04`/text** → clears that field.

## Checksum
```
checksum = 0x13  XOR  (XOR of every payload byte)
```
(payload = the de-stuffed bytes between `10 02` and `10 03`; padding `00`s don't affect it).
Verified on all 11 cleanly-decoded header frames; it also correctly flagged the one frame where
a single data byte was mis-sampled.

## Behavior
On a track change the HU emits, ~45 ms apart: a clear + populated **Title**, then **Album**,
then **Artist**. In steady state (no change) these are not re-sent — the iMID retains the last
values (which is why a steady-state capture shows no text).

## Worked examples (hex, from the capture)
```
Title  "Gnosis":          10 02  46 50 03 01 00 41 04 47 6e 6f 73 69 73 [00..]  10 03  6d
Album  "Songs of Power":  10 02  46 50 03 01 00 40 04 53 6f 6e 67 73 20 6f 66 20 50 6f 77 65 72 [00..] 10 03 53
Artist "Imperial Age":    10 02  46 50 03 01 00 42 04 49 6d 70 65 72 69 61 6c 20 41 67 65 [00..]       10 03 05
Clear Album:              10 02  46 50 03 01 00 40 [00..]                                              10 03 47
Clear Artist:             10 02  46 50 03 01 00 42 [00..]                                              10 03 45
```
Check: XOR(`46 50 03 01 00 40 04 53 6f 6e 67 73 20 6f 66 20 50 6f 77 65 72`) = 0x40; 0x40^0x13 = **0x53** ✓

## Bridge implication
To show CarPlay now-playing on the iMID: an **ESP32 (or any MCU) UART at 19,200 8N1** that emits
these frames with CarPlay's title/artist/album. The hard reverse-engineering is done — this is
now a formatting task. Open: exact payload/pad length; whether the iMID needs the clear frames;
the non-now-playing DUET traffic (handshake/poll on the other wire) and whether any of it must be
answered to keep the link alive.

## Related DUET frames (partial decode, 2026-11-18)
Other HU->iMID frame types seen on the same wire (all DLE/STX/ETX, same 19200 8N1):
- **`29 30 03 00 01 00 …` status heartbeat** — sent every ~1.5 s while the HU is connected.
  Carries a track-index byte (steps at each track change) and an elapsed-time counter (resets
  at each track change). Its CONTINUOUS PRESENCE is the de-facto **"HU present" signal**: the
  iMID defers its own clock-adjust menu while receiving it (explains the two-menu behavior —
  native iMID "menu>adjust clock" is read-only when the HU is present; HU "setup>adjust clock"
  works). No explicit present-flag string found in an always-present capture; isolating a
  present *bit* would need a HU-unplugged capture to diff.
- **`0b 50 12 0a 00 00 <v6> <v7> 00 03 <ctr> 00` clock-set** — sent by the HU "setup>adjust
  clock" flow; bytes 6/7 change as the user turns the clock (value encoding not yet mapped to
  HH:MM — capture a KNOWN time to crack). Confirms the HU OWNS the clock.
- Other headers observed (control/source, undecoded): `71 60`, `05 3a 01 f3`, `0b 32 30/40`,
  `03 3b`, `10 30`, `14 50 12`.
Reply channel (iMID->HU) exists on the other DUET wire but was near-idle / not decoded here.

## Reply channel (iMID -> HU) = ACK — **Verified** (supersedes "not decoded" note above)
The second DUET wire (iMID -> HU) carries a single repeated byte **`0x06` (ASCII ACK)**: the
iMID acknowledges each HU frame with one `0x06` (one per ~1.5 s status heartbeat, several during
each now-playing burst). So the exchange is: **HU sends DLE/STX/ETX frame -> iMID replies `0x06`.**
Bridge implication: the bridge DRIVES the HU->iMID wire with now-playing frames, so it is the
*sender*; the iMID ACKs on its own wire. **The bridge does not need to answer anything to keep the
link alive** (it may optionally watch for `0x06` to confirm/retransmit, but that's not required).
This closes the "must any reply traffic be answered?" open item.
