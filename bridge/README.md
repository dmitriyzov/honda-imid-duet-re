# The bridge

The DUET side is finished and verified. The **metadata source is decided**: patch the head
unit so CarPlay's now-playing is emitted on the existing **CD (or USB) external-display
path**, so the iMID renders it as if a CD were playing. The accepted cost is a CD icon
instead of cover art — artwork never leaves the HU on any bus anyway, so no approach gets it
without emulating an iPod on the iMID's own port.

That makes the bridge's input the *existing, already-working* CD/USB metadata path rather
than anything CarPlay-specific, which is what the firmware work in the sibling
**honda-sasanqua-re** repo delivers. Nothing below blocks on CarPlay any more.

- [`esp32-duet-tx/duet_tx.h`](esp32-duet-tx/duet_tx.h) — portable C99 frame builder.
  Byte-for-byte identical to captured head-unit frames (checked by
  [`../tools/duet/duet_encode.py`](../tools/duet/duet_encode.py), 39 checks).
- [`esp32-duet-tx/esp32-duet-tx.ino`](esp32-duet-tx/esp32-duet-tx.ino) — flashable
  ESP32 sketch, for the permanent in-car install.
- [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py) — **run this first.** It drives
  the line from a laptop through a plain USB-TTL serial adapter, so no microcontroller is
  needed to answer the open questions. Four stages, from text-only up to a full head-unit
  imitation; the ACK responder runs in all of them.

**You do not need an ESP32 to test.** DUET is ordinary 19,200 8N1 serial, so a $5 USB-TTL
adapter plus `duet_send.py` does everything the sketch does, with a prompt instead of a
firmware flash. The ESP32 only earns its place in the finished install, where the bridge has
to run standalone in the car and read the head unit's bus for itself.

## Wiring

| ESP32 | iMID 32P | note |
|---|---|---|
| TX (GPIO17) | `DUET_RX` A13 | level-shift 3.3 V → 5 V if frames are not latched |
| RX (GPIO16) | `DUET_TX` A29 | **required, not optional** — the iMID polls at power-up and must be ACKed |
| GND | GND | required |
| — | `DUET_CONT` A30 | **never connect.** Static ~12 V enable, not data |

The sketch ACKs every well-formed frame the iMID sends. That is the handshake: the iMID is the
link initiator and repeats its op-`0xd4` poll every ~320 ms until something answers.

## Why the input side is the CD path, and not B_CAN-during-CarPlay

Worth recording so it is not re-litigated: a bridge that simply listens on B_CAN while CarPlay
plays would hear nothing. Per the sibling repo's static analysis
(`docs/notes/CarPlay_Metadata_Findings.txt`, `docs/notes/DESIGN-CarPlay-to-iMID.txt`), CD,
radio, iPod, USB and Bluetooth sources hand track text to the V850 sub-CPU, which builds the
B_CAN meter frames — but CarPlay hands it only a 3-byte status
(`DIPO_IMID_STATUS_APPS`), and the sub-CPU maps CarPlay to display state 11, which drops track
text. The iAP2 `NowPlayingUpdate` payload is received and queued in `NEventWatcher.exe`, but no
path from there to the B_CAN sender has been found.

Hence the chosen plan: make CarPlay *report as CD or USB* upstream, and the metadata arrives on
a path that already works. The deployment gate for modified firmware is tracked in the sibling
repo.

## Looking like a CD source

**This is now settled.** A capture that switches CD → AM → FM shows that the source is not a
mode byte at all: each source has its own opcode family, and **byte 2 of the `op 0x30` status
frame is the selector** (`0x03` disc, `0x01` tuner). To be a CD as far as the iMID is
concerned, speak the disc family — in this order:

1. `0b 32 40 00 00 00 00 00 00 36 00 00` (the disc indicator) before any text,
2. a `29 30 03 …` status frame — **byte 2 = `0x03` is what selects the CD renderer**,
3. the three text frames with types `0x41` Title / `0x40` Album / `0x42` Artist.

Nothing else distinguishes the CD source on this link, and there is no tuner field that has to
be suppressed — simply never sending `op 0x51`/`op 0xdf` is enough. The encoder already emits
exactly this. See the source section of the protocol reference for the evidence.

## Still unknown on the DUET side

- Whether the iMID needs the `29 30` heartbeat before accepting now-playing
  (`SEND_HEARTBEAT` in the sketch — try `0` first, it may just work).
- Whether the iMID needs the clear-then-populate burst or accepts a bare populated frame.

Both are answered by one session with [`../tools/duet/duet_send.py`](../tools/duet/duet_send.py)
and a USB-TTL adapter — no microcontroller required. Everything else on the DUET side is
decoded; the clock (hour and AM/PM) and the source question are both closed.

## Choosing the USB-TTL adapter

The jumper is the part that matters, and it is easy to buy the wrong board:

- On the common **CP2102** boards, the `3.3V` and `5V` pins are **power rails, not a logic-level
  selector** — `TXD`/`RXD` are fixed at 3.3 V. Workable, but `RXD` is not 5 V-tolerant
  (absolute max VDD+0.3 ≈ 3.6 V), so if the iMID drives 5 V it needs a divider (10 k from the
  iMID, 20 k to ground) or at least a 1–10 kΩ series resistor.
- An **FT232RL** board with a `3.3V/5V` jumper really does switch VCCIO, so TX swings a true
  5 V and RXD becomes 5 V-tolerant. It is also driverless on macOS, where CP210x and CH340
  both want a vendor driver.

**Measure first.** Key on, multimeter on the stock HU's `DUET_TX`: DUET idles high, so it reads
~3.3 V or ~5 V. At 3.3 V a plain CP2102 is fine as-is. At 5 V, use the FTDI board or add the
divider — and treat "stage 1 shows nothing" as possibly a level problem rather than a protocol
one.
