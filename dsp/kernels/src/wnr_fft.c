#include "wnr_fft.h"

#include "wnr_tables.h"

#define TW_POINTS  512U /* the table holds exp(-2 pi i q / 512) */
#define TW_QUARTER 128U /* for q = 0 .. 128 */

/* Bit-reverse the low 8 bits of i (shifts and masks only: no table, no multiply). */
static size_t reverse8(size_t i)
{
    size_t r = ((i & 0xF0U) >> 4U) | ((i & 0x0FU) << 4U);
    r = ((r & 0xCCU) >> 2U) | ((r & 0x33U) << 2U);
    return ((r & 0xAAU) >> 1U) | ((r & 0x55U) << 1U);
}

/* One radix-2 butterfly on the complex values at z[a] and z[b] with twiddle (wr, wi).
 * All four operands are loaded before any store, so the compiler need not reload them
 * after a store that might alias; the float operations and their order are unchanged. */
static inline void butterfly(float *z, size_t a, size_t b, float wr, float wi)
{
    const float zbr = z[b];
    const float zbi = z[b + 1U];
    const float zar = z[a];
    const float zai = z[a + 1U];
    const float br = zbr * wr - zbi * wi;
    const float bi = zbr * wi + zbi * wr;
    z[b] = zar - br;
    z[b + 1U] = zai - bi;
    z[a] = zar + br;
    z[a + 1U] = zai + bi;
}

/* In-place radix-2 decimation-in-time FFT of `points` (at most 256) interleaved complex
 * values. conj_tw = 1 uses conjugated twiddles (an unscaled inverse transform).
 * Twiddle k of a stage of length len is exp(-2 pi i q / 512) with q = k * 512 / len, from
 * the quarter-wave table: directly while q <= 128, and past a quarter turn as
 * exp(-i (pi/2 + p)) = -i exp(-i p), i.e. (re, im) = (im_p, -re_p) with p = q - 128.
 * WS10 D10.9 (c): the same arithmetic as before, restructured so that no butterfly
 * branches on the quarter turn, nothing divides, and bit reversal needs no inner loop. */
static void cfft(float *z, size_t points, int conj_tw)
{
    size_t i;
    size_t len;
    size_t stride = TW_POINTS / 2U; /* q step for k = 1 at len = 2 */
    unsigned shift = 0U;            /* reverse8(i) >> shift reverses the log2(points) low bits */

    while ((256U >> shift) > points) {
        shift++;
    }
    for (i = 0U; i < points; i++) {
        size_t j = reverse8(i) >> shift;
        if (i < j) {
            float re = z[2U * i];
            float im = z[2U * i + 1U];
            z[2U * i] = z[2U * j];
            z[2U * i + 1U] = z[2U * j + 1U];
            z[2U * j] = re;
            z[2U * j + 1U] = im;
        }
    }

    for (len = 2U; len <= points; len <<= 1U, stride >>= 1U) {
        const size_t half = len >> 1U;
        const size_t direct = (len >> 2U) + 1U < half ? (len >> 2U) + 1U : half;
        size_t start;
        for (start = 0U; start < points; start += len) {
            float *g = z + 2U * start;
            size_t k;
            for (k = 0U; k < direct; k++) {
                const float wr = wnr_tw512[2U * k * stride];
                const float wi = wnr_tw512[2U * k * stride + 1U];
                butterfly(g, 2U * k, 2U * (k + half), wr, conj_tw != 0 ? -wi : wi);
            }
            for (; k < half; k++) {
                const size_t p = k * stride - TW_QUARTER;
                const float wr = wnr_tw512[2U * p + 1U];
                const float wi = -wnr_tw512[2U * p];
                butterfly(g, 2U * k, 2U * (k + half), wr, conj_tw != 0 ? -wi : wi);
            }
        }
    }
}

/* TW_POINTS / frame for frame 256 or 512, without a division. */
static size_t table_step(size_t frame)
{
    return frame == TW_POINTS ? 1U : 2U;
}

void wnr_rfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = table_step(frame);
    size_t k;
    float z0r;
    float z0i;

    cfft(buf, points, 0);
    z0r = buf[0];
    z0i = buf[1];
    /* Bin M/2 of the real transform is the conjugate of bin M/2 of the complex one. */
    buf[points + 1U] = -buf[points + 1U];
    for (k = 1U; k < points / 2U; k++) {
        size_t kk = points - k;
        float ar = buf[2U * k];
        float ai = buf[2U * k + 1U];
        float cr = buf[2U * kk];
        float ci = buf[2U * kk + 1U];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai - ci);
        float or_ = 0.5f * (ai + ci);
        float oi = -0.5f * (ar - cr);
        float wr = wnr_tw512[2U * k * scale];
        float wi = wnr_tw512[2U * k * scale + 1U];
        float tr = wr * or_ - wi * oi;
        float ti = wr * oi + wi * or_;
        buf[2U * k] = er + tr;
        buf[2U * k + 1U] = ei + ti;
        buf[2U * kk] = er - tr;
        buf[2U * kk + 1U] = -(ei - ti);
    }
    buf[0] = z0r + z0i;
    buf[1] = 0.0f;
    buf[2U * points] = z0r - z0i;
    buf[2U * points + 1U] = 0.0f;
}

void wnr_irfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = table_step(frame);
    /* 2 / frame for the two frame sizes, folded at compile time: exact, with no runtime
     * division whose rounding on the DSP TI does not specify (WS10 D10.9 (a2)). */
    const float inv = frame == TW_POINTS ? 2.0f / (float)TW_POINTS : 4.0f / (float)TW_POINTS;
    size_t k;
    size_t n;
    float y0 = buf[0];
    float ym = buf[2U * points];

    buf[0] = 0.5f * (y0 + ym);
    buf[1] = 0.5f * (y0 - ym);
    buf[points + 1U] = -buf[points + 1U];
    for (k = 1U; k < points / 2U; k++) {
        size_t kk = points - k;
        float ar = buf[2U * k];
        float ai = buf[2U * k + 1U];
        float cr = buf[2U * kk];
        float ci = -buf[2U * kk + 1U];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai + ci);
        float dr = ar - cr;
        float di = ai - ci;
        float wr = wnr_tw512[2U * k * scale];
        float wi = wnr_tw512[2U * k * scale + 1U];
        float or_ = 0.5f * (dr * wr + di * wi);
        float oi = 0.5f * (di * wr - dr * wi);
        buf[2U * k] = er - oi;
        buf[2U * k + 1U] = ei + or_;
        buf[2U * kk] = er + oi;
        buf[2U * kk + 1U] = or_ - ei;
    }
    cfft(buf, points, 1);
    for (n = 0U; n < frame; n++) {
        buf[n] *= inv;
    }
}
