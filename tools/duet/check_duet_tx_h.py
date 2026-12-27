#!/usr/bin/env python3
"""Check bridge/esp32-duet-tx/duet_tx.h byte-for-byte against duet_encode.py.

Compiles a tiny host program around the header (needs `cc`), runs the iPod-family builders,
the idle keep-alives and the full iPod track-change sequence, and compares every wire frame
with the Python encoder's output (which duet_encode.py's self-test ties to real captures).

    python3 -I tools/duet/check_duet_tx_h.py
"""
import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import duet_encode as E                      # noqa: E402

HDR = os.path.join(HERE, "..", "..", "bridge", "esp32-duet-tx", "duet_tx.h")

C_MAIN = r'''
#include <stdio.h>
#include "duet_tx.h"
void duet_put(const uint8_t *b, size_t n) {
    if (n == 1 && b[0] == 0x06) return;
    for (size_t i = 0; i < n; i++) printf("%02x", b[i]);
    printf("\n");
}
static void nodelay(unsigned ms) { (void)ms; }
int main(void) {
    duet_send_ipod_text(DUET_IPOD_TITLE, "Never Get Better");
    duet_send_ipod_text(DUET_IPOD_ALBUM, "\xd0\x9b\xd0\xb5\xd1\x82\xd0\xbe");          /* Лето */
    duet_send_ipod_text(DUET_IPOD_ARTIST, "");
    duet_send_ipod_text(DUET_IPOD_TITLE, "Gianmarco Soresi Stand-Up: ChatGPT, Musical Theater");
    duet_send_ipod_text(DUET_IPOD_TITLE, "emoji \xf0\x9f\x8e\xb5 here");               /* U+1F3B5 */
    /* "Heart 🎄🕯️ | Cozy" (U+1F384, U+1F56F + U+FE0F) and a ZWJ family + keycap, trailing emoji */
    duet_send_ipod_text(DUET_IPOD_ALBUM, "Heart \xf0\x9f\x8e\x84\xf0\x9f\x95\xaf\xef\xb8\x8f | Cozy");
    duet_send_ipod_text(DUET_IPOD_ARTIST, " \xf0\x9f\x91\xa8\xe2\x80\x8d\xf0\x9f\x91\xa9 1\xe2\x83\xa3 Band \xf0\x9f\x8e\xb8");
    duet_send_ipod_text(DUET_IPOD_TITLE, "\xf0\x9f\x8e\xb5");                           /* emoji only */
    /* "Winter Fireplace ❄️🔥 Jazz ⭐ ⏰ ✅" -- BMP symbols U+2744, U+2B50, U+23F0, U+2705 */
    duet_send_ipod_text(DUET_IPOD_TITLE, "Winter Fireplace \xe2\x9d\x84\xef\xb8\x8f\xf0\x9f\x94\xa5 Jazz \xe2\xad\x90 \xe2\x8f\xb0 \xe2\x9c\x85");
    duet_send_ipod_status(80, 7, 0, 1, 0, 0);
    duet_send_ipod_status(125, 148, 2252, 1, 37, 0);
    duet_send_ipod_status(0, 1, 1, 1, 1, 1);
    duet_send_keepalive1();
    duet_send_keepalive2();
    duet_send_ipod_track("\xd0\xa2\xd1\x8b \xd0\xbd\xd0\xb5", "Single", "Chernikovskaya Hata",
                         148, 2252, nodelay);
    duet_send_ipod_track("Butterfly", "", "Crazy Town", 5, 0, nodelay);
    duet_send_ipod_track_full("\xd0\xa2\xd1\x8b \xd0\xbd\xd0\xb5", "Single", "Chernikovskaya Hata",
                              148, 2252, nodelay);
    duet_send_ipod_track_full("Butterfly", "", "Crazy Town", 5, 0, nodelay);
    duet_send_time(3, 55, 0);  duet_send_time(10, 33, 0);  duet_send_time(1, 28, 1);
    duet_send_time(12, 5, 1);  duet_send_time(8, 38, 1);
    return 0;
}
'''

