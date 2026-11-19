# Metra HDCC-01 — board teardown

Photographed 2026-11-18. Part IDs are read off the packages in the photos; where a marking
was partly obscured or inferred from package/context it says so.

## Why this board matters to this project

The HDCC-01 is a shipping product that does the DUET half of what this bridge must do: it
impersonates a head unit well enough that the iMID powers up, shows a clock and runs its menus.
Its behaviour on the wire is fully captured and decoded in
[duet-nowplaying-protocol.md](duet-nowplaying-protocol.md) — three message types, 20 frames in
67 s. **The board adds little to that**, because the captures already show everything it sends.
See "Is it worth reading the firmware?" below before spending time here.

## Identified parts

| Ref | Part | Function |
|---|---|---|
| **U3** | **ST STM32F303RCT6** (ARM Cortex-M4F, 256 KB flash, 48 KB RAM, LQFP64) | the main MCU — this runs the DUET emulation |
| U13 | TI **TPA3111D1** (TSSOP-28) | 10 W mono class-D audio amplifier — almost certainly the chime/beep speaker path, not DUET |
| U7 | **LM311** (SO-8) | comparator |
| Q4 | **FDS4465** (SO-8) | P-channel MOSFET, high-side load switch |
| K? | **Omron G6S-2 12VDC** | DPDT signal relay (audio or accessory switching) |
| U2 | ON **RGM34**-marked device, "50-5G" | rectifier / reverse-polarity protection on the 12 V input |
| D2, D4 | **S1A** | 1 A rectifier diodes |
| X1 | crystal | MCU clock, beside U3 |
| J1 | **micro-USB** receptacle | present and populated — likely a firmware-update or service port |
| J2 | **4-pad header**, beside the MCU | unpopulated. 4 pads next to an STM32 is almost certainly **SWD** (SWDIO/SWCLK/GND/VDD or NRST). **Inferred** — not confirmed by continuity |
| J3 | **5-pad header**, board edge | unpopulated; purpose unknown. Could be UART, could be test points. **Not identified** |

Board also carries two large connectors (J4 and one unlabelled) for the Honda harness, ~100 mm
× 70 mm, single-sided placement.

## Is it worth reading the firmware?

**No — recommended against.** Three reasons:

1. **It would mostly re-tell us what the captures already say.** The HDCC's entire DUET
   behaviour is three message types on a 4.992 s timer. We have that byte-for-byte, including
   checksums, and the encoder reproduces it exactly.
2. **It cannot answer the question that is actually open.** The remaining unknown is what the
   *iMID* requires — specifically which difference between the HDCC and the stock radio makes
   the iMID's clock editable. That logic lives in the iMID's firmware, not the HDCC's. Reading
   the HDCC tells us what Metra chose to send, which we can already see perfectly.
3. **⚠ Real risk of destroying the HDCC.** A commercial STM32 product is normally shipped with
   readout protection (RDP level 1) set. If it is, SWD cannot read flash, and the only way to
   clear the protection is a level 1 → 0 transition that **mass-erases the chip**. That bricks
   the HDCC permanently — and right now it is the most useful reference device in this project:
   a known-good DUET peer that can be re-captured at will, and the thing currently keeping the
   iMID working.

If the firmware is ever wanted, the non-destructive route is Metra's own update file (the
micro-USB at J1 suggests field updates exist), not SWD.

## What the board does usefully tell us

- The HDCC is an **STM32 doing bit-level DUET in software**, not an ASIC — consistent with its
  rock-steady 4.992 s timer and its minimal three-message repertoire.
- The **TPA3111D1 amplifier and the relay** show most of the board is about audio/chimes, not
  DUET. The DUET emulation is a small part of what this product does, which is consistent with
  how little it sends.
- Nothing here reveals how `DUET_CONT` is handled. **That is worth knowing** and a multimeter
  answers it in two minutes without opening anything — see the note in
  [../bridge/README.md](../bridge/README.md).
