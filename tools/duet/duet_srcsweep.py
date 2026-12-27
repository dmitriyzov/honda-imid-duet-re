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

INTERACTIVE (-i): step through the list yourself instead of on a timer. Works with --bits or
with the source sweep:
  python3 duet_srcsweep.py --port /dev/cu.usbserial-XXXX --bits -i
  python3 duet_srcsweep.py --port /dev/cu.usbserial-XXXX --tmpl ipod -i
Keys:
  Up / Down      next / previous step (sent at once)
  Right / Left   10 steps forward / back
  Enter          send the current step again, once more (for "does repeating it do anything?")
  space          toggle between the current step and the unmodified base frame (bits mode)
  t              resend the fake track text, then the current step. The text is sent only
                 at start-up, so after a step that blanks it, later steps show empty fields
                 until you press t
  k              keep-alive on/off: resend the current frame every second, as a head unit
                 does (default on). Turn it off to send only on keypresses
  g              go to a step: type its number, then Enter
  h              this help        q / Ctrl-C   quit
Each line shows the step, what changed, how many bytes the iMID sent back since the last
line, and (with -v) the frame in hex. The port stays open the whole time, which also avoids
the FT232R "reopen fails until replug" problem on macOS.

Run with plain python3 (not -I) so that pyserial is found.
"""
import sys, os, time, argparse, select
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


KEYS_HELP = ("keys: Up/Down step  Right/Left 10 steps  Enter resend  space base/step  "
             "t resend track text  k keep-alive  g goto  h help  q quit")


def read_key(fd, timeout):
    """One keypress from a cbreak-mode tty: 'up', 'down', 'left', 'right', 'enter', a
    character, or None on timeout."""
    r, _, _ = select.select([fd], [], [], timeout)
    if not r:
        return None
    c = os.read(fd, 1)
    if c == b'\x1b':                       # escape sequence: ESC [ A..D (or ESC O A..D)
        seq = b''
        while len(seq) < 2 and select.select([fd], [], [], 0.05)[0]:
            seq += os.read(fd, 1)
        return {b'[A': 'up', b'[B': 'down', b'[C': 'right', b'[D': 'left',
                b'OA': 'up', b'OB': 'down', b'OC': 'right', b'OD': 'left'}.get(seq, 'esc')
    if c in (b'\r', b'\n'):
        return 'enter'
    if c == b'\x03':
        return 'q'
    return c.decode('latin-1')


def interactive(items, put, preamble, verbose, keepalive=True):
    """items: list of (label, frame, base_frame_or_None). put(frame) -> bytes received."""
    import termios, tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    i, show_base, rx, sends = 0, False, 0, 0
    goto = None
    try:
        tty.setcbreak(fd)
        for f in preamble:
            rx += put(f); time.sleep(0.01)
        print(KEYS_HELP)

        def current():
            label, f, base = items[i]
            if show_base and base is not None:
                return "step %d BASE (unmodified)" % (i + 1), base
            return "step %d: %s" % (i + 1, label), f

        def send(why):
            nonlocal rx, sends
            label, f = current()
            rx += put(f); sends += 1
            print("%-8s %-40s  keep-alive %-3s  iMID bytes back: %d%s"
                  % (why, label, "on" if keepalive else "off", rx,
                     ("\n         " + f.hex(" ")) if verbose else ""), flush=True)
            rx = 0

        send("send")
        last = time.monotonic()
        while True:
            k = read_key(fd, 0.1)
            if goto is not None:                # collecting digits for 'g'
                if k == 'enter':
                    if goto.isdigit() and 1 <= int(goto) <= len(items):
                        i, show_base = int(goto) - 1, False
                        send("goto"); last = time.monotonic()
                    else:
                        print("no such step: %r (1..%d)" % (goto, len(items)))
                    goto = None
                elif isinstance(k, str) and len(k) == 1 and k.isdigit():
                    goto += k; print(k, end="", flush=True)
                elif k in ('esc', 'q'):
                    goto = None; print(" (cancelled)")
                continue
            if k == 'q':
                break
            elif k in ('up', 'down', 'right', 'left'):
                d = {'up': 1, 'down': -1, 'right': 10, 'left': -10}[k]
                i = max(0, min(len(items) - 1, i + d)); show_base = False
                send("step"); last = time.monotonic()
            elif k == 'enter':
                send("resend"); last = time.monotonic()
            elif k == ' ':
                show_base = not show_base
                send("toggle"); last = time.monotonic()
            elif k == 't':
                # Put the fake track back (boundary status + title/album/artist), then the
                # current step: once a step blanks the text, later steps would otherwise be
                # judged on an empty screen, since the sweep sends the text only at start-up.
                for f in preamble:
                    rx += put(f); time.sleep(0.01)
                send("text"); last = time.monotonic()
            elif k == 'k':
                keepalive = not keepalive
                print("keep-alive", "on" if keepalive else "off")
            elif k == 'g':
                goto = ""; print("go to step (1..%d), then Enter: " % len(items), end="", flush=True)
            elif k in ('h', '?'):
                print(KEYS_HELP)
            if keepalive and time.monotonic() - last >= 1.0:
                label, f = current()
                rx += put(f); last = time.monotonic()
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    print("quit (%d sends)" % sends)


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
    ap.add_argument("-i", "--interactive", action="store_true",
                    help="step with the arrow keys instead of a timer (see the keys above)")
    ap.add_argument("-v", "--verbose", action="store_true", help="interactive: print each frame")
    ap.add_argument("--no-keepalive", action="store_true",
                    help="interactive: start with keep-alive off (send only on keypresses)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    ser = None
    if not a.dry_run:
        import serial
        ser = serial.Serial(a.port, BAUD, bytesize=8, parity="E", stopbits=1, timeout=0)

    def put(f):
        if a.dry_run:
            if not a.interactive:
                print("          " + f.hex(" "))
            return 0
        ser.write(f); ser.flush()
        return len(ser.read(256))

    if a.interactive:
        if a.bits:
            items =[("byte %2d ^= 0x%02x" % (byte, mask), bit_frame(n, byte, mask),
                      E.wrap(E.ipod_status(track=n, total=99, percent=50, show_count=True)))
                     for n, (byte, mask) in enumerate(BIT_STEPS, 1)]
            pre = [E.wrap(E.ipod_status(track=0, total=99, percent=50, show_count=True,
                                        boundary=True))]
            pre += [E.wrap(E.ipod_nowplaying(fld, txt)) for fld, txt in
                    ((E.IPOD_TITLE, "Bit sweep"), (E.IPOD_ALBUM, "Shuffle/Repeat hunt"),
                     (E.IPOD_ARTIST, "DUET"))]
        else:
            tmpls = ("disc", "ipod") if a.tmpl == "both" else (a.tmpl,)
            items = [("%s byte2 = 0x%02x" % (tm, v), frame(tm, v), None)
                     for tm in tmpls for v in range(a.lo, a.hi + 1)]
            pre = []
        interactive(items, put, pre, a.verbose, keepalive=not a.no_keepalive)
        return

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
