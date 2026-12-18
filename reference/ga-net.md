# GA-Net — what it is, what it can carry, and how to listen to it

Research note, 2026-11-27; protocol section 2026-12-05 from the datasheet; **first car capture
decoded 2026-12-17** (see "Measured on the car" below). Each claim says whether it is measured on
this car, read from a datasheet or firmware, or taken from community work on other Hondas.

GA-Net is the *other* bus on the iMID's connector, and on this car it is **where the now-playing
text has to be**, by elimination: B_CAN is measured empty of track text, and the display-audio
iMID connector carries only those two data buses. The first capture (stock radio, iPhone on the
iMID's USB) shows the now-playing text on GA-Net in plain UTF-16 — see "Measured on the car".

> **Doing the work?** The operational hand-off — turnkey in-car capture steps, the HU-firmware
> RE state, and the decision tree — is in [`../docs/notes/GA-Net-HANDOFF.txt`](../docs/notes/GA-Net-HANDOFF.txt).
> This file is the physical layer, the frame format and the prior art it builds on.
>
> Earlier revisions of this file said GA-Net was *not* the now-playing path, citing the DUET
> ablation in [`../docs/01-duet-imid-bridge.md`](../docs/01-duet-imid-bridge.md). That ablation
> stands where it was run: on the **stock screenless head unit**, with a **CD** playing, pulling
> `GA_BUS±` left the titles working. So it rules GA-Net out for a *head-unit-owned source on a
> head unit that has a DUET cable* — and that is all. It says nothing about the **display-audio**
> head unit now in the car, which has no DUET wire to carry text in the first place.
>
> Note that this is a **configuration** split, not a model year: DUET tracks whether the head
> unit has its own screen, not when the car was built. See the variant table in that same file.

## What it is

Honda's **GA-NET II**, carried on **NEC's IEBus** (Inter Equipment Bus): a two-wire
differential, multi-master, half-duplex bus. The silicon is a published part — the NEC/Renesas
µPD6708 — so the physical layer and framing are documented, not guessed.

Which of the µPD6708's three speed modes Honda uses was the big unknown; community write-ups said
mode 0 (~163 µs/bit). **The car says otherwise** — see the next section.

## Measured on the car

First good capture, 2026-12-17: stock screenless radio + stock iMID, iPhone in iPod mode on the
iMID's USB, the LM339 front end below on the FX2 analyzer at 2 MS/s, 73 s, four track changes.
`iebus_decode.py --stats` on it: **625 frames, every parity bit good, every message checksum
good.** (Capture file kept locally, not in the repo.)

**Timing (MEASURED).** Every bit is about **39 µs** (~25.6 kbit/s raw), i.e. the datasheet's
**mode 2** class of timing, not mode 0:

| | high (driven) | low (quiet) |
|---|---|---|
| bit 0 | ~33 µs | ~6 µs |
| bit 1 | ~20 µs | ~18 µs |
| start bit | **~170 µs** | ~20 µs |

The start bit is a long *driven* pulse, not a long quiet gap. Frames carried up to 31 data bytes
each, so no message seen needed splitting. In a broadcast the acknowledge slots are present on the
wire and read 1 (undriven), which settles the datasheet ambiguity noted under "The frame".

**GA-Net is faster than DUET**, not slower: ~25.6 kbit/s raw against DUET's 19,200 baud. An
earlier revision of this file argued the opposite from the mode-0 figures; that was wrong for this
car.

**Who is on the bus (MEASURED addresses; roles INFERRED).**

| Address | Role | Evidence |
|---|---|---|
| `0x100` | the radio, bus master | sends the boot broadcast; every other node talks to it |
| `0x132` | the iMID's USB/media side (inferred) | sends the track text to `0x100` |
| `0x18E` | the car's own Bluetooth/HandsFreeLink unit (inferred) | sends a stored phone name |
| `0x119` | unknown | registers at boot, then quiet |

At key-on the radio broadcasts `00 30` to `0x1FF`; `0x132` and `0x119` answer with records
starting `01` (`01 01 32 0a`, `01 01 19 5f`). That is exactly the enumeration the display-audio
head unit's firmware performs (honda-sasanqua-re
`docs/notes/SubCPU-DisplayTask-0x1d-which-wire.txt`, ENUMERATION).

