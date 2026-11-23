#!/usr/bin/env python3
"""
Decode a Saleae CSV capture of a Honda DUET line (HU <-> 2012-14 iMID).

DUET physical layer: async serial, 19200 baud, **8E1** (8 data bits, EVEN parity, 1 stop),
idle HIGH. NOT 8N1 -- an 8N1 transmitter's frames are rejected by the iMID.
Framing: DLE/STX/ETX  ->  10 02  <payload...>  10 03  <checksum>
         (a 0x10 inside the payload is byte-stuffed as 10 10)
Checksum: 0x13 XOR (XOR of all payload bytes).

Every payload is <len> <op> <data...> where len = the number of bytes after it
(so len+1 == payload length -- holds for 134/134 captured frames) and op is the message
opcode. op 0x50 = display/info (sub-type at byte 2: 0x03 now-playing text, 0x12 setup menu),
op 0x30 = status (byte 2 = source: 0x00 off, 0x01 tuner, 0x03 disc/USB, 0x06 iPod,
0x09 Bluetooth), op 0x3a = clock tick (full time), op 0xd4/0xd7 = iMID -> HU.

THE SOURCE (CD / AM / FM) IS NOT A MODE BYTE -- it is which opcode family the HU uses.
  disc:  op 0x30 len 42 "29 30 03"  + op 0x50/0x03 now-playing text (title/album/artist)
  tuner: op 0x30 len 35 "22 30 01"  + op 0x51 preset list + op 0xdf tuned frequency
Byte 2 of op 0x30 is the source selector (0x03 disc, 0x01 tuner). So to make the iMID
render as a CD it is enough to speak the disc family; there is nothing else to set.

Numbers on this link are BCD, and 0xF is a blank digit: a 4-digit field like the tuned
frequency or the elapsed time is two bytes of packed BCD, e.g. ff 53 0f -> "_530_" (AM
530 kHz) and f1 03 5f -> "_1035_" (FM 103.5).

Now-playing payload: 46 50 03 01 00 <type> 04 <ASCII text> <00 pad>, always 71 bytes.
         type 0x41=Title, 0x40=Album, 0x42=Artist (type with no 04/text = clear that field).
BOTH wires carry framed messages and BOTH sides ACK with 0x06. The iMID brings the link
up by sending op 0xd4 every ~320 ms until the head unit answers.

NOTE ON GLITCHES. These captures contain single-sample spikes (~40 ns at 24 MS/s) that
look like UART start bits and shift the whole byte stream. They must be filtered or the
decode silently produces plausible-but-wrong bytes: on `key in, key on, adjust clock.csv`
filtering takes the checksum pass rate from 38% to 100%. A transition is therefore only
accepted once the new level has held for MIN_WIDTH of a bit time.

Full spec: reference/duet-nowplaying-protocol.md
Usage: python3 -I duet_decode.py <capture.csv> [channel_column_index] [--raw]
       (auto-picks the busiest channel if no index given)
"""
import csv, bisect, sys

BAUD = 19200
BIT  = 1.0 / BAUD      # ~52.08 us
MIN_WIDTH = 0.25       # drop transitions that don't hold this fraction of a bit
# Field-type numbering is per SOURCE FAMILY, and within sub-type 0x03 it is per MEDIUM:
# a CD advertises 41/40/42, a USB mass-storage volume advertises 46/45/47.
TYPE = {0x41: "TITLE", 0x40: "ALBUM", 0x42: "ARTIST",      # sub 0x03, CD
        0x46: "TITLE", 0x45: "ALBUM", 0x47: "ARTIST",      # sub 0x03, USB mass storage (see note)
        0x50: "TITLE", 0x51: "ALBUM", 0x52: "ARTIST",      # sub 0x06, iPod
        0x60: "BT_F0",  0x61: "BT_F1", 0x62: "BT_F2", 0x63: "BT_F3"}   # sub 0x09, Bluetooth
