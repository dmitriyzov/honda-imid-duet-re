#!/usr/bin/env python3
"""
Generate a synthetic Saleae-style CSV of a GA-Net II (NEC IEBus) bus, with the bit
timing MEASURED on the CR-V (2026-12-17).

Two jobs:
  1. It is the test fixture for iebus_decode.py -- build frames with known contents,
     decode them back, and check every field survives. Run --selftest.
  2. It gives you a known-good file to check a capture-and-decode pipeline at the desk.

It is NOT a bus emulator: nothing here drives a wire.

Bit cell written here (measured on the car, scaled by --bit-us / 39):
      bit 0 : high 33 us, low 6 us        bit 1 : high 20 us, low 19 us
      start : high 170 us, low 20 us      idle between frames: --gap-us

Usage:
  python3 -I iebus_synth.py --selftest
  python3 -I iebus_synth.py --demo out.csv [--analog] [--noise 0.004] [--rate 2000000]
  python3 -I iebus_synth.py out.csv --frame MASTER:SLAVE:CTRL:hexbytes [--frame ...]
  python3 -I iebus_synth.py out.csv --message MASTER:SLAVE:CTRL:hexbytes [--ganet] [--mode N]
Options:
  --analog         write volts (two columns, BUS+/BUS-) instead of a 0/1 column
  --pulses         write a "duration_us,level" pulse list (the ESP32/RMT shape);
                   decode it with iebus_decode.py --pulses
  --rate HZ        sample rate for the written CSV (default 2000000)
  --bit-us US      bit period in microseconds (default 39, as measured)
  --gap-us US      idle between frames in microseconds (default 2000)
  --noise V        gaussian noise amplitude, analog mode only
  --broadcast      emit the frames as broadcast (no acknowledge bits)
  --jitter PCT     random per-period jitter, percent (default 0)
  --message SPEC   one MESSAGE, split into frames at the mode's per-frame maximum: the
                   first frame's length field is the whole message, each later frame's
                   is the bytes still to come
  --ganet          append the GA-Net checksum byte to each --message
  --mode N         0/1/2, per-frame data cap for --message (default 2)
"""
import csv, math, random, sys

BIT_US = 39.0                      # measured bit period on the CR-V
# (high, low) in microseconds at BIT_US, measured on the car
CELL_US = {0: (33.0, 6.0), 1: (20.0, 19.0), "start": (170.0, 20.0)}
AMP_HI, AMP_LO = 0.9, 0.0          # volts on BUS+ for logic 0 (high) / logic 1 (low)


def parity_even(value, nbits):
    """Parity bit that makes the count of 1s in field+parity even."""
    return bin(value & ((1 << nbits) - 1)).count("1") & 1


MODE_MAX_BYTES = {0: 16, 1: 32, 2: 128}


def ganet_checksum(master, slave, body, broadcast=False):
    """Last byte of every GA-Net message the sasanqua HU builds (disp_frame_build 0xa7f60;
    the same sum verifies received messages). body = the message WITHOUT the checksum.
    sum = (0x8F unicast | 0x0F broadcast) + L + sum(body) + swap(master) + swap(slave),
    L = len(body) + 1, swap(a) = (a >> 4) + (a << 4) on the 12-bit address, all mod 256."""
    def swap(a):
        return ((a >> 4) + ((a & 0xF) << 4)) & 0xFF
    s = (0x0F if broadcast else 0x8F) + len(body) + 1 + sum(body) + swap(master) + swap(slave)
    return s & 0xFF


def split_message(master, slave, control, data, mode=0):
    """One message -> frames (master, slave, control, chunk, length_field)."""
    cap = MODE_MAX_BYTES[mode]
    out, k = [], 0
    while k < len(data):
        out.append((master, slave, control, data[k:k + cap], len(data) - k))
        k += cap
    return out


