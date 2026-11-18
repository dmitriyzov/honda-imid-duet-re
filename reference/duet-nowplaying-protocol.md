# DUET now-playing protocol — **DECODED & checksum-verified**

How the Honda head unit sends **Title / Album / Artist** to the 2012–14 iMID over the **DUET**
line. Decoded from logic-analyzer captures of the proven combo (stock HU playing a CD, iMID
showing the text), with known track titles as the crib.

Confidence: **Verified** — every frame in every capture now checksums clean (128/128 across the
three usable captures), the ASCII matches the crib, and the frame builder in
[../bridge/esp32-duet-tx/duet_tx.h](../bridge/esp32-duet-tx/duet_tx.h) reproduces captured
frames byte for byte.

Source captures (not in this repo — in the parent `CR-V Radio/` directory):
- `great-duet-capture.csv` — the breakthrough. Tracks "The Legacy of Atlantis" → "Gnosis" →
  "Windborn", album "Songs of Power", artist "Imperial Age". 66 frames.
- `key in, key on, adjust clock.csv` — the HU "setup → adjust clock" flow. 53 frames.
- `Good-duet-capture.csv` (= `digital.csv`, identical files) — a short 9-frame fragment.
- `digital-1.csv` — **no DUET content.** 1.5 M rows, but both DUET probes recorded only noise
  (≈350 k sub-microsecond spikes, zero framed bytes at any glitch threshold). `CAN_H` in it
  *is* real 125 kbit/s B_CAN. Don't spend time re-decoding its DUET columns.

## ⚠ Read this before decoding any capture

These captures contain **single-sample spikes** — ~40 ns at 24 MS/s — that a UART decoder reads
as start bits. They shift the byte stream and produce *plausible but wrong* bytes: frames that
look well-formed, with sensible-looking payloads, that simply fail the checksum. On
`key in, key on, adjust clock.csv` the pass rate was **38%** unfiltered and **100%** filtered.

An unfiltered decode is what produced the earlier wrong readings in this file's history —
`10 03` terminators misread as `41 03`, a phantom `c3 05` where the wire said `c3 01`, frames
merging into each other. **Always deglitch**: accept a transition only once the new level has
held for ≥ ¼ bit time. [../tools/duet/duet_decode.py](../tools/duet/duet_decode.py) does this
and reports the pass rate; treat anything under 100% as a decode problem, not a protocol
mystery.

## Physical layer
- **Async serial UART, 19,200 baud, 8 data bits, no parity, 1 stop (8N1), idle HIGH.**
  Base bit time ≈ 52.08 µs. Measured pulse widths cluster at 0.95 and 1.07 bit times
  (rise/fall asymmetry), integer multiples thereafter — a clean 19,200 line.
  (NOT the ~350 kbit/s PWM from an older forum capture — that was a different unit.)
- Carried on the DUET data wire from the HU to the iMID (the one that, when unplugged, blanks
  the title on the next track change). DUET_CONT is a separate static ~12 V enable — not data,
  and not safe for a 5 V analyzer or a 3.3 V GPIO.

## Framing (DLE / STX / ETX)
```
10 02   <payload...>   10 03   <checksum>
DLE STX                DLE ETX
```
- A `0x10` byte **inside the payload is byte-stuffed** as `10 10` (emit two 0x10; receiver
  collapses back to one). `10 02` and `10 03` are the only unescaped control sequences.
- The checksum byte follows `10 03`.