**Now-playing text (MEASURED).** Class-`0x60` messages, control `F`, 25 bytes, sent `0x132 →
0x100`:

```
60 32 01 00 03 <field> 02 <chunk<<4 | n> <16 bytes UTF-16BE, 0xFFFF pad> <checksum>
```

| Field ID (byte 5) | Content |
|---|---|
| `B8` | title |
| `B9` | album |
| `BA` | artist |
| `BD` | genre |
| `BE` | composer |

Text is **UTF-16BE**, Cyrillic included (`Бит шатает голову` decoded intact). A field longer than
16 bytes continues in chunks 1, 2, …; it ends at the chunk holding the `0xFFFF` padding. The low
nibble of byte 7 is *not* a chunk count. On a track change the sender first sends every field
all-zero (a "clear"), then the new strings. A separate `60 32 01 00 03 a0 …` message once a
second carries the elapsed seconds in byte 8. The same field IDs appear in the display-audio head
unit's firmware, so this table very likely carries over to it (INFERRED).

**Checksum (MEASURED = firmware formula).** Last byte = `(0x8F, or 0x0F for a broadcast) + L +
sum(data[0..L-2]) + swap(master) + swap(slave)`, with `swap(a) = (a >> 4) + (a << 4)` on the
12-bit address, all mod 256. It reproduces every message in the capture;
`iebus_synth.py --selftest` checks it against captured values.

**The display-audio (CarPlay) head unit on the same bus (MEASURED, 2026-12-17, 17 s, iPod
source, CarPlay switched off; 154 frames, all parity- and checksum-clean):**

- It is also unit `0x100`, sends the same `00 30` broadcast, and acknowledges everyone. (An
  earlier capture where it NAKed `0x132` was taken on a flat battery with the unit rebooting.)
- The old iMID side announces itself exactly as it does to the stock radio: `0x132` → `01 01 32`
  (one logical device, `0x32`), `0x119` → `01 01 19`. `0x18E` joins later with `01 02 23 0f`
  (logical devices `0x23`, `0x0F`) — unsolicited, ~4.7 s after the broadcast — and the head unit
  still registers it and re-sends its setup messages to everyone. So a device can join late.
- The head unit then sends each device its page list (class `02`:
  `0d 00 01 02 04 0d 0f 12 22 23 24 45 34 07` — exactly the list in its firmware), group lists
  (classes `03`, `06`), class `04`, and class `40` with page `0x22` (iPod).
- **It sends no class-`0x60` text at all.** Its firmware sends now-playing text only to devices
  that announce a *display* logical ID (`0x01`, `0x11` … `0x61`; honda-sasanqua-re
  `docs/notes/SubCPU-DisplayTask-0x1d-which-wire.txt`, "WHO GETS TEXT"), and none of the old
  system's devices does. On the stock radio it is the other way round: the radio owns the
  display and `0x132` feeds it text.
- `0x119` sends a class-`0x60` message carrying an 8-character ASCII ID; with Honda's "power
  for XM receiver and HandsFreeLink" pin text, `0x119` is very likely the XM tuner (INFERRED).

Consequence: to get text out of this head unit, something on GA-Net has to announce a display
logical ID. The old iMID won't; a bridge would have to, which means transmitting on the bus.
The project did not take that route: the bridge reads now-playing from the iPhone over
Bluetooth instead (bridge/README.md, 2026-12-17), so GA-Net is not on the bridge's path.

PITFALL: three captures before this one showed only identical 340–620 µs pulses and no frames.
The cause was **one half-seated pin (BUS−) in the owner's adapter harness**, which smeared every
edge into a slow hump. Pulse widths that change when you move the comparator threshold mean the
wire, not the protocol, is the problem.

## What Honda says it is for

The pin descriptions are unusually explicit. On the 2013 audio-navigation unit's connector C,
`GA+B` and `GA_GND` are **"Power source for XM receiver and HandsFreeLink control unit"**, and
`GA_AUDIO_L/R ±` are a separate **analog** audio pair feeding sound *from* those units back into
the head unit.

