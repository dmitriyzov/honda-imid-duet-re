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
| Reply channel (iMID→HU) | **Verified.** A single repeated `0x06` (ACK) per frame. The bridge only *sends*; nothing must be answered to keep the link alive |
| `29 30` status heartbeat | **Partly decoded.** ~1.0 s cadence while the HU is connected; de-facto "HU present" signal (iMID defers its clock while it flows). Track index, elapsed seconds, offered-field list and a change-pending bit identified |
| `0b 50 12 0a` clock-set frames | **Minutes decoded** (BCD, confirmed against a second frame type); **hour byte inferred only** — settled by one capture that *sweeps the hour*, not by a known-time capture |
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
