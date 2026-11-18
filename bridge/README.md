# The bridge

The DUET **transmit** side is finished and verified; the **metadata source** is the
open problem, and it is not where the hand-off assumed it was.

- [`esp32-duet-tx/duet_tx.h`](esp32-duet-tx/duet_tx.h) — portable C99 frame builder.
  Byte-for-byte identical to captured head-unit frames (checked by
  [`../tools/duet/duet_encode.py`](../tools/duet/duet_encode.py), 16/16 vectors).
- [`esp32-duet-tx/esp32-duet-tx.ino`](esp32-duet-tx/esp32-duet-tx.ino) — flashable
  ESP32 sketch. `MODE_SERIAL` lets you type `Title|Artist|Album` into the serial
  monitor and watch the iMID; that is the bench test to run first.

## Wiring

| ESP32 | iMID 32P | note |
|---|---|---|
| TX (GPIO17) | `DUET_RX` A13 | level-shift 3.3 V → 5 V if frames are not latched |
| RX (GPIO16) | `DUET_TX` A29 | optional — the iMID's `0x06` ACKs |
| GND | GND | required |
| — | `DUET_CONT` A30 | **never connect.** Static ~12 V enable, not data |

## The metadata problem — read this before building

The hand-off premise was "the 2015-16 CarPlay head unit emits now-playing on B_CAN, so
the bridge just forwards it." The sibling repo's static analysis says otherwise, and the
distinction decides the whole architecture:

- **CD / radio / iPod / USB / Bluetooth** sources *do* hand track text to the V850
  sub-CPU, which builds the B_CAN meter frames. A B_CAN → DUET bridge works for these.
- **CarPlay does not.** `RN_ExtDispCarPlay_NotifyStatus` carries a 3-byte status only
  (`DIPO_IMID_STATUS_APPS`); the sub-CPU maps CarPlay to display state 11, which drops
  track text. The iAP2 `NowPlayingUpdate` payload *is* received and queued in
  `NEventWatcher.exe`, but no path from there to the B_CAN sender has been found.
  See honda-sasanqua-re `docs/notes/CarPlay_Metadata_Findings.txt` and
  `docs/notes/DESIGN-CarPlay-to-iMID.txt`.

So there is nothing on B_CAN to forward *while CarPlay is playing*. Three ways out:

1. **Ship it for the sources that work.** Build the bridge now against B_CAN; it gives
   title/artist/album for Bluetooth, USB and CD immediately. CarPlay stays "Apps" until
   option 2 lands. This is the only option with no unsolved dependency, and the DUET
   side is identical in all three.
2. **Patch the head unit** (the sibling project's 2-byte sub-CPU change + a CE-side
   bridge) so CarPlay reports as iPod and emits track text. Then option 1's bridge
   covers CarPlay too with no change. Blocked on getting modified firmware accepted by
   the updater — out of scope in that repo.
3. **Take metadata from the phone, not the head unit.** The ESP32 would get
   title/artist/album over Bluetooth AVRCP as a controller, bypassing the head unit
   entirely. Untested, and the interaction with an iPhone already running CarPlay
   (wireless CarPlay itself uses Bluetooth to bootstrap) is the risk. Attractive because
   it needs no firmware modification at all.

Option 1 is the recommended sequencing: the DUET half is done, so build against B_CAN,
prove the whole chain on a Bluetooth source, and CarPlay becomes a drop-in once either
option 2 or 3 resolves.

## Still unknown on the DUET side

- Whether the iMID needs the `29 30` heartbeat before accepting now-playing
  (`SEND_HEARTBEAT` in the sketch — try `0` first, it may just work).
- Whether the iMID needs the clear-then-populate burst or accepts a bare populated frame.
- The clock-set hour byte — see the protocol reference.

All three are answered by one bench session with the sketch in `MODE_SERIAL`.
