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

**Provenance.** The two good captures were taken with **SL1**; `digital.csv`,
`Good-duet-capture.csv` and `digital-1.csv` are earlier **SL2** attempts. That matches what the
data shows — the SL2 files are the noisy/empty ones — so prefer SL1 for DUET work, and treat
an SL2 capture as suspect until it decodes 100% clean.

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

## Framing (DLE / STX / ETX) — **length and opcode identified**
```
10 02   <len> <op> <data...>   10 03   <checksum>
DLE STX                        DLE ETX
```
- A `0x10` byte **inside the payload is byte-stuffed** as `10 10` (emit two 0x10; receiver
  collapses back to one). `10 02` and `10 03` are the only unescaped control sequences.
- The checksum byte follows `10 03`.
- **byte 0 = `len`**, the number of payload bytes *after* it — so `payload length == len + 1`.
  **Verified on 134/134 frames**, every type, both directions, zero violations. What earlier
  notes called the "fixed header" of a now-playing frame is really this: `46` is not a magic
  number, it is 70 = the 71-byte payload minus the length byte itself.
- **byte 1 = `op`**, the message opcode. A type is an (op, len) pair:

| op | len | direction | what |
|---|---|---|---|
| `0x30` | 42 | HU → iMID | media status, ~1 s while playing |
| `0x30` | 17 | HU → iMID | idle beacon, first frame of the ~5.15 s group |
| `0x30` | 8 | HU → iMID | seen once entering the clock menu |
| `0x32` | 12 | HU → iMID | source/state, in the beacon group |
| `0x3a` | 6 | HU → iMID | **minute tick** |
| `0x3b` | 4 | HU → iMID | in the beacon group; always `03 3b 00 00` |
| `0x50` | 71 | HU → iMID | **now-playing text** (sub-type `03` at byte 2) |
| `0x50` | 12 | HU → iMID | **clock set** (sub-type `12` at byte 2) |
| `0x50` | 21 | HU → iMID | seen once entering the clock menu (sub-type `12`) |
| `0x60` | 114 | HU → iMID | in the beacon group; all-zero body |
| `0xd4` | 14 | **iMID → HU** | **power-up poll** (see the handshake below) |
| `0xd7` | 9 | **iMID → HU** | report, once after the clock menu closed |

  So `0x50` is one "display/info" opcode whose byte 2 selects text vs clock — the now-playing
  and clock-set frames are two faces of the same message, which is worth knowing if you ever
  need a field the captures don't show.
  The iMID's two opcodes both have the high bit set where the HU's don't; with only two
  samples, read that as a coincidence until something confirms it.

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

## The link is symmetric, and there IS a handshake — **Verified**

⚠ **This corrects an earlier claim in this file that "the bridge only sends; nothing must be
answered."** That was read off a steady-state capture, where the iMID really does send nothing
but `0x06`. The key-on capture shows the rest.

Both wires carry framed messages, and **both sides ACK with a bare `0x06`** — one ACK per
frame, exactly (66 HU frames ↔ 66 iMID ACKs in `great-duet-capture.csv`, with the ACK landing
~1 ms after each frame ends).

**Bring-up, from `key in, key on, adjust clock.csv`:**

```
 7.785  iMID→HU   00                        line comes up (power-on garbage)
10.877  iMID→HU   0d d4 07 00 04 30 c3 10 00 00 00 00 00 00
10.889  HU→iMID   06                        head unit answers
11.197  iMID→HU   0d d4 …                   again, ~320 ms later
11.209  HU→iMID   06
          … 5 polls in all, every ~320 ms …
12.303  HU→iMID   10 30 …                   HU starts transmitting; polls stop
12.317  iMID→HU   06                        roles now reversed
```

**The iMID is the initiator.** It polls with op `0xd4` every ~320 ms and only stops once the
head unit has answered; the HU then begins its own traffic and the iMID switches to ACKing.
The payload (`07 00 04 30 c3 10 00 …`) is identical in all five polls, so nothing in it is a
nonce or a counter — a fixed ACK is very likely enough of a reply.

