# Bridge parts list

What the permanent in-car bridge (`esp32-duet-tx/`) needs: iPhone now-playing over Bluetooth LE,
written to the 2012-14 iMID over DUET. Wiring and pin evidence are in [README.md](README.md)
("Wiring") and [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).
No CAN parts: the clock comes from the phone (Current Time Service), not B-CAN.

## The circuit in one picture

```
ACC 12 V ──fuse 1 A──┬──► Pololu buck (5 V out) ──5 V──┬──► ESP32 DevKit VIN
                     │                                  └──► SparkFun converter HV
                     │
                     └────────────────────────────────────────► iMID A30 / radio B14  (DUET_CONT)

ESP32 3V3 pin ──────────────► SparkFun converter LV

ESP32 GPIO17 (3.3 V) ──► SparkFun LV1 ═[channel 1]═ HV1 ── 5 V ──► iMID A29 / radio B5 (DUET_TX)

All grounds (buck GND, ESP32 GND, SparkFun GND) ──► bare chassis
```

SparkFun Logic Level Converter, BOB-12009, header pins as printed on the board (schematic
`Logic_Level_Bidirectional.pdf`, rev V01, sparkfun.com):

```
  Low-voltage side (JP1)          High-voltage side (JP2)
  LV1  ◄── ESP32 GPIO17           HV1  ──► DUET_TX (A29 / B5)
  LV2      unused, leave open     HV2      unused, leave open
  LV   ◄── ESP32 3V3              HV   ◄── 5 V from the buck
  GND  ◄── ground                 GND  ◄── ground (same ground; one is enough)
  LV3      unused, leave open     HV3      unused, leave open
  LV4      unused, leave open     HV4      unused, leave open
```

## Parts

| # | Part | Example | Why | Status |
|---|---|---|---|---|
| 1 | ESP32 with Bluetooth LE | ESP32 DevKit V1 (ESP-WROOM-32) | runs the sketch; GPIO17 = DUET TX | **in hand**, flashed with the bridge |
| 2 | 12 V → 5 V step-down with built-in protection (powers the ESP32 and the converter's HV side) | **Pololu D36V28F5** (#3782, ~$32): input up to 50 V, reverse-voltage protection up to 40 V, over-current, short-circuit and over-temperature shutoff (per pololu.com, 2026-12-20) | powers the ESP32 and the shifter from ACC; needs no extra diodes | to buy |
| 3 | Fuse + holder, 1 A | inline blade holder, or add-a-fuse if tapping the fuse box | protects the tap wire | to buy |
| 4 | 3.3 V → 5 V level shifter | **SparkFun Logic Level Converter – Bi-Directional (BOB-12009)**, 4 channels, one used | DUET_TX idles at 5.1 V, so the ESP32's 3.3 V output must be raised. Ready-made board, no extra parts; unused channels can be left open (each has its own 10 kΩ pull-ups) | **in hand** (bought 2026-12-23) |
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

### How the SparkFun converter drives DUET_TX

From SparkFun's schematic (MEASURED, i.e. read from the published schematic): each channel is one
BSS138 MOSFET, gate tied to LV, with a 10 kΩ pull-up to LV on the low side and a 10 kΩ pull-up to
HV on the high side.

- **Low bits:** the ESP32 pulls LV1 low and the MOSFET pulls HV1 hard to ground. Strong and fast.
- **High bits and idle:** the MOSFET turns off and the 10 kΩ resistor pulls HV1 up to 5 V. This
  is passive, unlike the FTDI adapter proven on the car, which drives 5 V actively.
- At 19200 baud a bit lasts 52 µs. The 10 kΩ pull-up only needs to charge the wire, so rising
  edges should take a few µs on an in-dash run (INFERRED: the wire's capacitance and the iMID
  input's load are not measured).
- During ESP32 boot GPIO17 floats, and the LV pull-up holds it high, which is DUET idle.
  Harmless.

**Check before trusting it (OPEN):**
1. On the bench, power the board (LV from the ESP32's 3V3, HV from 5 V), run the bridge sketch,
   and record HV1 with the logic analyzer. Frames should decode as 19200 8E1, the same as the
   FTDI captures.
2. In the car, with the bridge connected and nothing sending, A29 should read about 5 V to
   chassis.

What would overturn the plan: the iMID input loading the line enough that HV1 idles well below
5 V, or the edges slowing until frames fail to decode. The fallback is an SN74AHCT125N
(push-pull 5 V output, a DIP chip plus a 0.1 µF capacitor): tie unused inputs 5/9/12 to GND and
OE 4/10/13 to 5 V.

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
