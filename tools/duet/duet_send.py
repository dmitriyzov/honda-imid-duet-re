#!/usr/bin/env python3
"""
Drive a 2012-14 iMID's DUET line from a laptop through a USB-TTL serial adapter.

No microcontroller needed.

  --mode play   (default) drive now-playing: status every ~1 s, and the full track-change
                sequence whenever you type a track. This is what puts text on the display.
  --mode hdcc   the two keep-alive frames every 4.992 s and NOTHING else -- a byte-exact
                replica of what a Metra HDCC-01 sends, which is known to bring a real iMID
                up. Use it to prove wiring, grounding and logic level before anything else.

  --family ipod (default) iPod/USB family: iPod icon, UTF-16 text (32 chars/field), track
                count and progress bar. Works with the iMID's own USB port empty.
  --family disc CD family: CD icon, Latin-1 only (64 chars/field). Fallback.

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
The signal names are the HEAD UNIT's point of view, so they do NOT cross. Wiring by label
alone inverts this and nothing works.

  adapter TX  -> DUET_TX  (iMID A29 / radio B5)   the head unit transmits here
  adapter RX  <- DUET_RX  (iMID A13 / radio B4)   the iMID transmits here
  adapter GND -> BARE CHASSIS                     (MANDATORY -- see below)

GROUND IS THE #1 FAILURE, and it cost a full bench day twice. Use BARE CHASSIS.

SH_DUET (B15) also works -- but ONLY while the radio is plugged in, because the RADIO is what
grounds it. Pull the radio and B15 becomes a floating wire, the adapter loses the reference it
shares with the iMID, and everything stops -- while the display stays lit, because DUET_CONT is
a separate pin. That is a trap: it works, you change something unrelated, and it stops.
For the permanent install there is no DUET head unit at all, so chassis is the only option.

Symptoms of a bad or absent ground, none of which look like a ground fault:
  * the TX line does not move when you transmit (see the meter test below)
  * DUET_RX floats to ~8 V -- ABOVE the FT232RL's 5.5 V input limit, so you are also
    damaging the adapter while you debug
  * stray 0x06 bytes arrive and get counted as ACKs, so the link looks alive when it is dead
  * the iMID's frames arrive with bits missing -- every run of 1s loses its first bit

THE METER TEST -- do this before believing anything else. Transmit frames back to back and
read DUET_TX (B5) against chassis with a multimeter:
  ~1.2 V  the adapter is driving the line. Good.
  ~5.2 V  the line is not being driven: no ground, or the jumper is not on the terminal.
  never touch DUET_CONT (A30 / B14): static ~12 V -- but it MUST be energised, or the
  iMID never transmits and ignores everything sent to it.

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
MODES = ("play", "hdcc")


class Link:
    """Sends framed messages, optionally ACKs what the iMID sends, counts both.

    All writes go through one lock. Without it the ACK responder can drop its 0x06
    into the middle of a frame the sender thread is writing, the iMID rejects the
    corrupted frame, and the result looks like "the iMID ignores my frames".
    """

    def __init__(self, ser, do_ack=True, log=print):
        self.ser, self.do_ack, self.log = ser, do_ack, log
        self.acks = self.rx_frames = self.rx_bad = self.tx_frames = 0
        # tx_frames exists so the ACK count can be read as a RATIO. The captures show
        # the iMID ACKs exactly one per head-unit frame, so acks/tx_frames should be
        # ~1.0. Far above 1.0 means the ACKs are not ACKs -- most likely 0x06-shaped
        # noise on a floating RX, which looks exactly like a healthy link otherwise.
        self.stop = threading.Event()
        self.wlock = threading.Lock()

    def _write(self, data):
        with self.wlock:
            self.ser.write(data)
            self.ser.flush()

    def send(self, payload):
        self.tx_frames += 1
        self._write(E.wrap(payload))

    def ack_loop(self):
        """Parse the iMID's wire; reply 0x06 to each well-formed frame unless --no-ack."""
        buf = bytearray(); in_frame = False; saw_dle = False
        while not self.stop.is_set():
            try:
                b = self.ser.read(1)
            except Exception as e:
                # Most often: another process has the port open. Two writers interleave
                # bytes mid-frame, the iMID rejects the result, and the display flickers
                # between the audio screen and "Audio Off".
                self.log("\n  SERIAL ERROR: %s\n  Is another copy of this script still "
                         "running?  pkill -f duet_send.py" % e)
                self.stop.set(); return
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