SRC = {0x00: "off", 0x01: "tuner", 0x03: "disc", 0x06: "iPod", 0x09: "BT",
       0x12: "setup-menu"}   # 0x12 is NOT an audio source -- see SETUP:STATUS below

def load(path):
    with open(path) as f:
        r = csv.reader(f); h = next(r)
        return h, [row for row in r]

def transitions(data, ci):
    T = [float(r[0]) for r in data]; L = [int(r[ci]) for r in data]
    tt = [T[0]]; ll = [L[0]]
    for i in range(1, len(L)):
        if L[i] != L[i-1]: tt.append(T[i]); ll.append(L[i])
    return tt, ll

def deglitch(tt, ll, minw=MIN_WIDTH*BIT):
    """Accept a transition only if the new level holds for at least minw."""
    ot = [tt[0]]; ol = [ll[0]]; n = len(tt); i = 1; dropped = 0
    while i < n:
        nxt = tt[i+1] if i+1 < n else tt[-1] + 1.0
        if nxt - tt[i] >= minw:
            if ll[i] != ol[-1]: ot.append(tt[i]); ol.append(ll[i])
        else:
            dropped += 1
        i += 1
    return ot, ol, dropped

def uart_bytes(tt, ll, bit=BIT):
    """8E1 LSB-first, idle high. Start = falling edge; sample each bit at its centre.

    The 8 data bits are read the same way regardless of parity, so this also decodes a
    capture correctly if you (wrongly) think the line is 8N1 -- which is how the parity
    bit went unnoticed for so long. Bit 9 is parity, bit 10 the stop bit."""
    def lvl(t):
        k = bisect.bisect_right(tt, t) - 1
        return ll[k] if k >= 0 else 1
    fe = [tt[k] for k in range(1, len(tt)) if ll[k] == 0 and ll[k-1] == 1]
    out = bytearray(); ts = []; fi = 0
    while fi < len(fe):
        t0 = fe[fi]; b = 0
        for d in range(8):
            if lvl(t0 + (1.5 + d) * bit): b |= 1 << d
        out.append(b); ts.append(t0)
        fi = bisect.bisect_left(fe, t0 + 9.4 * bit)   # skip to next frame's start edge
    return bytes(out), ts

def frame_quality(tt, ll, bit=BIT):
    """Verify the 8E1 assumption from the capture itself, rather than assuming it.

    Bit 9 must make the parity EVEN over the 8 data bits; bit 10 (stop) must be high.
    Across all 13 captures this reports 0 parity errors on every channel that frames
    cleanly -- which is what promotes 8E1 from an inference to a measurement."""
    def lvl(t):
        k = bisect.bisect_right(tt, t) - 1
        return ll[k] if k >= 0 else 1
    fe = [tt[k] for k in range(1, len(tt)) if ll[k] == 0 and ll[k-1] == 1]
    n = pbad = sbad = 0
    fi = 0
    while fi < len(fe):
        t0 = fe[fi]
        bits = [lvl(t0 + (1.5 + d) * bit) for d in range(8)]
        if (sum(bits) + lvl(t0 + 9.5 * bit)) % 2:
            pbad += 1
        if lvl(t0 + 10.5 * bit) != 1:
            sbad += 1
        n += 1
        fi = bisect.bisect_left(fe, t0 + 9.4 * bit)
    return n, pbad, sbad


def dle_frames(B, TS):
    """Parse 10 02 ... 10 03 <cksum>, de-stuffing 10 10 -> 10. Returns (time, payload, cksum)."""
    frames = []; i = 0
    while i < len(B) - 1:
        if B[i] == 0x10 and B[i+1] == 0x02:
            j = i + 2; c = bytearray()
            while j < len(B) - 1:
                if B[j] == 0x10 and B[j+1] == 0x10: c.append(0x10); j += 2; continue
                if B[j] == 0x10 and B[j+1] == 0x03:
                    ck = B[j+2] if j+2 < len(B) else None
                    frames.append((TS[i], bytes(c), ck)); i = j + 3; break
                c.append(B[j]); j += 1
            else: break
        else: i += 1
    return frames

