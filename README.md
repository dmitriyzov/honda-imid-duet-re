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
| `29 30` status heartbeat | **Partly decoded.** ~1.5 s cadence while the HU is connected; de-facto "HU present" signal (iMID defers its clock while it flows). Track-index + elapsed counter identified |
| `0b 50 12 0a` clock-set frames | **Partly decoded.** Sent by the HU "setup → adjust clock" flow; HH:MM value encoding not yet mapped (needs a known-time capture) |
| DUET / iMID pinout | **Verified** from the Honda SM — [reference/duet-pinout.csv](reference/duet-pinout.csv) |
| iMID internals | **Reported (9th-gen Accord), Inferred for CR-V.** JCI SH7761 / QNX / ETFS / Adobe Flash GUI; firmware obtainable via the HDS/HFL updater cache |
| CarPlay → iMID bridge | **Path clear.** An ESP32 (or any MCU) UART @ 19,200 8N1 emits the decoded DUET frames with CarPlay's title/artist/album — a formatting task now |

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
