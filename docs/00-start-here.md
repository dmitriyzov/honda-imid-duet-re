# Start here

An index by what you're trying to do, not by what we happened to look at.

## "I want to send Now Playing text to the 2012–14 iMID"

1. [../reference/duet-nowplaying-protocol.md](../reference/duet-nowplaying-protocol.md) —
   the **decoded** wire protocol: physical layer, DLE/STX/ETX framing, the payload, the
   type byte, the checksum, worked examples. This is the thing you implement.
2. [01-duet-imid-bridge.md](01-duet-imid-bridge.md) — the bridge plan end to end: which
   wire, what else is on the bus, the presence heartbeat, the ACK reply, and the open
   questions (clock value encoding, exact pad length).
3. [../tools/duet/duet_decode.py](../tools/duet/duet_decode.py) — feed it a Saleae CSV and
   it prints each frame decoded and checksum-checked. Use it to validate your own captures.

## "I want to wire up a capture"

1. [../reference/duet-pinout.csv](../reference/duet-pinout.csv) — iMID 32P + radio 20P pins,
   wire colours, roles.
2. [notes/DUET-Bench-Bringup-Checklist.txt](notes/DUET-Bench-Bringup-Checklist.txt) — bench
   power pins, voltage safety (DUET_CONT is static ~12 V — don't feed it to a 5 V analyzer).

## "I want to understand the hardware"

- [notes/StockRadio-Hardware-IDs.txt](notes/StockRadio-Hardware-IDs.txt) — the 39100-T0A
  radio chips; the V850ES/SJ3 is the DUET source / dump target.
- [notes/iMID-JCI-QNX-Findings.txt](notes/iMID-JCI-QNX-Findings.txt) — the iMID is a JCI
  SH7761 / QNX / ETFS unit; how its firmware can (reportedly) be obtained.

## "I want the receiver-side route"

The iMID firmware holds the DUET *parser*. Static analysis of it could confirm the exact
accepted fields and the presence handshake without more hardware captures. See the iMID
firmware section in [01-duet-imid-bridge.md](01-duet-imid-bridge.md).

## "I want to know what is NOT known"

- Clock **value** encoding in the `0b 50 12 0a` frames — capture a *known* time to crack it.
- An explicit "HU present" **bit** (vs. the heartbeat's mere presence) — needs a
  HU-unplugged capture to diff.
- Exact payload **pad length** the iMID expects — start by sending `header+type+04+text`,
  pad with `00` only if the iMID is picky.
- Where the bridge reads CarPlay's title/artist/album — that lives on the **B_CAN** side in
  the sibling [honda-sasanqua-re](https://github.com/dmitriyzov/honda-sasanqua-re) repo.

## How to read these documents

Findings are marked **Verified** (checked against a capture, with the bytes given),
**Inferred** (reasoned, not directly confirmed), or **Open** (not known). Keep those
markers honest.