So GA-Net is Honda's **accessory control bus** — satellite radio, Bluetooth phone, and the iMID
hanging off it as one more accessory — with every accessory's audio kept analog on its own
twisted pair. A bus that was not trusted to carry audio is not a bus designed to carry bulk data.

## Pins

| Unit | Bus − | Bus + | Shield | Notes |
|---|---|---|---|---|
| iMID, 32P connector A | `A11` GA_BUS− (PNK) | `A27` GA_BUS+ (BLU) | `A12` SH_GA_BUS | present on **every** iMID variant |
| 2013 audio-navigation unit, 14P connector C | `C11` GA_BUS− (PNK) | `C12` GA_BUS+ (BLU) | `C4` SH_GA_BUS | also `C5` GA_SYS_ON, `C6` GA+B, `C10` GA_GND |
| 2015-16 display-audio unit, 12P connector D | `D1` GA BUS− | `D7` GA BUS+ | `D2` SH GA BUS | also `D8` GA SYS ON, `D12` GA+B, `D6` GA GND |

These are low-voltage differential signal lines, not an enable like `DUET_CONT`. **Meter them
to chassis before connecting anything anyway.**

## Why it matters to this project

Two open questions. The first needs the bus probed; the second may not.

1. **How does an iMID-owned source's metadata reach the head unit?** With an iPhone on the
   iMID's own USB port, the *head unit* transmits the iPod-family now-playing text on DUET —
   proven in the captures — yet the iMID is the USB host and sends nothing on DUET but ACKs. The
   text has to get to the head unit somehow, and GA-Net is the only path left on that connector.
   The CD ablation does not cover this, because a CD is a head-unit-owned source.
   **ANSWERED 2026-12-17 (measured):** over GA-Net. `0x132` sends title/album/artist/genre/
   composer to the radio (`0x100`) as UTF-16 class-`0x60` messages; see "Measured on the car".
2. **Where does album artwork come from?** Narrowed hard on 2026-12-04. **DUET is eliminated by
   measurement** — zero unframed bytes across five iPod track changes — and **B_CAN is eliminated
   by ablation**: artwork still appeared with B_CAN disconnected, skipping from both the head unit
   and the phone. What is left is **GA-Net**, or **no bus at all** (the iMID drawing a tile it
   pulled from the phone over its own USB). On a *touchscreen* car the iMID has neither a USB port
   nor DUET, so there it would have to be GA-Net — but the touchscreen head unit's firmware has
   **no image path to the iMID at all** (static analysis, 2026-12-10: text plus a HasArtwork flag
   only; see honda-sasanqua-re `docs/notes/USB-Artwork-to-iMID-MiconMsg.txt`). The likely answer
   there is a placeholder tile, not the album's art. A GA-Net capture showing a big burst after a
   track change would overturn that.

**Ablation does not need the adapter.** Unplugging `A11`/`A27` and watching whether a *new*
track's art still appears is a connector pull, not a measurement. Build the comparator only if
that test says GA-Net carries the image and the bytes then need decoding.

## The frame, bit by bit

All of this is from the µPD6708 datasheet (sections 2.3–2.5), so it is specification, not
reverse engineering. Honda's *message catalog* on top of it is still unpublished — that is the
only part a capture has to recover.

### The bit cell

Every bit begins with a rising edge, and **the width of the high (driven) pulse is the bit
value**: wide = 0, narrow = 1. That is the entire decode, and the bus is self-clocking, so a
decoder needs no baud constant. The datasheet describes the cell as three periods (preparation
low, synchronous high, data high for 0 / low for 1) but gives no microsecond table — its
Figure 2-4 is marked "(Concept)". The real widths are the measured ones above.

Note the inversion that trips people up: **logic 1 is the quiet bus.** A wired-AND bus idles at
logic 1, so an idle bus decodes as a run of 1s and a frame is a burst of 0-activity.

### The frame

Fields in transmission order, every one of them **MSB first**:

| Field | Bits | Parity | Ack |
|---|---|---|---|
| start bit | 1 | — | — |
| broadcast bit | 1 | — | — |
| master address | 12 | ✓ | **none** |
| slave address | 12 | ✓ | ✓ |
| control field | 4 | ✓ | ✓ |
| message length | 8 | ✓ | ✓ |
| data byte × N | 8 | ✓ | ✓ |

