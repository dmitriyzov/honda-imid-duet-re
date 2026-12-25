# Bridge parts list

What the permanent in-car bridge (`esp32-duet-tx/`) needs: iPhone now-playing over Bluetooth LE,
written to the 2012-14 iMID over DUET. Wiring and pin evidence are in [README.md](README.md)
("Wiring") and [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md).
No CAN parts: the clock comes from the phone (Current Time Service), not B-CAN.

## The circuit in one picture

![Bridge wiring diagram](wiring.svg)

Every connection, wire by wire:

| From | To | Carries |
|---|---|---|
| ACC +12 V (switched) | 1 A fuse | 12 V |
| fuse | Pololu buck VIN | 12 V |
| fuse | iMID A30 / radio B14 (`DUET_CONT`) | 12 V |
| buck VOUT | ESP32 VIN | 5 V |
| buck VOUT | SparkFun HV | 5 V |
| ESP32 3V3 | SparkFun LV | 3.3 V |
| ESP32 GPIO17 | SparkFun LV1 | data, 3.3 V |
| SparkFun HV1 | iMID A29 / radio B5 (`DUET_TX`) | data, 5 V |
| ESP32 GND | SparkFun GND (either one; they are joined) | ground |
| buck GND, ESP32 GND | bare chassis (ring terminal) | ground |
| *optional:* iMID A13 / radio B4 (`DUET_RX`) | SparkFun HV2 | iMID replies, 5 V |
| *optional:* SparkFun LV2 | ESP32 GPIO16 | iMID replies, 3.3 V |

Pin names are as printed on the SparkFun BOB-12009 (schematic `Logic_Level_Bidirectional.pdf`,
rev V01). Channel 2 (LV2/HV2) may carry the optional `DUET_RX` line (see below). Leave LV3-4 and
HV3-4 unconnected.

### Bench version (no buck converter, iMID on a bench supply)

![Bench wiring diagram](wiring-bench.svg)

| From | To | Carries |
|---|---|---|
| bench PSU + (~12 V) | iMID A16 `+B_BACK_UP` and A30 `DUET_CONT` | 12 V |
| bench PSU − | iMID A10 `GND` | ground |
| laptop USB | ESP32 USB socket | 5 V power + serial log |
| ESP32 5V / VIN pin (USB 5 V) | SparkFun HV | 5 V |
| ESP32 3V3 | SparkFun LV | 3.3 V |
| ESP32 GND | SparkFun GND, **and** iMID A10 `GND` / PSU − | the one shared ground |
| ESP32 GPIO17 | SparkFun LV1 | data, 3.3 V |
| SparkFun HV1 | iMID A29 `DUET_TX` | data, 5 V |
| *optional:* iMID A13 `DUET_RX` | SparkFun HV2 | iMID replies, 5 V |
| *optional:* SparkFun LV2 | ESP32 GPIO16 | iMID replies, 3.3 V |

To reach the iMID's music screen on the bench, touch a 330 Ω resistor briefly between A7
`TFT_INFO` and A23 `REMOTE_SW_GND`. This stands in for the steering-wheel DISPLAY button. Unplug
any USB-TTL adapter from A29/A13 first, so that two transmitters never share the line.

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

**Optional:** `DUET_RX` (A13). The bridge works without it: the iMID does not need to be heard,
and the Metra HDCC never listens. Connected, it only lets the log count the iMID's ACKs.
- **The safe way to connect it is SparkFun channel 2.** Wire A13 to HV2 and LV2 to GPIO16. That
  channel is the divider and clamp this line needs: if HV2 is pulled above 5 V, the BSS138 turns
  off (its gate is tied to LV), and LV2 stays at 3.3 V on its own pull-up. INFERRED from the
  schematic.
- **Worst case:** about 0.3 mA leaks back into the 5 V rail through the HV-side 10 kΩ.
- The **8.2 V** once seen on this line was measured with the adapter's ground floating, not
  with a good shared ground.
- **Never wire A13 straight to a GPIO.**

No SN65HVD230 / CAN parts are needed (the clock comes from the phone).

## Open before install

- **Where to tap the harness.** The bridge needs `A29` (DUET_TX), `A30` (DUET_CONT) and ACC.
  Whether the old radio's connector B (B5/B14) is still reachable behind the CarPlay head unit,
  or the taps go at the iMID's 32P connector, depends on how the current head unit's harness
  is adapted. Decide with the dash apart.
- **DUET_CONT current.** It is a ~12 V wake/enable driven from ACC by the stock radio; its draw
  is not measured but is expected to be small. It shares the 1 A fused ACC feed.
- **Idle current** of the D36V28F5 is 2-3 mA; harmless, since it is on ACC.