**Bridge implication:** the bridge must **answer the iMID's frames with `0x06`**, at minimum
during bring-up. `bridge/esp32-duet-tx/esp32-duet-tx.ino` does this. Whether the iMID will
*also* accept now-playing without ever having been answered is untested — but there is no
reason to find out the hard way, since replying costs one byte.

The other iMID frame, op `0xd7` (`08 d7 00 00 05 00 00 00 00`), was sent once at t=33.5, about
3.9 s after the clock-adjust session ended. Reads as a menu-exit or user-action report.
**Inferred**, one sample.

---

# The other DUET frame types

All HU→iMID, all DLE/STX/ETX, same 19,200 8N1, same checksum.

## `29 30` — media status, **not** a presence heartbeat — 42-byte payload
```
29 30 03 00 01 00 00 05 ff ff ff <trk> ff f0 <sec> 00 00 00 12 00 71 34 ff ff
00 00 00 00 00 00 00 ff ff 08 <bnd> 41 40 42 00 <chg> <xx> <ctr>
 ^0                    ^11      ^14                 ^34 ^35..37   ^39 ^40 ^41
```
⚠ **This frame is not the "HU present" signal, and it does not carry the clock.** Both of
those were earlier guesses from the media capture alone; the key-on capture refutes them. See
the idle beacon below.

- Cadence **~1.0 s**, and **only while a source is playing**. In
  `key in, key on, adjust clock.csv` — key in, key on, clock menu, no media — this frame
  appears **zero times** in 35 s. In `great-duet-capture.csv` it runs 8.60 → 33.58 s, exactly
  the span in which a CD was playing.
- **No clock field.** The wall-clock minute rolled over (`0x41` → `0x42`) inside that span, at
  t≈28.8. Across all 32 status frames, the only bytes that change at all are bytes 11, 14, 34,
  39, 40 and 41 — and none of them moves at the rollover. The time goes out in the separate
  op-`0x3a` minute frame instead.
- **byte 11** = track index — steps 03 → 04 → 05 at each track change. **Verified.**
- **byte 14** = elapsed seconds in the track — counts up, resets to 00 at each change.
  **Verified.**
- **byte 34** = `0x0f` in the frame at a track boundary, `00` otherwise. **Verified.**
- **bytes 35–37** = `41 40 42` — the now-playing **type codes this source offers**, i.e. the
  frame advertises Title/Album/Artist availability. **Inferred** (they are exactly the three
  type bytes, in the order the fields are then sent). Constant in every frame.
- **byte 39 bit 7** set in the frame ~80 ms *before* a track change, cleared in the next.
  Reads as "change pending". **Inferred.** (An earlier note put this at byte 38 — off by one.)
- byte 40 = `0x1d` for the first eight frames of the capture then `00` for the rest; byte 41
  drifts `f0`…`f3`/`ff`. Undecoded.

## The idle beacon — the actual "HU present" signal — **Verified**

When **no source is playing**, the HU sends a group of five frames every **~5.15 s**:

```
10 30 …   (op 30, len 17)
05 3a …   (op 3a, len 6)   <- the minute tick
0b 32 …   (op 32, len 12)
03 3b …   (op 3b, len 4)
71 60 …   (op 60, len 114)
```
all inside ~40 ms, each ACKed by the iMID. Measured gaps: 5.166 s and 5.144 s.

**The beacon and the media status are mutually exclusive.** In `great-duet-capture.csv` the
beacon fires at t=5.08 (before playback), then not again until t=33.68 — a 28.6 s hole that is
exactly the media-status span. In the clock capture, with no media, the beacon runs throughout
and the status never appears. So the HU is always saying "I'm here", in one of two ways
depending on whether something is playing.

This is what makes the iMID defer its own clock-adjust menu (the two-menu behaviour owners
report): the beacon carries the minute every ~5 s, so the HU is visibly the clock's owner.

**Open:** whether the bridge must emit either of these before the iMID will accept
now-playing. The beacon is the cheaper guess if it turns out to be needed — five fixed frames,
only the minute varying.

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
- **byte 4 = minutes, BCD** — `0x34`, `0x41`, `0x42`, `0x55` across the captures. It always
  agrees with byte 10 of the clock-set frames. This is the HU announcing the wall-clock minute.