def checksum(payload):
    x = 0
    for b in payload: x ^= b
    return x ^ 0x13

def bcd(b):
    if b == 0xff:
        return "--"
    return "%d%d" % (b >> 4, b & 0xf) if (b >> 4) < 10 and (b & 0xf) < 10 else "??(%02x)" % b

def bcdn(bs):
    """Packed BCD across several bytes, with 0xF meaning 'blank digit'."""
    out = ""
    for b in bs:
        for n in (b >> 4, b & 0xf):
            out += "" if n == 0xf else str(n)
    return out

# iMID -> HU opcodes. The poll is 0d d4 07 00 04 30 c3 10 <state> 00 00 00 00 00; byte 8
# ("state") is 0x00 at power-up and 0x05 once the iMID is running its own menus. The iMID
# repeats the poll in bursts (~3 x 30 ms, then a ~240 ms pause) until the HU transmits --
# but it does NOT require an answer: the HDCC never replies and the iMID works anyway.
RX_OPS = {0xd4: "POLL", 0xd7: "REPORT"}

def nowplaying_text(p):
    """Decode one now-playing text body. Byte 6 is an ENCODING MARKER, not a constant:
    0x04 = Latin-1 (the disc family), 0x02 = UTF-16 big-endian (the USB family),
    0x00 = no text at all, i.e. clear the field."""
    mark, body = p[6], p[7:]
    if mark == 0x04:
        return body.split(b'\x00')[0].decode('latin1'), "latin1"
    if mark == 0x02:
        b = body.rstrip(b'\x00')
        if len(b) % 2:
            b = b[:-1]
        return b.decode('utf-16-be', errors='replace'), "utf16be"
    return "", ("clear" if mark == 0x00 else "mark%02x" % mark)


