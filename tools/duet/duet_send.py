#!/usr/bin/env python3
"""
Drive a 2012-14 iMID's DUET line from a laptop through a USB-TTL serial adapter.

No microcontroller needed. Modes, in the order to try them:

  --mode hdcc   the two keep-alive frames every 4.992 s and NOTHING else.
                This is a byte-exact replica of what a Metra HDCC-01 sends, which is
                known to bring a real iMID up. START HERE: if the iMID does not begin
                ACKing within a few seconds, the problem is wiring, grounding or logic
                level -- not the protocol. Nothing else is worth trying until this works.
  --mode text   hdcc + the three now-playing text frames when you type a track.
  --mode disc   text + the disc-indicator frame in each cycle.
  --mode full   disc + the ~1 s CD status frame. Closest imitation of the stock radio.

Two independent switches, for the experiment that decides who owns the clock:

  --time        also send the time message (hour/minute/AM-PM) in every cycle, as the
                stock radio does. The HDCC does not.
  --no-ack      do not answer the iMID's messages. The HDCC never answers.

Run --mode text four times, toggling those two, and check the iMID's "adjust clock"
menu each time. The two mixed combinations say which switch locks the clock:

    --time? --no-ack? | clock editable means ...
    no      yes       | (baseline: what the HDCC does)
    no      no        | locked -> ACKing is the lever
    yes     yes       | locked -> the time message is the lever

Run this one with plain `python3`, NOT `python3 -I`. Isolated mode implies -s, which drops
the user site-packages directory -- normally where pip puts pyserial -- so -I reports
"pyserial not installed" even when it is. duet_decode.py and duet_encode.py are stdlib-only
and can still be run with -I.

  python3 duet_send.py --list
  python3 duet_send.py --port /dev/tty.usbserial-1234 --mode hdcc
  python3 duet_send.py --port /dev/tty.usbserial-1234 --mode text
  python3 duet_send.py --dry-run --mode full --time      # print bytes, send nothing

In a text mode, type at the prompt and watch the display:

  Mutter|Rammstein|Mutter                   title|artist|album
  <empty line>                              re-send the last one
  .                                         clear all three fields

WIRING -- read bridge/README.md first.
  adapter TX  -> iMID DUET_RX (A13)      adapter GND -> iMID GND / SH_DUET (required)
  adapter RX  <- iMID DUET_TX (A29)      never touch DUET_CONT (A30): static ~12 V

The iMID will not say a word unless DUET_CONT (A30) is energised -- with no head unit
and no HDCC it never even powers its transmitter. So leave the car's DUET_CONT intact,
and make sure nothing else is driving A13 at the same time as the adapter.

Full protocol: reference/duet-nowplaying-protocol.md
"""
import sys, os, time, threading, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duet_encode as E

BAUD = 19200
PARITY = 'E'        # DUET is 8E1 -- EVEN parity, not 8N1. 8N1 frames are rejected.
HDCC_PERIOD = 4.992      # measured, and rock-steady in both HDCC captures
HDCC_PAIR_GAP = 0.200    # the HDCC spaces its two keep-alives this far apart
MODES = ("hdcc", "text", "disc", "full")


class Link:
    """Sends framed messages, optionally ACKs what the iMID sends, counts both.

    All writes go through one lock. Without it the ACK responder can drop its 0x06
    into the middle of a frame the sender thread is writing, the iMID rejects the
    corrupted frame, and the result looks like "the iMID ignores my frames".
    """

    def __init__(self, ser, do_ack=True, log=print):
        self.ser, self.do_ack, self.log = ser, do_ack, log
        self.acks = self.rx_frames = self.rx_bad = 0
        self.stop = threading.Event()
        self.wlock = threading.Lock()

    def _write(self, data):
        with self.wlock:
            self.ser.write(data)
            self.ser.flush()

    def send(self, payload):
        self._write(E.wrap(payload))

    def ack_loop(self):
        """Parse the iMID's wire; reply 0x06 to each well-formed frame unless --no-ack."""
        buf = bytearray(); in_frame = False; saw_dle = False
        while not self.stop.is_set():
            b = self.ser.read(1)
            if not b:
                continue
            b = b[0]
            if not in_frame:
                if b == 0x06:
                    self.acks += 1
                elif saw_dle and b == E.STX:
                    in_frame = True; buf.clear()
                saw_dle = (b == E.DLE) and not in_frame
                continue
            if saw_dle:
                saw_dle = False
                if b == E.DLE:
                    buf.append(E.DLE); continue
                if b == E.ETX:
                    ck = self.ser.read(1)
                    self.rx_frames += 1
                    good = ck and ck[0] == E.checksum(buf)
                    if good and self.do_ack:
                        self._write(b'\x06')
                    if good:
                        self.log("  iMID -> %s%s"
                                 % (bytes(buf[:9]).hex(' '),
                                    "  (ACKed)" if self.do_ack else "  (not ACKed)"))
                    else:
                        self.rx_bad += 1
                    in_frame = False; buf.clear(); continue
                in_frame = False; buf.clear(); continue
            if b == E.DLE:
                saw_dle = True
            else:
                buf.append(b)


