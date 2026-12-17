#!/usr/bin/env python3
"""
Decode a Saleae CSV capture of a Honda GA-Net II (NEC IEBus) pair into frames.

Companion to ../duet/duet_decode.py, for the *other* iMID bus. Spec and pin numbers:
../../reference/ga-net.md ; capture procedure: ../../docs/notes/GA-Net-HANDOFF.txt .

PHYSICAL LAYER
  Differential pair, wired-AND, multi-master, half-duplex (uPD6708 datasheet):
      logic "1"  =  BUS+ minus BUS-  <=  20 mV   ("low level",  the idle state)
      logic "0"  =  BUS+ minus BUS-  >= 120 mV   ("high level")
  Logic 1 is the *quiet* bus. In this decoder level 1 = driven (logic "0"), level 0 =
  quiet; polarity is auto-detected.

BIT TIMING -- MEASURED on the CR-V (2026-12-17, LM339 front end, 627/627 frames
  parity-clean, ../../reference/ga-net.md "Measured on the car"):
      bit 0 :  high ~33 us, low ~6 us      } one bit = ~39 us (~25.6 kbit/s raw),
      bit 1 :  high ~20 us, low ~18 us     } i.e. the datasheet's MODE 2 class of timing
      start :  high ~170 us, low ~20 us    <- a long DRIVEN pulse, not a quiet gap
  Every bit begins with a rising edge and **the width of the high pulse is the bit**:
  wide = 0, narrow = 1. The decoder SELF-CALIBRATES the narrow/wide split from the
  high-pulse histogram, treats any high wider than START_MULT x the wide pulse as a
  start bit, and ends a frame at a quiet gap longer than IDLE_MULT x the wide pulse.
  Short lows inside a frame (~90 us ones occur) are ignored, never frame boundaries.
  PITFALL (fixed here): an earlier version assumed mode 0 (~163 us/bit) and a start
  bit that was a long LOW. On the real bus it read the 170 us start pulse as the first
  data bit, so every address came out shifted one bit (master 0x100 printed as 0x880)
  and no frame passed parity.

FRAME ("communication frame", datasheet Fig. 2-1), every field MSB first:
      start bit        1     the long high above
      broadcast bit    1     0 = broadcast, 1 = ordinary   (yes, 0 means broadcast)
      master address  12  +P                    <- no acknowledge bit on this field
      slave address   12  +P +A
      control field    4  +P +A
      message length   8  +P +A                 <- 0x00 means 256, not 0
      data byte        8  +P +A   x N
  P = even parity over that field's bits (parity bit is 1 when the field has an odd
      number of 1s, so field+parity always has an even number of 1s).
  A = acknowledge, and it is INVERTED: **A=0 is ACK, A=1 is NAK**.
  In broadcast communication the acknowledge bits are not driven. The datasheet is
  ambiguous on whether the slot is on the wire; the car settles it: the slots ARE
  there and read 1 (undriven). The decoder still tries both and keeps the parse with
  fewer parity errors; --ack-mode forces one or the other.
  Message length counts the whole message; if it exceeds the mode's maximum per frame
  the message continues in further frames and the length field of the later frames
  counts the bytes still to come. On the car every message seen (up to 31 data bytes)
  fit in one frame.

CONTROL FIELD (datasheet Table 2-3). Bit 3 is the direction: 1 = master writes to
  slave, 0 = master reads from slave. 0x1/0x2/0x8/0x9/0xC/0xD are undefined and get no
  acknowledge. The two you expect to carry now-playing text are 0xE (writes command)
  and 0xF (writes data) -- most likely 0xF.

WHAT THIS TOOL IS FOR. Honda's *message catalog* on top of IEBus is unpublished; only
the link layer above is documented. So the point of a capture is the crib: decode
frames across a track change and look for the payload that changes with the track.
Use --crib for that; it groups frames by (broadcast, master, slave, control) and marks
which payload bytes moved between consecutive frames in a group.

INPUT. Saleae CSV, either flavour; the format is auto-detected.
  * ANALOG export (two columns, volts) -- the straight-off-the-pair capture. Give
    --plus/--minus, or let it pick the two most active analog columns. It differences
    them in software and applies the datasheet's 20 mV / 120 mV levels as a Schmitt
    trigger. 20 mV is only ~1 LSB on a Saleae analog input, so treat an analog decode
    as indicative and confirm anything load-bearing with the comparator front end.
  * DIGITAL export (0/1 columns) -- what you get from the LM339 comparator front end
    in ga-net.md ("The comparator to build"). Pick the column with --ch if needed;
    polarity is auto-detected, --invert overrides.
  * PULSE LIST (--pulses) -- "duration_us,level" per line, which is what an ESP32's RMT
    peripheral gives you (the ESP32 bridge's eventual input). Lines may also be
    "level,duration_us" --
    pass --pulses-swapped -- and a leading non-numeric header line is skipped.
  Sample rate: the shortest feature is the ~6 us low after a 0 bit, so capture at
  2 MS/s for margin (the Saleae software also asks for it). 500 kS/s (~3 samples on that
  low) still decoded a car capture with every parity bit good, so it works. This
  reader streams, so big files decode in flat memory. (A pulse list has no sample rate;
  the ESP32 RMT's 1 us tick is fine, a coarser one is not.)

Usage:
  python3 -I iebus_decode.py <capture.csv>                  # decode and print frames
  python3 -I iebus_decode.py <capture.csv> --crib           # group payloads for a crib
  python3 -I iebus_decode.py <capture.csv> --messages       # join split frames, GA-Net view
  python3 -I iebus_decode.py <capture.csv> --text           # now-playing text, per field
  python3 -I iebus_decode.py <capture.csv> --stats          # calibration + bus health
  python3 -I iebus_decode.py <capture.csv> --plus 'GA+' --minus 'GA-'
  python3 -I iebus_decode.py <capture.csv> --bits           # raw bit/pulse dump
Options:
  --plus/--minus COL   analog channel by header name or 0-based index
  --ch COL             single pre-squared channel (digital / comparator capture)
  --pulses             input is a "duration_us,level" pulse list (ESP32 RMT), not a
                       sampled CSV; --pulses-swapped if the columns are the other way
  --invert             flip the squared signal
  --hi V / --lo V      override the 0.120 / 0.020 V Schmitt levels (analog only)
  --unit US            force the period U in microseconds instead of self-calibrating
  --mode N             0/1/2, only used for the per-frame data-byte cap (default 2,
                       the timing class measured on the car)
  --ack-mode M         auto (default) | always | never
  --max N              stop after N frames
"""
import csv, sys, statistics