def frame_bits(master, slave, control, data, broadcast=False, length=None):
    """Bit list after the start bit, per Fig. 2-1. ACK bits are driven to 0 (= ACK).
    length = the length FIELD (defaults to len(data); a split message's first frame
    carries the whole message length)."""
    bits = []

    def push(value, nbits):
        for k in range(nbits - 1, -1, -1):
            bits.append((value >> k) & 1)

    # Broadcast bit: 0 = broadcast, 1 = ordinary.
    bits.append(0 if broadcast else 1)
    push(master, 12)
    bits.append(parity_even(master, 12))          # master field has no ack
    push(slave, 12)
    bits.append(parity_even(slave, 12))
    if not broadcast:
        bits.append(0)                            # ACK
    push(control, 4)
    bits.append(parity_even(control, 4))
    if not broadcast:
        bits.append(0)
    if not data:
        # Table 2-2: length 0x01..0xFF mean 1..255 bytes and 0x00 means **256**.
        # There is no encoding for "no data bytes", so an empty data field is not a
        # representable frame. (A read control code leaves length+data to the slave.)
        raise ValueError("IEBus has no zero-length encoding: 0x00 means 256 bytes")
    length = (len(data) if length is None else length) & 0xFF   # 256 -> 0x00
    push(length, 8)
    bits.append(parity_even(length, 8))
    if not broadcast:
        bits.append(0)
    for b in data:
        push(b, 8)
        bits.append(parity_even(b, 8))
        if not broadcast:
            bits.append(0)
    return bits


def waveform(frames, bit_us=BIT_US, gap_us=2000.0, broadcast=False, jitter_pct=0.0):
    """Return a list of (level, duration_seconds) runs. level 1 = driven (logic 0)."""
    k = bit_us / BIT_US
    runs = []

    def emit(level, us):
        d = us * k / 1e6
        if jitter_pct:
            d *= 1.0 + random.uniform(-jitter_pct, jitter_pct) / 100.0
        runs.append((level, d))

    emit(0, gap_us / k)
    for fr in frames:
        master, slave, control, data = fr[:4]
        length = fr[4] if len(fr) > 4 else None
        hi, lo = CELL_US["start"]
        emit(1, hi); emit(0, lo)
        for b in frame_bits(master, slave, control, data, broadcast, length):
            hi, lo = CELL_US[b]
            emit(1, hi); emit(0, lo)
        emit(0, gap_us / k)
    merged = []
    for lvl, d in runs:
        if merged and merged[-1][0] == lvl:
            merged[-1][1] += d
        else:
            merged.append([lvl, d])
    return [(l, d) for l, d in merged]


def write_pulses(path, runs):
    """Write a "duration_us,level" pulse list -- the ESP32/RMT shape.

    Use this to validate an ESP32 RMT capture path (the bridge's eventual GA-Net input)
    before trusting it on the car.
    """
    with open(path, "w") as fh:
        fh.write("# duration_us,level  (synthetic GA-Net, measured CR-V timing)\n")
        for lvl, dur in runs:
            fh.write("%.1f,%d\n" % (dur * 1e6, lvl))


def write_csv(path, runs, rate=2000000, analog=False, noise=0.0):
    dt = 1.0 / rate
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Time[s]", "GA_BUS+", "GA_BUS-"] if analog
                   else ["Time[s]", "GA_COMP"])
        t = 0.0
        for lvl, dur in runs:
            n = max(1, int(round(dur / dt)))
            for _ in range(n):
                if analog:
                    plus = AMP_HI if lvl else AMP_LO
                    minus = AMP_LO if lvl else AMP_LO
                    if noise:
                        plus += random.gauss(0, noise)
                        minus += random.gauss(0, noise)
                    w.writerow(["%.9f" % t, "%.6f" % plus, "%.6f" % minus])
                else:
                    w.writerow(["%.9f" % t, lvl])
                t += dt


DEMO = [
    # master, slave, control, data. 0xF = "write data", the likeliest now-playing
    # path; 0xE = "write command". Chosen to exercise the awkward cases:
    (0x110, 0x360, 0xF, list(b"TRACK ONE")),           # text payload
    (0x110, 0x360, 0xF, list(b"TRACK TWO")),           # the crib pair for the above
    (0x110, 0x360, 0xE, [0x34, 0x07, 0x22]),           # the sub-CPU's {code,data,group}
    (0x1A3, 0xFFF, 0xF, [0x00, 0xFF, 0x80, 0x01, 0x7F, 0xAA, 0x55, 0xF0,
                         0x0F, 0xC3, 0x3C, 0x99, 0x66, 0xE7, 0x18, 0xFE]),
    # ^ slave 0xFFF = general broadcast; byte values span both parities and the
    #   0x00/0xFF extremes.
]


