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
  [`../tools/duet/duet_encode.py`](../tools/duet/duet_encode.py), 16/16 vectors).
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

To be a CD as far as the iMID is concerned, send what the CD source sends — in this order:

1. `0b 32 40 00 00 00 00 00 00 36 00 00` (the source/mode candidate) before any text,
2. a status frame advertising `41 40 42` in bytes 35–37,
3. the three text frames with types `0x41` Title / `0x40` Album / `0x42` Artist.

Nothing else in the capture distinguishes the CD source on this link. The two competing
theories of how the iMID picks a mode (an enum in `op 0x32` vs. the advertised field list)
converge on this same recipe, so the bench test need not wait on settling them — see the
source-code section of the protocol reference.

## Still unknown on the DUET side

- Whether the iMID needs the `29 30` heartbeat before accepting now-playing
  (`SEND_HEARTBEAT` in the sketch — try `0` first, it may just work).
- Whether the iMID needs the clear-then-populate burst or accepts a bare populated frame.
- The clock-set hour byte — see the protocol reference.
- Whether `op 0x32` byte 2 is a source enum or a play-state (one FM→CD→XM capture).

All three are answered by one bench session with the sketch in `MODE_SERIAL`.