# Datasheet levels, in volts: logic 0 (high) >= 120 mV, logic 1 (low) <= 20 mV.
HI_V, LO_V = 0.120, 0.020
MODE_MAX_BYTES = {0: 16, 1: 32, 2: 128}
# Fig. 2-1 header..length transfer time / 45 bits, and data byte / 10 bits.
MODE_BIT_US = {0: 7330.0 / 45, 1: 2090.0 / 45, 2: 1590.0 / 45}

CONTROL = {
    0x0: "read slave status (SSR)",
    0x1: "undefined",
    0x2: "undefined",
    0x3: "read and lock data",
    0x4: "read lock address (low 8)",
    0x5: "read lock address (high 4)",
    0x6: "read and unlock slave status",
    0x7: "read data",
    0x8: "undefined",
    0x9: "undefined",
    0xA: "write and lock command",
    0xB: "write and lock data",
    0xC: "undefined",
    0xD: "undefined",
    0xE: "write command",
    0xF: "write data",
}


# ---------------------------------------------------------------- CSV ingest

def sniff(path):
    """Return (header, is_analog). Analog if any non-first cell is not 0/1."""
    with open(path, newline="") as f:
        r = csv.reader(f)
        header = [h.strip() for h in next(r)]
        analog = False
        for i, row in enumerate(r):
            if i >= 200:
                break
            for cell in row[1:]:
                c = cell.strip()
                if c and c not in ("0", "1"):
                    analog = True
                    break
            if analog:
                break
    return header, analog


def pick_columns(path, header, analog, want_plus, want_minus, want_ch):
    """Resolve requested columns, or choose by activity over a leading sample."""
    def resolve(spec):
        if spec is None:
            return None
        s = str(spec).strip()
        if s.isdigit():
            # A bare integer is a 0-based *data* column; column 0 of the CSV is Time.
            c = int(s) + 1
            if c >= len(header):
                sys.exit("column %s is past the end of %s" % (s, header))
            return c
        low = [h.lower() for h in header]
        if s.lower() in low:
            return low.index(s.lower())
        for i, h in enumerate(low):
            if s.lower() in h:
                return i
        sys.exit("no column matching %r in %s" % (spec, header))

    if want_ch is not None:
        return [resolve(want_ch)], None
    p, m = resolve(want_plus), resolve(want_minus)
    if p is not None and m is not None:
        return [p, m], None
    # Measure activity on every data column over the first chunk of the file.
    ncol = len(header)
    acc = [[] for _ in range(ncol)]
    with open(path, newline="") as f:
        r = csv.reader(f)
        next(r)
        for i, row in enumerate(r):
            if i >= 20000 or len(row) < ncol:
                break
            for c in range(1, ncol):
                try:
                    acc[c].append(float(row[c]))
                except ValueError:
                    pass
    def spread(c):
        v = acc[c]
        if len(v) < 2:
            return 0.0
        return (statistics.pstdev(v) if analog else
                sum(1 for i in range(1, len(v)) if v[i] != v[i - 1]))
    ranked = sorted(range(1, ncol), key=spread, reverse=True)
    if analog:
        if p is None and m is None:
            if len(ranked) < 2 or spread(ranked[1]) <= 0:
                sys.exit("could not find two active analog columns; pass --plus/--minus")
            p, m = ranked[0], ranked[1]
        elif m is None:
            m = next(c for c in ranked if c != p)
        else:
            p = next(c for c in ranked if c != m)
        return [p, m], None
    return [ranked[0]], None


