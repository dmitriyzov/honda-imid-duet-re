# GA-Net — what it is, what it can carry, and how to listen to it

Research note, 2026-11-27; protocol section added 2026-12-05 from the datasheet.
**Nothing here has been probed on the car yet** — not one GA-Net byte has been observed on this
vehicle. Everything below is from Honda's own service-manual pin descriptions, from the published
NEC part GA-Net is built on, or from community reverse-engineering of the same bus in other Honda
and Acura cars, and each claim says which.

GA-Net is the *other* bus on the iMID's connector, and on this car it is **where the now-playing
text has to be**, by elimination: B_CAN is measured empty of track text, and the display-audio
iMID connector carries only those two data buses. That is an inference, not a measurement — see
[`../docs/notes/GA-Net-HANDOFF.txt`](../docs/notes/GA-Net-HANDOFF.txt) for exactly how strong it
is and what would overturn it.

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

Acura and Honda use **mode 0**:

| | mode 0 | mode 1 | mode 2 |
|---|---|---|---|
| Bit rate | ~3.9–4.1 kbit/s | ~17–18 kbit/s | ~26–27 kbit/s |
| Max data bytes per frame | **16** | 32 | 128 |

Those kbit/s figures are **payload** rates measured with a maximum-size frame, not raw bit
rates — the datasheet's own note reads "actual transfer speed when the maximum number of bytes
is transferred". So 3.9 kbit/s already has the per-frame overhead subtracted, and it comes to
**~490 bytes/second as the absolute best case**.

The overhead not scaling matters more than the headline number. A mode-0 frame costs
**~7330 µs** for its 45 header/address/control/length bits *whatever* the payload, then
~1590 µs per data byte (datasheet Fig. 2-1). So throughput collapses on small frames:

| Payload | Frame time | Effective rate |
|---|---|---|
| 1 byte | 8.9 ms | ~112 B/s |
| 3 bytes | 12.1 ms | ~248 B/s |
| 9 bytes | 21.6 ms | ~416 B/s |
| 16 bytes (mode-0 max) | 32.8 ms | ~488 B/s |

Practical consequence: anything sending now-playing text here wants to fill 16-byte frames, and
a chatty one-message-per-frame design would get a quarter of the bus. Worth remembering when
matching a capture against the head unit's 3-byte `{code, data, group}` display protocol — those
are far more likely packed several to a frame than sent one per frame.

**GA-Net is slower than DUET.** DUET's 19,200 baud 8E1 gives a 1,745 B/s ceiling, and the link
is measured at 59–137 B/s in actual use. This is the single most counter-intuitive fact in this
file, and it is why "Honda moved to GA-Net in 2015 because it is faster" is backwards. See the
configuration table in [`../docs/01-duet-imid-bridge.md`](../docs/01-duet-imid-bridge.md): the
iMID's *job* shrank, so the dedicated cable went away.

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
   **Test:** play from the iMID's own USB, unplug GA-Net at `A11`/`A27`, change tracks.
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

Each bit is three periods, and the bus is **self-clocking** ("bit-by-bit synchronization"), so
a decoder needs no baud constant:

| Period | Level | |
|---|---|---|
| preparation | low (logic 1) | every bit starts here |
| synchronous | high (logic 0) | |
| data | **high ⇒ the bit is 0, low ⇒ the bit is 1** | |

Since the sync and data periods are about equal, writing `U` for one period:

- **bit 0** — low `U`, then high `2U` (sync and data both high)
- **bit 1** — low `U`, then high `U`, then low `U` again

So every bit begins with a rising edge and **the width of the high pulse is the bit value**:
wide = 0, narrow = 1. That is the entire decode.

Note the inversion that trips people up: **logic 1 is the quiet bus.** A wired-AND bus idles at
logic 1, so an idle bus decodes as a run of 1s and a frame is a burst of 0-activity.