def selftest():
    """Round-trip every demo frame through the decoder and compare field by field."""
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    import iebus_decode as D

    fails = 0
    for label, bcast in (("ordinary", False), ("broadcast", True)):
        for jit in (0.0, 4.0):
            runs = waveform(DEMO, broadcast=bcast, jitter_pct=jit)
            # Feed the decoder the run list directly, as (level, t_start, width).
            t = 0.0
            triples = []
            for lvl, d in runs:
                triples.append((lvl, t, d))
                t += d
            triples, _ = D.autopolarity(triples)
            cal = D.calibrate(triples)
            if not cal:
                print("FAIL %s jitter=%.0f%%: calibration failed" % (label, jit))
                fails += 1
                continue
            bursts = D.frames_of_bits(triples, cal)
            got = []
            for b in bursts:
                f = D.parse_best(b["bits"], 0, "auto")
                if f and f.get("master") is not None:
                    got.append(f)
            if len(got) != len(DEMO):
                print("FAIL %s jitter=%.0f%%: %d frames decoded, expected %d"
                      % (label, jit, len(got), len(DEMO)))
                fails += 1
                continue
            bad = 0
            for exp, f in zip(DEMO, got):
                m, s, c, d = exp
                if (f["master"], f["slave"], f["control"], f.get("data")) != (m, s, c, d):
                    print("FAIL %s jitter=%.0f%%: %03x/%03x/%X %s -> %03x/%03x/%X %s"
                          % (label, jit, m, s, c, bytes(d), f["master"], f["slave"],
                             f["control"], bytes(f.get("data", []))))
                    bad += 1
                if f["parity_bad"]:
                    print("FAIL %s jitter=%.0f%%: parity error on %03x/%X (%s)"
                          % (label, jit, m, c, f.get("parity_fail")))
                    bad += 1
                if f.get("broadcast") != bcast and s != 0xFFF:
                    print("FAIL %s jitter=%.0f%%: broadcast flag %r"
                          % (label, jit, f.get("broadcast")))
                    bad += 1
            bit = D.bit_period_us(triples, cal)
            b_err = abs(bit - BIT_US) / BIT_US * 100
            if b_err > 8:
                print("FAIL %s jitter=%.0f%%: bit period %.1f us, %.1f%% off"
                      % (label, jit, bit, b_err))
                bad += 1
            if bad:
                fails += bad
            else:
                print("ok   %s, jitter %.0f%%: %d/%d frames exact, bit %.1f us (%.1f%% err)"
                      % (label, jit, len(got), len(DEMO), bit, b_err))
    fails += selftest_messages(D)
    fails += selftest_car_vectors(D)
    print("\n%s" % ("ALL PASS" if not fails else "%d FAILURE(S)" % fails))
    return 1 if fails else 0


def ganet_text_message(page, logical_dev, field_id, chunk, text, screen=0x00, line=0):
    """A class-0x60 text message as ganet_text_sender (0xacf70) builds it, minus the
    checksum: 8 header bytes + 16 text bytes pre-filled 0xFF. field_id = byte 5 (iPod
    0xB8/0xB9/0xBA/0xBD/0xBE/0xBF); byte 7 = line | chunk << 4."""
    t = list(text[:16]) + [0xFF] * (16 - len(text[:16]))
    return [0x60, page, logical_dev, 0x00, screen, field_id, 0x00, line | (chunk << 4)] + t