class DryRun:
    """Stands in for a serial port: prints what would go out."""
    def write(self, data):
        for i in range(0, len(data), 24):
            print("    TX %s" % data[i:i+24].hex(' '))
    def flush(self): pass
    def read(self, n): time.sleep(0.05); return b''


def cycle_frames(mode, send_time, state):
    """One keep-alive cycle, in the order the head unit sends things."""
    out = [E.beacon()[0]]                                  # 10 30  keep-alive 1
    if send_time:
        t = time.localtime()
        out.append(E.clock_tick((t.tm_hour % 12) or 12, t.tm_min, pm=t.tm_hour >= 12))
    if mode in ("disc", "full"):
        out.append(E.source_mode(E.SRC_CD))                # disc indicator
    out.append((None, HDCC_PAIR_GAP))                      # the HDCC's 200 ms gap
    out.append(E.beacon()[4])                              # 71 60  keep-alive 2
    return out


def periodic(link, mode, send_time, state):
    last_cycle = last_status = 0.0
    while not link.stop.is_set():
        now = time.monotonic()
        # The idle beacon and the ~1 s status are MUTUALLY EXCLUSIVE: the beacon means
        # "nothing is playing", so sending both makes the iMID flip to the clock and back
        # once per beacon. Once a source is playing, the status frame IS the presence signal.
        playing = mode in ("disc", "full") and state.get('playing')
        if not playing and now - last_cycle >= HDCC_PERIOD:
            last_cycle = now
            for item in cycle_frames(mode, send_time, state):
                if link.stop.is_set():
                    break
                if isinstance(item, tuple):
                    time.sleep(item[1])
                else:
                    link.send(item); time.sleep(0.012)
        if playing and now - last_status >= 1.0:
            last_status = now
            if state.get('family') == 'ipod':
                dur = max(1, state.get('duration', 240))
                link.send(E.ipod_status(state['elapsed'],
                                        track=state['track'], total=state.get('total', 1),
                                        percent=100 * state['elapsed'] // dur,
                                        show_count=True))
            else:
                link.send(E.status(track=state['track'], elapsed=state['elapsed']))
            state['elapsed'] += 1
        time.sleep(0.02)


def send_track(link, mode, state, title, artist, album):
    """Reproduce the head unit's track-change sequence exactly.

    The iMID will not accept now-playing text that simply arrives. In every capture the text
    is preceded by a status frame with the change-pending bit set, and the frames either side
    of a track boundary carry byte 34 = 0x0f. Sending text without that is accepted and ACKed
    but silently not displayed -- verified live on the car.
    """
    if state.get('family') == 'ipod':
        # The clears blank the display, so send them ONCE per real track change -- never on a
        # timer. Re-running this sequence periodically is what makes the text flicker.
        state['track'] = state.get('track', 0) % 99 + 1
        state['total'] = max(state.get('total', 1), state['track'])
        k = dict(track=state['track'], total=state['total'], show_count=True, percent=0)
        link.send(E.ipod_status(0, boundary=True, **k)); time.sleep(0.040)
        link.send(E.ipod_status(0, boundary=True, **k)); time.sleep(0.043)
        for fld in (E.IPOD_TITLE, E.IPOD_ALBUM, E.IPOD_ARTIST):
            link.send(E.ipod_nowplaying(fld)); time.sleep(0.045)
        link.send(E.ipod_status(0, boundary=True, **k)); time.sleep(0.480)
        link.send(E.ipod_status(1, **k)); time.sleep(0.029)
        link.send(E.ipod_nowplaying(E.IPOD_TITLE,  title));  time.sleep(0.045)
        link.send(E.ipod_nowplaying(E.IPOD_ALBUM,  album));  time.sleep(0.045)
        link.send(E.ipod_nowplaying(E.IPOD_ARTIST, artist)); time.sleep(0.045)
        state['elapsed'] = 0
        state['playing'] = True
        return
    if mode == "text":
        for p in E.track(title, artist, album):
            link.send(p); time.sleep(0.045)
        return
    trk = state['track']
    link.send(E.status(trk, state['elapsed'], changing=True, boundary=True)); time.sleep(0.040)
    link.send(E.status(trk, state['elapsed'], boundary=True));                time.sleep(0.043)
    trk = trk % 99 + 1
    link.send(E.status(trk, 0, boundary=True));                               time.sleep(0.028)
    for fld in (E.TITLE, E.ALBUM, E.ARTIST):                 # clear all three first
        link.send(E.nowplaying(fld)); time.sleep(0.045)
    link.send(E.status(trk, 0, boundary=True));                               time.sleep(0.480)
    link.send(E.status(trk, 1, boundary=True));                               time.sleep(0.029)
    link.send(E.nowplaying(E.TITLE,  title));  time.sleep(0.045)
    link.send(E.nowplaying(E.ALBUM,  album));  time.sleep(0.045)
    link.send(E.nowplaying(E.ARTIST, artist)); time.sleep(0.045)
    state['track'] = trk
    state['elapsed'] = 2
    state['playing'] = True


