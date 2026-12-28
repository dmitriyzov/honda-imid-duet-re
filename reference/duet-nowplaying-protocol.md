# DUET now-playing protocol — **DECODED & checksum-verified**

How the Honda head unit sends **Title / Album / Artist** to the 2012–14 iMID over the **DUET**
line. Decoded from logic-analyzer captures of the proven combo (stock HU playing a CD, iMID
showing the text), with known track titles as the crib.

Confidence: **Verified** — every frame in every capture checksums clean (**1122/1123** across
the ten usable captures, both directions; the single exception is one glitched iMID poll), the
ASCII matches the crib, and the frame builder in
[../bridge/esp32-duet-tx/duet_tx.h](../bridge/esp32-duet-tx/duet_tx.h) reproduces captured
frames byte for byte.

Source captures (not in this repo — in the parent `CR-V Radio/` directory):
- `Saleae Logic captures/iMid, HDCC - changing clock.csv` — **stock HU unplugged, Metra HDCC-01
  driving the line**, and the iMID's *own* clock menu walked 10:48 → 2:31 → 4:32 AM. 435
  frames, of which only 20 are from the HDCC. This is the lower bound on what a bridge must
  send — see the HDCC section.
- `Saleae Logic captures/iMid, cd, fm, clock.csv` — **the decisive one.** 98 s with a narrated
  timeline: key on, CD (three tracks of "Songs of Power"), AM, FM 103.5 "KTU", then setup →
  adjust clock walking 1:28 PM → 1:33 PM → 12:33 PM → 11:33 AM → 10:33 AM. 148 frames.
  This capture settles the **source question** and the **clock hour/AM-PM** outright.
- `great-duet-capture.csv` — the breakthrough. Tracks "The Legacy of Atlantis" → "Gnosis" →
  "Windborn", album "Songs of Power", artist "Imperial Age". 66 frames.
- `key in, key on, adjust clock.csv` — the HU "setup → adjust clock" flow. 53 frames.
- `Good-duet-capture.csv` (= `digital.csv`, identical files) — a short 9-frame fragment.
- `Saleae Logic captures/iMid, stock HU, USB music.csv` and
  `… USB music, switching songs.csv` — **the USB/iPod family**, and the proof that text
  is UTF-16BE. 86 frames each, 100% clean. The first switches USB → CD mid-capture.
- `Saleae Logic captures/iPhone vs USB.csv` — an iPhone on the port. 61 frames. **The source
  of the iPod status-frame layout**: byte 2 = `0x06`, and the `op 0x50` sub-`0x06` text frames.
- `Saleae Logic captures/Russian songs.csv` — 151 frames, the UTF-16 crib (Cyrillic titles).
- `Saleae Logic captures/connecting HDCC.csv` — HDCC plugged in with the car off, then key and
  ACC in stages. 8 frames. Shows **DUET wakes at ACC, not key-on**, and that the HDCC's
  power-on blink is not a DUET transaction.
- `Saleae Logic captures/iMid, no HU, no HDCC, setting clock.csv` — **no DUET content, and it
  proves nothing.** *Corrected 2026-11-23.* This was previously read as "with no peer the iMID
  never brings up its transmitter". It does not show that. Seven of its eight channels are
  dead flat; the one active channel carries **46,062 edges in 67 s with pulse widths of
  0.0–5 µs** — sub-microsecond hash, not UART, and not an idle line either (an idle DUET line
  is flat high and would show *zero* edges). So the probe was floating or on the wrong pin, and
  the capture says nothing either way about what a lone iMID transmits. Don't re-decode, and
  don't cite it.
- `digital-1.csv` — **no DUET content.** 1.5 M rows, but both DUET probes recorded only noise
  (≈350 k sub-microsecond spikes, zero framed bytes at any glitch threshold). `CAN_H` in it
  *is* real 125 kbit/s B_CAN. Don't spend time re-decoding its DUET columns.

**`digital.csv` and `Good-duet-capture.csv` are the same file** — byte-identical, same MD5
(`f54795b2…`). 13 CSVs on disk, **12 distinct captures**.

**Provenance.** `digital.csv`, `Good-duet-capture.csv` and `digital-1.csv` are early **SL2**
attempts and are the noisy/empty ones; everything since was taken with **SL1** and decodes
100% clean. Prefer SL1, and treat any capture that does not decode cleanly as suspect before
blaming the protocol. (The SL1/SL2 split is correlated, not proven causal — probe placement
and grounding would explain it equally well.)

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

## ⚠ The `DUET_RX` / `DUET_TX` names do not cross — they are the HEAD UNIT's point of view

`DUET_RX` is iMID **A13** *and* audio-unit **B4**; `DUET_TX` is iMID **A29** *and* audio-unit
**B5**. There is no TX↔RX crossover, because the harness wire carries one label end to end
(confirmed by continuity: iMID `A29` is the same net as radio `B5`).

**The label is written from the head unit's side:**

| Wire | Head unit | iMID | To inject, you… |
|---|---|---|---|
| `DUET_TX` — iMID A29 / radio B5 | **transmits** | receives | **drive this** with the adapter's TX |
| `DUET_RX` — iMID A13 / radio B4 | receives | **transmits** | **listen here** with the adapter's RX |

**Verified live, 2026-11-22**: driving `B5` made the iMID display our now-playing text, and
listening on `B4` returned its `0x06` acknowledgements, one per frame.