def classify(p):
    if len(p) > 1 and p[1] in RX_OPS:
        return "iMID:" + RX_OPS[p[1]], p[2:].hex(' ')
    # Now-playing text. Byte 2 mirrors the source selector, and each source family numbers
    # its fields differently AND uses its own text encoding -- see nowplaying_text().
    if p[:2] == b'\x46\x50' and p[2] in (0x03, 0x06, 0x09) and p[3:5] == b'\x01\x00' and len(p) > 6:
        typ = TYPE.get(p[5], "FIELD_%02x" % p[5])
        txt, enc = nowplaying_text(p)
        return "NOWPLAYING", "%-6s=%r%s" % (
            typ, txt, "" if txt else " (%s)" % enc)
    # Sub-type 0x03 status. Track at 11; elapsed is bytes 13-14 as 4 packed BCD digits (mmss).
    # The manifest at 35-37 names the medium: 41 40 42 = CD, 46 45 47 = USB mass storage.
    # USB was CONFIRMED by `iPhone vs USB.csv`, where swapping the device on the single port --
    # with no mode button pressed -- moves the source between 0x06 (iPhone) and 0x03/46 45 47
    # (thumb drive) on its own. The drive there read "Unsupported", so USB has still never been
    # seen carrying text: its three field types are mapped Title/Album/Artist by position,
    # since both other families list their manifest in that order. INFERRED, not observed.
    if p[:3] == b'\x29\x30\x03' and len(p) >= 42:
        man = p[35:38]
        medium = "CD" if man == b'\x41\x40\x42' else ("USB" if man == b'\x46\x45\x47' else "DISC?")
        el = bcdn(p[13:15])
        return medium + ":STATUS", "track=%s elapsed=%s fields=%s%s" % (
            bcd(p[11]).lstrip('0') or '0', "%s:%s" % (el[:-2] or '0', el[-2:]) if el else "--",
            man.hex(' '), "  CHANGING" if p[39] & 0x80 else "")
    # iPod status. Same role as the disc status, shorter frame. Bytes 14-16 are the
    # elapsed time (packed BCD, 0xF = blank digit) and bytes 24-26 list the text field types
    # about to follow -- exactly as bytes 35-37 do for a disc. The two 6-nibble BCD fields at
    # 8-10 and 11-13 change on track change but their meaning is NOT established; printed raw.
    if p[:3] == b'\x1f\x30\x06' and len(p) >= 27:
        el = bcdn(p[14:17])
        return "IPOD:STATUS", "elapsed=%s fields=%s  bcd8=%s bcd11=%s" % (
            "%s:%s" % (el[:-2] or '0', el[-2:]) if len(el) >= 2 else "--",
            p[24:27].hex(' '), bcdn(p[8:11]), bcdn(p[11:14]))
    # Bluetooth status. Its own frame length and a FOUR-field text family (0x60-0x63).
    # Layout beyond the source byte is not established; the manifest sits at 37-39.
    if p[:3] == b'\x2b\x30\x09' and len(p) >= 40:
        return "BT:STATUS", "fields=%s  %s" % (p[37:40].hex(' '), p[3:12].hex(' '))
    # Tuner status. Frequency at 9-11 (packed BCD, 0xF blank); 8 ASCII chars at 14-21.
    if p[:3] == b'\x22\x30\x01' and len(p) >= 24:
        txt = p[14:22].decode('latin1').rstrip('\x00 ')
        return "FM:STATUS", "freq=%-5s text=%-10r sig=%d tag=%02x" % (
            bcdn(p[9:12]), txt, p[23], p[13])
    # Tuned frequency, as a 24-bit value in kHz (AM 530 -> 000212, FM 103.5 -> 01944c).
    if len(p) == 11 and p[1] == 0xdf:
        v = int.from_bytes(p[5:8], 'big')
        if v == 0 or v == 0xffffff:
            return "FM:FREQ", "(blank)" if v == 0 else "(off)"
        return "FM:FREQ", "%d kHz = %s" % (v, "%.1f MHz" % (v / 1000.0) if v > 20000 else "AM")
    # Preset list: six 17-byte records, each 01 + 16 bytes of NUL-padded ASCII.
    if len(p) == 114 and p[1] == 0x51:
        r = [p[5 + 17 * i + 1: 5 + 17 * i + 17].split(b'\x00')[0].decode('latin1')
             for i in range(6)]
        return "FM:PRESETS", " ".join("%d=%s" % (i + 1, v or "-") for i, v in enumerate(r))
    # Setup menu. Sub-type 0x12; byte 3 picks the screen, 0x0a being the clock.
    if p[:4] == b'\x0b\x50\x12\x0a' and len(p) >= 12:
        f = p[6]
        return "CLOCK", "%s:%s %s  state=%02x [%s%s%s sel=%s]" % (
            bcd(p[9]).lstrip('0') or '0', bcd(p[10]),
            {1: "AM", 2: "PM"}.get(p[7], "?%02x" % p[7]), f,
            "edit " if f & 0x80 else "", "adjust " if f & 0x40 else "",
            "up" if f & 0x20 else ("down" if f & 0x40 else ""),
            {2: "hour", 3: "min"}.get(f & 0x0f, f & 0x0f))
    if len(p) > 2 and p[1] == 0x50 and p[2] == 0x12:
        return "MENU", "screen=%02x  %s" % (p[3], p[4:].hex(' '))
    # Clock tick. Carries the WHOLE time: hour (0xF blanks the tens digit), minute, meridiem.
    if p[:2] == b'\x05\x3a' and len(p) == 6:
        return "TIME", "%s:%s %s  state=%02x" % (
            bcdn(p[3:4]) or "?", bcd(p[4]),
            {0x05: "AM", 0x06: "PM"}.get(p[5], "?%02x" % p[5]), p[2])
    # Beacon member. Byte 2 is 0x40 while a disc is the source, 0x30 otherwise.
    if p[:2] == b'\x0b\x32' and len(p) == 12:
        return "BEACON32", "b2=%02x (%s)" % (p[2], "disc" if p[2] == 0x40 else "not disc")
    # ---- the rest of the idle-beacon group. Fixed content in all 13 captures. ----
    # Short "nothing selected" status: the FIRST frame of the beacon group. Byte 15 bit 0x80
    # is the same change-pending flag the disc status carries in byte 39 bit 7 (seen twice:
    # great-duet-capture.csv and "iMid, stock HU, USB music, switching songs.csv").
    if p[:3] == b'\x10\x30\x00' and len(p) == 17:
        return "OFF:STATUS", "source=off%s" % ("  CHANGING" if p[15] & 0x80 else "")
    # Setup-menu pseudo-source. Byte 2 = 0x12 is not an audio source: this frame appears only
    # next to op 0x50 sub-type 0x12 menu frames. Byte 3 seen as 0x00 and 0x01.
    if p[:3] == b'\x07\x30\x12' and len(p) == 8:
        return "SETUP:STATUS", "menu pseudo-source, b3=%02x" % p[3]
    if p[:2] == b'\x03\x3b' and len(p) == 4:
        return "BEACON3B", "constant (03 3b 00 00 in 23/23 sightings)"
    # Same 114-byte shape as the op 0x51 preset list, but its body has NEVER been populated.
    # If the iMID's "Push SELECT for Song List" screen is fed from DUET, this is the frame.
    if len(p) == 114 and p[1] == 0x60:
        body = p[8:113]
        return "BEACON60", ("list-shaped, body EMPTY (35/35 sightings)" if not any(body)
                            else "list-shaped, POPULATED: " + body.hex(' '))
    return "OTHER", p[:16].hex(' ')

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    raw  = '--raw' in sys.argv
    if not args:
        print(__doc__); sys.exit(1)
    h, data = load(args[0])
    if len(args) > 1:
        ci = int(args[1])
    else:
        ci = max(range(1, len(data[0])),
                 key=lambda c: sum(1 for i in range(1, len(data)) if data[i][c] != data[i-1][c]))
    tt, ll = transitions(data, ci)
    tt, ll, dropped = deglitch(tt, ll)
    B, TS = uart_bytes(tt, ll)
    nb, pbad, sbad = frame_quality(tt, ll)
    print("# column %d (%s): %d glitch edges dropped, %d bytes" % (ci, h[ci].strip(), dropped, len(B)))
    print("# 8E1 check: %d byte frames, %d bad parity, %d bad stop bit" % (nb, pbad, sbad))
    # If the channel is just repeated 0x06, it's the ACK reply wire.
    if B and set(B) == {0x06}:
        print("# reply/ACK wire: %d x 0x06 (iMID acknowledges each HU frame)" % len(B)); return
    frames = dle_frames(B, TS)
    nok = sum(1 for _, c, ck in frames if ck == checksum(c))
    print("# %d DLE frames, %d checksum-OK (%.0f%%)"
          % (len(frames), nok, 100.0 * nok / len(frames) if frames else 0))
    if not frames:
        print("# no framed data on this channel -- probe not connected, or not a DUET line")
        return
    nlen = sum(1 for _, c, _ in frames if c and c[0] + 1 == len(c))
    if nlen != len(frames):
        print("# WARNING: %d frames violate len == byte0 + 1" % (len(frames) - nlen))
    for ts, c, ck in frames:
        kind, desc = classify(c)
        ok = "ok" if ck == checksum(c) else "BAD(calc=%02x)" % checksum(c)
        print("%8.3f  %-12s op=%02x len=%-3d ck=%s  %s"
              % (ts, kind, c[1] if len(c) > 1 else 0, len(c), ok, desc))
        if raw: print("                                      %s" % c.hex(' '))

if __name__ == "__main__":
    main()