def main():
    ap = argparse.ArgumentParser(description="Send DUET frames to a 2012-14 iMID.")
    ap.add_argument("--port", help="serial device, e.g. /dev/tty.usbserial-1234")
    ap.add_argument("--mode", default="hdcc", choices=MODES,
                    help="how much of the head unit to imitate (default hdcc)")
    ap.add_argument("--family", default="ipod", choices=("ipod", "disc"),
                    help="which now-playing family to speak (default ipod: UTF-16 text and an "
                         "iPod icon; disc gives a CD icon and Latin-1 only)")
    ap.add_argument("--time", action="store_true",
                    help="also send the time message each cycle (the stock radio does)")
    ap.add_argument("--no-ack", action="store_true",
                    help="never answer the iMID (the HDCC never does)")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--dry-run", action="store_true", help="print frames instead of sending")
    a = ap.parse_args()

    if a.list:
        try:
            from serial.tools import list_ports
        except ImportError:
            sys.exit("cannot import pyserial.\n"
                 "  If it IS installed, you are probably running with python3 -I:\n"
                 "  isolated mode hides user site-packages. Drop the -I.\n"
                 "  Otherwise:  python3 -m pip install pyserial")
        print("\n".join("%-28s %s" % (p.device, p.description)
                        for p in list_ports.comports()) or "no serial ports found")
        return

    if a.dry_run:
        ser = DryRun()
    else:
        if not a.port:
            sys.exit("need --port (or --list to find it, or --dry-run)")
        try:
            import serial
        except ImportError:
            sys.exit("cannot import pyserial.\n"
                 "  If it IS installed, you are probably running with python3 -I:\n"
                 "  isolated mode hides user site-packages. Drop the -I.\n"
                 "  Otherwise:  python3 -m pip install pyserial")
        ser = serial.Serial(a.port, BAUD, bytesize=8, parity=PARITY, stopbits=1, timeout=0.1)

    link = Link(ser, do_ack=not a.no_ack)
    state = {'track': 1, 'elapsed': 0, 'playing': False, 'family': a.family}
    threading.Thread(target=link.ack_loop, daemon=True).start()
    threading.Thread(target=periodic, args=(link, a.mode, a.time, state), daemon=True).start()

    print("mode=%s  time-message=%s  ack=%s"
          % (a.mode, "yes" if a.time else "no", "no" if a.no_ack else "yes"))
    if a.mode == "hdcc":
        print("\nHDCC replica: keep-alives only, every %.3f s. Nothing to type.\n"
              "Watch for 'iMID ->' lines. If none appear within ~10 s, stop and check\n"
              "wiring, ground and logic level before trying anything else.\n"
              "Ctrl-C to quit." % HDCC_PERIOD)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
    else:
        print("\nType  title|artist|album   (empty = resend, '.' = clear, Ctrl-C = quit)")
        last = ("Mutter", "Rammstein", "Mutter")
        try:
            while True:
                try:
                    line = input("duet> ").strip()
                except EOFError:
                    break
                if line == ".":
                    last = ("", "", "")
                elif line:
                    f = (line.split("|") + ["", ""])[:3]
                    last = (f[0].strip(), f[1].strip(), f[2].strip())
                send_track(link, a.mode, state, *last)
                print("  sent %r / %r / %r   iMID: %d acks, %d frames (%d bad)"
                      % (last + (link.acks, link.rx_frames, link.rx_bad)))
        except KeyboardInterrupt:
            pass

    link.stop.set()
    print("\niMID sent %d ACKs and %d frames (%d with bad checksums)."
          % (link.acks, link.rx_frames, link.rx_bad))
    if link.acks == 0 and link.rx_frames == 0 and not a.dry_run:
        print("Nothing came back at all. In order of likelihood:\n"
              "  1. DUET_CONT (A30) not energised -- the iMID stays mute, see bridge/README.md\n"
              "  2. RX wire or ground not connected\n"
              "  3. logic level mismatch (measure A29's idle voltage: 3.3 V or 5 V?)\n"
              "  4. something else still driving A13")


if __name__ == "__main__":
    main()