Four details that will silently corrupt a decode if you get them backwards:

1. **The broadcast bit is 0 for broadcast**, 1 for ordinary communication. Within a broadcast,
   slave address `FFF` is a general broadcast and anything else is a group broadcast.
2. **The acknowledge bit is inverted: `A=0` is ACK, `A=1` is NAK.**
3. **Parity is even** — the parity bit is 1 when its field holds an odd number of 1s, so field
   plus parity always has an even number of 1s.
4. **Message length `0x00` means 256 bytes**, not zero (Table 2-2). There is *no* encoding for
   an empty data field. If the length exceeds the mode's per-frame maximum the message continues
   in further frames, and the later frames' length fields count the bytes still to come.

The master address field has no acknowledge bit because that field *is* the arbitration: every
master compares what it put on the wire against what the wired-AND bus actually shows, and drops
out on a mismatch, so the **lowest** master address wins. In broadcast communication the
acknowledge bits are not driven. The datasheet is ambiguous about whether the bit *slot* stays on
the wire; on this car it does, reading 1. The decoder in [`../tools/iebus/`](../tools/iebus/)
still tries both ways and keeps whichever parses clean.

### The control field

Bit 3 is the direction: **1 = master writes to slave, 0 = master reads from slave** (Table 2-3).

| | | | |
|---|---|---|---|
| `0` read slave status | `4` read lock address (low 8) | `8` *undefined* | `C` *undefined* |
| `1` *undefined* | `5` read lock address (high 4) | `9` *undefined* | `D` *undefined* |
| `2` *undefined* | `6` read + unlock slave status | `A` write + lock command | `E` **write command** |
| `3` read + lock data | `7` read data | `B` write + lock data | `F` **write data** |

An undefined code gets no acknowledge. Now-playing text should arrive as `F` (write data), or
possibly `E` (write command).

### How the head unit talks to the bus — and why this matters for the firmware RE

The µPD6708 is not a transceiver, it is a protocol controller: it does the framing, parity,
acknowledges and arbitration in hardware, and the host microcontroller reaches it over a
**three-line clocked serial interface (SCK, SO, SI), MSB first**, writing commands into a
command register plus a 4-byte transmit FIFO and reading a 20-byte receive FIFO.

**This head unit does not use one.** Its V850 sub-CPU has an IEBus controller on chip and
drives it directly through memory-mapped registers (own address, slave address, control,
length, data; `0xFFFFF360`..), so the bit framing is in V850 silicon and the firmware hands it
whole messages. The message layout is read out of the firmware: master `0x100`, slave
`0x100+n` or broadcast `0x1FF`, control `0xF`, then a Honda header (class, page, logical
device, flags, opcode), arguments and an 8-bit checksum as the last byte. Track text is
class-`0x60` messages of 25 bytes carrying 16 bytes of one field each; page `0x22` is the iPod
screen, and byte 5 is the field ID (`0xB8`/`0xB9`/`0xBA`/`0xBF`, plus `0xBD`/`0xBE`). Details:
`honda-sasanqua-re/docs/notes/SubCPU-DisplayTask-0x1d-which-wire.txt`. The stock-radio capture
has since given the field meanings, the UTF-16BE encoding and the checksum (above); a capture of
this head unit still has to give its own direction, addresses and the iMID's logical device.

If a message ever exceeds the per-frame maximum, the controller splits it: the first frame's
length field is the whole message, each later one's the bytes still to come.
`../tools/iebus/iebus_decode.py --messages` joins such frames and checks the checksum; `--text`
rebuilds the text fields.

For other Honda/Acura units that do use a µPD6708, the host command codes are: `INIT` 0000,
`SETSA` 0001 (set slave address), `MREQ1` 0010, `MREQ2` 0011 (master request — broadcast +
control bits, byte count, first two data bytes), `ABORT` 0100, `SETSD` 0101 (set slave data),
`GETSTA` 0110, `SETREV` 0111.

## How to listen to it