def expected():
    w = E.wrap
    out = [
        E.ipod_nowplaying(E.IPOD_TITLE, "Never Get Better"),
        E.ipod_nowplaying(E.IPOD_ALBUM, "Лето"),
        E.ipod_nowplaying(E.IPOD_ARTIST, ""),
        E.ipod_nowplaying(E.IPOD_TITLE, "Gianmarco Soresi Stand-Up: ChatGPT, Musical Theater"),
        E.ipod_nowplaying(E.IPOD_TITLE, "emoji 🎵 here"),
        E.ipod_nowplaying(E.IPOD_ALBUM, "Heart 🎄🕯️ | Cozy"),
        E.ipod_nowplaying(E.IPOD_ARTIST, " 👨‍👩 1⃣ Band 🎸"),
        E.ipod_nowplaying(E.IPOD_TITLE, "🎵"),
        E.ipod_nowplaying(E.IPOD_TITLE, "Winter Fireplace ❄️🔥 Jazz ⭐ ⏰ ✅"),
        E.ipod_status(80, track=7, total=0, percent=0, show_count=True),
        E.ipod_status(125, track=148, total=2252, percent=37, show_count=True),
        E.ipod_status(0, track=1, total=1, percent=1, show_count=True, boundary=True),
        E.beacon()[0],
        E.beacon()[4],
    ]
    tracks = (("Ты не", "Single", "Chernikovskaya Hata", 148, 2252),
              ("Butterfly", "", "Crazy Town", 1, 1))
    # default: duet_send.py --seq minimal (boundary status, then the three fields)
    for title, album, artist, trk, tot in tracks:
        k = dict(track=trk, total=tot, show_count=True, percent=1)
        out += [E.ipod_status(0, boundary=True, **k), E.ipod_nowplaying(E.IPOD_TITLE, title),
                E.ipod_nowplaying(E.IPOD_ALBUM, album), E.ipod_nowplaying(E.IPOD_ARTIST, artist)]
    # fallback: the head unit's full sequence
    for title, album, artist, trk, tot in tracks:
        k = dict(track=trk, total=tot, show_count=True, percent=1)
        out += [E.ipod_status(0, boundary=True, **k), E.ipod_status(0, boundary=True, **k)]
        out += [E.ipod_nowplaying(f) for f in (E.IPOD_TITLE, E.IPOD_ALBUM, E.IPOD_ARTIST)]
        out += [E.ipod_status(0, boundary=True, **k), E.ipod_status(1, **k),
                E.ipod_nowplaying(E.IPOD_TITLE, title), E.ipod_nowplaying(E.IPOD_ALBUM, album),
                E.ipod_nowplaying(E.IPOD_ARTIST, artist)]
    out += [E.clock_tick(3, 55), E.clock_tick(10, 33), E.clock_tick(1, 28, pm=True),
            E.clock_tick(12, 5, pm=True), E.clock_tick(8, 38, pm=True)]
    return [w(p).hex() for p in out]


def main():
    with tempfile.TemporaryDirectory() as d:
        src, exe = os.path.join(d, "t.c"), os.path.join(d, "t")
        open(src, "w").write(C_MAIN)
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wno-unused-function", "-I",
                        os.path.dirname(HDR), src, "-o", exe], check=True)
        got = subprocess.run([exe], capture_output=True, text=True, check=True).stdout.split()
    want = expected()
    # Python's ipod_nowplaying cuts by characters; the emoji vector is short, so both agree.
    bad = 0
    for i, (g, w) in enumerate(zip(got, want)):
        if g != w:
            bad += 1
            print("FAIL frame %d\n  C    %s\n  want %s" % (i, g, w))
    if len(got) != len(want):
        bad += 1
        print("FAIL frame count: C %d, want %d" % (len(got), len(want)))
    print("duet_tx.h vs duet_encode.py: %d frames, %d failures" % (len(want), bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
