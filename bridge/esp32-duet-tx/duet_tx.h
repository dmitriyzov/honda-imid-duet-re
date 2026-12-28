// DUET transmit core for the 2012-14 Honda iMID. Portable C99, no dependencies.
//
// Reference implementation: reference/duet-nowplaying-protocol.md and tools/duet/duet_encode.py.
// Every builder here is checked byte-for-byte against the Python encoder (which is itself
// checked against captured head-unit frames) by tools/duet/check_duet_tx_h.py.
//
// You supply one function:
//     void duet_put(const uint8_t *buf, size_t n);   // write to a 19200 8E1 UART
//
// Two families: the iPod/USB one (preferred -- iPod icon, UTF-16) and the disc one (CD icon,
// Latin-1). See reference/duet-nowplaying-protocol.md. For the iPod family call
// duet_send_ipod_track() on a track change and duet_send_ipod_status() about once a second.

#ifndef DUET_TX_H
#define DUET_TX_H

#include <stdint.h>
#include <stddef.h>
#include <string.h>

#define DUET_BAUD      19200
#define DUET_DLE       0x10
#define DUET_STX       0x02
#define DUET_ETX       0x03

#define DUET_TITLE     0x41
#define DUET_ALBUM     0x40
#define DUET_ARTIST    0x42

#define DUET_NP_LEN    71          /* every now-playing payload is exactly this long */
#define DUET_MAX_TEXT  64          /* 71 - 5 header - 1 type - 1 text tag */
#define DUET_FRAME_MAX (2 + 2*DUET_NP_LEN + 3)   /* worst case, all bytes stuffed */

void duet_put(const uint8_t *buf, size_t n);     /* you implement this */

static inline uint8_t duet_cksum(const uint8_t *p, size_t n) {
    uint8_t x = 0;
    for (size_t i = 0; i < n; i++) x ^= p[i];
    return x ^ 0x13;
}

/* Wrap a payload in DLE/STX .. DLE/ETX + checksum, stuffing 0x10 as 10 10. */
static size_t duet_wrap(const uint8_t *p, size_t n, uint8_t *out) {
    size_t o = 0;
    out[o++] = DUET_DLE; out[o++] = DUET_STX;
    for (size_t i = 0; i < n; i++) {
        out[o++] = p[i];
        if (p[i] == DUET_DLE) out[o++] = DUET_DLE;   /* stuff */
    }
    out[o++] = DUET_DLE; out[o++] = DUET_ETX;
    out[o++] = duet_cksum(p, n);
    return o;
}

/* Build one now-playing payload. text == NULL or "" clears that field. */
static void duet_build_np(uint8_t field, const char *text, uint8_t *p) {
    static const uint8_t hdr[5] = { 0x46, 0x50, 0x03, 0x01, 0x00 };
    memset(p, 0, DUET_NP_LEN);
    memcpy(p, hdr, sizeof hdr);
    p[5] = field;
    if (text && *text) {
        size_t n = strlen(text);
        if (n > DUET_MAX_TEXT) n = DUET_MAX_TEXT;
        p[6] = 0x04;                      /* text tag */
        memcpy(p + 7, text, n);           /* rest stays 0x00 padding */
    }
}

static void duet_send_field(uint8_t field, const char *text) {
    uint8_t p[DUET_NP_LEN], f[DUET_FRAME_MAX];
    duet_build_np(field, text, p);
    duet_put(f, duet_wrap(p, sizeof p, f));
}

/* The burst the stock head unit sends on a track change: clear all three fields,
 * then populate them. Space the frames ~45 ms apart, as the HU does -- pass a
 * delay_ms callback so this file stays platform-free. */
static void duet_send_track(const char *title, const char *artist, const char *album,
                            void (*delay_ms)(unsigned)) {
    const uint8_t order[3] = { DUET_TITLE, DUET_ALBUM, DUET_ARTIST };
    for (int i = 0; i < 3; i++) { duet_send_field(order[i], NULL); delay_ms(45); }
    duet_send_field(DUET_TITLE,  title);  delay_ms(45);
    duet_send_field(DUET_ALBUM,  album);  delay_ms(45);
    duet_send_field(DUET_ARTIST, artist);
}