## Checksum
```
checksum = 0x13  XOR  (XOR of every payload byte)
```
(payload = the de-stuffed bytes between `10 02` and `10 03`; padding `00`s don't affect it).
Verified on all 128 frames across the three usable captures, and on every frame type — not just
now-playing.

## Now-playing payload — **length solved**
```
46 50 03 01 00   <type>   [04 <ASCII text>]   <00 padding to exactly 71 bytes>
```
- `46 50 03 01 00` — fixed 5-byte header on every now-playing frame. (`46 50` = "FP"; the rest
  constant. Role not fully pinned; treat as a literal prefix.)
- `<type>` — field selector:
  - `0x41` = **Title**
  - `0x40` = **Album**
  - `0x42` = **Artist**
- `04` — text tag, present when the field has text; then the ASCII string (not
  null-terminated inside the field; the string runs until the `00` padding).
- **The payload is always exactly 71 bytes**, in all 21 now-playing frames across all captures,
  text or empty. So the text field is 5 header + 1 type + 1 tag + **64 bytes of ASCII**, zero
  padded. That closes the old "exact pad length unknown" question: pad to 71.
- An **empty frame** = `46 50 03 01 00 <type>` + 65 bytes of `00`, **no `04`/text** → clears
  that field.

## Behavior
On a track change the HU emits, ~45 ms apart: **clear** Title, Album, Artist, then **populated**
Title, Album, Artist — six frames, the clears ~30 ms ahead of the populated set. In steady
state these are not re-sent; the iMID retains the last values (which is why a steady-state
capture shows no text).

## Worked examples (hex, from the capture)
```
Title  "Gnosis":          10 02  46 50 03 01 00 41 04 47 6e 6f 73 69 73 [00 x57]  10 03  6d
Album  "Songs of Power":  10 02  46 50 03 01 00 40 04 53 6f 6e 67 73 20 6f 66 20 50 6f 77 65 72 [00 x49] 10 03 53
Artist "Imperial Age":    10 02  46 50 03 01 00 42 04 49 6d 70 65 72 69 61 6c 20 41 67 65 [00 x52]       10 03 05
Clear Album:              10 02  46 50 03 01 00 40 [00 x65]                                              10 03 47
Clear Artist:             10 02  46 50 03 01 00 42 [00 x65]                                              10 03 45
```
Check: XOR(`46 50 03 01 00 40 04 53 6f 6e 67 73 20 6f 66 20 50 6f 77 65 72`) = 0x40; 0x40^0x13 = **0x53** ✓

## Reply channel (iMID → HU) = ACK — **Verified**
The second DUET wire (iMID → HU) carries a single repeated byte **`0x06` (ASCII ACK)**: the
iMID acknowledges each HU frame with one `0x06`. So the exchange is: **HU sends DLE/STX/ETX
frame → iMID replies `0x06`.** The bridge *drives* the HU→iMID wire, so it is the sender; **it
does not need to answer anything to keep the link alive.** Watching for `0x06` is still worth
doing — it is the only evidence that the iMID is listening at all.

---

# The other DUET frame types

All HU→iMID, all DLE/STX/ETX, same 19,200 8N1, same checksum.

## `29 30` status heartbeat — **Partly decoded**, 42-byte payload
```
29 30 03 00 01 00 00 05 ff ff ff <trk> ff f0 <sec> 00 00 00 12 00 71 34 ff ff
00 00 00 00 00 00 00 ff ff 08 <xx> 41 40 42 00 <flg> <yy> <ctr>
 ^0                    ^11      ^14                 ^33 ^35..37  ^38
```
- Cadence **~1.0 s** while the HU is connected (the earlier "~1.5 s" was measured off a
  mis-decoded capture; successive timestamps are 10.934, 11.894, 12.894, 13.894 … ).
- **byte 11** = track index — steps 03 → 04 → 05 at each track change. **Verified.**
- **byte 14** = elapsed seconds in the track — counts 00…08, resets to 00 at each change.
  **Verified.**
- **bytes 35–37** = `41 40 42` — the now-playing **type codes this source offers**, i.e. the
  heartbeat advertises Title/Album/Artist availability. **Inferred** (they are exactly the
  three type bytes, in the order the fields are then sent).
- **byte 38 bit 7** set in the frame ~80 ms *before* a track change, cleared in the next.
  Reads as "change pending". **Inferred.**
- byte 33 = `08` always; byte 34 = `0f` in the frame at a track boundary, `00` otherwise;
  byte 41 drifts `f0`…`f3`/`ff`. Undecoded.
- Its **continuous presence** is the de-facto **"HU present" signal**: the iMID defers its own
  clock-adjust menu while it flows, which explains the two clock menus owners report (native
  iMID "menu → adjust clock" read-only when the HU is present; HU "setup → adjust clock"
  works). No explicit present-*bit* has been isolated; that needs a HU-unplugged diff.
- **Open:** whether the bridge must emit this before the iMID will accept now-playing.

## `0b 50 12 0a` clock-set — **minutes Verified, hour Inferred**
Sent by the HU "setup → adjust clock" flow. 12-byte payload:
```
0b 50 12 0a 00 00 <state> 01 00 <hh?> <mm> 00
 ^0                   ^6        ^9   ^10
```
- **byte 10 = minutes, BCD.** **Verified twice over.** The capture shows it walk
  `0x55 54 53 52 51 50 49 48 47 46 45` as the user turned the clock down, then back up to
  `0x54` — a clean BCD decrement/increment, never a hex one. Independently, the `05 3a` minute
  frames below carried `0x55` in the same capture at the same moment, and `0x34` / `0x41` /
  `0x42` in the other captures — four distinct values, all valid BCD, none above `0x59`.
- **byte 6 = edit state**, a bitfield. **Inferred**, but self-consistent across all 26 frames:
  - `0x80` = editing, `0x40` = adjust in progress, `0x20` = direction is *up*
  - so `0x83` = field selected, idle · `0xc3` = adjusting **down** · `0xe3` = adjusting **up**
  - low nibble is `3` throughout; it steps `01 → 02 → 03` on entry to the menu, which reads
    more like a menu-entry step counter than a field index.
- **byte 9 = hour — Inferred only, do not trust.** It is `0x03` in every frame of the only
  capture, which decodes as 03:55 → 03:45 → 03:54 and is internally consistent. But nothing
  has ever been seen to *change* it, so an equally valid reading is "field tag `03` = the
  minute field" (compare the `04` text tag in now-playing frames), with the hour living in a
  frame we have not captured. **This is the one thing a single capture would settle** — see
  below.
- Confirms the **HU owns the clock**, which is why the Metra HDCC/AXHN-1 exists.

### The capture that settles the hour
Not "a capture at a known time" — that is ambiguous, because a constant byte and an hour byte
look identical when the hour never changes. Instead: **capture the HU's setup → adjust clock
flow while deliberately sweeping the HOUR** by several hours (e.g. 3 → 9), noting the displayed
time. Then either byte 9 sweeps with it (hour confirmed, BCD) or some other byte does (and byte
9 is a field tag). 60 seconds of capture, one probe on DUET_RX, and the clock side is closed.
Sweeping across 12 → 1 in the same run also reveals the AM/PM handling.

## `05 3a` minute tick — **newly identified**
```
05 3a <flag> f3 <mm> 05        6-byte payload
            ^2    ^4
```
- **byte 4 = minutes, BCD** — `0x34`, `0x41`, `0x42`, `0x55` across the captures, and it
  stepped `0x41` → `0x42` mid-capture, ~20 s apart, in `great-duet-capture.csv`. It always
  agrees with byte 10 of the clock-set frames. This is the HU announcing the wall-clock minute.
- byte 2 = `01` normally, goes `00` at the moment the clock-set flow starts. **Inferred** as an
  "authoritative / being edited" flag.
- byte 3 = `f3` and byte 5 = `05` are constant in every capture. If the hour is anywhere in
  this frame it is one of these, but neither moved — and all three captures appear to be from
  the same hour (minutes 34 → 41/42 → 55, increasing), so a constant and an hour are
  indistinguishable here. The hour-sweep capture above resolves this too.

## Undecoded frames
Seen on the same wire, checksums all clean, payloads stable across captures:

| Header | Len | Payload | Notes |
|---|---|---|---|
| `10 30` | 17 | `10 30 00 00 00 00 00 ff ff 00 …` | byte 15 goes `00`→`80` once at a source change |
| `0b 32 30` / `0b 32 40` | 12 | `0b 32 <30\|40> 00 00 00 00 00 00 36 00 00` | byte 2 toggles 30/40 with source state; byte 9 = `36` constant in all captures (so *not* a clock field) |
| `03 3b` | 4 | `03 3b 00 00` | always identical |
| `71 60` | 114 | `71 60 00 0b 00 00 ff ff 00 …` | all-zero body; a table/capability block? |
| `07 30 12` | 8 | `07 30 12 00 00 00 00 00` | once, at the start of the clock flow |
| `14 50 12` | 21 | `14 50 12 00 00 00 00 02 00 00 00 01 00 ff 0a ff 00 ff ff ff ff` | once, at the start of the clock flow |

None of these are needed to display now-playing text.

---

## Implementing it

The spec above is executable, and both implementations are checked against the captured bytes:

- [../tools/duet/duet_encode.py](../tools/duet/duet_encode.py) — reference encoder. Run it with
  no arguments for a self-test that rebuilds captured frames and asserts every byte, padding
  and checksum included (16/16 vectors pass).
- [../bridge/esp32-duet-tx/duet_tx.h](../bridge/esp32-duet-tx/duet_tx.h) — portable C99 frame
  builder, same vectors, for the MCU.
- [../bridge/esp32-duet-tx/esp32-duet-tx.ino](../bridge/esp32-duet-tx/esp32-duet-tx.ino) —
  flashable ESP32 sketch; `MODE_SERIAL` lets you type text and watch the iMID.

The reverse-engineering of the *transmit* side is finished. What is not finished is **where the
metadata comes from** — and it is not B_CAN during CarPlay. See
[../bridge/README.md](../bridge/README.md) before building.
