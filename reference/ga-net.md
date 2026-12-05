# GA-Net — what it is, what it can carry, and how to listen to it

Research note, 2026-11-27. **Nothing here has been probed on the car yet.** Everything below is
either from Honda's own service-manual pin descriptions, from the published NEC part GA-Net is
built on, or from community reverse-engineering of the same bus in other Honda and Acura cars.

GA-Net is the *other* bus on the iMID's connector. It is not the now-playing path on this car —
[`../docs/01-duet-imid-bridge.md`](../docs/01-duet-imid-bridge.md) settles that by ablation —
but it is the only remaining candidate for two open questions, so it is worth having written
down before anyone spends money on hardware.

> **Doing the work?** The operational hand-off — turnkey in-car capture steps, the HU-firmware
> RE state, and the decision tree — is in [`../docs/notes/GA-Net-HANDOFF.txt`](../docs/notes/GA-Net-HANDOFF.txt).
> This file is the physical layer and prior art it builds on. (Update since this note was
> written: B_CAN is now **measured** empty of track text, so GA-Net is the now-playing path by
> elimination, not just a candidate — see the hand-off.)

## What it is

Honda's **GA-NET II**, carried on **NEC's IEBus** (Inter Equipment Bus): a two-wire
differential, multi-master, half-duplex bus. The silicon is a published part — the NEC/Renesas
µPD6708 — so the physical layer and framing are documented, not guessed.

Acura and Honda use **mode 0**:

| | mode 0 | mode 1 | mode 2 |
|---|---|---|---|
| Bit rate | ~3.9–4.1 kbit/s | ~17–18 kbit/s | ~26–27 kbit/s |
| Max data bytes per frame | **16** | 32 | 128 |

A frame carries a broadcast bit, a 12-bit master address, a 12-bit slave address, a control
field, a length byte, parity, and an acknowledge bit after each byte. So the **~490 bytes/second**
the raw bit rate implies is a ceiling nobody reaches; **250–350 bytes/second sustained** is the
realistic figure.

**GA-Net is slower than DUET.** DUET's 19,200 baud 8E1 gives a 1,745 B/s ceiling, and the link
is measured at 59–137 B/s in actual use. This is the single most counter-intuitive fact in this
file, and it is why "Honda moved to GA-Net in 2015 because it is faster" is backwards. See the
configuration table in [`../docs/01-duet-imid-bridge.md`](../docs/01-duet-imid-bridge.md): the
iMID's *job* shrank, so the dedicated cable went away.

## What Honda says it is for

The pin descriptions are unusually explicit. On the 2013 audio-navigation unit's connector C,
`GA+B` and `GA_GND` are **"Power source for XM receiver and HandsFreeLink control unit"**, and
`GA_AUDIO_L/R ±` are a separate **analog** audio pair feeding sound *from* those units back into
the head unit.

So GA-Net is Honda's **accessory control bus** — satellite radio, Bluetooth phone, and the iMID
hanging off it as one more accessory — with every accessory's audio kept analog on its own
twisted pair. A bus that was not trusted to carry audio is not a bus designed to carry bulk data.

## Pins

| Unit | Bus − | Bus + | Shield | Notes |
|---|---|---|---|---|
| iMID, 32P connector A | `A11` GA_BUS− (PNK) | `A27` GA_BUS+ (BLU) | `A12` SH_GA_BUS | present on **every** iMID variant |
| 2013 audio-navigation unit, 14P connector C | `C11` GA_BUS− (PNK) | `C12` GA_BUS+ (BLU) | `C4` SH_GA_BUS | also `C5` GA_SYS_ON, `C6` GA+B, `C10` GA_GND |
| 2015-16 display-audio unit, 12P connector D | `D1` GA BUS− | `D7` GA BUS+ | `D2` SH GA BUS | also `D8` GA SYS ON, `D12` GA+B, `D6` GA GND |

These are low-voltage differential signal lines, not an enable like `DUET_CONT`. **Meter them
to chassis before connecting anything anyway.**

## Why it matters to this project

Two open questions. The first needs the bus probed; the second may not.

