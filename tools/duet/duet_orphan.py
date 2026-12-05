#!/usr/bin/env python3
"""duet_orphan.py <capture.csv> [capture.csv ...]

Is there ANY traffic on DUET that is not a well-formed frame?

This is the test that eliminated DUET as the album-artwork path. The frame
decoder in duet_decode.py skips whatever it does not recognise, so "the
decoder found no artwork" proves nothing on its own -- the image could in
principle arrive in some other framing the decoder walks straight past.

So this script ignores meaning entirely. It re-walks the raw byte stream,
marks every byte that belongs to a DLE/STX..DLE/ETX frame, and reports the
bytes left over. A bulk transfer has to show up here as a long back-to-back
run of unframed bytes.

Result on 'ipod track switches.csv' and 'ipod track switches 2.csv'
(2026-12-04, five iPod track changes between them): ZERO unframed bytes on
DUET_RX (the head unit's line), in both captures. There is no hidden channel.
Whatever draws the artwork tile, it is not DUET.

Reading the output: on DUET_TX every byte is reported as an orphan, and that
is correct, not a finding. The iMID's only transmission is a bare 0x06 ACK,
which carries no DLE/STX framing by design -- so expect '56 bytes outside any
frame, values: 06 x56, longest run 1'. A real bulk transfer looks nothing like
that: it would be a run of hundreds of mixed-value bytes back to back.

Usage mirrors duet_decode.py: pass Saleae CSV exports. Columns 1 and 2 are
tried as DUET_RX / DUET_TX.
"""
import sys, os
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import duet_decode as D


def report(path):
    print("=" * 70)
    print(os.path.basename(path))
    h, data = D.load(path)
    for ci in (1, 2):
        tt, ll = D.transitions(data, ci)
        tt, ll, dropped = D.deglitch(tt, ll)
        B, TS = D.uart_bytes(tt, ll)
        if not B:
            print("  col %d (%s): no bytes" % (ci, h[ci].strip()))
            continue
        dur = TS[-1] - TS[0] if len(TS) > 1 else 0

        # Walk the byte stream exactly as the framer does, marking membership.
        inside = [False] * len(B)
        i = nf = maxpay = 0
        while i < len(B) - 1:
            if B[i] == 0x10 and B[i + 1] == 0x02:
                j = i + 2
                while j < len(B) - 1:
                    if B[j] == 0x10 and B[j + 1] == 0x10:   # stuffed 0x10
                        j += 2
                        continue
                    if B[j] == 0x10 and B[j + 1] == 0x03:   # end of frame
                        for k in range(i, min(j + 3, len(B))):
                            inside[k] = True
                        nf += 1
                        maxpay = max(maxpay, j - (i + 2))
                        i = j + 3
                        break
                    j += 1
                else:
                    break
                continue
            i += 1

        orph = [(TS[k], B[k]) for k in range(len(B)) if not inside[k]]
        print("  col %d (%-9s): %5d bytes over %6.2f s = %6.1f B/s | %3d frames "
              "| largest payload %d B"
              % (ci, h[ci].strip(), len(B), dur, len(B) / dur if dur else 0, nf, maxpay))
        print("      bytes OUTSIDE any frame: %d (%.1f%%)"
              % (len(orph), 100.0 * len(orph) / len(B)))
        if orph:
            c = Counter(b for _, b in orph)
            print("      their values:",
                  ", ".join("%02x x%d" % (v, n) for v, n in c.most_common(8)))
            # Longest run of orphans spaced under 5 ms apart = a bulk transfer.
            run = best = 1
            bt = orph[0][0]
            for k in range(1, len(orph)):
                if orph[k][0] - orph[k - 1][0] < 0.005:
                    run += 1
                else:
                    if run > best:
                        best, bt = run, orph[k - 1][0]
                    run = 1
            best = max(best, run)
            print("      longest back-to-back orphan run: %d bytes (near t=%.3f s)"
                  % (best, bt))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for p in sys.argv[1:]:
        report(p)
