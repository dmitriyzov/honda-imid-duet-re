# Bridge parts list

What the permanent in-car bridge (`esp32-duet-tx/`) needs: iPhone now-playing over Bluetooth LE,
written to the 2012-14 iMID over DUET. Wiring and pin evidence are in [README.md](README.md)
("Wiring") and [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).
No CAN parts: the clock comes from the phone (Current Time Service), not B-CAN.

## The circuit in one picture

```
ACC 12 V ──fuse 1 A──┬──Schottky──► buck 12→5 V ──5 V──┬──► ESP32 DevKit VIN
                     │      TVS to GND at buck input   └──► 74AHCT125 VCC (pin 14)
                     │
                     └──────────────────────────────────────► iMID A30 / radio B14  (DUET_CONT)

ESP32 GPIO17 (3.3 V) ──► 74AHCT125 1A (pin 2) ; 1Y (pin 3) ── 5 V ──► iMID A29 / radio B5 (DUET_TX)
                          1OE (pin 1) to GND

All grounds (buck, ESP32, 74AHCT125) ──► bare chassis
```

## Parts

| # | Part | Example | Why | Status |
|---|---|---|---|---|
| 1 | ESP32 with Bluetooth LE | ESP32 DevKit V1 (ESP-WROOM-32) | runs the sketch; GPIO17 = DUET TX | **in hand**, flashed with the bridge |
| 2 | 12 V → 5 V step-down, ≥ 0.5 A | 8-30 V in / 5 V 3 A module (no reverse-polarity protection), or Pololu D24V10F5, or a car USB adapter cut open | powers the ESP32 and the shifter from ACC | to buy |
| 3 | Schottky diode, ≥ 1 A, ≥ 40 V | 1N5819 or SS34 | reverse-polarity protection for #2 (the cheap module has none) | to buy |
| 4 | TVS diode, ~24-27 V standoff | P6KE27A (through-hole) or SMBJ24A (SMD) | clamps car voltage spikes at #2's input; across +/GND after the diode | to buy |
| 5 | Fuse + holder, 1 A | inline blade holder, or add-a-fuse if tapping the fuse box | protects the tap wire | to buy |
| 6 | 3.3 V → 5 V level shifter | SN74AHCT125N (DIP-14) + 0.1 µF ceramic | DUET_TX idles at 5.1 V, so the ESP32's 3.3 V output must be raised. AHCT reads 3.3 V as high and drives a full 5 V push-pull, like the FTDI adapter set to 5 V that was proven on the car | to buy |
| 7 | Ring terminal + wire | M6 ring, 18-22 AWG | **bare chassis** ground; mandatory (SH_DUET B15 floats without the radio) | to buy / in hand |
| 8 | Perfboard + female headers | 5×7 cm protoboard, 2× 1×15 female headers | permanent soldered board, ESP32 removable for reflashing; no breadboard in the car | to buy (headers) |
| 9 | Enclosure, heat shrink, wire | small ABS box | | to buy |

Unused 74AHCT125 gates: tie their inputs (pins 5, 9, 12) to GND and their OE pins (4, 10, 13) to
5 V. Put the 0.1 µF from pin 14 to pin 7 (GND), close to the chip.

**Not needed:** anything on `DUET_RX` (A13). Reception is optional and that line can sit at
8.2 V, so leave it unconnected. If you ever connect it, it needs a 5 V → 3.3 V divider and a
clamp. No SN65HVD230 / CAN parts (clock is from the phone).

## Open before install

- **Where to tap the harness.** The bridge needs `A29` (DUET_TX), `A30` (DUET_CONT) and ACC.
  Whether the old radio's connector B (B5/B14) is still reachable behind the CarPlay head unit,
  or the taps go at the iMID's 32P connector, depends on how the current head unit's harness
  is adapted. Decide with the dash apart.
- **DUET_CONT current.** It is a ~12 V wake/enable driven from ACC by the stock radio; its draw
  is not measured but is expected to be small. It shares the 1 A fused ACC feed.
- **Idle current** of the buck module is unknown (the listing does not name the chip); harmless
  on ACC.