**A logic analyzer on the bare pair will show you nothing.** IEBus signalling is differential
with a tiny swing:

- **≤ 20 mV** of difference = logic **1**
- **≥ 120 mV** of difference = logic **0**

A Saleae digital input threshold is over a volt. It will sit there reading a flat line.

What actually works, cheapest first:

1. **Meter first.** `A11` and `A27` to chassis. Confirm it is a low-voltage signal pair before
   anything else touches it.
2. **Comparator front-end.** There is no need to improvise one — sigrok publishes a
   known-good schematic, **public domain**, reproduced below. Roughly $5 of parts.
3. **Or the proper silicon** — a Renesas **HA12240** IEBus differential transceiver.
4. **Do not use a plain RS-485 receiver** (MAX485, SN65HVD11). Their ±200 mV threshold sits
   *above* the 120 mV logic-0 level.

**Sample rate: 2 MS/s for margin.** The shortest feature is the ~6 µs quiet gap after a 0 bit,
about three samples at 500 kS/s. Both rates worked on the car: a 2 MS/s and a 500 kS/s capture
each decoded with every parity bit good. The Saleae software asks for at least 2 MS/s. For an *analog* capture keep the file size in
mind: Saleae analog exports one row per sample, not per transition.

Differencing two Saleae *analog* channels in software is roughly 20 mV per count, which makes a
120 mV swing about six counts. That is enough to answer the question worth asking first — *is
this bus alive, and does its traffic track playback?* — and too marginal to trust for a decode
you intend to build on. Treat an analog pass as reconnaissance and build the comparator before
believing any byte.

> **This project's own analyzer cannot do that**, so do not plan around it. It is an FX2 /
> Logic-1 **clone: digital only, no analog channels at any price**, fixed ~1.4–1.5 V threshold —
> which against a 120 mV swing reads a flat line. Genuine Saleae Logic 4/8/Pro have analog;
> clones never do. The LM339 comparator below is what made the first capture work. An ESP32
> needs the same comparator, because its 3.3 V CMOS inputs are as blind to 120 mV as the
> analyzer is.

### The comparator to build