⚠ **An earlier revision of this document asserted the opposite** (the iMID's point of view),
reasoning from a voltage measurement taken with `DUET_CONT` at 0 V: `DUET_TX` read 5 V and
`DUET_RX` 0 V. That is equally consistent with the correct reading — with its DUET disabled the
iMID tri-states its output (`DUET_RX`, 0 V) while its receiver input stays pulled up
(`DUET_TX`, 5 V). Two hypotheses fitted and the wrong one was picked. **Idle voltage cannot
settle the direction; only driving the line can.**

Each wire is unidirectional: a two-wire full duplex link, each side ACKing on its own wire.

## Physical layer
- **Async serial UART, 19,200 baud, 8 data bits, EVEN parity, 1 stop — `8E1` — idle HIGH.**
  ⚠ **Not 8N1.** Earlier revisions of this document said 8N1, and every decode built on it was
  still correct, because reading 8 data bits after the start bit gives the right value whether
  or not a parity bit follows. But a *transmitter* set to 8N1 emits structurally invalid bytes,
  and the iMID silently ignores every one of them. Confirmed on the raw waveform: of 6222 bytes
  in `iMid, cd, fm, clock.csv`, **6221 have even parity** (the exception is a known glitched
  frame) and the stop bit is high in all 6222. Confirmed again live: a receiver at 8N1 gets 0
  valid frames where one at 8E1 gets 100%.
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
| `0x30` | 17 | HU → iMID | idle beacon, first frame of the group — **source `0x00`, nothing selected**. Byte 15 bit `0x80` is the change-pending flag |
| `0x30` | 8 | HU → iMID | **setup-menu pseudo-source** — byte 2 = `0x12`, byte 3 = `0x00` or `0x01` |
| `0x32` | 12 | HU → iMID | source/state, in the beacon group |
| `0x3a` | 6 | HU → iMID | **clock tick** — the whole time (hour, minute, AM/PM) |
| `0x3b` | 4 | HU → iMID | in the beacon group; `03 3b 00 00` in **23/23** sightings, no variable field |
| `0x50` | 71 | HU → iMID | **now-playing text** (sub-type `03` at byte 2) |
| `0x50` | 12 | HU → iMID | **clock set** (sub-type `12` at byte 2) |
| `0x50` | 21 | HU → iMID | seen once entering the clock menu (sub-type `12`) |
| `0x60` | 114 | HU → iMID | in the beacon group; **the same 114-byte list shape as the `op 0x51` preset list**, body empty in **35/35** sightings — the one lead for the "Song List" screen |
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
Verified on all 1123 frames across the ten usable captures, both directions, and on every frame type — not just
now-playing.

## Now-playing payload — **length solved**
```
46 50 <src> 01 00   <type>   [<enc> <text>]   <00 padding to exactly 71 bytes>
```
- `46 50` — fixed opcode pair on every now-playing frame (`op 0x50`).
- `<src>` — **the source sub-type, which mirrors the source selector in `op 0x30` byte 2.**
  `0x03` for a disc, `0x06` for USB/iPod. Each family numbers its fields differently *and*
  carries text in a different encoding — see the USB section below.
- `<type>` — field selector, **per family**:

  | field | disc (`src` = `0x03`) | USB (`src` = `0x06`) |
  |---|---|---|
  | Title  | `0x41` | `0x50` |
  | Album  | `0x40` | `0x51` |
  | Artist | `0x42` | `0x52` |

- `<enc>` — **an encoding marker, not a constant.** This was previously documented as a fixed
  `04` "text tag" because every capture available at the time was a disc:
  - `0x04` → **Latin-1**, one byte per character (disc)
  - `0x02` → **UTF-16, big-endian**, two bytes per character (USB)
  - `0x00` → no text at all → **clears** that field
  - `0x13` → seen on Album/Artist with a 1-byte body (`05`, `06`) while a voice memo was the
    current item. Not text. **Undecoded.**
- **The payload is always exactly 71 bytes**, in every now-playing frame across every capture,
  text or empty, in both families. So the field is 5 header + 1 type + 1 marker + **64 bytes of
  text**, zero padded — which in UTF-16BE is 32 characters, not 64.
- An **empty frame** = `46 50 <src> 01 00 <type>` + 65 bytes of `00` → clears that field.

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

**Bridge implication — softened by the HDCC capture.** Answering with `0x06` is *worth doing*
but is **not required**: the Metra HDCC never answers the poll at all, and the iMID polled 414
times and worked anyway. See the HDCC section. `bridge/esp32-duet-tx/esp32-duet-tx.ino` and
`tools/duet/duet_send.py` both reply, which keeps the line quiet and a capture readable.

The other iMID frame, op `0xd7` (`08 d7 00 00 05 00 00 00 00`), was sent once at t=33.5, about
3.9 s after the clock-adjust session ended. Reads as a menu-exit or user-action report.
**Inferred**, one sample.

---

# The ground trap — a full day lost to it, 2026-11-25

Everything in this document was already correct. A whole bench day was still lost to one wire:
**the adapter's ground was not connected to anything at all.**

**The rule, after three revisions of it in one day:** ground to **bare chassis**.

`SH_DUET` (`B15`) *also* works — but **only while the radio is plugged in, because the radio is
what grounds it.** Pull the radio and `B15` is a floating wire. That is what makes it a trap
rather than a simple mistake: it works, you change something unrelated, and it stops, while the
display stays lit the whole time because `DUET_CONT` is a separate pin.

*(This section went back and forth. First it said chassis only, on the strength of one continuity
check that didn't beep. Then "either works", after both were tested — with the radio in. The
settled version is above: either works with the radio in, only chassis works without it. For the
permanent install there is no DUET head unit at all, so chassis is the only option.)*

**What a missing ground looks like.** Not one of these looks like a ground fault:

| symptom | what it looks like | what it is |
|---|---|---|
| `DUET_TX` (`B5`) reads a flat **5.2 V** while transmitting 100% busy | "the protocol is wrong" | the line is not being driven at all |
| `DUET_RX` (`B4`) reads **8.2 V** | "Honda uses 8 V logic" | measured with no ground reference — **and 8.2 V is over the FT232RL's 5.5 V input limit, so the adapter is being damaged while you debug** |
| stray `0x06` bytes arrive and are counted as ACKs | "the link is alive but the iMID ignores us" | noise. **3.28 acks per frame**, where a real iMID sends exactly 1.00 |
| the iMID's frames arrive with the first bit of every run of 1s missing | "open-collector line with a missing pull-up" | **wrong — this was my diagnosis and it was wrong.** No ground reference |

**The meter test, which settles it in 30 seconds.** Transmit frames back to back and read
`DUET_TX` (`B5`) against chassis with a multimeter:

- **~1.2 V** — the adapter is driving the line. (Low, not mid-rail, because a now-playing frame
  is mostly `0x00` padding, so the line sits low much more than half the time.)
- **~5.2 V** — not driving. **Check the ground wire first**, then whether the jumper is on the
  terminal. Stop and fix that before running another test.

**Retracted:** the claim that `DUET_RX` is open-collector with its pull-up inside the head unit,
and the instruction to plug `B4` into the radio to "restore" it. That instruction is what pulled
`B4` to 8.2 V and fed it into a 5 V input. `B4` belongs to the iMID's transmitter; leave it out
of the radio and measure any Honda line before connecting it to anything — the pinout already
notes that some are driven at ~10 V internally.

**Also retracted, and this is the bigger one:** every "the link is alive but nothing renders"
conclusion from 2026-11-24/25, and with it the whole "rendering needs the radio's Connector A"
line of reasoning. Those were read off an ack counter that was counting noise. `tools/duet/duet_send.py`
now prints **acks per frame** and warns when the ratio is not ~1.0, so that particular false
positive cannot recur.

**Confirmed working with the radio COMPLETELY REMOVED, 2026-11-25** — which is the result that
unblocks the permanent install. `DUET_CONT` jumpered straight to the radio harness's ACC pin,
adapter TX → `B5` `DUET_TX`, adapter GND → **bare chassis**, `B15` connected to nothing at all,
adapter RX off the car. Title, album and artist render.

**This retires the "rendering needs the radio's Connector A" question entirely.** Every result
that pointed at the radio was a grounding artifact: the adapter was grounded to `B15`, the radio
was grounding `B15`, so "radio present" and "ground present" were the same variable. The radio
was never contributing anything over a bus — it was contributing a ground.

Also confirmed earlier the same day with the radio present but mute: adapter TX → `B5`
`DUET_TX`, adapter GND → bare chassis, adapter RX **off
the car entirely**, `B4` empty, `B14`
`DUET_CONT` and `B15` `SH_DUET` in the radio, key in ACC. Title, artist and album render.
**Reception is not required** — the HDCC never listens either, so judge by the display, never by
the ack count.

---

# Full re-audit of every capture — 2026-11-23

Once the physical layer was finally right (8E1) there was a fair question: had any of the
captures been *mis-decoded* all along? So all **13** CSVs were re-decoded on **every channel**,
not just the busiest one, and every frame was checked against the classifier.

**Result: nothing was wrong, and nothing is left unnamed.** 1,123 frames, **1,122 checksum-OK
(99.9%)**, **zero unclassified**, zero violations of the `payload length == len + 1` rule. The
decode that was in this document before the 8E1 discovery was already correct, because the
decoder samples the 8 data bits and then hunts the next falling edge — it never cared about the
parity bit. The 8E1 error was purely a *transmit* bug.

Reproduce it with `tools/duet/duet_sweep.py`, which is in the repo for exactly this purpose:

```
python3 tools/duet/duet_sweep.py ~/Documents/CR-V\ Radio \
                                 ~/Documents/CR-V\ Radio/Saleae\ Logic\ captures
```

Four things did come out of it.

### 1. 8E1 is now measured, not inferred

The decoder gained `frame_quality()`, which checks bit 9 for even parity and bit 10 for a high
stop bit, and `duet_decode.py` prints the result on every run. Over every channel that frames at
all: **43,310 byte frames, 418 parity errors (1.0%), 35 bad stop bits.**

That 1% is not a protocol doubt — it is two specific channels. `connecting HDCC.csv` ch0 (152 of
205) and `iMid, HDCC - changing clock.csv` ch0 (261 of 8,615) are the glitch-ridden iMID-side
probes, where noise spikes manufacture false byte starts *between* real frames; every frame
those two channels produced still checksums (415/415 and 1/1). **Drop those two and the
remaining eleven channels give 34,490 byte frames, 5 parity errors and 7 bad stop bits** — and
a byte frame that fails parity on a clean channel is almost always one of those inter-frame
false starts too.

Before this, 8E1 rested on an inference from a transmitter that didn't work. Now the captures
assert it directly.

### 2. The beacon group is fully named — five frames, no payload left to find

What the group actually is, in order, at ~5 s intervals:

| | frame | carries |
|---|---|---|
| 1 | `op 0x30` len 17, source `0x00` | nothing selected; byte 15 bit `0x80` = change pending |
| 2 | `op 0x3a` len 6 | the time (stock HU only — the HDCC never sends it) |
| 3 | `op 0x32` len 12 | byte 2 = `0x40` iff a disc is the source |
| 4 | `op 0x3b` len 4 | `03 3b 00 00`, constant in 23/23 |
| 5 | `op 0x60` len 114 | list-shaped, body empty in 35/35 |

The group fires on a timer when idle *and* on every source change, which is why
`iMid, cd, fm, clock.csv` shows it at 11.9 / 17.0 / 18.9 s during a CD and then not again for
31 s. Under the HDCC the period is **exactly 4.992 s**; under the stock HU it drifts (5.20,
4.38 s). Nothing in frames 4 and 5 ever changes, so a bridge can emit them as byte-exact
constants, which `tools/duet/duet_send.py --mode hdcc` already does.

### 3. `op 0x60` is the "Song List" lead

It is **114 bytes — exactly the length of the `op 0x51` preset list**, which is six 17-byte
records of `01` + 16 NUL-padded ASCII. `op 0x60`'s body is all zeros in every one of 35
sightings, across a CD, a tuner, a thumb drive, an iPhone and the HDCC.

The obvious candidate, then, for the screen that says **"Push SELECT for Song List"** — a
114-byte list-shaped frame the stock HU sends religiously and never fills, because it has no
list to offer (CD-TEXT, an "Unsupported" drive).

**CLOSED AS A NON-GOAL, 2026-11-25.** Not disproven — *irrelevant*. That screen is reached by
pressing **SELECT on the head unit**, and the 2015-16 CarPlay unit replacing the radio has no
such button and no DUET pins at all. So the list is unreachable in the finished install
whatever fills it. Nor is the fallback text a problem: "Push SELECT for Song List" is simply
what the iMID draws **in place of the track count**, and the bridge always sends a count
(defaulting to "1 of 1"), so the line never appears.

`tools/duet/duet_encode.py` keeps `songlist()` and `duet_send.py --songlist` walks five guesses
at the record layout, in case this ever becomes interesting again. The builder is self-tested:
with no entries it reproduces the captured `op 0x60` byte for byte. Nothing beyond that is
proven, and the experiment is **unobservable without a SELECT button**, which is why it was
never run to a conclusion.

### 4. Source byte `0x12` is the setup menu, not an audio source

`07 30 12 <00|01> 00 00 00 00` appears twice, in two different captures, and both times it sits
immediately beside `op 0x50` sub-type `0x12` menu frames — once with `op 0xdf` "(blank)" next to
it. So byte 2 of `op 0x30` has a value that is not a source at all: it is "the user is in the
setup menu". Worth knowing before reading `0x12` as a media type.

### 5. There is no other handshake, and no presence/ID advertisement — **searched for, not found**

This was asked directly: is there a second handshake, or a "radio is here" announcement, that we
simply never decoded? Four places it could hide were checked, and it is in none of them.

**Bytes outside any frame.** Everything not inside a `10 02 … 10 03` frame and not a bare `0x06`
ACK: **8 runs, 479 bytes, of which 377 are `0xff`**. Every long run is on one of the two
glitch-ridden iMID-side probes and reads like a line idling high through noise
(`ff ff ff ff ff 01 01 ff ff …`). Nothing resembles a message. There is no out-of-band
signalling on this link.

**The one frame in 1,123 that fails its checksum.** It is not a message type:

```
0d d4 07 00 b3 fe 06 10 02 0d d4 07 00 04 30 c3 10 05 00 00 00 00 00
            ^^^^^^^^ corrupted      ^^ a complete, valid iMID poll
```

A poll was hit by noise, and the decoder resynchronised *inside* it and swallowed the start of
the next one — you can see the `10 02` sitting in the middle. One glitched poll, not a discovery.

**The two channels quiet enough to be skipped.** `DUET_RX` in `digital.csv` /
`Good-duet-capture.csv` has only 36 edges, below the sweep's threshold. Decoded by hand: **nine
bare `0x06` ACKs**, nothing else. (Also: those two files are **byte-identical duplicates** — same
MD5 — so the inventory is 13 files but **12 distinct captures**.)

**Slow or static lines.** In that same capture `DUET_CONT` and the GA-Net probe show **zero
edges across 3.1 s**, both flat high. No slow presence strobe, no pulsed enable.

So the answer is no, and the beacon group *is* the "I'm here":

> The Metra HDCC-01 — a third-party box with no Honda identity — gets the iMID fully working by
> sending those five frames and nothing else. It never identifies itself, never exchanges
> capabilities, and never even answers the iMID's poll. **The presence signal is the traffic.**

The whole link is **11 opcodes**: `0x30`, `0x32`, `0x3a`, `0x3b`, `0x50`, `0x51`, `0x60`, `0xdf`
from the head unit, `0xd4` and `0xd7` from the iMID, and a bare `0x06` either way. After an audit
of every byte of every channel of every capture, there is no twelfth.

### What stayed exactly as documented

- Every text family, field-type number and encoding marker, including Bluetooth's four fields
  and its unexplained marker `0x09` on field `0x60`.
- USB (`46 45 47`) has still **never** been seen carrying text: all six sightings are marker
  `0x00`, i.e. an explicit clear.
- The iMID's own direction: `op 0xd4` poll and one `op 0xd7`, nothing else, ever. Its state byte
  takes `0x03` → `0x00` → `0x05`, confirming the order this document already recorded.
- `digital-1.csv` DUET columns remain undecodable: 1.5 M rows over 137 s is ≈11 kS/s, below what
  19,200 baud needs, and the minimum post-deglitch edge gap is 13 µs against a 52 µs bit.

---

# The other DUET frame types

All HU→iMID, all DLE/STX/ETX, same 19,200 8E1, same checksum.

## `29 30 03` — **disc** status, not a presence heartbeat — 42-byte payload
```
29 30 03 00 01 00 00 05 ff ff ff <trk> <-elapsed-> 00 00 00 12 00 71 34 ff ff
00 00 00 00 00 00 00 ff ff 08 <bnd> 41 40 42 00 <chg> <xx> <ctr>
 ^0     ^2             ^11   ^13 ^14                ^34 ^35..37   ^39 ^40 ^41
```
**byte 2 = `0x03` is the source selector.** The tuner's status frame is the same opcode with
byte 2 = `0x01` and a different length and layout — see the source section below. This frame
plus `op 0x50` text *is* what makes the iMID render a CD.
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
  op-`0x3a` clock-tick frame instead.
- **byte 11** = track index — steps 03 → 04 → 05, and 07 → 08 → 09 in the new capture, at each
  track change. **Verified.** BCD (no value above 9 has been observed, but everything else
  numeric on this link is BCD).
- **bytes 13–14 = elapsed time, four packed BCD digits `mmss`**, with `0xF` blanking the leading
  digit — `f0 11` is 0:11. **Verified.** An earlier note called byte 14 "elapsed seconds" read
  as plain hex; the new capture disproves that, because the byte steps `09` → `10` and
  `0x19` → `0x20`, skipping `0x0a`–`0x0f`. It resets to `f0 00` at each track change.
- **byte 34** = `0x0f` in the first 2–3 frames of a new track — i.e. while the text for it has
  not been sent yet — and `00` once populated. **Verified** (fires at the source coming up and
  at every track change, in both CD captures).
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
05 3a …   (op 3a, len 6)   <- the clock tick
0b 32 …   (op 32, len 12)
03 3b …   (op 3b, len 4)
71 60 …   (op 60, len 114)
```
all inside ~40 ms, each ACKed by the iMID. Measured gaps: 5.166 s and 5.144 s.

**It also fires on every source change,** off-schedule: in `iMid, cd, fm, clock.csv` a group
goes out within ~30 ms of each of CD-on, AM, FM and leaving the clock menu. So it is "every
~5.15 s while idle, plus immediately on any state change", not a pure timer.

**The beacon and the media status are mutually exclusive.** In `great-duet-capture.csv` the
beacon fires at t=5.08 (before playback), then not again until t=33.68 — a 28.6 s hole that is
exactly the media-status span. `iMid, cd, fm, clock.csv` repeats the pattern with a 31.6 s hole
(18.93 → 50.63) covering its CD span. In the clock capture, with no media, the beacon runs
throughout and the status never appears. So the HU is always saying "I'm here", in one of two ways
depending on whether something is playing.

**The stock HU advertises the time in every beacon; the HDCC never does.** Measured: in all
three stock captures the `op 0x3a` tick lands **+0.014 s** after the group's `10 30`, every
time. In the HDCC capture, 8 beacon groups went out containing **zero** `op 0x3a`; the HDCC
sends it only when the time changes.

That difference is what decides who owns the clock — see the three-configuration comparison
below, which is the direct evidence for it.

**Mostly answered by the HDCC capture.** A shipping Metra HDCC-01 holds the link with just
**two** of these five frames — `10 30` and `71 60`, every ~5 s — and the iMID is happy. See the
HDCC section below. What is still untested is whether *now-playing text* needs any of them;
the HDCC sends no text, so it cannot tell us.

## `0b 50 12 0a` clock-set — **fully Verified**
Sent by the HU "setup → adjust clock" flow. 12-byte payload:
```
0b 50 12 0a 00 00 <state> <ap> 00 <hh> <mm> 00
 ^0                   ^6     ^7      ^9   ^10
```
- **byte 10 = minutes, BCD.** **Verified twice over.** The capture shows it walk
  `0x55 54 53 52 51 50 49 48 47 46 45` as the user turned the clock down, then back up to
  `0x54` — a clean BCD decrement/increment, never a hex one. Independently, the `05 3a` minute
  frames below carried `0x55` in the same capture at the same moment, and `0x34` / `0x41` /
  `0x42` in the other captures — four distinct values, all valid BCD, none above `0x59`.
- **byte 9 = hour, BCD, 12-hour (01–12).** **Verified.** The new capture walks the hour down
  1 → 12 → 11 → 10 and byte 9 follows exactly: `01` → `12` → `11` → `10`, matching the
  displayed time at every step. This also retires the old "byte 9 might be a field tag"
  reading, and retroactively confirms that `key in, key on, adjust clock.csv` was taken at
  **3:55 AM**.
- **byte 7 = meridiem: `0x01` AM, `0x02` PM.** **Verified.** It is `02` through 1:28 PM and
  12:33 PM, and flips to `01` in the very frame that shows 11:33 AM — i.e. exactly at the
  12 PM → 11 AM crossing, and nowhere else in 98 s.
- **byte 6 = edit state**, a bitfield. **Verified** across 51 frames in two captures:
  - `0x80` = editing, `0x40` = adjust in progress, `0x20` = direction is *up*
  - so `0x82`/`0x83` = field selected, idle · `0xc2` = adjusting **down** · `0xe3` = **up**
  - **low nibble is the selected field: `2` = hour, `3` = minute.** The new capture shows it
    sitting at `3` while the minutes were scrolled and at `2` while the hours were, which the
    single-capture note had mistaken for a constant. `01` and `05` also appear, on entry to and
    exit from the menu.
- Confirms the **HU owns the clock**, which is why the Metra HDCC/AXHN-1 exists.

## `op 0x3a` clock tick — **carries the WHOLE time — fully Verified**
```
05 3a <state> <hh> <mm> <ap>        6-byte payload
            ^2    ^3   ^4    ^5
```
⚠ **This supersedes the earlier "minute tick" reading, which was wrong.** That note claimed
bytes 3 and 5 were constants and that "neither is the hour" — asserted from the byte values in
one capture without checking the others. They are not constants:

- **byte 3 = hour, BCD, with `0xF` blanking the tens digit** — the same convention as the tuner
  frequency and the elapsed time. `0xf1` at 1:27 PM, `0xf3` at 3:55 AM, `0xf2`/`0xf4` as the
  HDCC was walked 2:31 → 4:31. And decisively, **`0x10`** in the frame right after the clock was
  set to 10:33 AM — the tens digit appearing is what proves `0xF` is a blank and not part of a
  constant.
- **byte 5 = meridiem: `0x05` AM, `0x06` PM.** `0x06` appears only in the 1:27/1:28 PM frames
  and `0x05` in every AM frame across four captures. It agrees with byte 7 of the clock-set
  frame (`0x01`/`0x02`) at every instant where both are present, including through the
  12 PM → 11 AM crossing.
- **byte 4 = minute, BCD.** (This part of the old note was right.)
- byte 2 = state: `0x01` settled, `0x00` while the HU's clock-set screen is open, `0x02` from
  the HDCC while its clock is being adjusted.

**So this one frame sets the iMID's clock, with no menu interaction.** That is how the Metra
HDCC does it — see below. The `0b 50 12 0a` clock-set frame is the *HU's menu rendering*, not
the mechanism.

Sent in every beacon group, *and* standalone the moment the time changes. A bridge that wants
the iMID clock right should send it once a minute regardless of what else it is doing. **Confirmed 2026-12-27 (bench):** a standalone `op 0x3a` sent while an iPod track is showing
sets the clock without disturbing the now-playing screen.

## When the link wakes — `connecting HDCC.csv`

The HDCC was plugged in with the car **off**, then the key and ACC were turned on in stages.
Timeline, measured:

| Event | Narrated | DUET activity |
|---|---|---|
| HDCC plugged in (it blinks green) | ~25 s | **none** — 1.7–3.2 s of contact bounce and power-up inrush on *both* wires at once, random bytes, no framing |
| key in | ~47–48 s | **none** (one stray byte) |
| key **on** | ~60 s | **none** |
| **ACC on** | ~65 s | first frame at **t=65.454** |
| ACC off / key off | ~84 s | **none** — a transient only, no shutdown message |

Two results:

- **The green blink is not a DUET transaction.** The HDCC is just booting; the iMID is unpowered
  with the car off. Nothing is exchanged, so there is no "capability check" to imitate.
- **DUET wakes at ACC, not at key-on.** Dead through both earlier key positions, alive within
  ~0.5 s of ACC. This is independent support for `DUET_CONT` being an ACC-tied enable, and it
  means a bridge has nothing to do until ACC.

### What stops the polling — and what the 4.7 s gap really was

The HDCC's keep-alive cycle is **free-running at 4.992 s**, identical in both HDCC captures. So
the difference between its first message landing 12 ms after ACC (here) and 5.4 s after ACC (in
the clock capture) is **only where ACC fell inside that cycle** — not a boot delay. An earlier
version of this section blamed a slow boot; that was wrong.

What stops the iMID polling is **receiving a message**, not being acknowledged: here it polled
once at t=65.454, the HDCC's keep-alive arrived at t=65.466, and the iMID never polled again —
even though the HDCC **never ACKs**. The stock HU behaves the same way (polls stop when the HU
starts transmitting).

**Unexplained:** in `iMid, HDCC - changing clock.csv` the iMID polled **415 times across 41 s
with no gap over 1 s**, including 367 polls *after* the HDCC's keep-alives had begun. Receiving
messages did not stop it there. It correlates with the user working the iMID's own menus
throughout that capture — poll byte 8 goes to `0x05` at t=31.4, right as the clock menu was
entered, and stays there — so the repeated `op 0xd4` may be the iMID reporting menu state or
asking for something rather than merely saying hello. Not resolved; do not build on it.

### Design consequence either way

To get the clean bring-up, the bridge must answer the iMID's first poll **within ~12 ms of ACC**.
An MCU that boots when ACC comes up will not manage that — it lands in the 4.7 s-late case. Keep
the bridge on a permanent supply and have it already running at ACC, so which state the link
settles into is a decision rather than a race.

# Who owns the clock — three configurations, and what each one allows

The clock-adjust behaviour only makes sense once you compare all three setups. Reported
behaviour on the car, with the DUET traffic measured for each:

| Setup | iMID polls? | presence frames | periodic `op 0x3a` | iMID's "adjust clock" |
|---|---|---|---|---|
| **nothing on DUET** | **no — silent** | none | none | enterable, **numbers frozen**, exits with *"setting incomplete"* |
| **Metra HDCC** | yes, forever | `10 30` + `71 60` / ~5 s | **no**, only on change | **editable, and "set" commits** |
| **stock Honda HU** | 5 polls, then stops | full 5-frame beacon | **yes**, in every beacon | enterable, **numbers frozen** |

Editing is something a peer **enables**, not a degraded mode the iMID falls into. Note that the
*least* capable configuration — nothing attached — is a **locked** clock, so "less support" does
not mean "more freedom". With nothing attached the iMID never even powers its transmitter, so it
has no peer to commit a change to, and refuses.

Given a peer, two differences between the HDCC and the stock HU could each explain why one
allows editing and the other does not. **Both fit every capture; nothing taken so far separates
them:**

| | stock HU | HDCC |
|---|---|---|
| **(a)** advertises the time in every keep-alive cycle | **yes** | **no** (only on change) |
| **(b)** ACKs the iMID's messages | **yes** | **never** |

(a) is the more natural reading — whoever broadcasts the time owns it — but (b) is a real
difference and cannot be dismissed. More HDCC captures will not help, because the HDCC does both
things the same way every time.

**The experiment that does settle it is our own bridge**, once it is transmitting. Send the two
keep-alives in all four combinations and check the iMID's clock menu each time:

| keep-alives | + time message | + ACK | expected if (a) | expected if (b) |
|---|---|---|---|---|
| yes | no | no | editable | editable |
| yes | no | **yes** | editable | **locked** |
| yes | **yes** | no | **locked** | editable |
| yes | **yes** | **yes** | locked | locked |

Rows 2 and 3 are the discriminating ones. This also directly produces the answer the bridge
needs, whichever way it goes.

## The empty-line capture — `iMid, no HU, no HDCC, setting clock.csv`

**The iMID sent nothing at all.** One DUET wire sat flat idle-high for the entire 67 s — not one
transition. The other carried continuous floating-line noise (1210 edges/s with no idle gaps,
widths clustered at 5–10 µs and 60–560 µs, no DLE/STX anywhere) that starts exactly when the
iMID powers up at ACC. Zero frames, both wires.

That is the finding, not a failed capture: **with no peer, the iMID never brings up its DUET
transmitter and never polls.** Compare the HDCC capture, where it polled 414 times. Which
channel is which doesn't matter here — neither carries frames either way.

⚠ The capture has no usable DUET content; don't try to re-decode it for frames.

### Measured voltages (2026-11-19, stock head unit connected)

| Pin | Key out | Key in (pos 0) | Key on | ACC / engine |
|---|---|---|---|---|
| `DUET_CONT` (A30) | 0 V | 0 V | **~10 V** | **~12 V** |
| `DUET_TX` (A29) | **5.1 V**, for ~45 s after key-out | **5.1 V** | 5.1 V | 5.1 V |

Two things follow:

- **The DUET line is 5 V logic.** Settled — set a level-switching adapter to 5 V.
- **`DUET_CONT` tracks ignition, and rises before the iMID is fully up.** It is live at "key on",
  one position before the iMID starts talking.
- `DUET_TX` idles high **even at key-in and for ~45 s after key-out**, so something holds that
  line through a delayed power-down. It is not a line that goes limp with the ignition.

⚠ **These were taken with the stock head unit connected, so they do NOT yet test the hypothesis
below.** The discriminating measurement is `DUET_CONT` at A30 with **nothing** connected — see
the warning at the end of this section.

### Why the iMID stays silent — `DUET_CONT`, **now Verified**

**Measured 2026-11-22, ACC on, nothing connected to DUET** (no head unit, no HDCC):

| Pin | Reading |
|---|---|
| `DUET_CONT` (A30) | **0 V** |
| `DUET_RX` (A13 / radio B4) | 0 V |
| `DUET_TX` (A29 / radio B5) | **5 V** |

`DUET_CONT` is **0 V with no head unit but ~12 V with one**, so it is **driven by the head unit
(or the HDCC), not by the car's ignition circuit.** The hypothesis predicted exactly this and
the alternative — that it comes from the car — is ruled out.

**Consequence for the bridge: it must assert `DUET_CONT` itself.** Supplying ACC-switched ~12 V
to iMID A30 is what the stock head unit does there (~10 V at key on, ~12 V at ACC).

Two refinements this also settles:

- **`DUET_CONT` is a logical enable, not a power gate.** The iMID held its own `DUET_TX` at a
  clean 5 V idle with `DUET_CONT` at 0 V — the transmitter was powered and in a valid idle
  state, and the iMID simply chose not to speak.
- **It explains the silent capture's two channels.** `DUET_TX` reads 5 V and `DUET_RX` 0 V with
  nothing connected, which matches the capture exactly: the wire that sat flat idle-high for
  67 s was the iMID's own `DUET_TX`, and the one carrying 1210 edges/s of noise was `DUET_RX` —
  an unterminated conductor with no driver at either end. Ordinary floating-wire pickup, not a
  misbehaving output.

### The original reasoning, for the record

The trigger is **not** received frames. In the HDCC capture the iMID's first poll is at
**t=25.726** and the HDCC's first frame at **t=30.431** — the iMID polled **4.7 s before it had
received anything**. So something out-of-band enables its transmitter.

`DUET_CONT` (iMID **A30** ← audio unit **B14**) is the obvious candidate: the pinout describes
it as a control/wake-enable tied to ACC, and it is exactly what is missing when the head unit is
unplugged and present when either the HU or the HDCC is installed. **Inferred.** Probe it with a
**multimeter only** — it is a static ~12 V line that will destroy a 3.3 V input or an analyzer.

⚠ **The hypothesis is falsifiable and has not been tested.** Measuring A30 with a head unit
*connected* (as above) cannot distinguish the two possibilities, because both predict ~12 V:

| | A30 with nothing connected, ACC on |
|---|---|
| the head unit / HDCC **drives** `DUET_CONT` | **~0 V** → hypothesis holds, and the bridge must assert it |
| `DUET_CONT` comes from the car's ignition circuit | **~12 V** → **hypothesis is dead**; `DUET_CONT` was energised during the silent capture and something *else* keeps the iMID mute |

So the one measurement worth taking is **A30, ACC on, no head unit and no HDCC.** While set up
that way, also read **A29** and **A13** — the silent capture had one wire flat idle-high and the
other carrying floating noise, and these two readings say which wire was which and whether the
noisy one was simply a dangling unterminated conductor.

### What "setting incomplete" implies

The iMID keeps its own time — alone on the bench it displayed 5:04 AM and rolled to 5:05 AM, so
it has a running RTC. But *committing* a new value evidently is not a local operation: with no
peer the commit fails and the iMID reports *"setting incomplete"*. With the HDCC — which replies
to a clock change with `op 0x3a` at `state=0x02` while adjusting and `0x01` after "set" — the
commit succeeds. **Inferred**, but it is the only story consistent with all three setups.

### What this means for the bridge — it is now a design choice

- **Omit `op 0x3a`** and behave like the HDCC: the iMID keeps its own clock and the owner sets it
  from the steering wheel. **The bridge then never needs a time source at all** — probably the
  better build.
- **Send `op 0x3a` in every beacon** and behave like the stock HU: the bridge owns the clock, the
  iMID's menu goes read-only, and the bridge must source the time from somewhere.

Either way the bridge must assert `DUET_CONT`-equivalent enable, i.e. leave the car's existing
`DUET_CONT` wire intact — it is what makes the iMID talk at all.


# What the Metra HDCC does — **the minimum viable head unit**

`iMid, HDCC - changing clock.csv` is the most useful capture for the bridge: the **stock HU was
unplugged** and a Metra **HDCC-01** drove the line instead. It is a shipping commercial product
doing exactly our job, so what it gets away with is a lower bound on what we must do.

In **67 seconds it sent 20 frames, of only three types**:

| Frame | Len | Cadence |
|---|---|---|
| `10 30 00 00 00 00 00 ff ff 00 …` | 17 | every ~4.99 s |
| `71 60 00 0b 00 00 ff ff 00 …` | 114 | ~200 ms after each `10 30` |
| `05 3a <state> <hh> <mm> <ap>` | 6 | only when the time changed |

And that is **all**. No `29 30` status, no `0b 32` disc indicator, no `03 3b`, no `op 0x50` text
(it has no metadata to show). The iMID powered up, displayed a clock, and ran its menus.

Three conclusions, all of which matter:

1. **The "HU present" signal is just `10 30` + `71 60`, every ~5 s.** Two fixed frames, zero
   variable content. The stock HU's 5-frame group is a superset. Our encoder already emits both
   byte-for-byte — same payloads, same checksums (`0x33` and `0xf6`).
2. **Beacon framing is loose.** The stock HU packs its group into ~40 ms; the HDCC spaces its
   two frames **200 ms** apart and the iMID is content. So timing within the group is not
   something to replicate carefully.
3. **The iMID's poll does NOT have to be answered.** ⚠ *This corrects "the bridge MUST reply
   `0x06`" recorded earlier in this document.* The HDCC sent **zero** `0x06` bytes while the
   iMID polled **414 times** over 41 s — and the iMID still worked. The iMID does ACK what it
   receives (21 ACKs for 20 frames). With the stock HU the iMID polls 5 times and stops, so
   answering only ends the polling. Replying is still worth doing — it is one byte, and it keeps
   a capture readable — but it is **not a gate**.

### Why the clock jumped 10:48 → 2:31 AM

The iMID showed `10:48` on ACC, then jumped to `2:31 AM` on the first "up" press of its own
clock menu. `10:48` was the iMID's own value, with nothing authoritative on the line yet — the
HDCC's first `op 0x3a` of the session only went out at t=41.8, by which point the user had
already pressed up. From then on the display tracked the HDCC's `op 0x3a` exactly
(`f2`→2:31, `f4`→4:31, then 4:32).

Also note the iMID sent **nothing but polls** in its own direction — 415 frames, all `op 0xd4`.
So the steering-wheel clock adjustment does **not** travel over DUET; the HDCC learned about it
some other way (it is wired to the car's other buses) and reported the result back as `op 0x3a`.

### The iMID's poll frame
```
0d d4 07 00 04 30 c3 10 <state> 00 00 00 00 00
                         ^8
```
Byte 8 is `0x00` at power-up and `0x05` once the iMID is running its own menus (`0x03` for one
frame at the very start). Undecoded beyond that. Cadence is **bursts**: ~3 polls 30 ms apart,
then a ~240 ms pause, repeating for as long as nothing transmits.

## How the iMID knows the source (CD vs AM vs FM) — **SOLVED**

**There is no mode byte. The source is carried by *which opcode family the HU speaks*.** The
`iMid, cd, fm, clock.csv` capture switches CD → AM → FM with a probe on the line, and the two
sources use entirely different, non-overlapping frame sets:

| | **disc** | **tuner (AM/FM)** | **USB / iPod** |
|---|---|---|---|
| status frame | `op 0x30`, len **42**, `29 30 **03**` | `op 0x30`, len **35**, `22 30 **01**` | `op 0x30`, len **32**, `1f 30 **06**` |
| text frame | `op 0x50` sub-type `0x03` — title/album/artist | `op 0x51` — the six preset labels | `op 0x50` sub-type `0x06` — title/album/artist |
| field types | `41` / `40` / `42` | — | `50` / `51` / `52` |
| text encoding | Latin-1 (marker `04`) | Latin-1 | **UTF-16BE** (marker `02`) |
| extra | — | `op 0xdf` — the tuned frequency | — |

**Byte 2 of `op 0x30` is the source selector.** The full observed map:

| byte 2 | source | status len | manifest | text types | encoding |
|---|---|---|---|---|---|
| `0x00` | off / none | 17 | — | — | — |
| `0x01` | tuner (AM/FM) | 35 | — | presets via `op 0x51` | Latin-1 |
| `0x03` | **CD** | 42 | `41 40 42` | `41`/`40`/`42` | Latin-1 (`04`) |
| `0x03` | **USB mass storage** | 42 | `46 45 47` | `46`/`45`/`47` | never seen populated |
| `0x06` | **iPod** | 32 | `50 51 52` | `50`/`51`/`52` | **UTF-16BE** (`02`) |
| `0x09` | **Bluetooth** | 44 | at 37–39 | `60`/`61`/`62`/`63` | Latin-1 (`04`), also `09` |
| `0x12` | **setup menu** — not an audio source | 8 | — | — | — |

Note `0x03` is **not** "disc" — it covers a CD *and* a USB mass-storage volume, told apart by the
manifest and by the `op 0x32` beacon (`0x40` only for a real disc). On the head unit all of
`USB` / `Bluetooth` / `iPod` are reached with the same **AUX** button, and there is a single
physical USB port.

**`46 45 47` is the USB mass-storage source — SETTLED 2026-11-19 by `iPhone vs USB.csv`.**

This went through two wrong labels first. It was called "USB mass storage" on the strength of a
capture's narration (no evidence), then retracted to "a no-media state" when the frames turned out
to be entirely blank. The deciding capture swaps the device on the single USB port — iPhone →
thumb drive → iPhone → thumb drive — **without touching the mode button**:

```
 0.327  src=0x06  manifest 50 51 52   iPhone        elapsed 1:20 … 1:26
 6.659  src=0x03  manifest 46 45 47   thumb drive   track --, elapsed --
32.196  src=0x06  manifest 50 51 52   iPhone        elapsed 1:27, 'Never Get Better'
37.791  src=0x03  manifest 46 45 47   thumb drive
```

Two results:

1. **The head unit re-selects the source by itself when the device changes.** No user input moved
   it. So `USB` and `iPod` are not two menu entries the user picks between — they are what the HU
   reports for whichever device is on the port, which is exactly the behaviour the user described
   (with an iPhone attached, the AUX cycle shows iPhone + Bluetooth and no USB entry).
2. **`46 45 47` belongs to the thumb drive**, appearing only and exactly while it is plugged in.

The drive read **"Unsupported"** on the head unit, so the USB source has *still* never been
observed carrying text — it sends its three `op 0x50` frames (types `46`/`45`/`47`) and they are
empty. The mapping to Title/Album/Artist is **inferred by position**: both other families list
their manifest in Title, Album, Artist order. A drive the HU can actually read would confirm it
and reveal the encoding marker USB uses.

Incidental but useful: the iPod source **keeps its playback position across the swap** — elapsed
reads 1:26 as the iPhone is pulled and 1:27 when it returns, roughly 25 s later. The HU is not
restarting the track.

The original disc/tuner pair comes with a
different payload length and layout, so the iMID dispatches on it. The moment the user pressed
AM/FM, the HU stopped sending `29 30 03` and `op 0x50` text entirely and started sending
`22 30 01`, `op 0x51` and `op 0xdf`. Nothing gradual, no shared mode field.

This closes the question the old version of this section left open, and it corrects both of the
hypotheses it floated:

- **`op 0x32` byte 2 is not a source enum.** It is `0x40` only while a disc is the source and
  `0x30` for everything else — radio off, AM *and* FM all send `0x30`. So it is a **disc
  indicator**, and the predicted `0x10`/`0x20`/`0x50`/`0x60` values for other sources do not
  exist. (It was never going to be an enum: a 2-value field across 3 observed sources.)
- **The "advertised field list" hypothesis is also wrong**, at least as the mechanism. Status
  bytes 35–37 stay `41 40 42` and the tuner frame has no equivalent field at all — it has its
  own fixed layout instead. The iMID is not rendering from a field list; it has one renderer
  per source family.
  *Updated 2026-11-19 — and then corrected the same day.* The manifest is **real, and it does
  vary.** The first revision of this note claimed it "only ever restates that family's own fixed
  numbering, and never varied in any capture." That was wrong, and the
  `… switching songs.csv` capture falsifies it directly: **within source `0x03`**, a CD
  advertises `41 40 42` and a USB mass-storage volume advertises `46 45 47`, with matching text
  frame types. So the manifest is what distinguishes the two media that share a source byte, and
  it is a plausible render list rather than decoration. What remains true is that it does not
  select the *renderer* — the source byte and frame length do that.

### The source map — byte 2 of `op 0x30`, swept on the car 2026-11-22

Driving the status frame with byte 2 stepped through `0x00`–`0x0F` and watching the iMID:

| byte | source shown | our `op 0x50` text renders? |
|---|---|---|
| `0x01` | FM (tuner) | n/a — tuner uses `op 0x51` |
| `0x02` | XM1 | untested |
| **`0x03`** | **Disc** | ✅ **yes — title, album, artist** |
| **`0x04`** | **iPod** | ❌ icon correct, **no text** |
| `0x05` | AUX "Extension" | ❌ |
| `0x06` | AUX "Extension" | ❌ |
| `0x07` | AUX "Auxiliary Input" | ❌ |
| `0x08` | AUX "Extension" | ❌ |
| `0x0b` | "in call" | ❌ |

The sweep also showed BT "Pairing", a TV-like mode and Pandora at values not yet pinned down
individually.

**Only Disc renders our text.** That is the same pattern as the tuner: each source family has
its own text frame — disc uses `op 0x50` sub-type `0x03`, the tuner `op 0x51` — so **iPod
almost certainly has a third text opcode we have never captured.**

#### Getting the iPod icon instead of the CD icon

Worth doing if the CD icon bothers you: iPod is the natural fit for CarPlay audio, and `0x04`
already produces the right icon. What is missing is only its text frame. **One capture of the
stock head unit playing a USB stick or an iPod** — same rig as every other capture here — would
reveal it, exactly as `great-duet-capture.csv` revealed the disc frames. Until then, Disc is the
only source that displays text.

### What this means for masquerading as CD — **the recipe is unchanged, and now confirmed**

The practical conclusion survives intact, and is now proven rather than hedged: **to look like a
CD, speak the disc family.** That is exactly what the encoder already emits.

1. `29 30 03 …` status (byte 2 = `0x03`) — this is the part that selects the CD renderer,
2. the three `op 0x50` text frames with types `0x41`/`0x40`/`0x42`,
3. `0b 32 40 …` in the beacon group, so the disc indicator agrees with the rest.

There is nothing else in the capture that distinguishes the CD source, and no tuner-only field
that has to be suppressed — simply never sending `op 0x51`/`op 0xdf` is sufficient.

# iPod source (`0x06`) — **DECODED 2026-11-19**

The head unit's own UI calls this mode **iPod**, not USB — it is what an iPhone on the
cable gets. A plain flash drive instead lands on source `0x03` with the `46 45 47`
manifest (see the source map above).

Captures: `iMid, stock HU, USB music.csv` (86 frames, 86 checksum-OK) and
`iMid, stock HU, USB music, switching songs.csv` (86 frames, 86 checksum-OK). Stock HU, iPhone
connected over USB, with a narrated crib. The first capture also **switches USB → CD partway
through**, so both families appear on the same wire in one recording — that is what makes the
comparison airtight rather than inferred across captures.

## Text is UTF-16 big-endian — **Verified, and confirmed on the panel**

This is the headline. The disc family's Latin-1 is *not* how this link carries text in general;
it is one of (at least) two encodings, selected by the marker byte.

```
46 50 06 01 00 52 02   00 47 00 69 00 6f 00 6c 00 ec 00 20 00 26 00 20 00 41 00 73 00 73 00 69 00 61
                   ^^  G     i     o     l     ì     ␠     &     ␠     A     s     s     i     a
                   marker 0x02 = UTF-16BE
```
`Giolì & Assia` → `ì` is `00 ec` (U+00EC). And from the sibling capture:
```
46 50 06 01 00 50 02   00 44 00 4e 00 41 00 20 22 1e
                       D     N     A     ␠     ∞
```
`DNA ∞` → `22 1e` is **U+221E INFINITY**, which has no Latin-1 representation at all. That rules
out "Latin-1 with an odd pad" and any single-byte codepage: the field is genuine UTF-16BE.

**The iMID renders it correctly.** Confirmed visually on the car 2026-11-19: `∞` appears next to
`DNA`, and `Giolì` shows with its accent exactly as on the phone. So UTF-16BE is a real capability
of the panel, not just something the head unit happens to transmit.

**Cyrillic works too — settled 2026-11-19** with `Russian songs.csv` (151 frames, 151 checksum-OK),
and the user confirms the iMID displayed it the same way the iPhone does:

| field | text | note |
|---|---|---|
| Title | `Фантастика` | `04 24 04 30 04 3d …` — Russian, `и` = U+0438 |
| Artist | `Ева Польна` | |
| Title | `Зоряний пісок` | **Ukrainian** — `пісок` carries **U+0456**, the Byelorussian-Ukrainian `і`, not U+0438 |
| Artist | `Remy Lights` | |

So the panel font covers Latin-1 accents, U+221E, and the Cyrillic block including
Ukrainian-specific letters. No transliteration or substitution is happening anywhere on the path.

Practical limit: 64 payload bytes = **32 characters** in this family, against 64 in the disc
family — and this is **observed, not just arithmetic**. In the same capture the album
`Je Te Laisserai Des Mots - Single` arrived as `Je Te Laisserai Des Mots - Singl`: cut at exactly
32 characters. Budget for it when emulating iPod; long album/title strings will lose their tails.

## iPod status frame — `op 0x30`, len 32, `1f 30 06`

```
1f 30 06 00 01 00 00 02  ff f2 58  ff 22 52  ff f2 41  00 00 ff ff ff 08 00  50 51 52  00 00 00 1e 74
 0  1  2  3  4  5  6  7   8  9 10  11 12 13  14 15 16                        24 25 26
```
- **bytes 14–16 — elapsed time**, packed BCD, `0xF` = blank digit. **Verified**: it increments
  by exactly 1 per second (14 increments across 14.4 s) and **resets to `00` at the moment the
  user pressed next**, which is also when the title frames change. `ff f2 41` → 2:41.
- **bytes 24–26 — the field-type manifest** `50 51 52`, the USB family's own Title/Album/Artist
  numbering. Parallel to `41 40 42` at bytes 35–37 of the disc status.
- **bytes 8–10 and 11–13 — two more 6-nibble BCD fields. UNDECODED.** They change on track
  change and look like durations (`ff 22 53` → 22:53, `ff f2 58` → 2:58), but the narration did
  not record track lengths, and the two values move inconsistently with a simple
  duration/remaining reading. Do not rely on them; they are printed raw by the decoder.
- byte 31 drifts slowly (`f0 f1 f2 …`, `74 75 76 …`) — **undecoded**.

The idle beacon `op 0x32` byte 2 is `0x30` here, consistent with the existing rule: `0x40` only
for a disc, `0x30` for everything else.

## Timeline of the capture, against the narration

| t (s) | wire | narration |
|---|---|---|
| 9.6 | source → `06`, fields `50 51 52` | HU powers up into USB mode |
| 11.3 | TITLE `New Recording 67`, Album/Artist marker `0x13` | last-played item was a voice memo |
| 16.5–17.2 | `I'll Be Fine` / `Fire Hell and Holy Water` / `Giolì & Assia`, elapsed 2:41 | music playing, resumed mid-track |
| 26.4–27.1 | clear, then `Dreaming` / `The Films Collection` / `DJ Dado`, elapsed resets to 0:00 | pressed next |
| 41.9 | source → `03`, len 42, fields `41 40 42`, **Latin-1** | switched to CD |
| 42.2 | `Call of the Towers` / `Songs of Power` / `Imperial Age` | |

Field order differs between families: the disc sends Title, Album, Artist; USB sends
Title, **Artist, Album**. Both are preceded by a three-frame clear.

## What this changes for the bridge — **iPod is the mode to emulate**

The bridge currently speaks the **disc** family, which is still the right default: it is the
best-attested path and the iMID's CD renderer is known-good.

But a CarPlay source is conceptually a USB source, and the USB family buys **UTF-16BE**, i.e.
correct rendering of accented and non-Latin track metadata — which Latin-1 simply cannot carry.
If international metadata matters, speaking the `0x06` family is now a documented option:
`1f 30 06 …` status + `op 0x50` sub-type `0x06` with types `50`/`51`/`52` and marker `0x02`.

**Resolved 2026-11-19:** the panel renders `ì` and `∞` correctly, so UTF-16BE is a genuine
advantage and not just a wire format. The remaining font question is **Cyrillic**, which no
capture covers yet.

Everything needed to masquerade as iPod is now documented:
1. `1f 30 06 …` status (byte 2 = `0x06`), manifest `50 51 52` at bytes 24–26, elapsed at 14–16,
2. three `op 0x50` frames, sub-type `0x06`, types `0x50`/`0x51`/`0x52`, marker `0x02` + UTF-16BE,
3. `0b 32 30 …` in the beacon group (`0x30`, i.e. *not* disc).

Field order on a track change is Title, **Artist, Album** — the disc family sends Title, Album,
Artist — each preceded by a three-frame clear.


# Bluetooth source (`0x09`) — **partially decoded 2026-11-19**

From `… switching songs.csv`, where the AUX button walked USB → Bluetooth → iPod. Bluetooth was
selected with **nothing playing**, so every text field came through empty — the *structure* is
established, the content is not.

- status: `op 0x30`, len **44**, `2b 30 09 …`; the field manifest sits at bytes **37–39** and was
  seen as `0f 00 00` and then `00 60 00`.
- text: `op 0x50` sub-type `0x09`, and uniquely a **four**-field family — types `0x60`, `0x61`,
  `0x62`, `0x63` (every other source uses three). Which is Title/Album/Artist, and what the
  fourth carries, is **unknown**; the decoder labels them `BT_F0..BT_F3` rather than guess.
- markers seen: `0x04` (Latin-1) on `61`/`62`/`63`, `0x00` (clear), and **`0x09`** on type `0x60`
  — a marker value not seen anywhere else. **Undecoded.**

A capture with audio actually playing over Bluetooth would settle all three open points at once.

# iPod / USB frames — **decoded and driven on the car, 2026-11-22**

A second now-playing family. Same `op 0x50`, but **sub-type `0x06`**, field codes
`0x50`/`0x51`/`0x52`, text tag `0x02`, and the text is **UTF-16BE** — 32 characters per field
instead of the disc family's 64, bought in exchange for accented and non-Latin rendering
(Cyrillic confirmed on screen).

**This is the better masquerade for CarPlay**: the iMID shows an **iPod icon** rather than a CD,
and it works with **nothing plugged into the iMID's own USB port** — which retires the "sharp
open risk" recorded in [../docs/01-duet-imid-bridge.md](../docs/01-duet-imid-bridge.md).

## `op 0x50` sub-type `0x06` — iPod text
```
46 50 06 01 00 <field> <tag> <UTF-16BE text> <00 pad>        71-byte payload
                 ^5      ^6   ^7
```
`field` `0x50` title / `0x51` album / `0x52` artist. `tag` `0x02` = text follows, absent = clear
that field. Send the three clears, then the three populated frames.

## `op 0x30` len 32 — iPod status
```
1f 30 06 00 01 00 00 02 ff <trk> ff <total> ff <elapsed> 00 00 ff ff ff 08 00 50 51 52 00 00 00 <f> <pct>
    ^1 ^2                ^7   ^9-10    ^12-13   ^15-16                      ^25-27           ^30  ^31
```
Every field below was established by driving that byte on the car and watching the display:

| byte | meaning |
|---|---|
| 2 | `0x06` = iPod/USB source |
| **7** | `0x02` = content valid. At `0x00` the iMID **blanks title, album, artist and the count** and shows only the icon — exactly what the head unit sends the moment the device is unplugged |
| 9–10 | current track number, packed BCD, `0xF` blanks leading digits |
| 12–13 | total track count, same encoding |
| 15–16 | elapsed time, 4 BCD digits `mmss`. **No numeric time is displayed in this mode** — the progress bar replaces it — but the head unit sends it anyway |
| 24–26 | `50 51 52`, the field codes this source offers (counted from the length byte = 0, as in the template above; an earlier version of this row said 25–27) |
| **30** | bit `0x40` shows the "*n* of *m*" count. Clear, and the iMID shows "Push SELECT for Song List" instead. The captured template has `0x1e`, i.e. the count hidden |
| **31** | progress bar, **BCD percent, 1–99** |
| **17** | **play-mode icons** (bench bit sweep 2026-12-25, set one bit at a time): `0x01` = **repeat one** (repeat icon with "1"), `0x10` = **shuffle**, `0x20` = **shuffle albums** (shuffle + disc icon). Bits `0x02`/`0x04`/`0x08`/`0x40`/`0x80` draw nothing, alone (sweep) or combined (2026-12-27 bench sweep of `03 05 09 11 21 41 81 06 0a 12 22 42 82 0c 30 ff`: the three icons follow bits `0x01`, `0x10`, `0x20` independently (`0x30`, both shuffle bits, was not reported), and no value drew a repeat-all icon). So no repeat-all icon was found; the bridge shows repeat-all as no icon. **Icon only:** with a real iPhone on the iMID's own USB (2026-12-27), `0x10` drew the shuffle icon but did not change the phone's shuffle mode, which the iMID controls itself |
| 3 | any of bits `0x04`–`0x80` switches the screen to **"Extension" with the AUX icon** (sweep steps 50–55). `0x01`/`0x02`: nothing reported. So this byte is another source/mode selector |
| 27 | bit `0x40` **clears the album line** (step 14). Nothing reported for its other seven bits |
| 28 | the stock head unit sends `0x81` (capture 1) or `0x80` (capture 2) in ONE status frame at each track change, `0x00` otherwise. Held at `0x81` for 10 s on the bench (2026-12-27, real iPhone on the iMID's USB): no visible change |
| 4 | base `0x01`. Going straight to step 56 (`0x00`) keeps all three text fields, so bit `0x01` does **not** blank the text. In the first pass, the fields were empty from step 56 on because the screen had just come back from the "Extension"/AUX screen of steps 50–55. INFERRED: a source change drops the text, and the sweep sends text only at start-up. Steps 57–79 still need a pass with the text resent (`t`) |
| 5 | bit `0x10` shows **"Loading..."** with the iPod icon (step 68): the "device is loading" state |
| 6 | bit `0x80` shows the **volume indicator at 0**, a speaker icon with "—" (step 79). Reads as a mute or volume display. Whether other values of this byte draw a level is untested |

Bit-sweep reading (2026-12-26, owner, bench, `duet_srcsweep.py --bits -i`): steps 1–127 flip one bit each of bytes 30, 27, 28, 29, 17, 18, 3, 4, 5, 6 and the `0xff` fillers 19, 20, 21, 8, 11, 14. Nothing was reported for any bit not listed in this table. Results from step 56 on were judged with the text already blank (see byte 4), so 68 and 79 were seen on an empty screen.

⚠ **Two traps in byte 31**, both found on the car:
- **It is BCD, not a 0–255 scale.** Feeding it binary makes the bar run to the end and jump
  backwards as the nibbles roll past 9.
- **`0x00` draws a FULL bar**, not an empty one — the iMID reads it as "position unknown".
  Values 1, 10, 50, 90 and 99 were each held for several seconds and all render correctly.
  A track genuinely at the start must send **1**, not 0. `0x00` is therefore useful as an
  explicit "no progress information" signal, and the bridge uses it that way — see the display
  policy in [../bridge/README.md](../bridge/README.md).

# Tuner frames

Not needed by the bridge, but documented because they are what *proved* the disc family is the
right thing to copy. Both are checksum-verified by builders in the reference encoder.

## `op 0xdf` — tuned frequency — **Verified**
```
0a df 01 00 01 <--- kHz, 24-bit big-endian --->  ff ff ff
 ^0                 ^5   ^6   ^7
```
- AM 530 kHz → `00 02 12` (= 530). FM 103.5 MHz → `01 94 4c` (= 103500). Both exact.
- `00 00 00` is sent at band transitions (blank); `ff ff ff` appears while seeking (no lock).
- Byte 5 doubles as a band indicator only incidentally — it is just the high byte of the kHz
  value, which is `00` for every AM frequency and `01` for every FM one.

## `op 0x51` — preset labels — **Verified**
```
71 51 01 00 00  [ 01 <16 bytes ASCII, NUL-padded> ] x6  00 00 00 00 00 00 00
 ^0                ^5                                    ^107
```
Six 17-byte records, 114-byte payload. The capture reads them straight out:
AM `" 530" " 600" "1060" "1400" "1620" "1620"`, FM `"103.5" "102.7" "104.7" "102.1" "104.5"
"107.9"` — the car's actual presets. A record of `"0"` in all six slots is sent once at the
band switch, before the real list.

## `22 30 01` — tuner status — **mostly decoded**
```
22 30 01 <b3> 00 <b5> 00 <b7> <b8> <-- freq BCD --> ff <tag> <8 bytes ASCII> 00 <sig> …
 ^0     ^2                              ^9 ^10 ^11      ^13   ^14..21            ^23
```
- **bytes 9–11 = the tuned frequency as four packed BCD digits, `0xF` = blank.** **Verified.**
  `ff 53 0f` → `_530_` (AM 530), `f1 03 5f` → `_1035_` (FM 103.5). At the end of the capture it
  steps `_1037_` → `_1039_` as the HU sought upward, which confirms **103.9 did come on** after
  the recording stopped.
- **bytes 14–21 = 8 characters of display text**, space-padded, alternating between the station
  name and the frequency: `"KTU -   "`, `"KTU     "`, `"103.5   "`. Byte 13 tags which
  (`0x02`/`0x03`); `0x00` with an empty text field means "nothing to show yet".
- byte 23 climbs `0x4e` → `0x4f` → `0x50` as the tuner locked during the seek. Reads as signal
  strength. **Inferred.**
- byte 3 = `05` on AM, `00` on FM; byte 5 = `00` on AM, `0x22` on FM. Band/mode flags,
  undecoded.

## ✅ Confirmed working on the car — 2026-11-22

Now-playing text was driven onto a 2012-14 iMID from a laptop through a USB-TTL adapter, with
the head unit's `DUET_TX` conductor unplugged. The iMID rendered the title, album and artist,
and ACKed every frame (84 ACKs, one per frame). Three things had to be right, and each one had
been wrong at some point in this document:

1. **8E1, not 8N1.** An 8N1 transmitter's bytes are structurally invalid; the iMID discards
   them in silence. See the physical-layer section.
2. **Drive `DUET_TX` (iMID A29 / radio B5), listen on `DUET_RX` (A13 / B4).** The labels are
   the head unit's point of view. See the naming section.
3. **Never send the idle beacon while a source is playing.** They are mutually exclusive, and
   sending both makes the display flip to the clock and back once per beacon. While playing,
   the ~1 s status frame *is* the presence signal.

And one more, which is what separates "ACKed" from "displayed":

4. **Text alone is ACKed but not shown.** The iMID only takes now-playing text that arrives
   inside a track-change sequence: a status frame with the **change-pending bit** (byte 39
   bit 7) set, and the frames around the boundary carrying **byte 34 = `0x0f`**. Send the
   three clears, then the three populated frames, as the head unit does. Without the flags the
   iMID shows the elapsed time and nothing else. `send_track()` in
   [../tools/duet/duet_send.py](../tools/duet/duet_send.py) reproduces the exact sequence.

## ✅ The bridge CAN own the clock — tested 2026-11-22

**Sending `op 0x3a` sets the iMID's clock.** Verified on the car: a deliberately wrong time of
**7:11 AM**, sent in every keep-alive cycle, changed the iMID's display to 7:11. So the bridge
owns the clock simply by advertising it, exactly as the stock head unit does.

**Confirmed again 2026-11-25 with arbitrary times.** `duet_send.py --clock HH:MM` takes any
24-hour time, converts it to the 12-hour + meridiem form the message wants, and sends it in
place of the local time. Driving the display to times it was not already showing is what makes
the write observable at all — matching the real clock proves nothing. The encoder was checked
against a capture first: 3:47 AM builds `05 3a 01 f3 47 05`, against the captured
`05 3a 01 f3 34 05` for 3:34 AM.

⚠ **This reverses an earlier conclusion in this file** that the clock was not controllable from
DUET. That test was run with the stock radio *completely* unplugged, which independently breaks
rendering (see below) — the frames were ACKed and ignored, and the negative result was an
artifact of the test rig, not a property of the protocol.

### The iMID's own clock menu stays frozen, and we cannot change that

Tested in the working configuration: **frozen with the time message, frozen without it, and
frozen across an ACC cycle with no time message.** So neither of the two levers this document
spent a long time weighing — the time message, or ACKing — unlocks it.

Whatever the Metra HDCC does to leave that menu editable, it is not something we can reproduce
over DUET, and it is **unexplained**. It also no longer matters: a frozen menu is precisely how
the car behaves with its stock radio, and the bridge sets the time itself.

**Design consequence: the bridge needs a time source** — the car's clock off B_CAN, or a small
RTC. It cannot delegate to the iMID.

## ⚠ What else the iMID needs before it will render — narrowed, 2026-11-22

With the stock radio **fully unplugged** (and `DUET_CONT` jumpered from harness `A24`), the
iMID **acknowledges every frame and displays nothing** — 485 ACKs, no text. Reconnecting part
of the radio brings rendering back immediately.

**The minimal set that works**, established by reconnecting one plug at a time:

| Connector | Connected? |
|---|---|
| **Audio Unit Connector A (24P)** — power: `A1` GND, `A3` +B, `A24` ACC | **yes** |
| **Connector B (20P)** | **only `B14` `DUET_CONT` and `B15` `SH_DUET`** — no other pin |
| Connector C (14P) | no |
| Connector D (3P) | no |
| Connector E (8P) | no |

### What this rules out

- **GA-Net is not involved.** The suspicion that the iMID must be told over GA-Net that
  something is playing before it will enter now-playing mode is **disproven** — Connector C
  was never reconnected.
- **B_CAN is not involved.** `B3`/`B13` were never reconnected either, in this or any
  successful run.
- Connectors **D** and **E** play no part.

### The likely answer, and the test that settles it

With only Connector A attached, **the radio cannot communicate on any bus** — no DUET, no
B_CAN, no GA-Net. So it is almost certainly not *doing* anything. What Connector A gives it is
**power**, and the only thing a powered radio then contributes is **driving `DUET_CONT` at
`B14`**.

Which makes the simplest explanation: **`DUET_CONT` alone is the requirement, and the earlier
`A24` → `B14` jumper was not actually delivering it.** That jumper's voltage at `B14` was never
measured.

**Test:** remove the radio entirely, fit the `A24` → `B14` jumper, and **measure `B14`**. If it
reads ~0 V the jumper was faulty and this whole question collapses to "energise `DUET_CONT`" —
which the bridge already plans to do. If it reads ~12 V and rendering still fails, then
Connector A supplies something real and `A12` (`SCTY_RADIO_SW`, the anti-theft interlock) and
`A21` (`SWD+B`, amp remote-enable) are the candidates.

**Until that is settled, the permanent install should assume `DUET_CONT` must be driven the way
the radio drives it**, not merely tied to ACC.

## What a track change looks like on the wire — **Measured 2026-12-04**

From `ipod track switches.csv` (3 changes) and `ipod track switches 2.csv` (2 changes): iPhone on
the iMID's **own USB port**, stock head unit, B_CAN disconnected. Both decode at **100% checksum,
0 bad parity, 0 bad stop bits** — 56 and 47 frames.

The head unit does **not** wait for metadata before touching the display. On every skip it:

1. sends an `op 0x30` status with the **track index already incremented** and **byte 28 = `0x81`**
   — the "changing" flag. Byte 28 is `0x00` in all 70 other status messages across both captures;
2. ~23 ms later sends all three text fields **blank** — `46 50 06 01 00 <50|51|52> 02 00` then
   zeros. These are real messages with the field tag present and empty text, not omissions;
3. **~3.3 s later** sends the real title, album and artist.

Measured gap from blanking to real text, five for five:

```
3.36 s   3.44 s   3.25 s   3.42 s   3.33 s
```

**The track index is provisional.** In `ipod track switches.csv` it stepped 14 → 15 at the instant
of the skip, then **corrected to 1** when the metadata landed 3.3 s later (that track was "Acid
Chase", track 1 of a single). The head unit increments its own counter optimistically, blanks the
text, and reconciles when the answer arrives — the behaviour of something that **issued** the skip
and is waiting, rather than something that was told a track had changed.

Why blank at all: the iMID has **no invalidation logic**. No timeout, no staleness, no concept of
expiry. It renders the last string it was handed, indefinitely. Without an explicit clear, the
previous song's title would sit over the new song's audio for those 3.3 s — and forever, if the
phone never answered.

**The bridge should copy this**: set the changing flag, blank all three fields, then fill. Writing
the new title directly leaves the old song on screen for a beat on every skip.

> **Corrected by the 2026-12-25 bench test below.** The explicit blank messages are **not
> needed**. The boundary status message alone clears all three fields.

## Fast-skip sequences on the desk bench — **Measured 2026-12-25**

**Setup.** The iMID was powered alone on a bench supply:
- `+B_BACK_UP` (A16) and `DUET_CONT` (A30) to +12 V; `GND` to the supply's minus.
- FT232R TX to `DUET_TX` (A29) and RX to `DUET_RX` (A13).
- **No B_CAN, no GA-Net, no head unit.** The clock, the iPod status bar ("iPod: 1 of 1") and track
  text all rendered.

**Reaching the music screen on the bench.** Touch a **330 Ω** resistor briefly between `TFT_INFO`
(A7) and `REMOTE_SW_GND` (A23). This does the job of the steering-wheel DISPLAY button. `TFT_INFO`
idles at 3 V. 1 kΩ and 2 kΩ do nothing. The other buttons on that switch line have not been mapped.

**Method.** `duet_send.py` ran with `--seq` switched at runtime (`:seq NAME`). Each burst was five
tracks sent back to back. The owner filmed the screen with a phone, so the timings carry about one
video frame of error.

| `--seq` | messages per track | time per track | screen blank → new title | every title shown |
|---|---|---|---|---|
| `full` (stock HU, 480 ms pause) | 10 | ≈1.0 s | — | yes, "no lag" |
| `nopause` | 10 | 0.87 s | 0.56–0.63 s | yes |
| `short` | 8 | 0.38–0.41 s | 0.20–0.28 s | yes |
| `minimal` (boundary status + text) | 4 | 0.17–0.21 s | **0.03–0.07 s** | yes |

**Findings, all MEASURED:**
- **The iMID adds no visible lag.** Each field appears when its message arrives, in the order
  sent: title, then album, then artist. The gaps match the transmit time, about 45 ms per 71-byte
  text message at 19,200 8E1, plus the pauses. The iMID never fell behind, and it never mixed two
  tracks on screen.
- **The screen clears on the boundary status message.** That is the first message of a track
  change, and the clearing happens before any blank text message is sent. In the `minimal` run,
  "Min 3" was sent with an empty album and artist. It showed its title alone, with nothing left
  over from "Min 2". So the iMID does have invalidation, triggered by the boundary status.
- **Fields fade in over about 60–80 ms.** In the `short` burst the artist never appeared on the
  first three tracks. The next track's clear arrived during the fade, so this is cosmetic.
- **The first track after the sender starts usually renders.** "Warmup", sent straight after a
  restart, displayed. The one first track that failed, earlier that day, is unexplained.

**Bridge consequence.** On a skip, send the boundary status first and the title as soon as it is
known, then album and artist whenever they arrive. The explicit blanks and the 480 ms pause can
be dropped.
- **The blank holds, and the fields fill one at a time (MEASURED, same session).** Using `minimal`
  at `:speed 0.002`, the boundary status was followed by 2.5 s of nothing, then the title, then
  2.5 s later the album, then 2.5 s later the artist. The screen stayed blank for the whole first
  wait, and no old text came back. Each field then appeared under the one before it without the
  screen blinking or redrawing. So the bridge can send each field as soon as the phone reports it.
- **OPEN:** whether this holds on the car. It is one bench session on one iMID.

**Host quirk (macOS + FT232R).** After the serial port is closed it often cannot be reopened.
`tcsetattr` fails with `EINVAL` until the USB adapter is replugged. Keep one sender running and
feed it lines, for example `tail -f cmds.txt | python3 -u duet_send.py ...`. The `:seq` and
`:speed` prompt commands exist for this.

### No artwork anywhere in it

Both captures were walked byte by byte with every byte marked for frame membership. **Zero bytes
fall outside a known message** in either file. Largest payload 71 bytes; 68.8 and 72.5 B/s
sustained, about 4% of what 19,200 baud allows. So artwork is not on DUET — and not in some
unparsed format on DUET either, which is the loophole the earlier CD-traffic argument left open.

## Undecoded frames
Seen on the same wire, checksums all clean, payloads stable across captures:

| Header | Len | Payload | Notes |
|---|---|---|---|
| `10 30` | 17 | `10 30 00 00 00 00 00 ff ff 00 …` | byte 15 goes `00`→`80` once at a source change |
| `0b 32 30` / `0b 32 40` | 12 | `0b 32 <30\|40> 00 00 00 00 00 00 36 00 00` | byte 2 = **disc indicator**: `0x40` disc, `0x30` everything else (off, AM, FM). Not a source enum — see above. byte 9 = `36` constant in all captures (so *not* a clock field) |
| `03 3b` | 4 | `03 3b 00 00` | always identical |
| `71 60` | 114 | `71 60 00 0b 00 00 ff ff 00 …` | all-zero body; a table/capability block? |
| `07 30 12` | 8 | `07 30 12 00 00 00 00 00` | once, at the start of the clock flow |
| `14 50 12` | 21 | `14 50 12 00 00 00 00 02 00 00 00 04 00 ff 02 ff …` | setup-menu rendering; `op 0x50` sub-type `0x12` is the **menu** family, of which the clock (`byte 3 = 0x0a`) is one screen. `0d 50 12` (14 bytes) interleaves with it as the user scrolls |

None of these are needed to display now-playing text.

---

## Implementing it

The spec above is executable, and both implementations are checked against the captured bytes:

- [../tools/duet/duet_encode.py](../tools/duet/duet_encode.py) — reference encoder. Run it with
  no arguments for a self-test that rebuilds captured frames and asserts every byte, padding
  and checksum included (**39 checks, 0 failures**). One of them is a cross-capture check: the
  status template taken from `great-duet-capture.csv` rebuilds a frame from
  `iMid, cd, fm, clock.csv` byte for byte, which is good evidence the template is not
  overfitted to one recording.
- [../bridge/esp32-duet-tx/duet_tx.h](../bridge/esp32-duet-tx/duet_tx.h) — portable C99 frame
  builder, same vectors, for the MCU.
- [../bridge/esp32-duet-tx/esp32-duet-tx.ino](../bridge/esp32-duet-tx/esp32-duet-tx.ino) —
  flashable ESP32 sketch; `MODE_SERIAL` lets you type text and watch the iMID.

The reverse-engineering of the *transmit* side is finished. What is not finished is **where the
metadata comes from** — and it is not B_CAN during CarPlay. See
[../bridge/README.md](../bridge/README.md) before building.