1. **How does an iMID-owned source's metadata reach the head unit?** With an iPhone on the
   iMID's own USB port, the *head unit* transmits the iPod-family now-playing text on DUET —
   proven in the captures — yet the iMID is the USB host and sends nothing on DUET but ACKs. The
   text has to get to the head unit somehow, and GA-Net is the only path left on that connector.
   The CD ablation does not cover this, because a CD is a head-unit-owned source.
   **Test:** play from the iMID's own USB, unplug GA-Net at `A11`/`A27`, change tracks.
2. **Where does album artwork come from?** Narrowed hard on 2026-12-04. **DUET is eliminated by
   measurement** — zero unframed bytes across five iPod track changes — and **B_CAN is eliminated
   by ablation**: artwork still appeared with B_CAN disconnected, skipping from both the head unit
   and the phone. What is left is **GA-Net**, or **no bus at all** (the iMID drawing a tile it
   pulled from the phone over its own USB). On a *touchscreen* car the iMID has neither a USB port
   nor DUET, so there it would have to be GA-Net — but a 2 kB tile needs ~5–10 s at this bus's
   rate, which sits awkwardly against the 1–2 s lag observed on a one-display car.

**Ablation does not need the adapter.** Unplugging `A11`/`A27` and watching whether a *new*
track's art still appears is a connector pull, not a measurement. Build the comparator only if
that test says GA-Net carries the image and the bytes then need decoding.

## How to listen to it

**A logic analyzer on the bare pair will show you nothing.** IEBus signalling is differential
with a tiny swing:

- **≤ 20 mV** of difference = logic **1**
- **≥ 120 mV** of difference = logic **0**

A Saleae digital input threshold is over a volt. It will sit there reading a flat line.

What actually works, cheapest first:

1. **Meter first.** `A11` and `A27` to chassis. Confirm it is a low-voltage signal pair before
   anything else touches it.
2. **Comparator front-end.** An LM339 or LM393 across the pair with a threshold around 70 mV,
   TTL out into one logic-analyzer channel. This is what the IEBus community builds, and it is
   a few dollars of parts.
3. **Or the proper silicon** — a Renesas **HA12240** IEBus differential transceiver.
4. **Do not use a plain RS-485 receiver** (MAX485, SN65HVD11). Their ±200 mV threshold sits
   *above* the 120 mV logic-0 level.

Sample rate is a non-issue: bits are around **162 µs**, so 1 MS/s is already luxurious.

Differencing two Saleae *analog* channels in software is tempting and roughly 20 mV per count,
which makes a 120 mV swing about six counts. Too marginal to trust for a first look.

## Prior art

The link layer is solved and tooled. Honda's *message catalog* is not published anywhere.

- [NEC/Renesas µPD6708 datasheet](https://www.renesas.com/en/document/dst/upd6708-data-sheet) —
  the bus itself: modes, bit rates, frame format.
- [AVCLAN-Mockingboard](https://github.com/halleysfifthinc/AVCLAN-Mockingboard) — emulates a CD
  changer on Toyota's AVC-LAN, which is IEBus too. **Ships a Wireshark IEBus dissector.**
- [flux242's AVC-LAN/IEBus sniffer](http://flux242.blogspot.com/2007/09/avclan-iebus-sniffer-and-device.html)
  — sniffer plus device emulator, with schematics.
- [Hacking GA-NET to get touchscreen coordinates](https://acurazine.com/forums/audio-video-electronics-navigation-22/%5Bworking-%5D-hacking-ga-net-iebus-get-touchscreen-coordinates-346909/page7/)
  — Honda-specific and marked working; also the source for "Acura/Honda use mode 0".
- [Reversing the Acura/Honda CD changer protocol](https://www.eevblog.com/forum/projects/reversing-acurahonda-cd-changer-protocol/)
  — decoded master/slave addresses, control bits and payloads.
- [Honda navi replacement over IEBus](https://borkedlabs.com/blog/2014/05-29-honda-navi-replacement-iebus/)
  — measured roughly 162 µs per bit on a Honda bus.

Nobody has published a now-playing or artwork message set. That part would be from scratch —
but unlike DUET, the framing and bit coding arrive already solved.
