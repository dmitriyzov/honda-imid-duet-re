#!/usr/bin/env python3
"""Follow an esp32-ams-desktest serial log and print each AMS update as it arrives, with
the time it was seen (to the millisecond), so you can compare against the phone/car screen.

    python3 watch_log.py /path/to/ams-serial.log
    python3 watch_log.py --title-only /path/to/ams-serial.log   # one line per title change

Reads only lines appended after it starts. Ctrl-C to quit.
"""
import argparse, sys, time, re, datetime

UPD = re.compile(r'^\s*(?:\d+ )?\[upd\] entity (\d) attr (\d)(?: \(was truncated\))?: "(.*)"$')
NAMES = {(0, 0): "app", (0, 1): "state", (1, 0): "queue #", (1, 1): "queue of",
         (2, 0): "artist", (2, 1): "album", (2, 2): "TITLE", (2, 3): "duration"}
STATES = {"0": "paused", "1": "playing", "2": "rewinding", "3": "fast-forward"}
BOLD, DIM, CYAN, YEL, OFF = "\033[1m", "\033[2m", "\033[36m", "\033[33m", "\033[0m"


def stamp():
    return datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]


TITLE_ONLY = False


def show(line):
    m = UPD.match(line)
    if TITLE_ONLY:
        if m and (int(m[1]), int(m[2])) == (2, 2):
            print(f"{CYAN}{BOLD}{stamp()}  {m[3]}{OFF}")
        return
    if not m:
        if line.startswith("[ble]") or line.startswith("[ams]"):
            print(f"{DIM}{stamp()}  {line}{OFF}")
        return
    key = (int(m[1]), int(m[2]))
    name, val = NAMES.get(key, f"{key}"), m[3]
    if key == (0, 1):                                   # "state,rate,elapsed"
        parts = val.split(",")
        st = STATES.get(parts[0], "?") if parts and parts[0] else "?"
        el = f"{float(parts[2]):.1f}s" if len(parts) > 2 and parts[2] else ""
        val = f"{st} {el}"
    if key == (2, 3) and val:
        s = int(float(val)); val = f"{s // 60}:{s % 60:02d}"
    if key == (2, 2):
        print(f"\n{CYAN}{BOLD}{stamp()}  TITLE    {val}{OFF}")
    elif key in ((2, 0), (2, 1)):
        print(f"{YEL}{stamp()}  {name:<8} {val}{OFF}")
    else:
        print(f"{DIM}{stamp()}  {name:<8} {val}{OFF}")


def main():
    global TITLE_ONLY
    ap = argparse.ArgumentParser(description="Live, timestamped view of an AMS desk-test log.")
    ap.add_argument("log", help="serial log file written by the logger")
    ap.add_argument("--title-only", action="store_true",
                    help="print one line per title change and nothing else")
    args = ap.parse_args()
    TITLE_ONLY, path = args.title_only, args.log
    with open(path, "rb") as f:
        f.seek(0, 2)                                    # start at the end, like tail -f
        buf = b""
        while True:
            chunk = f.read()
            if not chunk:
                time.sleep(0.05)
                continue
            buf += chunk.replace(b"\x00", b"")
            *lines, buf = buf.split(b"\n")
            for raw in lines:
                show(raw.decode("utf-8", "replace").rstrip("\r"))
            sys.stdout.flush()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
