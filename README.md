# honda-imid-duet-re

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
| DUET now-playing protocol | **DECODED & checksum-verified.** 19,200 8N1 idle-high, DLE/STX/ETX framing, ASCII payload, type byte (Title/Album/Artist), checksum `0x13 ^ xor(payload)` — [reference/duet-nowplaying-protocol.md](reference/duet-nowplaying-protocol.md) |
| Which bus carries now-playing | **Verified by physical ablation.** It is **DUET** — unplugging GA-Net and both B_CAN wires leaves titles working; unplugging DUET_RX blanks the title on the next track change |
| Frame structure | **Verified on 134/134 frames.** `10 02 <len> <op> <data> 10 03 <ck>`, where `len` = payload length − 1. Each type is an (op, len) pair; op `0x50` = display/info, byte 2 selects now-playing text vs clock |
| Handshake | **Verified.** The link is *symmetric* — both sides send framed messages and both ACK with `0x06`. The **iMID is the initiator**: at power-up it polls with op `0xd4` every ~320 ms until the head unit answers, and only then does the HU transmit. **The bridge must answer `0x06`** — this corrects the earlier "nothing must be answered" |
| `29 30` frame | **Partly decoded, and reclassified.** It is a **media status** (~1.0 s) sent *only while a source plays* — not a presence heartbeat, and it carries **no clock**. Track index, elapsed seconds, offered-field list and a change-pending bit identified |
| "HU present" signal | **Verified.** A 5-frame **idle beacon group every ~5.15 s**, sent when nothing is playing and mutually exclusive with the media status. It carries the minute, which is why the iMID defers its own clock menu |
| `0b 50 12 0a` clock-set frames | **Minutes decoded** (BCD, confirmed against a second frame type); **hour byte inferred only** — settled by one capture that *sweeps the hour*, not by a known-time capture |
| Source/mode byte (CD vs FM vs XM) | **One strong candidate, unconfirmed.** `op 0x32` byte 2 is `0x40` for exactly the CD span and `0x30` outside it, and is not re-sent at track changes. Whether it is a source enum or a play-state turns on what the radio was on before/after — or one FM→CD→XM capture. A competing reading: the iMID may render from the advertised field list (`41 40 42`) and need no mode byte |
| DUET / iMID pinout | **Verified** from the Honda SM — [reference/duet-pinout.csv](reference/duet-pinout.csv) |
| iMID internals | **Reported (9th-gen Accord), Inferred for CR-V.** JCI SH7761 / QNX / ETFS / Adobe Flash GUI; firmware obtainable via the HDS/HFL updater cache |
| DUET payload length | **Solved.** Every now-playing payload is exactly **71 bytes** — 5 header + type + text tag + 64 bytes of zero-padded ASCII |
| CarPlay → iMID bridge | **Transmit side built and verified** ([bridge/](bridge/)): portable C99 frame builder + flashable ESP32 sketch, byte-for-byte equal to captured HU frames. **The open problem is the metadata source** — CarPlay emits no track text on B_CAN, only an "Apps" status. Read [bridge/README.md](bridge/README.md) before building |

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
