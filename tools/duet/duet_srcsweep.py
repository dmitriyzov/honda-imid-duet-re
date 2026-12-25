#!/usr/bin/env python3
"""
Live source sweep: step byte 2 of the op 0x30 status (the source selector) through a range of
values and watch what the iMID shows for each.

The iMID picks its screen from byte 2 AND the status frame's length, so the sweep can use
either template:
  --tmpl disc   len 42, as the 2026-11-22 sweep (0x03 = Disc, 0x04 = iPod icon without text)
  --tmpl ipod   len 32, the iPod/USB family (0x06 = iPod with text)
  --tmpl both   (default) the disc range, then the ipod range, in one run

STEP MARKER: the track-number field is set to the step's value in decimal (0x1a -> 26), so
wherever the screen shows a track counter, it also says which value is live. Each step is
announced here with a timestamp. Film the screen, then match the video to this log.

Each value is held for --hold seconds with the status resent once a second, as a head unit does.
Nothing else is sent (no text, no keep-alive), so whatever appears comes from byte 2 alone.

  python3 duet_srcsweep.py --port /dev/cu.usbserial-XXXX --tmpl disc --from 0 --to 0x1f
  python3 duet_srcsweep.py --dry-run --tmpl ipod --from 0 --to 3

Run with plain python3 (not -I) so that pyserial is found.
"""
import sys, os, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duet_encode as E

BAUD = 19200


# --bits: flip ONE bit of the iPod status (len 32) per step, to find unmapped indicators such as
# shuffle / repeat. Byte 30 first (only bit 0x40 is known; the stock HU also sets 0x02-0x10),
# then the unmapped zero / fixed bytes. Bytes 2, 7, 9-16, 22-26 and 31 are mapped and left alone.
BIT_STEPS = ([(30, m) for m in (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x80)]
             + [(b, 1 << k) for b in (27, 28, 29, 17, 18, 3, 4, 5, 6) for k in range(8)]
             # steps 80+: the 0xff filler bytes (clearing a bit of 0xff)
             + [(b, 1 << k) for b in (19, 20, 21, 8, 11, 14) for k in range(8)])


def bit_frame(step, byte, mask):
    p = bytearray(E.ipod_status(track=step, total=99, percent=50, show_count=True))
    p[byte] ^= mask
    return E.wrap(bytes(p))


def frame(tmpl, value):
    if tmpl == "disc":
        p = bytearray(E.status(track=value % 100))
    else:
        p = bytearray(E.ipod_status(track=value, total=0x3f, percent=50, show_count=True))
    p[2] = value
    return E.wrap(bytes(p))


def main():
    ap = argparse.ArgumentParser(description="Sweep the iMID's source byte (op 0x30 byte 2).")
    ap.add_argument("--port")
    ap.add_argument("--tmpl", choices=("disc", "ipod", "both"), default="both",
                    help="both = the disc range, then the ipod range, in one run (default)")
    ap.add_argument("--from", dest="lo", type=lambda v: int(v, 0), default=0)
    ap.add_argument("--to", dest="hi", type=lambda v: int(v, 0), default=0x1f)
    ap.add_argument("--hold", type=float, default=5.0, help="seconds per value (default 5)")
    ap.add_argument("--bits", action="store_true",
                    help="instead of the source sweep: put a fake iPod track up, then flip one "
                         "bit of the iPod status per step (%d steps); the track counter shows "
                         "the step number" % len(BIT_STEPS))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    ser = None
    if not a.dry_run:
        import serial
        ser = serial.Serial(a.port, BAUD, bytesize=8, parity="E", stopbits=1, timeout=0)

    def put(f):
        if a.dry_run:
            print("          " + f.hex(" "))
        else:
            ser.write(f); ser.flush(); ser.read(256)

    if a.bits:
        print("bit sweep: %d steps, %.1f s each (~%.0f s total)"
              % (len(BIT_STEPS), a.hold, len(BIT_STEPS) * a.hold))
        put(E.wrap(E.ipod_status(track=0, total=99, percent=50, show_count=True, boundary=True)))
        for fld, txt in ((E.IPOD_TITLE, "Bit sweep"), (E.IPOD_ALBUM, "Shuffle/Repeat hunt"),
                         (E.IPOD_ARTIST, "DUET")):
            time.sleep(0.01); put(E.wrap(E.ipod_nowplaying(fld, txt)))
        t0 = time.monotonic()
        try:
            for i, (byte, mask) in enumerate(BIT_STEPS, 1):
                f = bit_frame(i, byte, mask)
                print("%7.1f s  step %2d: byte %2d ^= 0x%02x" % (time.monotonic() - t0, i, byte, mask),
                      flush=True)
                if a.dry_run:
                    put(f); continue
                end = time.monotonic() + a.hold
                while time.monotonic() < end:
                    put(f)
                    time.sleep(min(1.0, max(0.0, end - time.monotonic())))
        except KeyboardInterrupt:
            print("stopped")
        print("%7.1f s  done" % (time.monotonic() - t0))
        return

    tmpls = ("disc", "ipod") if a.tmpl == "both" else (a.tmpl,)
    n = (a.hi - a.lo + 1) * len(tmpls)
    print("template %s, values 0x%02x..0x%02x, %.1f s each (~%.0f s total)"
          % ("+".join(tmpls), a.lo, a.hi, a.hold, n * a.hold))
    t0 = time.monotonic()
    try:
        for tm, v in [(tm, v) for tm in tmpls for v in range(a.lo, a.hi + 1)]:
            f = frame(tm, v)
            print("%7.1f s  %-4s byte2 = 0x%02x  (counter shows %d)"
                  % (time.monotonic() - t0, tm, v, v % 100 if tm == "disc" else v), flush=True)
            if a.dry_run:
                print("          " + f.hex(" "))
                continue
            end = time.monotonic() + a.hold
            while time.monotonic() < end:
                ser.write(f); ser.flush()
                ser.read(256)                      # drain the iMID's ACKs and polls
                time.sleep(min(1.0, max(0.0, end - time.monotonic())))
    except KeyboardInterrupt:
        print("stopped")
    print("%7.1f s  done" % (time.monotonic() - t0))


if __name__ == "__main__":
    main()