/* op 0x3a -- the clock tick, which carries the WHOLE time. THIS is the frame that sets the
 * iMID's clock; no menu interaction is needed, and it is all the Metra HDCC uses.
 * hh is 12-hour (1-12): byte 3 is BCD with 0xF blanking the tens digit (1 -> 0xf1, 10 -> 0x10).
 * byte 5 is 0x05 AM / 0x06 PM. Send it once a minute. */
static void duet_send_time(uint8_t hh, uint8_t mm, int pm) {
    uint8_t p[6] = { 0x05, 0x3a, 0x01, 0, 0, 0 };
    uint8_t f[DUET_FRAME_MAX];
    p[3] = (uint8_t)(hh < 10 ? (0xf0 | hh) : (((hh / 10) << 4) | (hh % 10)));
    p[4] = (uint8_t)(((mm / 10) << 4) | (mm % 10));
    p[5] = pm ? 0x06 : 0x05;
    duet_put(f, duet_wrap(p, sizeof p, f));
}

/* The HU's clock-set MENU frame -- this renders the head unit's adjust-clock screen. For
 * simply setting the time, use duet_send_time() above instead.
 * hh is 12-hour (1-12), mm decimal; both sent as BCD.
 * pm selects the meridiem byte: 0x01 AM, 0x02 PM. */
static void duet_send_clock(uint8_t hh, uint8_t mm, uint8_t state, int pm) {
    uint8_t p[12] = { 0x0b, 0x50, 0x12, 0x0a, 0x00, 0x00, state, 0x01, 0x00, 0, 0, 0x00 };
    uint8_t f[DUET_FRAME_MAX];
    p[7]  = pm ? 0x02 : 0x01;
    p[9]  = (uint8_t)(((hh / 10) << 4) | (hh % 10));
    p[10] = (uint8_t)(((mm / 10) << 4) | (mm % 10));
    duet_put(f, duet_wrap(p, sizeof p, f));
}



/* Four packed BCD digits across two bytes, 0xF blanking leading zeros: 7 -> ff f7. */
static void duet_bcd4(unsigned v, uint8_t *out) {
    unsigned d[4], i;
    for (i = 0; i < 4; i++) { d[3 - i] = (v > 0 || i == 0) ? (v % 10u) : 0xfu; v /= 10u; }
    for (i = 0; i < 4; i++) if (d[i] == 0 && i < 3 && d[i + 1] == 0xfu) d[i] = 0xfu;
    out[0] = (uint8_t)((d[0] << 4) | d[1]);
    out[1] = (uint8_t)((d[2] << 4) | d[3]);
}

/* ---------------------------------------------------------------- iPod / USB family
 * The preferred masquerade: the iMID shows an iPod icon rather than a CD, renders UTF-16
 * (accented and Cyrillic text confirmed on the car), and works with nothing plugged into the
 * iMID's own USB port. Costs 32 characters per field instead of the disc family's 64.
 * Verified end-to-end 2026-11-22; see reference/duet-nowplaying-protocol.md.
 */
#define DUET_IPOD_TITLE  0x50
#define DUET_IPOD_ALBUM  0x51
#define DUET_IPOD_ARTIST 0x52
#define DUET_IPOD_MAX_CHARS 32          /* UTF-16 code units, not bytes */

/* One text field. `utf16be` is big-endian UTF-16, `units` its length in code units. */
static void duet_send_ipod_field(uint8_t field, const uint16_t *utf16be, size_t units) {
    uint8_t p[DUET_NP_LEN], f[DUET_FRAME_MAX];
    size_t i, n = 0;
    memset(p, 0, sizeof p);
    p[0] = 0x46; p[1] = 0x50; p[2] = 0x06; p[3] = 0x01; p[4] = 0x00; p[5] = field;
    if (utf16be && units) {
        if (units > DUET_IPOD_MAX_CHARS) units = DUET_IPOD_MAX_CHARS;
        p[6] = 0x02;                                  /* text tag */
        for (i = 0; i < units; i++) {
            p[7 + n++] = (uint8_t)(utf16be[i] >> 8);
            p[7 + n++] = (uint8_t)(utf16be[i] & 0xff);
        }
    }
    duet_put(f, duet_wrap(p, sizeof p, f));
}

