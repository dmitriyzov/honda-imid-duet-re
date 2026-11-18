#!/usr/bin/env python3
"""
Decode a Saleae CSV capture of a Honda DUET line (HU <-> 2012-14 iMID).

DUET physical layer: async serial, 19200 baud, 8N1, idle HIGH.
Framing: DLE/STX/ETX  ->  10 02  <payload...>  10 03  <checksum>
         (a 0x10 inside the payload is byte-stuffed as 10 10)
Checksum: 0x13 XOR (XOR of all payload bytes).
Now-playing payload: 46 50 03 01 00 <type> 04 <ASCII text> <00 pad>
         type 0x41=Title, 0x40=Album, 0x42=Artist (type with no 04/text = clear that field).
Other HU->iMID frames: 29 30... = status heartbeat (~1.5s; presence/track-index/elapsed),
         0b 50 12 0a... = clock-set (HU "setup>adjust clock"; value enc TBD).
Reply wire (iMID->HU): single 0x06 (ACK) per frame.

Full spec: reference/duet-nowplaying-protocol.md
Usage: python3 -I duet_decode.py <capture.csv> [channel_column_index]
       (auto-picks the busiest channel if no index given)
"""
import csv, bisect, sys
from collections import defaultdict

BAUD = 19200
BIT  = 1.0 / BAUD      # ~52.08 us
TYPE = {0x41: "TITLE", 0x40: "ALBUM", 0x42: "ARTIST"}

def load(path):
    T, cols = [], None; data = []
    with open(path) as f:
        r = csv.reader(f); h = next(r)
        for row in r: data.append(row)
    return h, data

def transitions(data, ci):
    T = [float(r[0]) for r in data]; L = [int(r[ci]) for r in data]
    tt = [T[0]]; ll = [L[0]]
    for i in range(1, len(L)):
        if L[i] != L[i-1]: tt.append(T[i]); ll.append(L[i])
    return tt, ll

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
        fi = bisect.bisect_left(fe, t0 + 9 * bit)   # skip to next frame's start edge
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

def classify(payload):
    if payload[:5] == b'\x46\x50\x03\x01\x00' and len(payload) > 5:
        typ = TYPE.get(payload[5], "FIELD_%02x" % payload[5])
        txt = payload[7:].split(b'\x00')[0].decode('latin1') if len(payload) > 7 and payload[6] == 0x04 else ""
        return "NOWPLAYING", "%s=%r" % (typ, txt)
    if payload[:4] == b'\x29\x30\x03\x00': return "STATUS", payload[4:].hex(' ')
    if payload[:4] == b'\x0b\x50\x12\x0a': return "CLOCK",  payload[4:].hex(' ')
    return "OTHER", payload[:16].hex(' ')

def main():
    if len(sys.argv) < 2:
        print(__doc__); sys.exit(1)
    h, data = load(sys.argv[1])
    if len(sys.argv) > 2:
        ci = int(sys.argv[2])
    else:
        ci = max(range(1, len(data[0])),
                 key=lambda c: sum(1 for i in range(1, len(data)) if data[i][c] != data[i-1][c]))
    print("# column %d (%s)" % (ci, h[ci].strip()))
    tt, ll = transitions(data, ci)
    B, TS = uart_bytes(tt, ll)
    # If the channel is just repeated 0x06, it's the ACK reply wire.
    if B and set(B) == {0x06}:
        print("# reply/ACK wire: %d x 0x06 (iMID acknowledges each HU frame)" % len(B)); return
    frames = dle_frames(B, TS)
    print("# %d DLE frames" % len(frames))
    for ts, c, ck in frames:
        kind, desc = classify(c)
        ok = "ok" if ck == checksum(c) else "BAD(calc=%02x)" % checksum(c)
        print("%8.3f  %-10s ck=%s  %s" % (ts, kind, ok, desc))

if __name__ == "__main__":
    main()
