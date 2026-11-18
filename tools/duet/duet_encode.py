#!/usr/bin/env python3
"""
Build Honda DUET frames to send to a 2012-14 iMID (the bridge's transmit side).

This is the inverse of duet_decode.py and the reference implementation of
reference/duet-nowplaying-protocol.md. Run it with no arguments to execute the
self-test, which rebuilds frames captured from the stock head unit and asserts
that every byte -- including the zero padding and the checksum -- matches.

  python3 -I duet_encode.py                 # self-test against captured frames
  python3 -I duet_encode.py "Title" "Artist" "Album"   # print frames to send

Send the bytes at 19200 8N1, idle high. The iMID replies 0x06 per frame on its own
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

def clock(hh, mm, state=0x83):
    """Clock-set frame. hh/mm are decimal; they go on the wire as BCD.

    UNCONFIRMED: byte 9 is read as the hour here, but no capture has ever shown it
    change -- see the clock section of the protocol reference before relying on this."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    return bytes([0x0b, 0x50, 0x12, 0x0a, 0x00, 0x00, state, 0x01, 0x00, bcd(hh), bcd(mm), 0x00])

def minute_tick(mm):
    """The ~once-per-minute clock tick the HU emits."""
    bcd = lambda v: ((v // 10) << 4) | (v % 10)
    return bytes([0x05, 0x3a, 0x01, 0xf3, bcd(mm), 0x05])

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
    (minute_tick(55),                              0x8e),   # t=12.318
    (minute_tick(41),                              0x9a),   # great-duet t=5.093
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
    print("self-test: %d vectors, %d failures" % (len(VECTORS) + 3, bad))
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