/* op 0x30 len 32 -- iPod/USB status.
 *   elapsed_s  elapsed seconds (sent, but this mode never displays a numeric time)
 *   track,total  shown as "<track> of <total>"; pass show_count=0 to hide the counter
 *   percent    progress bar, 1..99. ** 0 means "position unknown" and draws a FULL bar **,
 *              which is the deliberate way to say "no progress info" -- a track really at
 *              the start must pass 1. See the display policy in bridge/README.md.
 *   boundary   set for the frames around a track change
 */
/* Bench experiment hook: force a byte of the iPod status frame to a fixed value after it is
 * built (index 2..31; byte 0/1 are length/op). Set by the bridge's 'x' console command. Off by
 * default, so the frames are unchanged unless someone asks. */
static uint8_t duet_status_force_on[32], duet_status_force_val[32];

/* Byte 17 of the iPod status frame = the play-mode icons (bench sweep 2026-12-25):
 * 0x01 repeat one, 0x10 shuffle, 0x20 shuffle albums. The bridge sets it from the phone. */
static uint8_t duet_ipod_playmode = 0;

static void duet_send_ipod_status(unsigned elapsed_s, unsigned track, unsigned total,
                                  int show_count, unsigned percent, int boundary) {
    static const uint8_t tmpl[32] = {
        0x1f,0x30,0x06,0x00,0x01,0x00,0x00,0x02, 0xff,0xf2,0x70,0xff,0x22,0x52,0xff,0xf1,
        0x20,0x00,0x00,0xff,0xff,0xff,0x08,0x00, 0x50,0x51,0x52,0x00,0x00,0x00,0x1e,0x40 };
    uint8_t p[32], f[DUET_FRAME_MAX];
    unsigned mm = elapsed_s / 60u, ss = elapsed_s % 60u;
    memcpy(p, tmpl, sizeof p);
    p[15] = (uint8_t)(mm >= 10u ? (((mm / 10u) << 4) | (mm % 10u)) : (0xf0u | mm));
    p[16] = (uint8_t)(((ss / 10u) << 4) | (ss % 10u));
    duet_bcd4(track, &p[9]);
    duet_bcd4(total, &p[12]);
    if (percent > 99u) percent = 99u;
    p[31] = (uint8_t)(((percent / 10u) << 4) | (percent % 10u));
    p[30] = (uint8_t)(show_count ? (p[30] | 0x40) : (p[30] & (uint8_t)~0x40));
    p[17] = duet_ipod_playmode;
    if (boundary) { p[22] = 0x00; p[23] = 0x0f; }
    for (unsigned i = 2; i < sizeof p; i++)
        if (duet_status_force_on[i]) p[i] = duet_status_force_val[i];
    duet_put(f, duet_wrap(p, sizeof p, f));
}

/* Characters the iMID cannot draw (bench 2026-12-26: emoji render as dots, and so does the BMP
 * snowflake U+2744): everything outside the Basic Multilingual Plane; the BMP symbol blocks
 * emoji come from -- Misc Technical U+2300-23FF, Misc Symbols + Dingbats U+2600-27BF (incl. the
 * music notes, untested), Misc Symbols and Arrows U+2B00-2BFF; and the invisible emoji glue --
 * variation selectors U+FE00-FE0F, zero-width joiner U+200D, combining keycap U+20E3.
 * Same rule as ipod_droppable() in tools/duet/duet_encode.py. */
/* Bench experiment: when set (the bridge's 's' command), nothing is dropped, and characters
 * outside the BMP go out as UTF-16 surrogate pairs, to see what the iMID draws for them. */