def selftest_messages(D):
    """Multi-frame messages: split -> waveform -> decode -> reassemble -> checksum."""
    fails = 0
    hu, imid = 0x100, 0x131           # 0x131: a made-up iMID unit address
    body = ganet_text_message(0x22, 0x01, 0xB8, 0, b"Bohemian Rhapsod")
    good = body + [ganet_checksum(hu, imid, body)]
    bad = list(good); bad[12] ^= 0x01                 # one flipped text bit
    ack = [0x80]; ack = ack + [ganet_checksum(hu, imid, ack)]
    cases = [("25-byte text message, 2 frames", hu, imid, good, True),
             ("same with one corrupted byte", hu, imid, bad, False),
             ("2-byte reply {0x80, ck}", hu, imid, ack, True)]
    for jit in (0.0, 4.0):
        frames = []
        for _, m, s, msg, _ok in cases:
            frames += split_message(m, s, 0xF, msg, 0)
        runs = waveform(frames, jitter_pct=jit)
        t, triples = 0.0, []
        for lvl, d in runs:
            triples.append((lvl, t, d)); t += d
        triples, _ = D.autopolarity(triples)
        cal = D.calibrate(triples)
        parsed = []
        for b in D.frames_of_bits(triples, cal):
            f = D.parse_best(b["bits"], 0, "auto")
            if f and f.get("master") is not None:
                f["t"] = b["t"]; parsed.append(f)
        msgs = D.reassemble(parsed)
        if len(parsed) != len(frames) or len(msgs) != len(cases):
            print("FAIL messages jitter=%.0f%%: %d frames / %d messages, expected %d / %d"
                  % (jit, len(parsed), len(msgs), len(frames), len(cases)))
            fails += 1
            continue
        for (label, m, s, msg, ok), got in zip(cases, msgs):
            problems = []
            if (got["master"], got["slave"], got["data"]) != (m, s, msg):
                problems.append("content differs")
            if not got["complete"]:
                problems.append("incomplete")
            if D.ganet_checksum_ok(got) != ok:
                problems.append("checksum %s" % ("rejected" if ok else "accepted"))
            if problems:
                print("FAIL %s, jitter %.0f%%: %s" % (label, jit, ", ".join(problems)))
                fails += 1
            else:
                print("ok   %s, jitter %.0f%%: %d frame(s), checksum %s as expected"
                      % (label, jit, got["frames"], "OK" if ok else "BAD"))
    return fails