Start from [sigrok's IEBus sniffer schematic](https://sigrok.org/wimg/4/43/Iebus-sniffer.png)
(public domain, uploader *Enki*): one section of an **LM339** quad comparator with `BUS+` on
`IN1+` and `BUS−` on `IN1−`. Its pin numbers are right (OUT1=2, V+=3, IN1−=4, IN1+=5, GND=12),
but **as published its threshold is 0 mV**. An idle IEBus pair sits at about 0 mV differential,
so at idle the output is decided by the LM339's offset (a few mV) and noise. Build this
version instead, which puts the threshold between the spec levels (≤ 20 mV idle, ≥ 120 mV
dominant) and adds hysteresis:

| Part | Value | Connection |
|---|---|---|
| U1 | LM339 (DIP-14) | one section used |
| R1 | 10 kΩ | `BUS+` (`A27`; head unit `D7`) to pin 5 (IN1+) |
| R2 | 10 kΩ | `BUS−` (`A11`; head unit `D1`) to pin 4 (IN1−) |
| R3 | 390 kΩ | pin 4 (IN1−) to +5 V: biases the threshold up by ~62 mV |
| R4 | 1 MΩ | pin 2 (OUT1) to pin 5 (IN1+): hysteresis |
| R5 | 10 kΩ | pin 2 (OUT1) up to **3.3 V** (the capture device's logic level) |
| C1 | 100 nF | pin 3 to pin 12, close to the chip |
| — | — | pin 3 = **+5 V**, pin 12 = GND (chassis, shared with the capture device) |
| — | — | unused sections: tie their inputs to GND (pins 6, 7, 8, 9, 10, 11) |

**No 120 Ω across the bus.** The car's modules already terminate it, and NEC's reference
circuit has one terminator per bus, not per node (below).

**This exact circuit captured the car cleanly on 2026-12-17** (ESP32 VIN ≈ 4.7 V as the 5 V
rail). Thresholds (computed), over the datasheet's common-mode range:

| Common mode | Output goes high at | Output drops low at |
|---|---|---|
| 2.25 V | +91 mV | +59 mV |
| 2.50 V | +87 mV | +55 mV |
| 2.75 V | +84 mV | +51 mV |

Both sit well inside the 20–120 mV gap. The bias and hysteresis resistors push about 6 µA into
the bus, which is negligible. 10 kΩ inputs are fine at this speed (a bit period is ~39 µs).
Output high = dominant (logic 0); the decoder finds the polarity itself.

PITFALLS
- **The plain sigrok circuit has no idle threshold** (above). It may appear to work on a bench
  where the LM339's offset happens to fall the right way, and then chatter in the car.
- **Hysteresis must be computed against the common mode, not ground.** Feedback from the
  output moves `IN1+` relative to ~2.5 V, not relative to 0 V. A "3.3 V × Rs / (Rf + Rs)"
  estimate with Rs = 180 Ω gives a feedback resistor (R4 here) of Rf ≈ 22 kΩ, which really pulls `IN1+` about 20 mV *down* when
  the output is low and only ~5 mV up when it is high. That leaves the release point below 0 mV,
  so the output stays high on an idle bus. With 10 kΩ inputs and the 390 kΩ bias, 1 MΩ is right.
- **A smeared capture is a wiring fault first.** Fixed-width pulses hundreds of µs long, with no
  ~20/33 µs bits and widths that move when you change R3, came from a half-seated harness pin.
  Meter each lead to the rig's ground (about 2.5 V each) before blaming the circuit.
- **V+ stays at 5 V** (it sets the 0–3.5 V input common-mode window); the open-collector output
  takes its logic-high level from R5's rail, so R5 goes to 3.3 V for an ESP32 or a 3.3 V analyzer.

**RESOLVED 2026-12-09 — the common-mode voltage no longer needs measuring.** The
**µPD72042B** datasheet (NEC, S13990EJ3V0DS, Aug 2002) specifies it: `VOCOM = 1/2 VDD ± 0.25 V`,
so a 5 V node holds the pair at **2.25–2.75 V**. That is comfortably inside an LM339's
0 V to `V+ − 1.5 V` = 3.5 V input window, so **V+ = 5 V is correct and no 12 V variant is
needed.** The receiver side of the same table also confirms the two levels this
file has been quoting — `VIH = 120 mV` min, `VIL = 20 mV` max — and adds a third number nobody
had: **`VIHYS = 25 mV` typical input hysteresis.** Real IEBus receivers ignore differential
wobble below 25 mV; the comparator above has about 32 mV of hysteresis, in the same spirit.

### Where sigrok's resistor values actually come from

They are **NEC's**, not sigrok's. The µPD72042B datasheet's "Circuit connected to IEBus" figure
gives exactly:

- **protective resistor `RS` = 180 Ω ± 5 %** — in series on each leg, one pair per node
- **terminating resistor `RL` = 120 Ω ± 5 %** — one per *bus*, not per node

sigrok's schematic is that figure with the µPD72042B swapped for an LM339 comparator: 180 Ω
series resistors per node, plus a 120 Ω terminator that belongs to the *bus*, which a car
already has. A listen-only sniffer can use larger series resistors (10 kΩ above) since it
never drives the bus. Two further cautions from the
same page, worth honouring on a car: **do not put inductive parts in the bus line**, and total
bus capacitance between BUS+ and BUS− must stay under **8000 pF** at a 6 MHz node clock.

### Decoding what you captured

`../tools/iebus/iebus_decode.py` decodes any of three capture shapes into frames: a two-column
**analog** export (it differences the pair and applies the 20 mV / 120 mV levels as a Schmitt
trigger), a one-column **digital** export from the comparator, or — with `--pulses` — a
`duration_us,level` **pulse list**, which is what an **ESP32's RMT** peripheral produces. It
self-calibrates the narrow/wide split from the pulse-width histogram, takes any very long high as
a start bit, auto-detects polarity, and reports the measured bit period against all three modes.

```
python3 -I tools/iebus/iebus_decode.py capture.csv --stats      # slicing + bus health first
python3 -I tools/iebus/iebus_decode.py capture.csv --text       # now-playing fields
python3 -I tools/iebus/iebus_decode.py capture.csv --messages   # every message, checksum checked
python3 -I tools/iebus/iebus_decode.py capture.csv --crib       # what changes between messages
```

A healthy capture of this car reports a bit period near **39 µs** with every parity bit good. A
low parity rate or a bit period that matches no mode means the slicing or the wiring is off, not
that the car is broken.

`../tools/iebus/iebus_synth.py` writes synthetic captures with the measured timing. `--selftest`
round-trips known frames through the decoder, checks the checksum formula against values copied
from the car capture, and rebuilds a UTF-16 title with `--text`. Both tools are stdlib-only.

## Prior art

The link layer is solved and tooled. Honda's *message catalog* is not published anywhere.

- [NEC/Renesas µPD6708 datasheet](https://www.renesas.com/en/document/dst/upd6708-data-sheet) —
  the bus itself: modes, bit rates, frame format, control codes, and the host-side command set.
  **This is the source for "The frame, bit by bit" above**, which was read out of it directly
  rather than inferred; sections 2.3–2.5 for the wire, 5.1–5.2 for the host interface.
- [AVCLAN-Mockingboard](https://github.com/halleysfifthinc/AVCLAN-Mockingboard) — emulates a CD
  changer on Toyota's AVC-LAN, which is IEBus too. **Ships a Wireshark IEBus dissector.**
- [flux242's AVC-LAN/IEBus sniffer](http://flux242.blogspot.com/2007/09/avclan-iebus-sniffer-and-device.html)
  — sniffer plus device emulator, with schematics.
- **µPD72042B datasheet** (NEC, `S13990EJ3V0DS`, 3rd edition, Aug 2002) — the *other* NEC IEBus
  part, and for hardware purposes the more useful of the two. Unlike the µPD6708 it **contains
  the IEBus driver and receiver** and connects straight to the bus through the 180 Ω series
  resistors, so it needs no comparator and no external transceiver. Layers 1 and 2 in hardware,
  **33-byte TX / 40-byte RX FIFOs** (versus the µPD6708's 4 / 20), three- or two-wire serial to
  the host, 16-pin SOP, 5 V, 6 or 6.29 MHz crystal, modes **0 and 1 only** — so with this car
  measured at mode-2 timing it is probably **not** a usable bridge part here. Its host serial is LSB-first (the µPD6708's
  is MSB-first). It is obsolete (Rochester lists it so) but broker stock exists around
  $2.50–$3.75; not an Amazon part, and broker supply carries counterfeit risk.
- [sigrok's IEBus page](https://sigrok.org/wiki/Protocol_decoder:Iebus) — **the hardware is the
  value here.** Its [schematic](https://sigrok.org/wimg/4/43/Iebus-sniffer.png) is public domain
  and is the front end written up above. Two caveats on the software, both verified:
  the decoder is **not in mainline libsigrokdecode** (cloned at HEAD `71f4514`, 1 Oct 2024:
  132 decoders, no `iebus`, no `avclan`, and all three source links on the page are dead),
  despite the page claiming "Status: 100%". Its timing figures are **mode 2, 39 µs/bit** —
  which turned out to match this car exactly. Use `../tools/iebus/iebus_decode.py`, which is
  tested against the car capture.
- [Hacking GA-NET to get touchscreen coordinates](https://acurazine.com/forums/audio-video-electronics-navigation-22/%5Bworking-%5D-hacking-ga-net-iebus-get-touchscreen-coordinates-346909/page7/)
  — Honda-specific and marked working; also the source of the "Acura/Honda use mode 0" claim,
  which does not hold for this CR-V.
- [Reversing the Acura/Honda CD changer protocol](https://www.eevblog.com/forum/projects/reversing-acurahonda-cd-changer-protocol/)
  — decoded master/slave addresses, control bits and payloads.
- [Honda navi replacement over IEBus](https://borkedlabs.com/blog/2014/05-29-honda-navi-replacement-iebus/)
  — reported roughly 162 µs per bit on a Honda bus, derived by dividing frame duration by bit
  count. That is the datasheet's mode-0 figure; this CR-V measures 39 µs/bit, so either that car
  differs or the estimate was off.

Nobody had published a now-playing message set; the text messages above are this project's own.
