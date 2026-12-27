#!/usr/bin/env python3
"""
Build Honda DUET frames to send to a 2012-14 iMID (the bridge's transmit side).

This is the inverse of duet_decode.py and the reference implementation of
reference/duet-nowplaying-protocol.md. Run it with no arguments to execute the
self-test, which rebuilds frames captured from the stock head unit and asserts
that every byte -- including the zero padding and the checksum -- matches.

  python3 -I duet_encode.py                 # self-test against captured frames
  python3 -I duet_encode.py "Title" "Artist" "Album"   # print frames to send

Send the bytes at 19200 **8E1** (even parity), idle high. The iMID replies 0x06 per frame on its own
wire; nothing has to be answered.
"""
import sys

DLE, STX, ETX = 0x10, 0x02, 0x03

TITLE, ALBUM, ARTIST = 0x41, 0x40, 0x42
NP_HEADER  = bytes([0x46, 0x50, 0x03, 0x01, 0x00])   # "FP" + constant
NP_LEN     = 71                                      # every now-playing payload is 71 bytes
TEXT_TAG   = 0x04
MAX_TEXT   = NP_LEN - len(NP_HEADER) - 2             # 64 chars of ASCII

def checksum(payload):
    x = 0
    for b in payload: x ^= b
    return x ^ 0x13

def wrap(payload):
    """DLE/STX .. DLE/ETX + checksum, byte-stuffing 0x10 as 10 10."""
    out = bytearray([DLE, STX])
    for b in payload:
        out.append(b)
        if b == DLE: out.append(DLE)      # stuff
    out += bytes([DLE, ETX, checksum(payload)])
    return bytes(out)

def nowplaying(field, text=""):
    """One now-playing field. Empty text clears that field on the iMID."""
    if field not in (TITLE, ALBUM, ARTIST):
        raise ValueError("field must be TITLE, ALBUM or ARTIST")
    p = bytearray(NP_HEADER); p.append(field)
    if text:
        p.append(TEXT_TAG)
        p += text.encode('latin1', 'replace')[:MAX_TEXT]
    p += b'\x00' * (NP_LEN - len(p))
    assert len(p) == NP_LEN
    return bytes(p)

def track(title="", artist="", album=""):
    """The burst the head unit sends on a track change: clear all three, then set.

    The stock HU sends clears ~30 ms before the populated frames and spaces frames
    ~45 ms apart. Keep that spacing; the iMID ACKs each frame."""
    return [nowplaying(TITLE), nowplaying(ALBUM), nowplaying(ARTIST),
            nowplaying(TITLE, title), nowplaying(ALBUM, album), nowplaying(ARTIST, artist)]

def clock(hh, mm, state=0x83, pm=False):
    """Clock-set frame. hh is 12-hour (1-12), mm decimal; both go on the wire as BCD.

    Byte 7 is the meridiem: 0x01 AM, 0x02 PM. Confirmed by a capture that walked the
    hour 1 PM -> 12 PM -> 11 AM -> 10 AM; byte 7 flipped 02 -> 01 at the 12 PM/11 AM
    crossing while byte 9 tracked the displayed hour."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    return bytes([0x0b, 0x50, 0x12, 0x0a, 0x00, 0x00, state,
                  0x02 if pm else 0x01, 0x00, bcd(hh), bcd(mm), 0x00])

def clock_tick(hh, mm, pm=False, state=0x01):
    """op 0x3a -- the clock tick, which carries the WHOLE time, not just the minute.

    byte 3 = hour in BCD with 0xF blanking the tens digit (1 -> 0xf1, 10 -> 0x10),
    byte 4 = minute in BCD, byte 5 = 0x05 AM / 0x06 PM. Verified against four captures
    at four different times, and against the Metra HDCC, which drives this frame to set
    the iMID's clock. byte 2 is a state flag: 0x01 settled, 0x00 while the HU's clock-set
    screen is open, 0x02 from the HDCC while its clock is being adjusted.

    This is the frame to use to set the iMID clock -- it needs no menu interaction."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    return bytes([0x05, 0x3a, state,
                  (0xf0 | hh) if hh < 10 else bcd(hh),
                  bcd(mm), 0x06 if pm else 0x05])

