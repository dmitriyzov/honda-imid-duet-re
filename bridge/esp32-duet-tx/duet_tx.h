// DUET transmit core for the 2012-14 Honda iMID. Portable C99, no dependencies.
//
// Reference implementation: reference/duet-nowplaying-protocol.md
// Cross-checked byte-for-byte against captured head-unit frames by
// tools/duet/duet_encode.py (16/16 vectors).
//
// You supply one function:
//     void duet_put(const uint8_t *buf, size_t n);   // write to a 19200 8E1 UART
// and call duet_send_track() when the metadata changes.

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

#endif /* DUET_TX_H */
