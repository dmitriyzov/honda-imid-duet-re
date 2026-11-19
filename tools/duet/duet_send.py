#!/usr/bin/env python3
"""
Drive a 2012-14 iMID's DUET line from a laptop through a USB-TTL serial adapter.

No microcontroller needed. This is the bench tool for answering, in order:

  stage 1  text only          -- does the iMID display text with no other traffic?
  stage 2  + source/mode      -- ... if not, does op 0x32 = 0x40 (CD) unlock it?
  stage 3  + media status      -- ... if not, does the ~1 s op 0x30 status unlock it?
  stage 4  + idle beacon      -- ... if not, does the ~5.15 s beacon group unlock it?

Every stage also runs the ACK responder. It is not strictly required -- the Metra HDCC
never answers the iMID's poll and the iMID works regardless -- but answering stops the
iMID polling in bursts forever, which keeps the capture readable.

  python3 -I duet_send.py --list
  python3 -I duet_send.py --port /dev/tty.usbserial-1234 --stage 1
  python3 -I duet_send.py --dry-run --stage 4          # print the bytes, send nothing

Then type metadata at the prompt and watch the display:

  Gnosis|Imperial Age|Songs of Power        title|artist|album
  <empty line>                              re-send the last one
  .                                         clear all three fields

WIRING -- read bridge/README.md first.
  adapter TX  -> iMID DUET_RX (A13)      adapter GND -> iMID GND (required)
  adapter RX  <- iMID DUET_TX (A29)      never touch DUET_CONT (A30): static ~12 V
Measure the idle voltage on the HU's DUET_TX before driving the line, and match it
(most adapters jumper 3.3/5 V). Disconnect the stock head unit's DUET_TX from the
line first -- two drivers on one wire fight.

Full protocol: reference/duet-nowplaying-protocol.md
"""
import sys, os, time, threading, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duet_encode as E

BAUD = 19200

class Link:
    """Sends framed messages; ACKs whatever the iMID sends; counts both."""

    def __init__(self, ser, log=print):
        self.ser, self.log = ser, log
        self.acks = self.rx_frames = self.rx_bad = 0
        self.stop = threading.Event()

    def send(self, payload):
        self.ser.write(E.wrap(payload))
        self.ser.flush()

    def ack_loop(self):
        """Parse the iMID's wire. Reply 0x06 to each well-formed frame."""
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
                    if ck and ck[0] == E.checksum(buf):
                        self.ser.write(b'\x06'); self.ser.flush()
                        self.log("  iMID -> %s  (ACKed)" % bytes(buf[:8]).hex(' '))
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


def periodic(link, stage, state):
    """Stage 3 sends the ~1 s media status; stage 4 adds the ~5.15 s beacon group."""
    last_status = last_beacon = 0.0
    while not link.stop.is_set():
        now = time.monotonic()
        if stage >= 3 and now - last_status >= 1.0:
            last_status = now
            link.send(E.status(track=state['track'], elapsed=state['elapsed']))
            state['elapsed'] = (state['elapsed'] + 1) % 100
        if stage >= 4 and now - last_beacon >= 5.15:
            last_beacon = now
            t = time.localtime()
            for p in E.beacon(hh=(t.tm_hour % 12) or 12, mm=t.tm_min,
                              pm=t.tm_hour >= 12, mode=E.SRC_CD):
                link.send(p); time.sleep(0.010)
        time.sleep(0.05)


def send_track(link, stage, state, title, artist, album):
    if stage >= 2:
        link.send(E.source_mode(E.SRC_CD))       # announce the source first
        time.sleep(0.045)
    if stage >= 3:
        link.send(E.status(track=state['track'], elapsed=0))
        time.sleep(0.030)
    for p in E.track(title, artist, album):      # 3 clears, then 3 populated
        link.send(p)
        time.sleep(0.045)
    state['track'] = state['track'] % 99 + 1
    state['elapsed'] = 0


def main():
    ap = argparse.ArgumentParser(description="Send DUET now-playing frames to a 2012-14 iMID.")
    ap.add_argument("--port", help="serial device, e.g. /dev/tty.usbserial-1234")
    ap.add_argument("--stage", type=int, default=1, choices=(1, 2, 3, 4),
                    help="how much of the head unit's behaviour to imitate (default 1)")
    ap.add_argument("--list", action="store_true", help="list serial ports and exit")
    ap.add_argument("--dry-run", action="store_true", help="print frames instead of sending")
    a = ap.parse_args()

    if a.list:
        try:
            from serial.tools import list_ports
        except ImportError:
            sys.exit("pyserial not installed:  python3 -m pip install pyserial")
        ports = list(list_ports.comports())
        print("\n".join("%-28s %s" % (p.device, p.description) for p in ports)
              or "no serial ports found")
        return

    if a.dry_run:
        ser = DryRun()
    else:
        if not a.port:
            sys.exit("need --port (or --list to find it, or --dry-run)")
        try:
            import serial
        except ImportError:
            sys.exit("pyserial not installed:  python3 -m pip install pyserial")
        ser = serial.Serial(a.port, BAUD, bytesize=8, parity='N', stopbits=1, timeout=0.1)

    link = Link(ser)
    state = {'track': 1, 'elapsed': 0}
    threading.Thread(target=link.ack_loop, daemon=True).start()
    threading.Thread(target=periodic, args=(link, a.stage, state), daemon=True).start()

    print(__doc__.split("WIRING")[0].strip())
    print("\nstage %d. Type  title|artist|album  (empty = resend, '.' = clear, Ctrl-C = quit)"
          % a.stage)
    last = ("Gnosis", "Imperial Age", "Songs of Power")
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
            send_track(link, a.stage, state, *last)
            print("  sent %r / %r / %r   iMID: %d acks, %d frames (%d bad)"
                  % (last + (link.acks, link.rx_frames, link.rx_bad)))
    except KeyboardInterrupt:
        pass
    finally:
        link.stop.set()
        print("\niMID sent %d ACKs and %d frames (%d with bad checksums)."
              % (link.acks, link.rx_frames, link.rx_bad))
        if link.acks == 0 and link.rx_frames == 0 and not a.dry_run:
            print("Nothing came back at all -- check the RX wire, the ground, and that the\n"
                  "stock head unit is disconnected from the line.")


if __name__ == "__main__":
    main()
