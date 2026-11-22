# Honda iMid & DUET reverse-engineering

Reverse-engineering notes for the **DUET** link and the **2012–14 Honda iMID**
(multi-information display) — the pieces needed to put arbitrary "Now Playing" text
onto that cluster display.

Three devices live here, none of them the CarPlay head unit:

- the **stock 39100-T0A screenless radio** (Panasonic MN103SH40 host + NEC/Renesas
  V850ES/SJ3 sub-micon) — the factory **DUET source**;
- the **DUET** link itself — async serial, now fully decoded; and
- the **2012–14 iMID** — a Johnson Controls unit (Renesas SH7761 / QNX / ETFS / Flash).

The CarPlay head-unit firmware ("Sasanqua", which speaks **B_CAN**, not DUET) is a
separate project: **[honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re)**.
The two repos meet at exactly one seam — the CarPlay→iMID bridge — and each points at the
other there.

**No firmware images are distributed here.** See [LEGAL.md](LEGAL.md).

---

## Start here

**[docs/00-start-here.md](docs/00-start-here.md)** — index by what you're trying to do.

## What is actually settled

| Area | State |
|---|---|
| DUET now-playing protocol | **DECODED & checksum-verified.** 19,200 **8E1** (even parity) idle-high, DLE/STX/ETX framing, ASCII payload, type byte (Title/Album/Artist), checksum `0x13 ^ xor(payload)` — [reference/duet-nowplaying-protocol.md](reference/duet-nowplaying-protocol.md) |
| Which bus carries now-playing | **Verified by physical ablation.** It is **DUET** — unplugging GA-Net and both B_CAN wires leaves titles working; unplugging DUET_RX blanks the title on the next track change |
| Frame structure | **Verified on 1122/1123 frames.** `10 02 <len> <op> <data> 10 03 <ck>`, where `len` = payload length − 1. Each type is an (op, len) pair; op `0x50` = display/info, byte 2 selects now-playing text vs clock |
| Handshake | **Verified.** The link is *symmetric* — both sides send framed messages and both ACK with `0x06`. The **iMID is the initiator**: at power-up it polls with op `0xd4` in ~30 ms bursts until the head unit answers, and only then does the HU transmit. **Answering is optional, not a gate** — the Metra HDCC never answers and the iMID works regardless, so replying only stops the polling |
| `op 0x3a` clock tick | **Fully decoded, and it carries the WHOLE time** — byte 3 = hour (BCD, `0xF` blanks the tens digit), byte 4 = minute, byte 5 = `05` AM / `06` PM. **This one frame sets the iMID clock with no menu interaction**, which is how the Metra HDCC does it. Supersedes the earlier "minute tick" reading, which wrongly called bytes 3 and 5 constants |
| Minimum viable head unit | **Measured against a real product.** A Metra HDCC-01 holds the link with **two fixed frames every ~5 s** (`10 30` + `71 60`) plus `op 0x3a` when the time changes — no status frame, no disc indicator, no ACKs. The encoder already emits all three byte-for-byte |
| `29 30` frame | **Partly decoded, and reclassified.** It is a **media status** (~1.0 s) sent *only while a source plays* — not a presence heartbeat, and it carries **no clock**. Track index, elapsed seconds, offered-field list and a change-pending bit identified |
| "HU present" signal | **Verified.** A 5-frame **idle beacon group every ~5.15 s**, sent when nothing is playing and mutually exclusive with the media status. It carries the minute, which is why the iMID defers its own clock menu |
| `0b 50 12 0a` clock-set frames | **Fully decoded.** byte 9 = hour (BCD, 12-hour), byte 10 = minute (BCD), **byte 7 = meridiem** (`01` AM / `02` PM), byte 6 = edit-state bitfield whose low nibble is the selected field (2 = hour, 3 = minute). Settled by a capture that walks the hour 1 PM → 12 PM → 11 AM → 10 AM |
| How the iMID knows the source (CD vs AM vs FM) | **SOLVED — there is no mode byte.** Each source has its own opcode family, and **byte 2 of the `op 0x30` status frame is the selector** (`0x03` disc, `0x01` tuner). Disc sends `29 30 03` + `op 0x50` text; the tuner sends `22 30 01` + `op 0x51` presets + `op 0xdf` frequency. `op 0x32` byte 2 turned out to be a **disc indicator** (`0x40` disc, `0x30` off *and* AM *and* FM), not an enum |
| Tuner frames | **Decoded** (not needed by the bridge, but they prove the disc family is the right one to copy). `op 0xdf` = tuned frequency as 24-bit kHz; `op 0x51` = the six preset labels as 17-byte ASCII records; `22 30 01` bytes 9–11 = frequency in packed BCD with `0xF` blanking |
| DUET / iMID pinout | **Verified** from the Honda SM — [reference/duet-pinout.csv](reference/duet-pinout.csv) |
| iMID internals | **Reported (9th-gen Accord), Inferred for CR-V.** JCI SH7761 / QNX / ETFS / Adobe Flash GUI; firmware obtainable via the HDS/HFL updater cache |
| DUET payload length | **Solved.** Every now-playing payload is exactly **71 bytes**. Disc family: 5 header + type + tag + 64 bytes of Latin-1. iPod family: same 71 bytes but **UTF-16BE**, so 32 characters |
| iPod / USB family | **Decoded and driven on the car.** `op 0x30` len 32 with byte 2 = `0x06`, and `op 0x50` **sub-type `0x06`** text in UTF-16BE (fields `50`/`51`/`52`). Gives an **iPod icon instead of a CD icon**, accented/Cyrillic text, a track counter and a progress bar — and works with the iMID's own USB port empty |
| CarPlay → iMID bridge | **WORKING ON THE CAR (2026-11-22)** — title/artist/album, track counter and progress bar driven onto the iMID from a laptop. Transmit side built and verified ([bridge/](bridge/)): portable C99 frame builder + flashable ESP32 sketch, byte-for-byte equal to captured HU frames. **The open problem is the metadata source** — CarPlay emits no track text on B_CAN, only an "Apps" status. Read [bridge/README.md](bridge/README.md) before building |

## Layout

```
docs/        the findings, written to be read
docs/notes/  raw research, dated, less polished
reference/   machine-readable tables (CSV) + the protocol spec
tools/       original scripts (duet/duet_decode.py decodes a Saleae capture)
```

## Licence

Dual-licensed: **CC BY 4.0** for the prose and data (`docs/`, `reference/`), **MIT** for
the code (`tools/`). Neither covers Honda's, Mitsubishi's or Johnson Controls' firmware,
none of which is here. See [LICENSE](LICENSE) and [LEGAL.md](LEGAL.md).

## Related

- **[honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re)** — the 2015–16
  Mitsubishi/Melco "Sasanqua" CarPlay head-unit firmware (MEF package, camera exit-delay,
  V850 syscon, the CarPlay→B_CAN masquerade for the *newer* iMID). That repo is the source
  of the CarPlay now-playing data this bridge forwards.
