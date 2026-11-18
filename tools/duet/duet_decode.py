#!/usr/bin/env python3
"""
Decode a Saleae CSV capture of a Honda DUET line (HU <-> 2012-14 iMID).

DUET physical layer: async serial, 19200 baud, 8N1, idle HIGH.
Framing: DLE/STX/ETX  ->  10 02  <payload...>  10 03  <checksum>
         (a 0x10 inside the payload is byte-stuffed as 10 10)
Checksum: 0x13 XOR (XOR of all payload bytes).

Every payload is <len> <op> <data...> where len = the number of bytes after it
(so len+1 == payload length -- holds for 134/134 captured frames) and op is the message
opcode. op 0x50 = display/info (sub-type at byte 2: 0x03 now-playing text, 0x12 clock),
op 0x30 = status, op 0x3a = minute tick, op 0xd4/0xd7 = iMID -> HU.

Now-playing payload: 46 50 03 01 00 <type> 04 <ASCII text> <00 pad>, always 71 bytes.
         type 0x41=Title, 0x40=Album, 0x42=Artist (type with no 04/text = clear that field).
BOTH wires carry framed messages and BOTH sides ACK with 0x06. The iMID brings the link
up by sending op 0xd4 every ~320 ms until the head unit answers.

NOTE ON GLITCHES. These captures contain single-sample spikes (~40 ns at 24 MS/s) that
look like UART start bits and shift the whole byte stream. They must be filtered or the
decode silently produces plausible-but-wrong bytes: on `key in, key on, adjust clock.csv`
filtering takes the checksum pass rate from 38% to 100%. A transition is therefore only
accepted once the new level has held for MIN_WIDTH of a bit time.

Full spec: reference/duet-nowplaying-protocol.md
Usage: python3 -I duet_decode.py <capture.csv> [channel_column_index] [--raw]
       (auto-picks the busiest channel if no index given)
"""
import csv, bisect, sys

BAUD = 19200
BIT  = 1.0 / BAUD      # ~52.08 us
MIN_WIDTH = 0.25       # drop transitions that don't hold this fraction of a bit
TYPE = {0x41: "TITLE", 0x40: "ALBUM", 0x42: "ARTIST"}

def load(path):
    with open(path) as f:
        r = csv.reader(f); h = next(r)
        return h, [row for row in r]

def transitions(data, ci):
    T = [float(r[0]) for r in data]; L = [int(r[ci]) for r in data]
    tt = [T[0]]; ll = [L[0]]
    for i in range(1, len(L)):
        if L[i] != L[i-1]: tt.append(T[i]); ll.append(L[i])
    return tt, ll

def deglitch(tt, ll, minw=MIN_WIDTH*BIT):
    """Accept a transition only if the new level holds for at least minw."""
    ot = [tt[0]]; ol = [ll[0]]; n = len(tt); i = 1; dropped = 0
    while i < n:
        nxt = tt[i+1] if i+1 < n else tt[-1] + 1.0
        if nxt - tt[i] >= minw:
            if ll[i] != ol[-1]: ot.append(tt[i]); ol.append(ll[i])
        else:
            dropped += 1
        i += 1
    return ot, ol, dropped

def uart_bytes(tt, ll, bit=BIT):
    """8N1 LSB-first, idle high. Start = falling edge; sample each bit at its centre."""
    def lvl(t):
        k = bisect.bisect_right(tt, t) - 1
        return ll[k] if k >= 0 else 1
    fe = [tt[k] for k in range(1, len(tt)) if ll[k] == 0 and ll[k-1] == 1]
    out = bytearray(); ts = []; fi = 0
    while fi < len(fe):
        t0 = fe[fi]; b = 0
        for d in range(8):
            if lvl(t0 + (1.5 + d) * bit): b |= 1 << d
        out.append(b); ts.append(t0)
        fi = bisect.bisect_left(fe, t0 + 9.4 * bit)   # skip to next frame's start edge
    return bytes(out), ts

