# Bridge parts list

What the permanent in-car bridge (`esp32-duet-tx/`) needs: iPhone now-playing over Bluetooth LE,
written to the 2012-14 iMID over DUET. Wiring and pin evidence are in [README.md](README.md)
("Wiring") and [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).
No CAN parts: the clock comes from the phone (Current Time Service), not B-CAN.

## The circuit in one picture

```
ACC 12 V ──fuse 1 A──┬──► Pololu D36V28F5 ──5 V──┬──► ESP32 DevKit VIN
                     │                            └──► 74AHCT125 VCC (pin 14)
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
| 2 | 12 V → 5 V step-down with built-in protection | **Pololu D36V28F5** (#3782, ~$32): input up to 50 V, reverse-voltage protection up to 40 V, over-current, short-circuit and over-temperature shutoff (per pololu.com, 2026-12-20) | powers the ESP32 and the shifter from ACC; needs no extra diodes | to buy |
| 3 | Fuse + holder, 1 A | inline blade holder, or add-a-fuse if tapping the fuse box | protects the tap wire | to buy |
| 4 | 3.3 V → 5 V level shifter | SN74AHCT125N (DIP-14) + 0.1 µF ceramic | DUET_TX idles at 5.1 V, so the ESP32's 3.3 V output must be raised. AHCT reads 3.3 V as high and drives a full 5 V push-pull, like the FTDI adapter set to 5 V that was proven on the car | to buy |
| 5 | Ring terminal + wire | M6 ring, 18-22 AWG | **bare chassis** ground; mandatory (SH_DUET B15 floats without the radio) | to buy / in hand |
| 6 | Perfboard + female headers | 5×7 cm protoboard, 2× 1×15 female headers | permanent soldered board, ESP32 removable for reflashing; no breadboard in the car | to buy (headers) |
| 7 | Enclosure, heat shrink, wire | small ABS box | | to buy |

Why not a cheaper converter: generic 8-30 V modules and Pololu's small D24V10F5 / D36V6F5
have **no** reverse-voltage protection (their pages say so), so they would need an added
diode. Reverse-voltage protection only matters if + and − are swapped (a wiring mistake or
reversed jump leads): checking the two supply wires with a multimeter before connecting makes
the **Pololu D36V6F5** (#3792, ~$7, 5 V 600 mA, up to 50 V input, over-current/short/thermal
shutoff, no reverse protection) an acceptable cheaper choice. The D36V28F5's 50 V input limit also covers the turn-on spike that long supply leads
cause (Pololu: spikes can reach about twice the input voltage), so no clamp diode either.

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
- **Idle current** of the D36V28F5 is 2-3 mA; harmless, since it is on ACC.
