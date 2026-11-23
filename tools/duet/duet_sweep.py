#!/usr/bin/env python3
"""
Re-audit a whole directory of Saleae CSV captures against the current decoder.

Why this exists: when the physical layer turned out to be 8E1 rather than 8N1, the obvious
worry was that every earlier decode had been quietly wrong. This answers that in one run --
it decodes EVERY channel of EVERY capture (not just the busiest one), checks every frame's
checksum and length rule, verifies the 8E1 parity/stop bits directly, and prints anything the
classifier could not name. A clean run is the evidence behind the frame tables in
reference/duet-nowplaying-protocol.md.

As of 2026-11-23, over the 13 captures in ~/Documents/CR-V Radio and its "Saleae Logic
captures" folder: 1,122 checksum-valid frames, 0 unclassified, 0 length-rule violations,
34,490 byte frames with 5 parity errors (all in inter-frame noise on two glitched channels).

Usage: python3 duet_sweep.py <dir-or-csv> [more...]
"""
import sys, os, glob, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duet_decode as D

MIN_EDGES = 50          # below this a channel is dead or unprobed, not worth decoding


def paths(args):
    out = []
    for a in args:
        out += sorted(glob.glob(os.path.join(a, "*.csv"))) if os.path.isdir(a) else [a]
    return out


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    kinds, ops, srcs = collections.Counter(), collections.Counter(), collections.Counter()
    fields = collections.Counter()
    unnamed = collections.defaultdict(list)
    lenbad = []
    nbytes = nparity = nstop = nframes = nok = 0

    for path in paths(sys.argv[1:]):
        name = os.path.basename(path)
        try:
            h, data = D.load(path)
        except Exception as e:
            print("!! %s: %s" % (name, e))
            continue
        print("\n=== %s  (%d rows)" % (name, len(data)))
        for ci in range(1, len(data[0])):
            if sum(1 for i in range(1, len(data)) if data[i][ci] != data[i - 1][ci]) < MIN_EDGES:
                continue
            tt, ll = D.transitions(data, ci)
            tt, ll, dropped = D.deglitch(tt, ll)
            nb, pbad, sbad = D.frame_quality(tt, ll)
            B, TS = D.uart_bytes(tt, ll)
            label = "ch%d %-10s" % (ci, h[ci].strip())
            if B and set(B) == {0x06}:
                print("  %s ACK wire: %d x 0x06" % (label, len(B)))
                continue
            frames = D.dle_frames(B, TS)
            if not frames:
                print("  %s %d bytes, NO FRAMES (unprobed, noise, or too low a sample rate)"
                      % (label, len(B)))
                continue
            # Only count parity on channels that actually frame -- elsewhere the "bytes" are noise.
            nbytes += nb; nparity += pbad; nstop += sbad
            good = [(ts, p) for ts, p, ck in frames if ck == D.checksum(p)]
            nframes += len(frames); nok += len(good)
            print("  %s %d frames, %d ck-ok (%.0f%%) | %d byte frames, %d bad parity, %d bad stop"
                  % (label, len(frames), len(good), 100.0 * len(good) / len(frames), nb, pbad, sbad))
            for ts, p in good:
                if p and p[0] + 1 != len(p):
                    lenbad.append((name, ci, ts, p.hex(' ')))
                op = p[1] if len(p) > 1 else -1
                ops[op] += 1
                kind, _ = D.classify(p)
                kinds[kind] += 1
                if kind == "OTHER" and len(unnamed[(op, len(p))]) < 3:
                    unnamed[(op, len(p))].append((name, ci, p.hex(' ')))
                if kind == "NOWPLAYING":
                    fields[(p[2], p[5])] += 1
                if op == 0x30 and len(p) > 2:
                    srcs[p[2]] += 1

    print("\n\n########## TOTALS")
    print("frames: %d, %d checksum-OK (%.1f%%)" % (nframes, nok, 100.0 * nok / nframes if nframes else 0))
    print("8E1:    %d byte frames, %d bad parity, %d bad stop bit" % (nbytes, nparity, nstop))
    print("length rule (len+1 == payload): %d violations" % len(lenbad))
    for r in lenbad[:10]:
        print("   ", r)
    print("\nframe kinds:")
    for k, n in kinds.most_common():
        print("  %-14s %6d" % (k, n))
    print("\nop 0x30 source byte:")
    for v, n in sorted(srcs.items()):
        print("  %02x  %6d  %s" % (v, n, D.SRC.get(v, "UNKNOWN")))
    print("\nnow-playing (sub-type, field type):")
    for (sub, t), n in sorted(fields.items()):
        print("  sub %02x field %02x  %5d  %s" % (sub, t, n, D.TYPE.get(t, "?")))
    if unnamed:
        print("\n!!! UNCLASSIFIED frames -- the classifier needs a new rule:")
        for sig in sorted(unnamed):
            print("  op %02x len %d" % sig)
            for f, ci, hx in unnamed[sig]:
                print("      %-40s ch%d  %s" % (f[:40], ci, hx))
    else:
        print("\nUnclassified frames: NONE.")


if __name__ == "__main__":
    main()