The datasheet gives **no microsecond table** for the three periods — its Figure 2-4 is marked
"(Concept)" and the text says the lengths depend on the bit type and on whether the master or
the slave is driving. What *is* specified is whole-frame timing (Fig. 2-1, fx = 12 MHz): mode 0
takes ~7330 µs for the 45 header-through-length bits and ~1590 µs per data byte. Both divide out
to **~163 µs per bit, so U ≈ 54 µs** — which is what borkedlabs measured on a real Honda
bus. That measurement and the datasheet's "approx. 3.9 Kbps" never disagreed; see the throughput
table above for why. For mode 1 it is ~46 µs/bit and for mode 2 ~35 µs/bit, so a capture's bit
period alone identifies the mode.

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
acknowledge bits are not driven at all — though the datasheet is ambiguous about whether the bit
*slot* disappears from the wire or merely goes undriven, which is why the decoder in
[`../tools/iebus/`](../tools/iebus/) tries it both ways and keeps whichever parses clean.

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
screen, and byte 5 is the field ID (iPod `0xB8`/`0xB9`/`0xBA`/`0xBF`, plus `0xBD`/`0xBE`). Details, the checksum formula and what a first capture should show:
`honda-sasanqua-re/docs/notes/SubCPU-DisplayTask-0x1d-which-wire.txt`. A capture still has to
supply which field ID is title, artist and album, the text encoding and the iMID's own address.