def squared_runs(path, cols, analog, invert, hi_v, lo_v):
    """Stream the CSV and yield (level, t_start, width) runs of the squared signal.

    Analog: diff = plus - minus, Schmitt triggered at the datasheet levels.
    Digital: the column as-is. In both cases level 1 == IEBus logic "0" (bus active
    high / driven), level 0 == IEBus logic "1" (quiet bus), which is what the bit
    decoder below expects.
    """
    runs = []
    lvl = None
    t0 = None
    tprev = None
    sign = 1

    if analog:
        # Decide the sign of the pair from a leading sample: if the activity is mostly
        # negative, the probes are swapped. Cheap and self-documenting.
        pos = neg = 0.0
        with open(path, newline="") as f:
            r = csv.reader(f)
            next(r)
            for i, row in enumerate(r):
                if i >= 20000:
                    break
                try:
                    d = float(row[cols[0]]) - float(row[cols[1]])
                except (ValueError, IndexError):
                    continue
                pos = max(pos, d)
                neg = min(neg, d)
        if -neg > pos:
            sign = -1

    with open(path, newline="") as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            try:
                t = float(row[0])
                if analog:
                    v = sign * (float(row[cols[0]]) - float(row[cols[1]]))
                    if lvl is None:
                        cur = 1 if v >= hi_v else 0
                    elif lvl == 0:
                        cur = 1 if v >= hi_v else 0
                    else:
                        cur = 0 if v <= lo_v else 1
                else:
                    cur = 1 if float(row[cols[0]]) >= 0.5 else 0
            except (ValueError, IndexError):
                continue
            if invert:
                cur ^= 1
            if lvl is None:
                lvl, t0 = cur, t
            elif cur != lvl:
                runs.append((lvl, t0, t - t0))
                lvl, t0 = cur, t
            tprev = t
    if lvl is not None and tprev is not None and tprev > t0:
        runs.append((lvl, t0, tprev - t0))
    return runs, sign


def pulse_runs(path, invert, swapped):
    """Read a "duration_us,level" pulse list into (level, t_start, width) runs.

    This is the ESP32/RMT shape: the front end already squared the bus with a
    comparator and reported edge-to-edge durations, so there is no sample rate and
    no threshold to pick. Adjacent same-level entries are merged, which also absorbs
    an RMT buffer boundary landing mid-pulse.
    """
    runs = []
    t = 0.0
    with open(path) as f:
        for ln, line in enumerate(f):
            s = line.strip().replace(",", " ").replace(";", " ")
            if not s or s.startswith("#"):
                continue
            parts = s.split()
            if len(parts) < 2:
                continue
            try:
                a, b = float(parts[0]), float(parts[1])
            except ValueError:
                if ln == 0:
                    continue        # a header line
                continue
            dur_us, lvl = (b, a) if swapped else (a, b)
            lvl = 1 if lvl >= 0.5 else 0
            if invert:
                lvl ^= 1
            if dur_us <= 0:
                continue
            w = dur_us / 1e6
            if runs and runs[-1][0] == lvl:
                runs[-1][2] += w
            else:
                runs.append([lvl, t, w])
            t += w
    return [(l, s, w) for l, s, w in runs], 1


def autopolarity(runs):
    """Find the idle (logic "1") level and map it to 0. Returns possibly-flipped runs.

    The idle level is the one holding the LONGEST single run: gaps between frames and
    start bits are far longer than any bit pulse. (Picking the level that holds most of
    the TOTAL time fails on a dense burst of back-to-back frames -- e.g. a track-change
    text burst -- where the active level can dominate; the two-frame self-test caught it.)
    """
    m1 = max((w for l, _, w in runs if l == 1), default=0.0)
    m0 = max((w for l, _, w in runs if l == 0), default=0.0)
    if m1 > m0:
        return [(l ^ 1, s, w) for l, s, w in runs], True
    return runs, False