def selftest_car_vectors(D):
    """Values copied from the first good car capture (2026-12-17, stock radio): the
    checksum formula must reproduce them, and --text must rebuild the fields."""
    import contextlib, io
    fails = 0
    vectors = [  # (master, slave, broadcast, message incl. checksum)
        (0x100, 0x1FF, True, [0x00, 0x30]),                       # boot broadcast
        (0x132, 0x100, False, [0x01, 0x01, 0x32, 0x0A]),           # device record
        (0x100, 0x132, False, [0x80, 0x54]),                       # 2-byte reply
        (0x119, 0x100, False, [0x01, 0x01, 0x19, 0x5F]),
        (0x100, 0x18E, False, [0x50, 0x00, 0x23, 0x02, 0x32, 0x01, 0x46]),
        (0x132, 0x100, False, [0x60, 0x32, 0x01, 0x00, 0x03, 0xBA, 0x02, 0x00,
                               0x00, 0x48, 0x00, 0x75, 0x00, 0x73, 0x00, 0x6B, 0x00, 0x79,
                               0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x4B]),  # "Husky"
    ]
    for m, s_, bc, msg in vectors:
        got = ganet_checksum(m, s_, msg[:-1], broadcast=bc)
        if got != msg[-1]:
            print("FAIL car checksum %03x->%03x: computed %02x, captured %02x"
                  % (m, s_, got, msg[-1]))
            fails += 1
    if not fails:
        print("ok   checksum formula reproduces %d captured messages" % len(vectors))

    def text_msg(field, chunk, raw):
        body = [0x60, 0x32, 0x01, 0x00, 0x03, field, 0x02, (chunk << 4) | 0x02]
        body += list(raw) + [0xFF] * (16 - len(raw))
        return body + [ganet_checksum(0x132, 0x100, body)]
    title = "Бит шатает голову".encode("utf-16-be")             # 34 bytes = 3 chunks
    frames = [(0x132, 0x100, 0xF, text_msg(0xB8, 0, [0] * 16))]  # clear first
    for c in range(3):
        frames.append((0x132, 0x100, 0xF, text_msg(0xB8, c, title[16 * c:16 * c + 16])))
    runs = waveform(frames, jitter_pct=3.0)
    t, triples = 0.0, []
    for lvl, d in runs:
        triples.append((lvl, t, d)); t += d
    cal = D.calibrate(triples)
    parsed = []
    for b in D.frames_of_bits(triples, cal):
        f = D.parse_best(b["bits"], 2, "auto")
        if f and f.get("master") is not None:
            f["t"] = b["t"]; parsed.append(f)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        D.print_text(parsed)
    text = out.getvalue()
    if "(cleared)" in text and "'Бит шатает голову'" in text and "BAD" not in text:
        print("ok   UTF-16 title in 3 chunks + clear rebuilt by --text")
    else:
        print("FAIL --text output:\n" + text)
        fails += 1
    return fails


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    if "--selftest" in argv:
        return selftest()

    opt = {"--rate": "2000000", "--bit-us": str(BIT_US), "--gap-us": "2000",
           "--noise": "0", "--jitter": "0", "--mode": "2"}
    flags = set()
    frames = []
    messages = []
    out = None
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in opt:
            opt[a] = argv[i + 1]
            i += 2
        elif a == "--frame":
            spec = argv[i + 1].split(":")
            if len(spec) != 4:
                sys.exit("--frame wants MASTER:SLAVE:CTRL:hexbytes")
            frames.append((int(spec[0], 16), int(spec[1], 16), int(spec[2], 16),
                           list(bytes.fromhex(spec[3])) if spec[3] else []))
            i += 2
        elif a == "--message":
            spec = argv[i + 1].split(":")
            if len(spec) != 4:
                sys.exit("--message wants MASTER:SLAVE:CTRL:hexbytes")
            messages.append((int(spec[0], 16), int(spec[1], 16), int(spec[2], 16),
                             list(bytes.fromhex(spec[3]))))
            i += 2
        elif a in ("--analog", "--demo", "--broadcast", "--pulses", "--ganet"):
            flags.add(a)
            i += 1
        elif not a.startswith("--"):
            out = a
            i += 1
        else:
            sys.exit("unknown option %r" % a)

    if "--demo" in flags:
        frames = DEMO
        if out is None:
            # --demo may be given as "--demo out.csv"
            for a in argv[1:]:
                if not a.startswith("--") and a.endswith(".csv"):
                    out = a
                    break
    for (m, s, c, d) in messages:
        if "--ganet" in flags:
            d = d + [ganet_checksum(m, s, d, broadcast="--broadcast" in flags)]
        frames += split_message(m, s, c, d, int(opt["--mode"]))
    if not out:
        sys.exit("need an output .csv path")
    if not frames:
        sys.exit("no frames: pass --demo, --frame or --message")

    runs = waveform(frames, bit_us=float(opt["--bit-us"]), gap_us=float(opt["--gap-us"]),
                    broadcast="--broadcast" in flags,
                    jitter_pct=float(opt["--jitter"]))
    if "--pulses" in flags:
        write_pulses(out, runs)
    else:
        write_csv(out, runs, rate=int(opt["--rate"]), analog="--analog" in flags,
                  noise=float(opt["--noise"]))
    total = sum(d for _, d in runs)
    print("wrote %s: %d frame(s), %.1f ms, %s, bit=%.1f us%s" %
          (out, len(frames), total * 1e3,
           "pulse list (decode with --pulses)" if "--pulses" in flags
           else "analog volts (GA_BUS+/GA_BUS-)" if "--analog" in flags
           else "digital (comparator output)",
           float(opt["--bit-us"]), ", broadcast" if "--broadcast" in flags else ""))
    for fr in frames:
        m, s, c, d = fr[:4]
        print("  master %03x -> slave %03x  control %X  len %-3s %s" %
              (m, s, c, fr[4] if len(fr) > 4 else len(d), bytes(d).hex(" ")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
