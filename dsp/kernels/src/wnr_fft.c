#include "wnr_fft.h"

#include <stddef.h>

#include "wnr_tables.h"

#define CPOINTS ((size_t)WNR_FRAME / 2U) /* complex FFT size M */

/* In-place radix-2 decimation-in-time FFT of CPOINTS interleaved complex values.
 * conj_tw = 1 uses conjugated twiddles (an unscaled inverse transform). */
static void cfft(float *z, int conj_tw)
{
    size_t i;
    size_t j = 0U;
    size_t len;

    for (i = 0U; i < CPOINTS; i++) {
        size_t bit = CPOINTS >> 1U;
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

    for (len = 2U; len <= CPOINTS; len <<= 1U) {
        size_t half = len >> 1U;
        size_t stride = CPOINTS / len;
        size_t start;
        for (start = 0U; start < CPOINTS; start += len) {
            size_t k;
            for (k = 0U; k < half; k++) {
                size_t a = 2U * (start + k);
                size_t b = a + 2U * half;
                float wr = wnr_fft_tw[2U * k * stride];
                float wi = conj_tw != 0 ? -wnr_fft_tw[2U * k * stride + 1U]
                                        : wnr_fft_tw[2U * k * stride + 1U];
                float br = z[b] * wr - z[b + 1U] * wi;
                float bi = z[b] * wi + z[b + 1U] * wr;
                z[b] = z[a] - br;
                z[b + 1U] = z[a + 1U] - bi;
                z[a] += br;
                z[a + 1U] += bi;
            }
        }
    }
}

void wnr_rfft(float *buf)
{
    size_t k;
    float z0r;
    float z0i;

    cfft(buf, 0);
    z0r = buf[0];
    z0i = buf[1];
    /* Bin M/2 of the real transform is the conjugate of bin M/2 of the complex one. */
    buf[CPOINTS + 1U] = -buf[CPOINTS + 1U];
    for (k = 1U; k < CPOINTS / 2U; k++) {
        size_t kk = CPOINTS - k;
        float ar = buf[2U * k];
        float ai = buf[2U * k + 1U];
        float cr = buf[2U * kk];
        float ci = buf[2U * kk + 1U];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai - ci);
        float or_ = 0.5f * (ai + ci);
        float oi = -0.5f * (ar - cr);
        float wr = wnr_split_tw[2U * k];
        float wi = wnr_split_tw[2U * k + 1U];
        float tr = wr * or_ - wi * oi;
        float ti = wr * oi + wi * or_;
        buf[2U * k] = er + tr;
        buf[2U * k + 1U] = ei + ti;
        buf[2U * kk] = er - tr;
        buf[2U * kk + 1U] = -(ei - ti);
    }
    buf[0] = z0r + z0i;
    buf[1] = 0.0f;
    buf[2U * CPOINTS] = z0r - z0i;
    buf[2U * CPOINTS + 1U] = 0.0f;
}

void wnr_irfft(float *buf)
{
    size_t k;
    size_t n;
    float y0 = buf[0];
    float ym = buf[2U * CPOINTS];
    const float scale = 2.0f / (float)WNR_FRAME;

    buf[0] = 0.5f * (y0 + ym);
    buf[1] = 0.5f * (y0 - ym);
    buf[CPOINTS + 1U] = -buf[CPOINTS + 1U];
    for (k = 1U; k < CPOINTS / 2U; k++) {
        size_t kk = CPOINTS - k;
        float ar = buf[2U * k];
        float ai = buf[2U * k + 1U];
        float cr = buf[2U * kk];
        float ci = -buf[2U * kk + 1U];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai + ci);
        float dr = ar - cr;
        float di = ai - ci;
        float wr = wnr_split_tw[2U * k];
        float wi = wnr_split_tw[2U * k + 1U];
        float or_ = 0.5f * (dr * wr + di * wi);
        float oi = 0.5f * (di * wr - dr * wi);
        buf[2U * k] = er - oi;
        buf[2U * k + 1U] = ei + or_;
        buf[2U * kk] = er + oi;
        buf[2U * kk + 1U] = or_ - ei;
    }
    cfft(buf, 1);
    for (n = 0U; n < WNR_FRAME; n++) {
        buf[n] *= scale;
    }
}