static int duet_keep_symbols = 0;

static int duet_droppable(uint32_t cp) {
    return cp >= 0x10000 || (cp >= 0x2300 && cp <= 0x23ff) || (cp >= 0x2600 && cp <= 0x27bf) ||
           (cp >= 0x2b00 && cp <= 0x2bff) || (cp >= 0xfe00 && cp <= 0xfe0f) ||
           cp == 0x200d || cp == 0x20e3;
}

/* UTF-8 -> UTF-16 code units for the iMID, at most `max` units. Drops undrawable characters
 * (duet_droppable) and the space runs that leaves: no leading space, no doubled space, no
 * trailing space. Malformed bytes become U+FFFD. Returns the number of units written. */
static size_t duet_utf8_to_utf16(const char *s, uint16_t *out, size_t max) {
    const uint8_t *p = (const uint8_t *)(s ? s : "");
    size_t n = 0;
    while (*p) {
        uint32_t cp; int len;
        if (p[0] < 0x80)                { cp = p[0];        len = 1; }
        else if ((p[0] & 0xe0) == 0xc0) { cp = p[0] & 0x1f; len = 2; }
        else if ((p[0] & 0xf0) == 0xe0) { cp = p[0] & 0x0f; len = 3; }
        else if ((p[0] & 0xf8) == 0xf0) { cp = p[0] & 0x07; len = 4; }
        else { cp = 0xfffd; len = 1; }
        for (int i = 1; i < len; i++) {
            if ((p[i] & 0xc0) != 0x80) { cp = 0xfffd; len = i; break; }
            cp = (cp << 6) | (p[i] & 0x3f);
        }
        p += len;
        if (duet_keep_symbols && cp >= 0x10000 && cp <= 0x10ffff) {
            if (n + 2 > max) break;
            cp -= 0x10000;
            out[n++] = (uint16_t)(0xd800 | (cp >> 10));
            out[n++] = (uint16_t)(0xdc00 | (cp & 0x3ff));
            continue;
        }
        if (!duet_keep_symbols && duet_droppable(cp)) continue;
        if (cp == ' ' && (n == 0 || out[n - 1] == ' ')) continue;
        if (n + 1 > max) break;
        out[n++] = (uint16_t)cp;          /* everything left is in the BMP: one unit each */
    }
    while (n && out[n - 1] == ' ') n--;
    return n;
}

/* One iPod text field from a UTF-8 string (cut to 32 UTF-16 units). */
static void duet_send_ipod_text(uint8_t field, const char *utf8) {
    uint16_t u[DUET_IPOD_MAX_CHARS];
    size_t n = duet_utf8_to_utf16(utf8, u, DUET_IPOD_MAX_CHARS);
    duet_send_ipod_field(field, n ? u : NULL, n);
}

/* The iPod track change: one boundary status, then the three text fields. This is
 * duet_send.py --seq minimal. Bench-measured 2026-12-25 (reference/duet-nowplaying-protocol.md,
 * "Fast-skip sequences on the desk bench"):
 *   - the boundary status ALONE blanks all three fields;
 *   - the title shows 0.03-0.07 s after the change;
 *   - the blank holds while the text is late (2.5 s tested);
 *   - each field can arrive on its own, and appears without a redraw.
 * Not yet confirmed on the car; duet_ipod_track_step_full() below is the proven fallback.
 * Pass total = 0 to show "1 of 1".
 *
 * duet_ipod_track_step() sends ONE frame and returns the pause after it, so a caller can run
 * the sequence without blocking and abandon it when a newer track arrives. Steps
 * 0..DUET_IPOD_TRACK_STEPS-1; DUET_IPOD_TITLE_STEP is the one that puts the title on the wire.
 * A caller may also send step 0 alone at the skip and each field later, as the phone reports
 * it (duet_send_ipod_text). */
#define DUET_IPOD_TRACK_STEPS 4
#define DUET_IPOD_TITLE_STEP  1

