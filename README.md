# Honda iMid & DUET reverse-engineering

Reverse-engineering notes for the **DUET** link and the **2012–14 Honda iMID**
(multi-information display) — the pieces needed to put arbitrary "Now Playing" text
onto that cluster display.

Three devices live here, none of them the CarPlay head unit:

- the **stock 39100-T0A screenless radio** (Panasonic MN103SH40 host + NEC/Renesas
  V850ES/SJ3 sub-micon) — the factory **DUET source**;
- the **DUET** link itself — async serial, now fully decoded; and
- the **2012–14 iMID** — a Johnson Controls unit (Renesas SH7761 / QNX / ETFS / Flash).

The CarPlay head-unit firmware ("Sasanqua", which sends now-playing over **GA-Net** and only
the clock over B_CAN — never DUET) is a
separate project: **[honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re)**.
The CarPlay→iMID bridge here does not depend on it: it reads now-playing from the iPhone over
Bluetooth LE. The repos share the GA-Net findings (bus side here, firmware side there).

**No firmware images are distributed here.** See [LEGAL.md](LEGAL.md).

---

## Start here

**[docs/00-start-here.md](docs/00-start-here.md)** — index by what you're trying to do.

## What is actually settled

| Area | State |
|---|---|
| DUET now-playing protocol | **DECODED & checksum-verified.** 19,200 **8E1** (even parity) idle-high, DLE/STX/ETX framing, ASCII payload, type byte (Title/Album/Artist), checksum `0x13 ^ xor(payload)` — [reference/duet-nowplaying-protocol.md](reference/duet-nowplaying-protocol.md) |
| Which bus carries now-playing | **Verified by physical ablation.** It is **DUET** — unplugging GA-Net and both B_CAN wires leaves titles working; unplugging DUET_RX blanks the title on the next track change. **Scope:** that test ran with a **CD** playing, so it settles the path for sources the *head unit* owns. For iPod/USB, where the iMID is the player, the metadata reaches the head unit over **GA-Net** — measured 2026-12-17 on the stock radio: UTF-16 text from `0x132` to the radio, decoded intact ([reference/ga-net.md](reference/ga-net.md)) |
| Frame structure | **Verified on 1122/1123 frames.** `10 02 <len> <op> <data> 10 03 <ck>`, where `len` = payload length − 1. Each type is an (op, len) pair; op `0x50` = display/info, byte 2 selects now-playing text vs clock |
| Handshake | **Verified.** The link is *symmetric* — both sides send framed messages and both ACK with `0x06`. The **iMID is the initiator**: at power-up it polls with op `0xd4` in ~30 ms bursts until the head unit answers, and only then does the HU transmit. **Answering is optional, not a gate** — the Metra HDCC never answers and the iMID works regardless, so replying only stops the polling |
| Time message (sets the clock) | **Fully decoded and driven on the car.** A single message carries the whole time: hour and minute as packed BCD (`0xF` blanks a leading zero) plus an AM/PM byte. **It sets the iMID's clock outright, with no menu interaction** — verified 2026-11-25 by sending arbitrary times from a laptop and watching the display follow (`duet_send.py --clock HH:MM`). The iMID's *own* clock menu stays frozen whether the message is sent or not, which is also how the car behaves with its stock radio — so the bridge must carry a time source of its own. Supersedes an earlier "minute tick" reading, which wrongly called two of those bytes constants |
| Minimum viable head unit | **Measured against a real product.** A Metra HDCC-01 holds the link with **two fixed messages every ~5 s** (a short status, and the 114-byte list message) plus `op 0x3a` when the time changes — no status frame, no disc indicator, no ACKs. The encoder already emits all three byte-for-byte |
| Media status message | **Partly decoded, and reclassified.** It is a **media status** (~1.0 s) sent *only while a source plays* — not a presence heartbeat, and it carries **no clock**. Track index, elapsed seconds, offered-field list and a change-pending bit identified |
| "HU present" signal | **Verified.** A 5-message **idle beacon group every ~5 s** (exactly 4.992 s under the Metra HDCC; it drifts under the stock radio), sent when nothing is playing and mutually exclusive with the media status. It carries the minute, which is why the iMID defers its own clock menu |
| The clock-set messages the stock menu sends | **Fully decoded.** byte 9 = hour (BCD, 12-hour), byte 10 = minute (BCD), **byte 7 = meridiem** (`01` AM / `02` PM), byte 6 = edit-state bitfield whose low nibble is the selected field (2 = hour, 3 = minute). Settled by a capture that walks the hour 1 PM → 12 PM → 11 AM → 10 AM |
| How the iMID knows the source (CD vs AM vs FM) | **SOLVED — there is no mode byte.** Each source has its own opcode family, and **byte 2 of the `op 0x30` status frame is the selector** (`0x03` disc, `0x01` tuner). Disc sends `29 30 03` + `op 0x50` text; the tuner sends `22 30 01` + `op 0x51` presets + `op 0xdf` frequency. `op 0x32` byte 2 turned out to be a **disc indicator** (`0x40` disc, `0x30` off *and* AM *and* FM), not an enum |
| Tuner frames | **Decoded** (not needed by the bridge, but they prove the disc family is the right one to copy). `op 0xdf` = tuned frequency as 24-bit kHz; `op 0x51` = the six preset labels as 17-byte ASCII records; `22 30 01` bytes 9–11 = frequency in packed BCD with `0xF` blanking |
| DUET / iMID pinout | **Verified** from the Honda SM — [reference/duet-pinout.csv](reference/duet-pinout.csv) |
| Which cars have DUET at all | **Settled from the Honda SM, 2026-11-27 — it is a configuration split, not a model-year change.** It tracks whether the head unit has **its own screen**. 2013 *without* navigation: `A13`/`A29`/`A30` = DUET RX / TX / CONT. 2013 *with* navigation: all three **Not Used**. 2015 with normal audio: DUET present. 2015 *with display audio*: all three **Not Used** — and the iMID's USB connector B and its four analog audio pins disappear with them. Screenless radio → DUET. Head unit with a screen → GA-Net and B_CAN only. The 2015-16 display-audio head unit's own connector list contains the word DUET **zero** times. Honda never "replaced DUET with GA-Net": the iMID's job shrank from *being the radio's display* to *repeating a summary*, and the dedicated cable went with it |
| Album artwork | **Not on DUET and not on B_CAN — both eliminated by test. GA-Net probably not either:** the stock-radio GA-Net capture (2026-12-17) showed only text, elapsed time and short status messages, no image traffic, so **local rendering** (the iMID pulling art from the phone on its own USB) is the likeliest. Inferred, not settled. DUET: a capture of an **iPod source across five track changes** was walked byte by byte and **every byte belongs to a known message — zero unframed bytes**, largest payload 71 B, 68-72 B/s sustained; that closes the "maybe it is sent in a format the decoder skips" loophole. B_CAN: artwork still appeared with **B_CAN disconnected**, skipping from both the head unit and the phone. Also measured: **pull the DUET pair and the iMID shows nothing audio-related at all** — not stale text, not the old tile; reconnect and the previous screen returns **instantly, artwork included**. So the tile is cached **inside the iMID**, and the audio screen is wholly head-unit-directed even though the iMID is the player. Left standing: **GA-Net**, or **no bus at all** — the iMID drawing a tile it pulled from the phone over its own USB. See [reference/ga-net.md](reference/ga-net.md) |
| iMID internals | **Reported (9th-gen Accord), Inferred for CR-V.** JCI SH7761 / QNX / ETFS / Adobe Flash GUI; firmware obtainable via the HDS/HFL updater cache |
| DUET payload length | **Solved.** Every now-playing payload is exactly **71 bytes**. Disc family: 5 header + type + tag + 64 bytes of Latin-1. iPod family: same 71 bytes but **UTF-16BE**, so 32 characters |
| iPod / USB family | **Decoded and driven on the car.** `op 0x30` len 32 with byte 2 = `0x06`, and `op 0x50` **sub-type `0x06`** text in UTF-16BE (fields `50`/`51`/`52`). Gives an **iPod icon instead of a CD icon**, accented/Cyrillic text, a track counter and a progress bar — and works with the iMID's own USB port empty |
| What the iMID needs before it renders anything | **SOLVED, 2026-11-25 — and it is less than we thought.** No head unit is required: the stock radio can be **completely removed**. Exactly three things are needed — `DUET_CONT` (iMID `A30` / radio `B14`) energised from ACC-switched 12 V, `DUET_TX` (iMID `A29` / radio `B5`) driven, and **the sender's ground on bare chassis metal**. Grounding to `SH_DUET` (`B15`) instead works *only while the radio is plugged in*, because the radio is what grounds that pin — which is why "radio present" and "ground present" looked like one variable for a day. Receiving is never required; `DUET_CONT` is static ~12 V and must **never** reach a GPIO |
| CarPlay → iMID bridge | **DUET side WORKING ON THE CAR (2026-11-22)** from a laptop. **Metadata source SOLVED 2026-12-17: the iPhone itself, over Bluetooth LE** (Apple Media Service): the ESP32 reads title/album/artist, position, queue count and the phone's clock, measured with wired CarPlay running, so the head unit needs no patch. The ESP32 bridge ([bridge/esp32-duet-tx/](bridge/esp32-duet-tx/)) is built and run against the phone; not yet driven into the iMID. Parts list and wiring diagram: [bridge/PARTS.md](bridge/PARTS.md) (level shifter in hand; buck converter to buy). Open: fast-skip timing (car test), where to tap the harness, the permanent box. Read [bridge/README.md](bridge/README.md) before building |

## Layout

```
docs/        the findings, written to be read
docs/notes/  raw research, dated, less polished
reference/   machine-readable tables (CSV) + the protocol spec
tools/duet/  original scripts for the DUET link (duet_decode.py decodes a Saleae capture)
tools/iebus/ the same for GA-Net/IEBus: iebus_decode.py (--text prints now-playing
             fields, --crib finds payloads that change), iebus_synth.py (--selftest)
bridge/      the ESP32 CarPlay→iMID bridge: sketch, parts list (PARTS.md), wiring diagram
```

## Licence

Dual-licensed: **CC BY 4.0** for the prose and data (`docs/`, `reference/`), **MIT** for
the code (`tools/`). Neither covers Honda's, Mitsubishi's or Johnson Controls' firmware,
none of which is here. See [LICENSE](LICENSE) and [LEGAL.md](LEGAL.md).

## Related

- **[honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re)** — the 2015–16
  Mitsubishi/Melco "Sasanqua" CarPlay head-unit firmware (MEF package, camera exit-delay,
  V850 syscon and its GA-Net output, the parked CarPlay-as-iPod patch). The bridge does not use
  it: its now-playing comes from the iPhone over Bluetooth LE.