def dle_frames(B, TS):
    """Parse 10 02 ... 10 03 <cksum>, de-stuffing 10 10 -> 10. Returns (time, payload, cksum)."""
    frames = []; i = 0
    while i < len(B) - 1:
        if B[i] == 0x10 and B[i+1] == 0x02:
            j = i + 2; c = bytearray()
            while j < len(B) - 1:
                if B[j] == 0x10 and B[j+1] == 0x10: c.append(0x10); j += 2; continue
                if B[j] == 0x10 and B[j+1] == 0x03:
                    ck = B[j+2] if j+2 < len(B) else None
                    frames.append((TS[i], bytes(c), ck)); i = j + 3; break
                c.append(B[j]); j += 1
            else: break
        else: i += 1
    return frames

def checksum(payload):
    x = 0
    for b in payload: x ^= b
    return x ^ 0x13

def bcd(b):
    return "%d%d" % (b >> 4, b & 0xf) if (b >> 4) < 10 and (b & 0xf) < 10 else "??(%02x)" % b

# iMID -> HU opcodes, seen only in the key-on capture.
RX_OPS = {0xd4: "POLL", 0xd7: "REPORT"}

def classify(p):
    if len(p) > 1 and p[1] in RX_OPS:
        return "iMID:" + RX_OPS[p[1]], p[2:].hex(' ')
    if p[:5] == b'\x46\x50\x03\x01\x00' and len(p) > 5:
        typ = TYPE.get(p[5], "FIELD_%02x" % p[5])
        txt = p[7:].split(b'\x00')[0].decode('latin1') if len(p) > 7 and p[6] == 0x04 else ""
        return "NOWPLAYING", "%-6s=%r%s" % (typ, txt, "" if txt else " (clear)")
    if p[:4] == b'\x29\x30\x03\x00' and len(p) >= 42:
        return "STATUS", "track=%d elapsed=%ds fields=%s%s" % (
            p[11], p[14], p[35:38].hex(' '), "  CHANGING" if p[39] & 0x80 else "")
    if p[:4] == b'\x0b\x50\x12\x0a' and len(p) >= 12:
        f = p[6]
        return "CLOCK", "%s:%s  state=%02x [%s%s%s sel=%d]" % (
            bcd(p[9]), bcd(p[10]), f,
            "edit " if f & 0x80 else "", "adjust " if f & 0x40 else "",
            "up" if f & 0x20 else ("down" if f & 0x40 else ""), f & 0x0f)
    if p[:2] == b'\x05\x3a' and len(p) == 6:
        return "MINUTE", "mm=%s flag=%02x" % (bcd(p[4]), p[2])
    return "OTHER", p[:16].hex(' ')

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    raw  = '--raw' in sys.argv
    if not args:
        print(__doc__); sys.exit(1)
    h, data = load(args[0])
    if len(args) > 1:
        ci = int(args[1])
    else:
        ci = max(range(1, len(data[0])),
                 key=lambda c: sum(1 for i in range(1, len(data)) if data[i][c] != data[i-1][c]))
    tt, ll = transitions(data, ci)
    tt, ll, dropped = deglitch(tt, ll)
    B, TS = uart_bytes(tt, ll)
    print("# column %d (%s): %d glitch edges dropped, %d bytes" % (ci, h[ci].strip(), dropped, len(B)))
    # If the channel is just repeated 0x06, it's the ACK reply wire.
    if B and set(B) == {0x06}:
        print("# reply/ACK wire: %d x 0x06 (iMID acknowledges each HU frame)" % len(B)); return
    frames = dle_frames(B, TS)
    nok = sum(1 for _, c, ck in frames if ck == checksum(c))
    print("# %d DLE frames, %d checksum-OK (%.0f%%)"
          % (len(frames), nok, 100.0 * nok / len(frames) if frames else 0))
    if not frames:
        print("# no framed data on this channel -- probe not connected, or not a DUET line")
        return
    nlen = sum(1 for _, c, _ in frames if c and c[0] + 1 == len(c))
    if nlen != len(frames):
        print("# WARNING: %d frames violate len == byte0 + 1" % (len(frames) - nlen))
    for ts, c, ck in frames:
        kind, desc = classify(c)
        ok = "ok" if ck == checksum(c) else "BAD(calc=%02x)" % checksum(c)
        print("%8.3f  %-12s op=%02x len=%-3d ck=%s  %s"
              % (ts, kind, c[1] if len(c) > 1 else 0, len(c), ok, desc))
        if raw: print("                                      %s" % c.hex(' '))

if __name__ == "__main__":
    main()