static unsigned duet_ipod_track_step(int step, const char *title, const char *album,
                                     const char *artist, unsigned track, unsigned total) {
    if (!total) { track = 1; total = 1; }
    switch (step) {
    case 0: duet_send_ipod_status(0, track, total, 1, 1, 1); return 5;   /* blanks the screen */
    case 1: duet_send_ipod_text(DUET_IPOD_TITLE,  title);  return 5;
    case 2: duet_send_ipod_text(DUET_IPOD_ALBUM,  album);  return 5;
    case 3: duet_send_ipod_text(DUET_IPOD_ARTIST, artist); return 5;
    }
    return 0;
}

/* FALLBACK: the head unit's own sequence, copied from captures and proven on the car
 * (duet_send.py --seq full), about 1.0 s. Swap it in if the minimal one misbehaves in the car. */
#define DUET_IPOD_TRACK_STEPS_FULL 10
#define DUET_IPOD_TITLE_STEP_FULL  7

static unsigned duet_ipod_track_step_full(int step, const char *title, const char *album,
                                          const char *artist, unsigned track, unsigned total) {
    if (!total) { track = 1; total = 1; }
    switch (step) {
    case 0: duet_send_ipod_status(0, track, total, 1, 1, 1); return 40;
    case 1: duet_send_ipod_status(0, track, total, 1, 1, 1); return 43;
    case 2: duet_send_ipod_field(DUET_IPOD_TITLE,  NULL, 0); return 45;
    case 3: duet_send_ipod_field(DUET_IPOD_ALBUM,  NULL, 0); return 45;
    case 4: duet_send_ipod_field(DUET_IPOD_ARTIST, NULL, 0); return 45;
    case 5: duet_send_ipod_status(0, track, total, 1, 1, 1); return 480;  /* the HU's pause */
    case 6: duet_send_ipod_status(1, track, total, 1, 1, 0); return 29;
    case 7: duet_send_ipod_text(DUET_IPOD_TITLE,  title);  return 45;
    case 8: duet_send_ipod_text(DUET_IPOD_ALBUM,  album);  return 45;
    case 9: duet_send_ipod_text(DUET_IPOD_ARTIST, artist); return 45;
    }
    return 0;
}

static void duet_send_ipod_track(const char *title, const char *album, const char *artist,
                                 unsigned track, unsigned total, void (*delay_ms)(unsigned)) {
    for (int s = 0; s < DUET_IPOD_TRACK_STEPS; s++)
        delay_ms(duet_ipod_track_step(s, title, album, artist, track, total));
}

static void duet_send_ipod_track_full(const char *title, const char *album, const char *artist,
                                      unsigned track, unsigned total, void (*delay_ms)(unsigned)) {
    for (int s = 0; s < DUET_IPOD_TRACK_STEPS_FULL; s++)
        delay_ms(duet_ipod_track_step_full(s, title, album, artist, track, total));
}

/* The idle keep-alive pair (nothing playing): the iMID shows its clock screen. Send
 * frame 1, wait 200 ms, frame 2, every ~5 s (the Metra HDCC's measured rhythm). NEVER
 * while a source is "playing": the status frame and this beacon are mutually exclusive,
 * and mixing them flips the display to the clock and back. */
static void duet_send_keepalive1(void) {
    static const uint8_t p[17] = { 0x10,0x30,0,0,0,0,0,0xff,0xff,0,0,0,0,0,0,0,0 };
    uint8_t f[DUET_FRAME_MAX];
    duet_put(f, duet_wrap(p, sizeof p, f));
}
static void duet_send_keepalive2(void) {
    uint8_t p[114], f[DUET_FRAME_MAX + 2 * 114];
    memset(p, 0, sizeof p);
    p[0] = 0x71; p[1] = 0x60; p[3] = 0x0b; p[6] = 0xff; p[7] = 0xff; p[113] = 0xff;
    duet_put(f, duet_wrap(p, sizeof p, f));
}

#endif /* DUET_TX_H */