Messages can be longer than the 16 data bytes a mode-0 frame carries (the firmware builds up
to 31). The controller splits such a message across frames: the first frame's length field is
the whole message, each later one's the bytes still to come. `../tools/iebus/iebus_decode.py
--messages` joins them, checks the HU's checksum and unpacks class-`0x60` text; the synth
builds split messages (`--message ... --ganet`) and the self-test covers it.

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

Sample rate is a non-issue: `U` is around **54 µs**, so even 50 kS/s gives ~2700 samples per
period. For a *digital* capture 1 MS/s is harmless. For an *analog* capture it is actively bad —
Saleae analog exports one CSV row per sample rather than one per transition, so 1 MS/s on two
channels for 30 s is a multi-gigabyte file holding nothing extra. **Capture analog at 50–200
kS/s.**

Differencing two Saleae *analog* channels in software is roughly 20 mV per count, which makes a
120 mV swing about six counts. That is enough to answer the question worth asking first — *is
this bus alive, and does its traffic track playback?* — and too marginal to trust for a decode
you intend to build on. Treat an analog pass as reconnaissance and build the comparator before
believing any byte.

> **This project's own analyzer cannot do that**, so do not plan around it. It is an FX2 /
> Logic-1 **clone: digital only, no analog channels at any price**, fixed ~1.4–1.5 V threshold —
> which against a 120 mV swing reads a flat line. Genuine Saleae Logic 4/8/Pro have analog;
> clones never do. The comparator is therefore step one here, not a fallback, and the hand-off's
> INSTRUMENT section has the real order: **DMM → ESP32 + LM393 + trimpot (~$15) → scope only if
> stuck.** The ESP32 needs that comparator regardless, because its 3.3 V CMOS inputs are every
> bit as blind to 120 mV as the analyzer is.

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
| R2 | 10 kΩ | `BUS+` (`A27`) to pin 5 (IN1+) |
| R3 | 10 kΩ | `BUS−` (`A11`) to pin 4 (IN1−) |
| Rb | 390 kΩ | pin 4 (IN1−) to +5 V: biases the threshold up by ~62 mV |
| Rf | 1 MΩ | pin 2 (OUT1) to pin 5 (IN1+): hysteresis |
| R4 | 10 kΩ | pin 2 (OUT1) up to **3.3 V** (the capture device's logic level) |
| C1 | 100 nF | pin 3 to pin 12, close to the chip |
| — | — | pin 3 = **+5 V**, pin 12 = GND (chassis, shared with the capture device) |
| — | — | unused sections: tie their inputs to GND (pins 6, 7, 8, 9, 10, 11) |

**No 120 Ω across the bus.** The car's modules already terminate it, and NEC's reference
circuit has one terminator per bus, not per node (below).

Thresholds (computed; not yet bench-tested), over the datasheet's common-mode range:

| Common mode | Output goes high at | Output drops low at |
|---|---|---|
| 2.25 V | +91 mV | +59 mV |
| 2.50 V | +87 mV | +55 mV |
| 2.75 V | +84 mV | +51 mV |

Both sit well inside the 20–120 mV gap. The bias and hysteresis resistors push about 6 µA into
the bus, which is negligible. 10 kΩ inputs are fine at IEBus speed (a bit period is ~160 µs).
Output high = dominant (logic 0); the decoder finds the polarity itself.

PITFALLS
- **The plain sigrok circuit has no idle threshold** (above). It may appear to work on a bench
  where the LM339's offset happens to fall the right way, and then chatter in the car.
- **Hysteresis must be computed against the common mode, not ground.** Feedback from the
  output moves `IN1+` relative to ~2.5 V, not relative to 0 V. A "3.3 V × Rs / (Rf + Rs)"
  estimate with Rs = 180 Ω gives Rf ≈ 22 kΩ, which really pulls `IN1+` about 20 mV *down* when
  the output is low and only ~5 mV up when it is high. That leaves the release point below 0 mV,
  so the output stays high on an idle bus. With 10 kΩ inputs and the 390 kΩ bias, 1 MΩ is right.
- **V+ stays at 5 V** (it sets the 0–3.5 V input common-mode window); the open-collector output
  takes its logic-high level from R4's rail, so R4 goes to 3.3 V for an ESP32 or a 3.3 V analyzer.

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
`duration_us,level` **pulse list**, which is what an **ESP32's RMT** peripheral produces and so
the expected path on this project's rig. It self-calibrates `U` from
the pulse-width histogram rather than trusting a constant, auto-detects probe polarity, and
reports the implied bit period against all three modes, so `--stats` tells you whether the slicing
worked before you read a single byte. `--crib` is the one that does the real work: it groups
frames by (broadcast, master, slave, control) and marks the payload bytes that moved between
consecutive frames in a group, which is how a track change gives up the now-playing message.

`../tools/iebus/iebus_synth.py` builds synthetic mode-0 captures. `--selftest` round-trips known
frames through the decoder; `--demo out.csv` writes a known-good file, so you can prove your
whole capture-and-decode pipeline works on the bench instead of discovering it is broken in the
car. Both tools are stdlib-only.

Two sanity checks the decoder gives you for free. A **non**-IEBus signal reports an implied bit
period that matches no mode, with a loud warning and no frames — verified against this project's
DUET UART captures, which produce zero parsed frames rather than plausible garbage. And a real
mode-0 bus should land within a few percent of 163 µs/bit with nearly every parity bit good; a
low parity rate means the bit slicing is off, not that the car is broken.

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
  the host, 16-pin SOP, 5 V, 6 or 6.29 MHz crystal, modes **0 and 1 only** (no mode 2 —
  consistent with Honda being mode 0 at ~3.9 Kbps). Its host serial is LSB-first (the µPD6708's
  is MSB-first). It is obsolete (Rochester lists it so) but broker stock exists around
  $2.50–$3.75; not an Amazon part, and broker supply carries counterfeit risk.
- [sigrok's IEBus page](https://sigrok.org/wiki/Protocol_decoder:Iebus) — **the hardware is the
  value here.** Its [schematic](https://sigrok.org/wimg/4/43/Iebus-sniffer.png) is public domain
  and is the front end written up above. Two caveats on the software, both verified:
  the decoder is **not in mainline libsigrokdecode** (cloned at HEAD `71f4514`, 1 Oct 2024:
  132 decoders, no `iebus`, no `avclan`, and all three source links on the page are dead),
  despite the page claiming "Status: 100%"; and every timing figure on it is **mode 2, 39 µs/bit**
  — Toyota AVC-LAN, four times faster than Honda's mode 0. It also defers frame-field
  annotation to a separate `avclan` decoder. So treat it as a circuit, not a decoder;
  `../tools/iebus/iebus_decode.py` is the mode-0-tested path and self-calibrates `U` rather
  than hard-coding a mode.
- [Hacking GA-NET to get touchscreen coordinates](https://acurazine.com/forums/audio-video-electronics-navigation-22/%5Bworking-%5D-hacking-ga-net-iebus-get-touchscreen-coordinates-346909/page7/)
  — Honda-specific and marked working; also the source for "Acura/Honda use mode 0".
- [Reversing the Acura/Honda CD changer protocol](https://www.eevblog.com/forum/projects/reversing-acurahonda-cd-changer-protocol/)
  — decoded master/slave addresses, control bits and payloads.
- [Honda navi replacement over IEBus](https://borkedlabs.com/blog/2014/05-29-honda-navi-replacement-iebus/)
  — measured roughly 162 µs per bit on a Honda bus, and derived it by dividing frame duration by
  bit count while noting there seemed to be no clear specification. The datasheet's Fig. 2-1
  independently gives the same ~163 µs, so this figure is now corroborated, not just plausible.

Nobody has published a now-playing or artwork message set. That part would be from scratch —
but unlike DUET, the framing and bit coding arrive already solved.