PROMPT_HELP = """
At the duet> prompt:
  title|album|artist   send a track. Fields are in the order the iMID DRAWS them:
                       title on top, album in the middle, artist at the bottom.
  title|album          artist left blank
  title                album and artist left blank
  <Enter>              resend the last track (announces it as a track change again)
  .                    clear all three fields
  ?                    this help
  :seq NAME            switch the iPod track-change sequence (full, nopause, short,
                       minimal, textonly) without restarting
  :speed X             divide every pause in the sequence by X (1.0 = as captured)
  Ctrl-C               quit

Watch the counter after each send:
  acks per frame ~1.0  the iMID is answering properly
  acks per frame >>1   not ACKs -- interference on a floating line
  0 acks               fine if the RX wire is off the car; judge by the DISPLAY

Command-line options:  python3 duet_send.py --help
"""


def cycle_frames(mode, send_time, state):
    """One keep-alive cycle, in the order the head unit sends things."""
    out = [E.beacon()[0]]                                  # 10 30  keep-alive 1
    if send_time:
        fixed = state.get('clock')
        if fixed:
            # A deliberately WRONG time, so "the clock changed" is observable. Sending the
            # laptop's own time proves nothing when the iMID already agrees with it.
            hh12, mm, pm = fixed
        else:
            t = time.localtime()
            hh12, mm, pm = (t.tm_hour % 12) or 12, t.tm_min, t.tm_hour >= 12
        out.append(E.clock_tick(hh12, mm, pm=pm))
    if state.get('family') == 'disc':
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
        playing = (mode == "play") and state.get('playing')
        if not playing and now - last_cycle >= HDCC_PERIOD:
            last_cycle = now
            for item in cycle_frames(mode, send_time, state):
                if link.stop.is_set():
                    break
                if isinstance(item, tuple):
                    time.sleep(item[1])
                else:
                    link.send(item); time.sleep(0.012)
        # Hold off while a track change is mid-flight. Otherwise this thread can emit a
        # status carrying the OUTGOING track's elapsed time just as the new one is announced,
        # and the progress bar flashes the old position before snapping back.
        if playing and not state.get('changing') and now - last_status >= 1.0:
            last_status = now
            if state.get('family') == 'ipod':
                dur = max(1, state.get('duration', 240))
                total = state.get('total') or 0
                trk, tot = (state['track'], total) if total else (1, 1)
                # 0 would draw a FULL bar (it means "unknown"), so a real position floors at 1.
                pct = max(1, min(99, 100 * state['elapsed'] // dur))
                link.send(E.ipod_status(state['elapsed'], track=trk, total=tot,
                                        percent=pct, show_count=True))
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
    state['changing'] = True
    state['elapsed'] = 0
    try:
        _send_track(link, mode, state, title, artist, album)
    finally:
        state['changing'] = False


# Shorter iPod track-change sequences, for the fast-skip car test (--seq). Only "full" is
# proven on the car; the others are guesses at what the iMID really needs, ordered from the
# safest to the most aggressive. Each is a list of (frame-kind, pause-after-seconds):
#   'st0b' status elapsed 0 + boundary   'st1' status elapsed 1   'clr' blank all three
#   'text' title, album, artist
SEQS = {
    "full":     [('st0b', .040), ('st0b', .043), ('clr', .045), ('st0b', .480), ('st1', .029),
                 ('text', .045)],                                  # the head unit's, proven
    "nopause":  [('st0b', .040), ('st0b', .043), ('clr', .045), ('st0b', .030), ('st1', .029),
                 ('text', .045)],                                  # full minus the 480 ms pause
    "short":    [('st0b', .005), ('clr', .005), ('st1', .005), ('text', .005)],
    "minimal":  [('st0b', .005), ('text', .005)],                  # no blanking, one status
    "textonly": [('text', .005)],                                  # control: expected to FAIL
}


def _send_ipod_seq(link, state, title, artist, album):
    total = state.get('total') or 0
    k = (dict(track=state['track'], total=total, show_count=True) if total
         else dict(track=1, total=1, show_count=True))
    k['percent'] = 1
    speed = state.get('speed', 1.0)          # --ramp: every pause divided by this
    for kind, pause in SEQS[state.get('seq', 'full')]:
        pause = pause / speed
        if kind == 'st0b':
            link.send(E.ipod_status(0, boundary=True, **k))
        elif kind == 'st1':
            link.send(E.ipod_status(1, **k))
        elif kind == 'clr':
            for fld in (E.IPOD_TITLE, E.IPOD_ALBUM, E.IPOD_ARTIST):
                link.send(E.ipod_nowplaying(fld)); time.sleep(pause)
            continue
        elif kind == 'text':
            link.send(E.ipod_nowplaying(E.IPOD_TITLE,  title));  time.sleep(pause)
            link.send(E.ipod_nowplaying(E.IPOD_ALBUM,  album));  time.sleep(pause)
            link.send(E.ipod_nowplaying(E.IPOD_ARTIST, artist))
        time.sleep(pause)


def _send_track(link, mode, state, title, artist, album):
    if state.get('family') == 'ipod' and (state.get('seq', 'full') != 'full'
                                          or state.get('speed', 1.0) != 1.0):
        state['track'] = state.get('track', 0) % 99 + 1
        _send_ipod_seq(link, state, title, artist, album)
        state['elapsed'] = 0
        state['playing'] = True
        return
    if state.get('family') == 'ipod':
        # The clears blank the display, so send them ONCE per real track change -- never on a
        # timer. Re-running this sequence periodically is what makes the text flicker.
        state['track'] = state.get('track', 0) % 99 + 1
        # With no --total we cannot know the position in a list, so show "1 of 1" rather
        # than a misleading "n of n" or the "Push SELECT for Song List" placeholder.
        total = state.get('total') or 0
        k = (dict(track=state['track'], total=total, show_count=True) if total
             else dict(track=1, total=1, show_count=True))
        k['percent'] = 1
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
    ap.add_argument("--mode", default="play", choices=MODES,
                    help="play: drive now-playing (default). hdcc: keep-alives only, the "
                         "wiring validator -- a byte-exact replica of a Metra HDCC-01")
    ap.add_argument("--family", default="ipod", choices=("ipod", "disc"),
                    help="which now-playing family to speak (default ipod: UTF-16 text and an "
                         "iPod icon; disc gives a CD icon and Latin-1 only)")
    ap.add_argument("--total", type=int, default=0, metavar="N",
                    help="how many tracks are in the list, for the \"n of N\" counter. "
                         "Omit it and the display shows \"1 of 1\" -- the tool cannot know "
                         "how many tracks you will play, and \"n of n\" would be misleading")
    ap.add_argument("--duration", type=int, default=240, metavar="SEC",
                    help="assumed track length, used to drive the progress bar (default 240)")
    ap.add_argument("--time", action="store_true",
                    help="also send the time message each cycle (the stock radio does), using "
                         "this computer's local time")
    ap.add_argument("--clock", metavar="HH:MM",
                    help="send THIS time instead of the computer's, as 24-hour HH:MM (e.g. "
                         "--clock 3:47 or --clock 15:47). Implies --time. Use a time the iMID "
                         "is NOT already showing, otherwise you cannot tell whether it changed. "
                         "The value is static -- it will not tick forward")
    ap.add_argument("--no-ack", action="store_true",
                    help="never answer the iMID (the HDCC never does)")
    ap.add_argument("--listen", type=float, default=0.0, metavar="SEC",
                    help="transmit NOTHING for SEC seconds and report every byte that arrives, "
                         "with timestamps. This is how you tell a real iMID from interference: "
                         "if 0x06 bytes only appear while we transmit, they are our own TX "
                         "crosstalking onto the DUET_RX wire, not the iMID answering")
    ap.add_argument("--songlist", action="store_true",
                    help="run the op 0x60 'Song List' experiment: walk five guesses at the "
                         "frame's layout, ~18 s each, announcing which is live as the track "
                         "title. Press SELECT on the iMID during each one and report what the "
                         "list screen shows. UNPROVEN -- nothing we ever captured populates it")
    ap.add_argument("--seq", default="full", choices=list(SEQS),
                    help="iPod track-change sequence (fast-skip test). full = the head unit's, "
                         "proven (~1 s). nopause / short / minimal = shorter guesses, untested. "
                         "textonly = control, expected to show nothing")
    ap.add_argument("--skip-test", type=int, default=0, metavar="N",
                    help="instead of the prompt, send N numbered fake songs back to back "
                         "(\"Skip 01 short\", ...), one every --skip-gap seconds, then keep the "
                         "last one up. Watch whether EACH number appears on the iMID")
    ap.add_argument("--skip-gap", type=float, default=0.5, metavar="SEC",
                    help="seconds between fake songs in --skip-test (default 0.5, a fast thumb)")
    ap.add_argument("--ramp", action="store_true",
                    help="interactive speed ramp: send --tracks numbered songs at 1.0x, ask "
                         "whether you saw them all, then 1.1x, 1.2x ... until you say no. "
                         "Speed divides every pause in the --seq sequence; frame transmit time "
                         "is fixed by the baud rate and does not shrink")
    ap.add_argument("--tracks", type=int, default=6, metavar="N",
                    help="songs per round in --ramp (default 6)")
    ap.add_argument("--ramp-step", type=float, default=0.1, metavar="X",
                    help="speed increase per round in --ramp (default 0.1)")
    ap.add_argument("--hold", type=float, default=1.0, metavar="SEC",
                    help="in --ramp, how long each title stays up before the next song "
                         "(default 1.0, enough to read it; the sequence speed is what's tested)")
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

    if a.listen:
        import collections
        print("listening for %.0f s, transmitting nothing. Ctrl-C to stop early." % a.listen)
        t0 = time.monotonic(); seen = collections.Counter(); first = last = None; n = 0
        try:
            while time.monotonic() - t0 < a.listen:
                b = ser.read(1)
                if not b:
                    continue
                t = time.monotonic() - t0
                seen[b[0]] += 1; n += 1
                if first is None:
                    first = t
                last = t
                if n <= 40:
                    print("  %7.3f s  %02x" % (t, b[0]))
        except KeyboardInterrupt:
            pass
        if not n:
            print("\nSILENCE: not one byte in %.0f s." % a.listen)
            print("A powered, enabled iMID on a good link sends 0x06 the moment it is spoken to,")
            print("so silence while we are quiet is EXPECTED and proves nothing by itself --")
            print("the point of this run is the comparison with a run that does transmit.")
        else:
            print("\n%d bytes in %.0f s (first at %.3f s, last at %.3f s)" % (n, a.listen, first, last))
            print("byte values: %s" % ", ".join("%02x x%d" % (v, c) for v, c in seen.most_common(10)))
            print("\nWe transmitted NOTHING, so every one of these came from the car.")
        return

    fixed_clock = None
    if a.clock:
        try:
            hh, mm = (int(x) for x in a.clock.split(":"))
        except ValueError:
            sys.exit("--clock wants 24-hour HH:MM, e.g. --clock 15:47")
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            sys.exit("--clock out of range: %s (want 00:00..23:59)" % a.clock)
        fixed_clock = ((hh % 12) or 12, mm, hh >= 12)
        a.time = True
        print("clock: sending %d:%02d %s every %.3f s"
              % (fixed_clock[0], mm, "PM" if fixed_clock[2] else "AM", HDCC_PERIOD))
        print("  The clock only goes out while NOTHING is playing -- send a track and it stops.")

    link = Link(ser, do_ack=not a.no_ack)
    state = {'track': 0, 'elapsed': 0, 'playing': False, 'family': a.family,
             'total': a.total, 'duration': a.duration, 'clock': fixed_clock, 'seq': a.seq}
    if a.seq != "full" and a.family != "ipod":
        sys.exit("--seq applies to --family ipod only")
    threading.Thread(target=link.ack_loop, daemon=True).start()
    threading.Thread(target=periodic, args=(link, a.mode, a.time, state), daemon=True).start()

    print("mode=%s  time-message=%s  ack=%s"
          % (a.mode, "yes" if a.time else "no", "no" if a.no_ack else "yes"))

    if a.songlist:
        # Five guesses at the op 0x60 body. Everything here is unproven; the point is that the
        # DISPLAY picks the winner. The title names the live variant so there is no counting.
        ENTRIES = ["One Alpha", "Two Bravo", "Three Charl", "Four Delta", "Five Echo", "Six Fox"]
        VARIANTS = [
            ("A", "records at offset 8, tag 01, Latin-1",      dict(offset=8, tag=0x01)),
            ("B", "records at offset 5, as op 0x51 presets",   dict(offset=5, tag=0x01)),
            ("C", "offset 8, NO tag byte, bare text",          dict(offset=8, tag=0x00)),
            ("D", "offset 8, tag 01, byte 2 = entry count 6",  dict(offset=8, tag=0x01, count=6)),
            ("E", "offset 8, tag 01, UTF-16BE like iPod text", dict(offset=8, tag=0x01,
                                                                    encoding='utf-16-be')),
        ]
        print("\nop 0x60 SONG LIST experiment -- %d variants, 18 s each.\n"
              "The track TITLE names the live variant. During each one, press SELECT on the\n"
              "iMID and look for a list. Report which letters (if any) showed entries.\n"
              % len(VARIANTS))
        try:
            for letter, desc, kw in VARIANTS:
                print("  variant %s: %s" % (letter, desc))
                send_track(link, a.mode, state, "LIST %s" % letter, "Bench", "Claude")
                frame = E.songlist(ENTRIES, **kw)
                end = time.monotonic() + 18.0
                # Deliberately NOT gated on link.stop: a READ error must never cut the
                # transmit side short. It did exactly that the first time this ran -- the
                # reader died during variant A and B..E each got zero seconds, which looks
                # identical to "the variants were tried and none worked".
                while time.monotonic() < end:
                    try:
                        link.send(frame)
                    except Exception as e:
                        print("    write failed: %s" % e); break
                    time.sleep(0.5)
            print("\ndone. Which variants put anything on the list screen?")
        except KeyboardInterrupt:
            print("\nstopped early")
        link.stop.set()
        return

    if a.ramp:
        if a.family != "ipod":
            sys.exit("--ramp applies to --family ipod only")
        pauses = sum(p for _, p in SEQS[a.seq]) + 2 * sum(p for k, p in SEQS[a.seq]
                                                           if k in ('clr', 'text'))
        print("\nSPEED RAMP: sequence '%s' (%.0f ms of pauses at 1.0x), %d songs per round, "
              "each held %.1f s.\nThe top line shows the song number and the speed, e.g. "
              "'3 of 6  x1.2'.\n" % (a.seq, pauses * 1000, a.tracks, a.hold))
        speed, last_good = 1.0, None
        try:
            time.sleep(1.0)
            while True:
                state['speed'] = speed
                worst = 0.0
                for i in range(1, a.tracks + 1):
                    t0 = time.monotonic()
                    send_track(link, a.mode, state, "%d of %d  x%.1f" % (i, a.tracks, speed),
                               "Speed ramp", "Round x%.1f" % speed)
                    took = time.monotonic() - t0
                    worst = max(worst, took)
                    time.sleep(a.hold)
                print("  x%.1f: sequence took up to %.2f s (pauses %.0f ms)"
                      % (speed, worst, pauses * 1000 / speed))
                ans = input("  Did you see ALL %d numbers at x%.1f?  y = faster, n = it broke, "
                            "r = repeat this speed, q = quit: " % (a.tracks, speed)).strip().lower()
                if ans == "r":
                    continue
                if ans == "y":
                    last_good = speed
                    speed = round(speed + a.ramp_step, 2)
                    continue
                if ans == "n":
                    print("\n  RESULT: x%.1f broke. Last speed you confirmed: %s."
                          % (speed, "x%.1f" % last_good if last_good else "none"))
                    print("  Tell Claude both numbers and the --seq you used (%s)." % a.seq)
                break
        except (KeyboardInterrupt, EOFError):
            print("\n  stopped. Last speed you confirmed: %s"
                  % ("x%.1f" % last_good if last_good else "none"))
        link.stop.set()
        return

    if a.skip_test:
        print("\nFAST-SKIP TEST: sequence '%s', %d fake songs, one every %.2f s.\n"
              "Watch the iMID's top line. Write down which numbers you SAW (e.g. 'all', "
              "'only 06', 'none, blank lines').\n" % (a.seq, a.skip_test, a.skip_gap))
        try:
            time.sleep(1.0)
            for i in range(1, a.skip_test + 1):
                t0 = time.monotonic()
                title = "Skip %02d %s" % (i, a.seq)
                send_track(link, a.mode, state, title, "Bridge test", "Album %02d" % i)
                took = time.monotonic() - t0
                print("  %s   sequence took %.2f s" % (title, took))
                time.sleep(max(0.0, a.skip_gap - took))
            print("\nlast song stays up. Ctrl-C when you have noted what you saw.")
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        link.stop.set()
        return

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
        # Entry order follows the iMID's own layout: it draws TITLE on top, then ALBUM,
        # then ARTIST at the bottom. Typing them in render order avoids a transposition
        # every single time. (The wire order is unchanged -- send_track still takes
        # title, artist, album.)
        print("\nType  title|album|artist   -- the order the iMID draws them, top to bottom")
        print("  Enter alone = resend      .  = clear all three      ?  = help      Ctrl-C = quit")
        last = ("Mutter", "Mutter", "Rammstein")          # title, album, artist
        try:
            while True:
                try:
                    line = input("duet> ").strip()
                except EOFError:
                    break
                if line == "?":
                    print(PROMPT_HELP); continue
                # Runtime switches, so a test series needs no restart. On macOS an FT232R
                # port often cannot be reopened after a close without a USB replug.
                if line.startswith(":seq"):
                    name = line[4:].strip()
                    if name in SEQS and state.get('family') == 'ipod':
                        state['seq'] = name; print("  seq = %s" % name)
                    else:
                        print("  :seq wants one of %s (iPod family only)" % ", ".join(SEQS))
                    continue
                if line.startswith(":speed"):
                    try:
                        state['speed'] = float(line[6:]); print("  speed = x%.2f" % state['speed'])
                    except ValueError:
                        print("  :speed wants a number, e.g. :speed 1.5")
                    continue
                if line == ".":
                    last = ("", "", "")
                elif line:
                    f = (line.split("|") + ["", ""])[:3]
                    last = (f[0].strip(), f[1].strip(), f[2].strip())
                send_track(link, a.mode, state, last[0], last[2], last[1])
                print("  sent title=%r album=%r artist=%r   sent=%d  iMID: %d acks "
                      "(%.1f per frame), %d frames (%d bad)"
                      % (last + (link.tx_frames, link.acks,
                                 link.acks / link.tx_frames if link.tx_frames else 0,
                                 link.rx_frames, link.rx_bad)))
        except KeyboardInterrupt:
            pass

    link.stop.set()
    ratio = link.acks / link.tx_frames if link.tx_frames else 0
    print("\nsent %d frames; iMID sent %d ACKs (%.2f per frame) and %d frames (%d bad)."
          % (link.tx_frames, link.acks, ratio, link.rx_frames, link.rx_bad))
    if link.acks and not 0.5 <= ratio <= 1.5:
        print("WARNING: the iMID ACKs exactly ONE per frame (66/66 in great-duet-capture.csv).\n"
              "  %.2f per frame is not an ACK pattern. Suspect 0x06-shaped noise on a floating\n"
              "  RX rather than a live link -- unplug the RX wire and see if the count survives."
              % ratio)
    if link.acks == 0 and link.rx_frames == 0 and not a.dry_run:
        print("Nothing came back at all. In order of likelihood:\n"
              "  1. GROUND, and specifically GND NOT CONNECTED AT ALL. Either bare chassis or\n"
              "     SH_DUET (B15) works -- but it must be on one of them. Easy to knock loose.\n"
              "     Confirm with the meter test: transmit and read DUET_TX (B5) vs chassis.\n"
              "     ~1.2 V = driving, ~5.2 V = not driving. This is the #1 cause.\n"
              "  2. DUET_CONT (A30 / B14) not energised -- the iMID stays mute\n"
              "  3. the TX jumper is not actually on the B5 terminal\n"
              "  4. something else still driving the line\n"
              "  NOTE: 0 acks alone is NOT a fault if the RX wire is off the car. The iMID does\n"
              "  not need to be heard -- the HDCC never listens. Judge by the DISPLAY.")


if __name__ == "__main__":
    main()
