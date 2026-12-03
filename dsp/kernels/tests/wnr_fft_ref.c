/*
 * Frozen copy of src/wnr_fft.c as of WS10 D10.9 (a2), before (c) restructured its loops:
 * the oracle for the FFT bit-identity test in test_wnr.c. Do not edit.
 */
#include "wnr_fft_ref.h"

#include "wnr_tables.h"

#define TW_POINTS  512U /* the table holds exp(-2 pi i q / 512) */
#define TW_QUARTER 128U /* for q = 0 .. 128 */

/* exp(-2 pi i q / 512) for q in 0 .. 255 from the quarter-wave table. Past a quarter
 * turn, exp(-i (pi/2 + p)) = -i exp(-i p), i.e. (re, im) = (im_p, -re_p). */
static void twiddle(size_t q, float *re, float *im)
{
    if (q <= TW_QUARTER) {
        *re = wnr_tw512[2U * q];
        *im = wnr_tw512[2U * q + 1U];
    } else {
        size_t p = q - TW_QUARTER;
        *re = wnr_tw512[2U * p + 1U];
        *im = -wnr_tw512[2U * p];
    }
}

/* In-place radix-2 decimation-in-time FFT of `points` interleaved complex values.
 * conj_tw = 1 uses conjugated twiddles (an unscaled inverse transform). */
static void cfft(float *z, size_t points, int conj_tw)
{
    size_t i;
    size_t j = 0U;
    size_t len;
    const size_t scale = TW_POINTS / points; /* twiddle index step for k = 1 */

    for (i = 0U; i < points; i++) {
        size_t bit = points >> 1U;
        if (i < j) {
            float re = z[2U * i];
            float im = z[2U * i + 1U];
            z[2U * i] = z[2U * j];
            z[2U * i + 1U] = z[2U * j + 1U];
            z[2U * j] = re;
            z[2U * j + 1U] = im;
        }
        while ((j & bit) != 0U) {
            j ^= bit;
            bit >>= 1U;
        }
        j |= bit;
    }

    for (len = 2U; len <= points; len <<= 1U) {
        size_t half = len >> 1U;
        size_t stride = scale * (points / len);
        size_t start;
        for (start = 0U; start < points; start += len) {
            size_t k;
            for (k = 0U; k < half; k++) {
                size_t a = 2U * (start + k);
                size_t b = a + 2U * half;
                float wr;
                float wi;
                float br;
                float bi;
                twiddle(k * stride, &wr, &wi);
                if (conj_tw != 0) {
                    wi = -wi;
                }
                br = z[b] * wr - z[b + 1U] * wi;
                bi = z[b] * wi + z[b + 1U] * wr;
                z[b] = z[a] - br;
                z[b + 1U] = z[a + 1U] - bi;
                z[a] += br;
                z[a + 1U] += bi;
            }
        }
    }
}

void wnr_fft_ref_rfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = TW_POINTS / frame;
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

void wnr_fft_ref_irfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = TW_POINTS / frame;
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