- Sent **twice over**: once in every idle beacon group, *and* standalone at the instant the
  minute rolls over. The `0x41` → `0x42` step in `great-duet-capture.csv` arrives at t=28.80 on
  its own, mid-playback, with no beacon group around it — so a bridge that wants the iMID clock
  right should send this frame once a minute regardless of what else it is doing.
- byte 2 = `01` normally, goes `00` at the moment the clock-set flow starts. **Inferred** as an
  "authoritative / being edited" flag.
- byte 3 = `f3` and byte 5 = `05` are constant in every capture. If the hour is anywhere in
  this frame it is one of these, but neither moved — and all three captures appear to be from
  the same hour (minutes 34 → 41/42 → 55, increasing), so a constant and an hour are
  indistinguishable here. The hour-sweep capture above resolves this too.

## How the iMID knows the source (CD vs FM vs XM) — **one strong candidate, not confirmed**

Every capture we have is CD-or-nothing, so no byte can be *proved* to be a source code. But one
moves at exactly the right moments and nothing else does.

**`op 0x32` byte 2** — the `0b 32 <xx> 00 00 00 00 00 00 36 00 00` frame in the beacon group:

```
 5.100   0b 32 30 …      before playback
 8.629   now-playing clears  (Title, Album, Artist)
 8.771   0b 32 40 …      <-- changes here, between the clears and the text
 8.897   now-playing text    (Title, Album, Artist)
         … 25 s of CD, three track changes, op 0x32 never sent again …
33.580   status frame with the change-pending bit set
33.703   0b 32 30 …      <-- changes back
```

It takes the value `0x40` for exactly the span the CD was the source, `0x30` outside it, and it
is **not** re-sent at any of the three track changes — so it tracks the *source*, not the track
and not the play position. The source announcement also arrives *before* the text it applies
to, which is the order you would design.

Read as a **source enum in the high nibble** (`3` → whatever preceded/followed the CD, `4` →
CD), this predicts the other sources take `0x10`/`0x20`/`0x50`/`0x60`. That is a guess from two
values.

**The caveat that matters:** `0x30` is only "CD" by elimination if we know what the radio was
actually on at t=5 s and t=33.7 s. If it was on FM, then `0x30` = FM and byte 2 is settled. If
it was off/standby, then byte 2 might be a play-state (`0x40` = playing) rather than a source
enum, and the source would live elsewhere. One sentence of recollection, or one FM→CD→XM
capture, decides it.

### The competing hypothesis — the iMID may not need a source code at all

**bytes 35–37 of the status frame are `41 40 42`** — exactly the Title/Album/Artist type codes,
which the HU then sends. That reads as the source *advertising which fields it offers*. If the
iMID renders from the advertised field set rather than from an enum, then an FM source would
advertise different type codes (station name, frequency, PTY) and the display would follow
automatically. In that model there is no "mode byte" to find.

Both hypotheses are checked by the same capture: **switch FM → CD → XM with a probe on
DUET_RX.** Watch `op 0x32` byte 2, status bytes 35–37, and whether any new `op 0x50` type bytes
appear beyond `0x40`/`0x41`/`0x42`.

### What this means for masquerading as CD

Favourably, the two hypotheses converge on the same recipe, so the bench test doesn't have to
wait for the answer. To look like a CD source, send what the CD source sends:

1. `0b 32 40 00 00 00 00 00 00 36 00 00` before the text,
2. a status frame advertising `41 40 42`, and
3. the three `op 0x50` text frames with types `0x41`/`0x40`/`0x42`.

That is the entire observable behaviour of the CD source on this link — there is nothing else
in the capture that distinguishes it.

## Undecoded frames
Seen on the same wire, checksums all clean, payloads stable across captures:

| Header | Len | Payload | Notes |
|---|---|---|---|
| `10 30` | 17 | `10 30 00 00 00 00 00 ff ff 00 …` | byte 15 goes `00`→`80` once at a source change |
| `0b 32 30` / `0b 32 40` | 12 | `0b 32 <30\|40> 00 00 00 00 00 00 36 00 00` | byte 2 = the **source/mode candidate**, see above; byte 9 = `36` constant in all captures (so *not* a clock field) |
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