# ------------------------------------------------------------- calibration

def calibrate(runs, forced_unit_us=None):
    """Split the high-pulse widths into narrow (bit 1) and wide (bit 0) clusters.

    1-D 2-means on the highs between the 10th and 90th percentile (start bits are rare
    enough to fall outside). On the car: narrow ~20 us, wide ~33 us. "unit" is kept for
    the old reports and equals the narrow width here.
    """
    highs = sorted(w for l, _, w in runs if l == 1)
    if len(highs) < 20:
        return None
    if forced_unit_us:
        u = forced_unit_us / 1e6          # the narrow (bit-1) high pulse
        return {"unit": u, "split": 1.33 * u, "narrow": u, "wide": 1.65 * u,
                "n": len(highs), "forced": True}
    lo, hi = highs[len(highs) // 10], highs[-len(highs) // 10 - 1]
    a, b = lo, hi
    if b <= a:
        return None
    for _ in range(60):
        mid = (a + b) / 2.0
        la = [w for w in highs if w <= mid]
        lb = [w for w in highs if w > mid]
        if not la or not lb:
            break
        na, nb = statistics.median(la), statistics.median(lb)
        if abs(na - a) < 1e-12 and abs(nb - b) < 1e-12:
            break
        a, b = na, nb
    return {"unit": a, "split": (a + b) / 2.0, "narrow": a, "wide": b,
            "n": len(highs), "forced": False}


# ------------------------------------------------------------- bit decoding

START_MULT = 2.5   # a high wider than this x the wide (bit-0) pulse is a start bit
IDLE_MULT = 10.0   # a quiet gap longer than this x the wide pulse ends a frame


def frames_of_bits(runs, cal, start_mult=START_MULT, idle_mult=IDLE_MULT):
    """Turn the run list into one bit list per frame.

    A frame begins at a start bit (a long HIGH, ~170 us on the car) and ends at the next
    start bit or at a long quiet gap. Every other high is one bit: narrower than the
    calibrated split = 1, wider = 0. Lows inside a frame carry no information.
    """
    wide = cal["wide"]
    split = cal["split"]
    start_w = start_mult * wide
    idle_w = idle_mult * wide
    bursts = []
    cur = None
    for lvl, t, w in runs:
        if lvl == 0:
            if w > idle_w and cur is not None:
                bursts.append(cur)
                cur = None
            continue
        if w > start_w:
            if cur is not None:
                bursts.append(cur)
            cur = []
            continue
        if cur is None:
            continue  # bits with no start bit seen (capture began mid-frame)
        cur.append((t, 0 if w > split else 1, w))
    if cur is not None:
        bursts.append(cur)
    out = []
    for b in bursts:
        if len(b) >= 16:
            out.append({"t": b[0][0], "bits": [x[1] for x in b],
                        "widths": [x[2] for x in b]})
    return out


def bit_period_us(runs, cal):
    """Median rising-edge-to-rising-edge time of ordinary bits, in microseconds."""
    start_w = START_MULT * cal["wide"]
    per = []
    for k in range(len(runs) - 1):
        l1, _, w1 = runs[k]
        l2, _, w2 = runs[k + 1]
        if l1 == 1 and l2 == 0 and w1 <= start_w and w2 <= 2 * cal["wide"]:
            per.append(w1 + w2)
    return statistics.median(per) * 1e6 if per else None


def take(bits, i, n):
    if i + n > len(bits):
        return None, i
    v = 0
    for k in range(n):
        v = (v << 1) | bits[i + k]
    return v, i + n


def even_parity_ok(value, nbits, parity):
    ones = bin(value).count("1") + parity
    return ones % 2 == 0


def parse_frame(bits, mode, with_acks):
    """Parse one bit list per Fig. 2-1. Returns a dict with per-field parity/ack."""
    i = 0
    f = {"errors": [], "parity_bad": 0, "naks": 0, "with_acks": with_acks}

    bcast, i = take(bits, i, 1)
    if bcast is None:
        return None
    f["broadcast"] = (bcast == 0)   # 0 = broadcast, 1 = ordinary

    def field(name, nbits, has_ack):
        nonlocal i
        v, i = take(bits, i, nbits)
        if v is None:
            f["errors"].append("truncated in %s" % name)
            return None
        p, i = take(bits, i, 1)
        if p is None:
            f["errors"].append("truncated at %s parity" % name)
            return None
        if not even_parity_ok(v, nbits, p):
            f["parity_bad"] += 1
            f.setdefault("parity_fail", []).append(name)
        if has_ack:
            a, i = take(bits, i, 1)
            if a is None:
                f["errors"].append("truncated at %s ack" % name)
                return None
            # A=0 is ACK, A=1 is NAK. In a broadcast nobody drives the slot, so it
            # reads 1 -- not a NAK (measured on the car: the slots ARE on the wire).
            if a == 1 and not f["broadcast"]:
                f["naks"] += 1
                f.setdefault("nak", []).append(name)
        return v

    f["master"] = field("master", 12, False)          # never has an ack
    if f["master"] is None:
        return f
    f["slave"] = field("slave", 12, with_acks)
    if f["slave"] is None:
        return f
    f["control"] = field("control", 4, with_acks)
    if f["control"] is None:
        return f
    f["length"] = field("length", 8, with_acks)
    if f["length"] is None:
        return f
    nominal = 256 if f["length"] == 0 else f["length"]
    f["length_nominal"] = nominal
    cap = MODE_MAX_BYTES.get(mode, 16)
    want = min(nominal, cap)
    f["continues"] = nominal > cap
    data = []
    for k in range(want):
        v = field("data[%d]" % k, 8, with_acks)
        if v is None:
            break
        data.append(v)
    f["data"] = data
    f["short"] = len(data) < want
    f["bits_used"] = i
    f["bits_total"] = len(bits)
    return f


def parse_best(bits, mode, ack_mode):
    """Broadcast ack slots are ambiguous in the datasheet, so try both and score."""
    if ack_mode == "always":
        return parse_frame(bits, mode, True)
    if ack_mode == "never":
        return parse_frame(bits, mode, False)
    a = parse_frame(bits, mode, True)
    if a is None:
        return None
    if not a.get("broadcast"):
        return a
    b = parse_frame(bits, mode, False)
    if b is None:
        return a
    def score(f):
        return (f["parity_bad"] + 4 * len(f["errors"]) +
                (0 if f.get("data") else 2) + (1 if f.get("short") else 0))
    return b if score(b) < score(a) else a


# ------------------------------------------------------------------ output

def reassemble(frames):
    """Join frames into messages. A message longer than the mode's per-frame maximum
    continues in later frames from the same master to the same slave with the same
    control, each carrying a length field = bytes still to come. Returns dicts with
    master, slave, control, broadcast, t, data, frames (count), complete."""
    out, pending = [], {}
    for f in frames:
        if f.get("master") is None or f.get("data") is None:
            continue
        key = (f["master"], f.get("slave"), f.get("control"))
        p = pending.get(key)
        if p is not None and f["length_nominal"] == p["total"] - len(p["data"]):
            p["data"] += f["data"]; p["frames"] += 1
        else:
            if p is not None:                     # an unfinished message was abandoned
                out.append(p)
            p = {"master": f["master"], "slave": f.get("slave"), "control": f.get("control"),
                 "broadcast": f.get("broadcast"), "t": f.get("t", 0.0),
                 "total": f["length_nominal"], "data": list(f["data"]), "frames": 1}
        p["complete"] = len(p["data"]) >= p["total"]
        if p["complete"]:
            pending.pop(key, None)
            out.append(p)
        else:
            pending[key] = p
    out += [p for p in pending.values()]
    out.sort(key=lambda m: m["t"])
    return out


def ganet_checksum_ok(msg):
    """The sasanqua HU's GA-Net message checksum (last byte); see iebus_synth.py."""
    d = msg["data"]
    if not msg.get("complete") or len(d) < 2:
        return False
    def swap(a):
        return ((a >> 4) + ((a & 0xF) << 4)) & 0xFF
    s = ((0x0F if msg.get("broadcast") else 0x8F) + len(d) + sum(d[:-1]) +
         swap(msg["master"]) + swap(msg["slave"] or 0)) & 0xFF
    return s == d[-1]


def print_messages(frames, limit):
    """One line per message; class-0x60/0x68 text messages are unpacked."""
    msgs = reassemble(frames)
    print("%-12s %-4s %-4s %-3s %-4s %-6s %s" %
          ("time[s]", "mstr", "slav", "ctl", "len", "cksum", "data"))
    for m in msgs[:limit]:
        d = m["data"]
        ck = "ok" if ganet_checksum_ok(m) else ("short" if not m["complete"] else "BAD")
        line = "%-12.6f %03x  %03x  %X   %-4d %-6s %s" % (
            m["t"], m["master"], m["slave"] or 0, m["control"] or 0, m["total"], ck, hexs(d))
        if len(d) >= 25 and d[0] in (0x60, 0x68):
            txt = text_of(d[8:24])
            line += "\n%14stext: %s  chunk %d  %s" % (
                "", TEXT_FIELDS.get(d[5], "field %02x" % d[5]), d[7] >> 4,
                "(cleared)" if txt is None else repr(txt))
        print(line)
    if len(msgs) > limit:
        print("... %d more messages" % (len(msgs) - limit))


# Class-0x60 text field IDs (byte 5). MEASURED 2026-12-17 on the stock radio, iPod via
# USB, sender 0x132 -> radio 0x100; the same IDs appear in the sasanqua HU firmware.
TEXT_FIELDS = {0xB8: "title", 0xB9: "album", 0xBA: "artist", 0xBD: "genre",
               0xBE: "composer", 0xBF: "field bf"}


def text_of(raw):
    """Decode a text field: UTF-16BE when it looks like it, else Latin-1. 0xFF pads."""
    b = bytes(raw)
    cut = b.find(b"\xff\xff")
    if cut >= 0:
        b = b[:cut]
    if not b.strip(b"\x00"):
        return None                         # an all-zero field = "clear"
    if len(b) % 2 == 0 and any(b[k] in (0x00, 0x04) for k in range(0, len(b), 2)):
        return b.decode("utf-16-be", "replace")
    return b.rstrip(b"\xff").decode("latin-1")


def _padded_end(part):
    """True when a 16-byte chunk holds the field's 0xFFFF end padding."""
    return any(part[k] == 0xFF and part[k + 1] == 0xFF for k in range(0, len(part) - 1, 2))


def print_text(frames):
    """Reassemble class-0x60 text fields and print one line per completed field.

    Layout seen on the car (sender 0x132 -> radio 0x100): [0]=0x60, [5]=field ID,
    [6]=0x02 (text), [7]=chunk<<4 | a low nibble that is NOT a chunk count (the HU
    firmware fills it from a line record), [8..23] = 16 text bytes, then the checksum.
    A field ends at the chunk holding its 0xFFFF padding; a string of exactly 16n bytes
    is followed by an all-0xFF chunk. An all-zero chunk 0 is the sender clearing the
    field before a track change. Missing chunks show as "<?>".
    """
    state = {}
    n = 0
    for m in reassemble(frames):
        d = m["data"]
        if len(d) < 25 or d[0] not in (0x60, 0x68) or d[6] != 0x02:
            continue
        key = (m["master"], m["slave"], d[5])
        chunk = d[7] >> 4
        part = d[8:24]
        st = state.setdefault(key, {"parts": {}, "done": True})
        if chunk == 0:
            st["parts"], st["done"] = {}, False
        if st["done"]:
            continue
        st["parts"][chunk] = part
        cleared = chunk == 0 and not any(part)
        if not cleared and not _padded_end(part):
            continue
        st["done"] = True
        raw, gaps = [], False
        for k in range(chunk + 1):
            if k in st["parts"]:
                raw += st["parts"][k]
            else:
                gaps = True
                raw += list("<?>".encode("utf-16-be"))
        txt = None if cleared else text_of(raw)
        ck = "" if ganet_checksum_ok(m) else "  [checksum BAD]"
        print("%-11.3f %03x->%03x  %-9s %s%s%s" % (
            m["t"], m["master"], m["slave"] or 0, TEXT_FIELDS.get(d[5], "field %02x" % d[5]),
            "(cleared)" if txt is None else repr(txt), "  [chunk missing]" if gaps else "", ck))
        n += 1
    if not n:
        print("no complete class-0x60 text fields found")


def ascii_of(data):
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def hexs(data):
    return " ".join("%02x" % b for b in data)


def describe(f):
    ctl = f.get("control")
    bits = []
    if f.get("broadcast"):
        bits.append("BCAST" + ("/general" if f.get("slave") == 0xFFF else "/group"))
    if f.get("parity_bad"):
        bits.append("PARITY x%d(%s)" % (f["parity_bad"], ",".join(f.get("parity_fail", []))))
    if f.get("naks"):
        bits.append("NAK(%s)" % ",".join(f.get("nak", [])))
    if f.get("continues"):
        bits.append("CONTINUES")
    if f.get("short"):
        bits.append("SHORT")
    if f.get("errors"):
        bits.append(";".join(f["errors"]))
    if not f.get("with_acks"):
        bits.append("no-ack-slots")
    tag = ("  [" + ", ".join(bits) + "]") if bits else ""
    return "%-28s" % ("%X %s" % (ctl, CONTROL.get(ctl, "?")) if ctl is not None else "ctl?") + tag


def print_frames(frames, limit):
    print("%-12s %-5s %-5s %-28s %-4s %s" %
          ("time[s]", "mstr", "slav", "control", "len", "data"))
    for f in frames[:limit]:
        if f.get("master") is None:
            continue
        print("%-12.6f %03x   %03x   %s %-4s %s | %s" % (
            f["t"], f["master"], f["slave"] if f.get("slave") is not None else 0xFFF,
            describe(f), f.get("length_nominal", "?"),
            hexs(f.get("data", [])), ascii_of(f.get("data", []))))


def print_crib(frames):
    """Group by (bcast, master, slave, control) and show what moves between frames.

    The group whose payload changes exactly at your track change is the now-playing
    message. Bytes that differ from the previous frame in the same group are
    bracketed.
    """
    groups = {}
    for f in frames:
        if f.get("master") is None or not f.get("data"):
            continue
        k = (f.get("broadcast"), f["master"], f.get("slave"), f.get("control"))
        groups.setdefault(k, []).append(f)
    print("%d message group(s) by (bcast, master, slave, control)\n" % len(groups))
    order = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    for (bc, m, s, c), fs in order:
        payloads = [bytes(f["data"]) for f in fs]
        changing = len(set(payloads)) > 1
        print("=" * 78)
        print("master %03x -> slave %03x  control %X (%s)%s" %
              (m, s if s is not None else 0xFFF, c, CONTROL.get(c, "?"),
               "  BROADCAST" if bc else ""))
        print("  %d frame(s), %d distinct payload(s)  -> %s" %
              (len(fs), len(set(payloads)),
               "VARIES (crib candidate)" if changing else "static"))
        prev = None
        shown = 0
        for f in fs:
            d = bytes(f["data"])
            if prev is not None and d == prev:
                continue
            cells = []
            for idx, b in enumerate(d):
                if prev is not None and idx < len(prev) and prev[idx] != b:
                    cells.append("[%02x]" % b)
                else:
                    cells.append(" %02x " % b)
            print("  %-11.6f len=%-4s %s" % (f["t"], f.get("length_nominal", "?"),
                                             "".join(cells)))
            print("  %-11s %-8s %s" % ("", "", "  " + ascii_of(d)))
            prev = d
            shown += 1
            if shown >= 40:
                print("  ... (%d more frames in this group)" % (len(fs) - shown))
                break
        print()


def print_stats(runs, cal, frames, flipped, sign, analog):
    tot = sum(w for _, _, w in runs)
    print("capture       %.3f s, %d level runs" % (tot, len(runs)))
    if analog:
        print("pair sign     %s (probes %s)" %
              ("+" if sign > 0 else "-",
               "as labelled" if sign > 0 else "swapped -- decoded inverted"))
    print("polarity      %s" % ("flipped to idle-low" if flipped else "idle already low"))
    if not cal:
        print("calibration   FAILED: too few high pulses to histogram.")
        print("              If the bus looks dead, re-read ga-net.md: a Saleae DIGITAL")
        print("              input cannot see this bus at all (threshold > 1 V vs a")
        print("              120 mV swing). Analog mode or a comparator is mandatory.")
        return
    print("calibration   narrow %.1f us (bit 1), wide %.1f us (bit 0), split %.1f us%s, n=%d"
          % (cal["narrow"] * 1e6, cal["wide"] * 1e6, cal["split"] * 1e6,
             " (forced)" if cal["forced"] else "", cal["n"]))
    bit_us = bit_period_us(runs, cal)
    if bit_us:
        best = min(MODE_BIT_US, key=lambda m: abs(MODE_BIT_US[m] - bit_us))
        poor = abs(MODE_BIT_US[best] - bit_us) > 0.35 * MODE_BIT_US[best]
        print("bit period    %.1f us  => closest to IEBus mode %d (%.1f us/bit)%s"
              % (bit_us, best, MODE_BIT_US[best],
                 "  <- as measured on the CR-V (~39 us)" if best == 2 and not poor else ""))
        if poor:
            print("              WARNING: that is a poor match to any mode. Suspect noise,")
            print("                       a bad probe contact, or that this is not IEBus.")
    highs = [w for l, _, w in runs if l == 1]
    if not frames and highs and statistics.median(highs) > 150e-6:
        print("              LIKELY A LEAD OFF THE BUS: nearly every pulse is a long, same-width")
        print("              hump (median %.0f us) and no 20/33 us bits exist. On the CR-V this"
              % (statistics.median(highs) * 1e6))
        print("              was a half-seated harness pin; meter each lead.")
    ok = [f for f in frames if f.get("master") is not None and not f["errors"]]
    clean = [f for f in ok if not f["parity_bad"]]
    print("frames        %d burst(s), %d parsed, %d with every parity bit good (%.0f%%)"
          % (len(frames), len(ok), len(clean),
             100.0 * len(clean) / len(ok) if ok else 0.0))
    if ok and len(clean) < 0.8 * len(ok):
        print("              A low parity rate means the bit slicing is off, not that")
        print("              the car is broken. Check the probes first (a half-seated")
        print("              pin smeared every pulse into ~0.5 ms humps on the car).")
    masters = {}
    for f in ok:
        masters[f["master"]] = masters.get(f["master"], 0) + 1
    if masters:
        print("masters seen  " + ", ".join("%03x x%d" % (k, v) for k, v in
                                           sorted(masters.items(), key=lambda kv: -kv[1])))


# -------------------------------------------------------------------- main

def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = argv[1]
    opt = {"--plus": None, "--minus": None, "--ch": None, "--hi": None, "--lo": None,
           "--unit": None, "--mode": "2", "--ack-mode": "auto", "--max": "200"}
    flags = set()
    i = 2
    while i < len(argv):
        a = argv[i]
        if a in opt:
            if i + 1 >= len(argv):
                sys.exit("%s needs a value" % a)
            opt[a] = argv[i + 1]
            i += 2
        elif a in ("--crib", "--stats", "--bits", "--invert", "--pulses",
                   "--pulses-swapped", "--messages", "--text"):
            flags.add(a)
            i += 1
        else:
            sys.exit("unknown option %r" % a)

    hi_v = float(opt["--hi"]) if opt["--hi"] else HI_V
    lo_v = float(opt["--lo"]) if opt["--lo"] else LO_V
    mode = int(opt["--mode"])
    limit = int(opt["--max"])

    pulses = "--pulses" in flags or "--pulses-swapped" in flags
    if pulses:
        analog = False
        print("# %s : pulse list (duration_us, level)%s" %
              (path, ", columns swapped" if "--pulses-swapped" in flags else ""))
        runs, sign = pulse_runs(path, "--invert" in flags,
                                "--pulses-swapped" in flags)
    else:
        header, analog = sniff(path)
        cols, _ = pick_columns(path, header, analog, opt["--plus"], opt["--minus"],
                               opt["--ch"])
        if analog and opt["--ch"] is None and len(cols) < 2:
            sys.exit("analog capture needs two columns; pass --plus and --minus")
        kind = "analog" if analog and opt["--ch"] is None else "digital/comparator"
        print("# %s : %s capture, columns %s" %
              (path, kind, ", ".join(header[c] for c in cols)))
        if analog and opt["--ch"] is None:
            print("# differencing %s - %s, Schmitt at %.0f mV / %.0f mV (datasheet levels)"
                  % (header[cols[0]], header[cols[1]], hi_v * 1000, lo_v * 1000))
        runs, sign = squared_runs(path, cols, analog and opt["--ch"] is None,
                                  "--invert" in flags, hi_v, lo_v)
    if len(runs) < 10:
        print("# only %d level transitions -- the bus looks idle or unseen." % len(runs))
        print("# Saleae DIGITAL inputs cannot see IEBus (>1 V threshold vs 120 mV swing).")
        return 1
    runs, flipped = autopolarity(runs)
    cal = calibrate(runs, float(opt["--unit"]) if opt["--unit"] else None)
    if not cal:
        print_stats(runs, cal, [], flipped, sign, analog)
        return 1
    bursts = frames_of_bits(runs, cal)
    frames = []
    for b in bursts:
        f = parse_best(b["bits"], mode, opt["--ack-mode"])
        if f:
            f["t"] = b["t"]
            f["widths"] = b["widths"]
            frames.append(f)

    if "--bits" in flags:
        for b in bursts[:limit]:
            print("%.6f  %3d bits  %s" % (b["t"], len(b["bits"]),
                                          "".join(str(x) for x in b["bits"])))
        return 0
    if "--stats" in flags:
        print_stats(runs, cal, frames, flipped, sign, analog)
        return 0
    if "--crib" in flags:
        print_crib(frames)
        return 0
    if "--messages" in flags:
        print_messages(frames, limit)
        return 0
    if "--text" in flags:
        print_text(frames)
        return 0
    print_frames(frames, limit)
    if len(frames) > limit:
        print("... %d more frames (--max to raise the cap)" % (len(frames) - limit))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