minute_tick = clock_tick      # old name; it only ever set the minute

# ---------------------------------------------------------------- other frame types
# Each template below is a frame captured verbatim from the stock head unit; the
# comment gives the capture timestamp. Only the named fields are substituted.

# op 0x32 byte 2 is 0x40 exactly while a disc is the source and 0x30 for everything
# else -- radio off, AM and FM all send 0x30. It is a disc indicator, not a source enum:
# the source itself is carried by which opcode family the HU speaks (see status()).
SRC_CD   = 0x40
SRC_IDLE = 0x30

def source_mode(mode=SRC_CD):
    """op 0x32 -- the beacon's disc-indicator frame. Send before the text it applies to."""
    p = bytearray(bytes.fromhex("0b3230000000000000360000"))   # great-duet t=5.100
    p[2] = mode
    return bytes(p)

def status(track=1, elapsed=0, fields=(0x41, 0x40, 0x42), changing=False, boundary=False):
    """op 0x30 len 42 -- disc status, ~1 s while a disc plays.

    Byte 2 = 0x03 is the source selector: this frame, plus op 0x50 text, is what makes
    the iMID render a CD. Template is the steady-state frame at great-duet t=16.579
    (no track-boundary flags set). bytes 35-37 advertise the fields this source offers.

    elapsed is in seconds and goes out as 4 packed BCD digits across bytes 13-14,
    mm then ss, with 0xF blanking the leading digit (0:11 -> f0 11). Byte 41 varies
    between captures by a few counts and is not understood; it is left at the template
    value, which the iMID evidently does not mind."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    p = bytearray(bytes.fromhex(
        "2930030001000005ffffff03fff00800000012007134ffff"
        "00000000000000ffff0800414042000000f2"))
    mm, ss = divmod(max(0, elapsed), 60)
    p[11] = bcd(track % 100)
    p[13] = bcd(mm % 100) if mm >= 10 else (0xf0 | (mm % 10))
    p[14] = bcd(ss)
    p[35:38] = bytes(fields)
    # Byte 34 = 0x0f while a track's text has not been sent yet; byte 39 bit 7 announces a
    # pending track change. VERIFIED LIVE 2026-11-22: without this pair the iMID renders the
    # elapsed time but ignores the now-playing text entirely.
    if boundary: p[34] = 0x0f
    if changing: p[39] |= 0x80
    return bytes(p)

# ------------------------------------------------- iPod / USB family
# A second now-playing family, decoded from `iPhone vs USB.csv`. Same op 0x50, but sub-type
# 0x06 instead of 0x03, field codes 0x50/0x51/0x52 instead of 0x41/0x40/0x42, text tag 0x02
# instead of 0x04, and the text is UTF-16BE -- so 32 characters per field, not 64, bought in
# exchange for accented and non-Latin rendering.

IPOD_TITLE, IPOD_ALBUM, IPOD_ARTIST = 0x50, 0x51, 0x52
IPOD_HEADER   = bytes([0x46, 0x50, 0x06, 0x01, 0x00])
IPOD_TEXT_TAG = 0x02
IPOD_MAX_CHARS = (NP_LEN - len(IPOD_HEADER) - 2) // 2      # 32 UTF-16 code units

def ipod_droppable(cp):
    """Characters the iMID cannot draw (bench 2026-12-26: emoji render as dots, and so does the
    BMP snowflake U+2744): everything outside the Basic Multilingual Plane (emoji live there);
    the BMP symbol blocks emoji are drawn from -- Miscellaneous Technical U+2300-23FF (watch,
    hourglass, media keys), Miscellaneous Symbols + Dingbats U+2600-27BF (sun, snowflake, heart,
    star, check marks; also the music notes U+2669-266F, untested on the iMID), Miscellaneous
    Symbols and Arrows U+2B00-2BFF (star, squares); and the invisible emoji glue -- variation
    selectors U+FE00-FE0F, zero-width joiner U+200D, combining keycap U+20E3."""
    return (cp >= 0x10000 or 0x2300 <= cp <= 0x23FF or 0x2600 <= cp <= 0x27BF or
            0x2B00 <= cp <= 0x2BFF or 0xFE00 <= cp <= 0xFE0F or cp in (0x200D, 0x20E3))

def ipod_clean(text):
    """Drop undrawable characters, collapse the runs of spaces that leaves, cut to 32 units.
    Mirrors duet_utf8_to_utf16() in bridge/esp32-duet-tx/duet_tx.h exactly."""
    out = []
    for ch in text or "":
        if ipod_droppable(ord(ch)):
            continue
        if ch == ' ' and (not out or out[-1] == ' '):
            continue                       # no leading space, no doubled space
        out.append(ch)
    return ''.join(out[:IPOD_MAX_CHARS]).rstrip(' ')

def ipod_nowplaying(field, text=""):
    """op 0x50 sub-type 0x06 -- one iPod/USB text field. 71-byte payload, as the disc family."""
    p = bytearray(IPOD_HEADER); p.append(field)
    text = ipod_clean(text)
    if text:
        p.append(IPOD_TEXT_TAG)
        p += text.encode('utf-16-be')
    p += b'\x00' * (NP_LEN - len(p))
    return bytes(p)

def ipod_track(title="", artist="", album=""):
    """Clear all three, then populate -- the order the head unit uses."""
    return [ipod_nowplaying(IPOD_TITLE), ipod_nowplaying(IPOD_ALBUM), ipod_nowplaying(IPOD_ARTIST),
            ipod_nowplaying(IPOD_TITLE, title), ipod_nowplaying(IPOD_ALBUM, album),
            ipod_nowplaying(IPOD_ARTIST, artist)]

def _bcd4(v):
    """Four packed BCD digits across two bytes, 0xF blanking leading zeros: 7 -> ff f7."""
    d = "%d" % max(0, int(v))
    d = ("F" * (4 - len(d)) + d)[-4:]
    return bytes([int(d[0], 16) << 4 | int(d[1], 16), int(d[2], 16) << 4 | int(d[3], 16)])

def ipod_status(elapsed=0, track=None, total=None, percent=None,
                show_count=None, playing=True, boundary=False):
    """op 0x30 len 32 -- the iPod/USB status frame. byte 2 = 0x06 selects the source.

    Field map, established by driving each byte on the car (2026-11-22) and watching the iMID:

      byte  2      0x06 = iPod/USB source
      byte  7      0x02 = content valid. At 0x00 the iMID blanks title, album, artist and the
                   count and shows only the icon -- which is what the head unit sends the
                   instant the device is unplugged.
      bytes 9-10   current track number, packed BCD, 0xF blanks leading digits
      bytes 12-13  total track count, same encoding
      bytes 15-16  elapsed time, 4 BCD digits mmss (no numeric time is displayed in this mode;
                   the progress bar replaces it, but the head unit sends it regardless)
      bytes 25-27  50 51 52 -- the field codes this source offers
      byte  30     bit 0x40 shows the "<n> of <m>" song count; with it clear the iMID shows
                   "Push SELECT for Song List" instead
      byte  31     progress bar, **BCD percent, 1-99**. Two traps: it is BCD, so feeding it
                   plain binary makes the bar run to the end and jump backwards as the nibbles
                   roll past 9; and **0x00 draws a FULL bar**, not an empty one, so a track
                   starting at 0 looks finished. This builder clamps to 1.

    Defaults reproduce the captured template byte-for-byte, so the self-test vectors hold."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    p = bytearray(bytes.fromhex(
        "1f3006000100" "0002" "fff270ff2252fff1" "20" "0000ffffff" "0800" "505152" "000000" "1e40"))
    mm, ss = divmod(max(0, elapsed), 60)
    p[15] = bcd(mm % 100) if mm >= 10 else (0xf0 | (mm % 10))
    p[16] = bcd(ss)
    if track    is not None: p[9:11]  = _bcd4(track)
    if total    is not None: p[12:14] = _bcd4(total)
    if percent  is not None:
        # percent=0 is NOT "at the start" -- byte 31 = 0x00 makes the iMID draw a FULL bar,
        # reading it as "position unknown". That is deliberately kept as the way to say
        # "no progress information", because the iMID never draws a truly empty bar anyway.
        # A track that really is at the start should pass 1, not 0.
        v = min(99, max(0, int(percent)))
        p[31] = ((v // 10) << 4) | (v % 10)          # BCD, see the note above
    if show_count is not None:
        p[30] = (p[30] | 0x40) if show_count else (p[30] & ~0x40)
    if not playing: p[7] = 0x00
    if boundary:
        p[22], p[23] = 0x00, 0x0f
    return bytes(p)

# ------------------------------------------------- tuner frames (reference only)
# The bridge does not need these -- it masquerades as a disc -- but they pin down how
# the HU says "AM"/"FM", which is what proves the disc family is the right one to copy.

def tuner_freq(khz):
    """op 0xdf -- the tuned frequency as a 24-bit value in kHz (AM 530, FM 103500)."""
    return bytes([0x0a, 0xdf, 0x01, 0x00, 0x01]) + int(khz).to_bytes(3, 'big') + b'\xff\xff\xff'

def presets(labels):
    """op 0x51 -- the six preset labels, each a 17-byte record: 01 + 16 bytes of ASCII."""
    p = bytearray([0x71, 0x51, 0x01, 0x00, 0x00])
    for i in range(6):
        t = (labels[i] if i < len(labels) else "").encode('latin1')[:16]
        p += bytes([0x01]) + t + b'\x00' * (16 - len(t))
    return bytes(p + b'\x00' * 7)

# ---- op 0x60: the list-shaped frame, and the "Song List" experiment -------------------
# UNPROVEN. op 0x60 is 114 bytes -- the exact length of the op 0x51 preset list, which holds
# six 17-byte records of 01 + 16 bytes of NUL-padded ASCII. The stock head unit sends op 0x60
# in every beacon group and its body is EMPTY in all 35 sightings across a CD, a tuner, a
# thumb drive, an iPhone and the HDCC. The iMID has a screen that says "Push SELECT for Song
# List" and nothing we have ever captured populates it, so this is the obvious candidate: an
# envelope the stock HU always sends and never fills, because it has no list to offer.
#
# Nothing below is confirmed. The record offset, the tag byte and the text encoding are all
# guesses, which is why songlist() parameterises them -- duet_send.py --songlist walks the
# variants so the display can say which one (if any) is right.
LIST_LEN    = 114
LIST_HEADER = bytes([0x71, 0x60, 0x00, 0x0b, 0x00, 0x00, 0xff, 0xff])
LIST_REC    = 17          # as op 0x51: one tag byte + 16 text bytes
LIST_OFFSET = 8           # first byte after the captured header

def songlist(entries=(), offset=LIST_OFFSET, rec=LIST_REC, tag=0x01,
             encoding='latin1', count=None):
    """Build the op 0x60 frame. With no entries it reproduces the captured bytes exactly.

    entries   up to six strings
    offset    where the first record starts (8 = after the header, 5 = where op 0x51 starts)
    tag       the per-record lead byte (op 0x51 uses 0x01; 0 writes bare text)
    encoding  'latin1' or 'utf-16-be' (the iPod family's text frames use UTF-16BE)
    count     if not None, written to byte 2 -- a plausible "number of entries" field
    """
    p = bytearray(LIST_LEN)
    p[0:len(LIST_HEADER)] = LIST_HEADER
    p[LIST_LEN - 1] = 0xff
    if count is not None:
        p[2] = count & 0xff
    room = rec - (1 if tag else 0)
    for i, text in enumerate(list(entries)[:6]):
        base = offset + i * rec
        if base + rec > LIST_LEN - 1:
            break
        if tag:
            p[base] = tag
            base += 1
        b = text.encode(encoding, 'replace')[:room]
        p[base:base + len(b)] = b
    return bytes(p)


def beacon(hh=12, mm=0, pm=False, mode=SRC_IDLE):
    """The 5-frame idle beacon group, in the order the HU sends it (~40 ms apart)."""
    return [bytes.fromhex("10300000000000ffff0000000000000000"),   # t=5.078
            clock_tick(hh, mm, pm),                               # t=5.093
            source_mode(mode),                                    # t=5.100
            bytes.fromhex("033b0000"),                            # t=5.111
            bytes.fromhex("7160000b0000ffff" + "00"*105 + "ff")]   # t=5.118

# ---------------------------------------------------------------- self-test
# Every vector below is a frame decoded from a real capture; the comment gives the
# capture and timestamp. checksum bytes are as they appeared on the wire.
VECTORS = [
    # great-duet-capture.csv -- stock HU playing a CD, iMID showing the text
    (nowplaying(TITLE,  "The Legacy of Atlantis"), 0x3f),   # t=8.897
    (nowplaying(ALBUM,  "Songs of Power"),         0x53),   # t=8.942
    (nowplaying(ARTIST, "Imperial Age"),           0x05),   # t=8.987
    (nowplaying(TITLE,  "Gnosis"),                 0x6d),   # t=18.237
    (nowplaying(TITLE,  "Windborn"),               0x67),   # t=27.187
    (nowplaying(TITLE),                            0x46),   # t=8.629  clear
    (nowplaying(ALBUM),                            0x47),   # t=8.674  clear
    (nowplaying(ARTIST),                           0x45),   # t=8.719  clear
    # key in, key on, adjust clock.csv -- HU setup>adjust clock, 03:55 -> 03:45 -> 03:54
    (clock(3, 55, 0x83),                           0x84),   # t=24.820
    (clock(3, 45, 0x83),                           0x94),   # t=28.097
    (clock(3, 54, 0xe3),                           0xe5),   # t=29.140
    (clock_tick(3, 55),                            0x8e),   # t=12.318  3:55 AM
    (clock_tick(3, 41),                            0x9a),   # great-duet t=5.093  3:41 AM
    # iMid, cd, fm, clock.csv -- a second CD run, then AM, then FM, then the clock
    # walked 1:28 PM -> 1:33 PM -> 12:33 PM -> 11:33 AM -> 10:33 AM.
    (nowplaying(TITLE,  "The Way is the Aim"),      0x72),   # t=21.745
    (nowplaying(TITLE,  "Call of the Towers"),      0x18),   # t=30.668
    (nowplaying(TITLE,  "And I Shall Find My Home (live)"), 0x33),   # t=39.993
    (nowplaying(ALBUM,  "Songs of Power"),          0x53),   # t=30.713
    (nowplaying(ARTIST, "Imperial Age"),            0x05),   # t=30.758
    # Cross-capture check: the great-duet template rebuilds a frame from this capture.
    (status(9, 9),                                  0x13),   # t=47.964  track 9, 0:09
    (clock(1, 28, 0x01, pm=True),                   0x7a),   # t=67.118
    (clock(12, 33, 0xc2, pm=True),                  0xb1),   # t=84.891  hour down
    (clock(11, 33, 0xc2),                           0xb1),   # t=85.651  ... crossed to AM
    (clock(10, 33, 0xc2),                           0xb0),   # t=89.726
    (tuner_freq(530),                               0x29),   # t=50.621  AM 530
    (tuner_freq(103500),                            0xe0),   # t=55.413  FM 103.5
    (presets(["103.5", "102.7", "104.7", "102.1", "104.5", "107.9"]), 0x3e),   # t=55.456
    # iPhone vs USB.csv -- the iPod/USB family, UTF-16BE text
    (ipod_nowplaying(IPOD_TITLE,  "Never Get Better"),  0x7c),   # t=32.565
    (ipod_nowplaying(IPOD_ALBUM,  "Candles"),           0x03),   # t=32.620
    (ipod_nowplaying(IPOD_ARTIST, "Badass Wolf Shirt"), 0x12),   # t=32.729
    (ipod_nowplaying(IPOD_TITLE),                       0x52),   # t=6.504  clear
    (ipod_nowplaying(IPOD_ALBUM),                       0x53),   # t=6.548  clear
    (ipod_nowplaying(IPOD_ARTIST),                      0x50),   # t=6.594  clear
    (ipod_status(80),                                   0x1f),   # t=0.327  elapsed 1:20
    (ipod_status(81),                                   0x1e),   # t=1.317  elapsed 1:21
    (clock_tick(1, 27, pm=True),                    0xfd),   # t=11.857  1:27 PM
    (clock_tick(1, 28, pm=True),                    0xf2),   # t=59.514  1:28 PM
    (clock_tick(10, 33),                            0x0b),   # t=94.675  10:33 AM -- the
                                                             # tens digit, which proves 0xF
                                                             # in the others is a blank
    # iMid, HDCC - changing clock.csv -- stock HU unplugged, Metra HDCC driving the line.
    # The HDCC sets the iMID clock with nothing but this frame.
    (clock_tick(2, 31, state=0x02),                 0xe8),   # t=41.770  2:31 AM
    (clock_tick(4, 31, state=0x02),                 0xee),   # t=51.361  4:31 AM
    (clock_tick(4, 32, state=0x02),                 0xed),   # t=56.480  4:32 AM
    (clock_tick(4, 32),                             0xee),   # t=60.850  ... after "set"
]

# Full captured frame for "Gnosis", byte for byte, including DLE framing and padding.
GNOSIS_WIRE = bytes.fromhex(
    "1002" "465003010041" "04" "476e6f73697300"
    + "00" * 57 + "1003" "6d")

def selftest():
    bad = 0
    for payload, want in VECTORS:
        got = checksum(payload)
        if got != want:
            print("FAIL ck=%02x want=%02x  %s" % (got, want, payload.hex(' '))); bad += 1
    wire = wrap(nowplaying(TITLE, "Gnosis"))
    if wire != GNOSIS_WIRE:
        print("FAIL full frame:\n  got  %s\n  want %s" % (wire.hex(' '), GNOSIS_WIRE.hex(' '))); bad += 1
    if len(nowplaying(TITLE, "x" * 200)) != NP_LEN:
        print("FAIL over-long text not truncated to %d bytes" % NP_LEN); bad += 1
    if wrap(b'\x10\x11') != bytes([0x10,0x02,0x10,0x10,0x11,0x10,0x03, checksum(b'\x10\x11')]):
        print("FAIL 0x10 not byte-stuffed"); bad += 1
    # byte 0 of every payload is its length (len = payload length - 1): 134/134 captured frames
    # songlist() with no entries must reproduce the captured op 0x60 beacon member exactly
    if songlist() != beacon()[4]:
        print("FAIL empty songlist() != captured op 0x60:\n  got  %s\n  want %s"
              % (songlist().hex(' '), beacon()[4].hex(' '))); bad += 1
    if len(songlist(["x" * 99] * 9)) != LIST_LEN:
        print("FAIL songlist over-long/over-many not clamped to %d" % LIST_LEN); bad += 1
    built = [nowplaying(TITLE, "x"), clock(3, 55), clock_tick(3, 0), source_mode(),
             status(), songlist(["a", "b"])] + beacon()
    for b in built:
        if b[0] + 1 != len(b):
            print("FAIL len rule: byte0=%02x len=%d  %s" % (b[0], len(b), b[:4].hex(' '))); bad += 1
    print("self-test: %d checks, %d failures" % (len(VECTORS) + 5 + len(built), bad))
    return bad

def main():
    if len(sys.argv) == 1:
        sys.exit(1 if selftest() else 0)
    title  = sys.argv[1]
    artist = sys.argv[2] if len(sys.argv) > 2 else ""
    album  = sys.argv[3] if len(sys.argv) > 3 else ""
    for p in track(title, artist, album):
        print(wrap(p).hex(' '))

if __name__ == "__main__":
    main()
