#include "wnr_fft.h"

#include "wnr_tables.h"

#include <stdint.h>

#define TW_POINTS  512U /* the table holds exp(-2 pi i q / 512) */
#define TW_QUARTER 128U /* for q = 0 .. 128 */

#define SIGN_BIT 0x80000000U /* a float's sign: XOR negates exactly */

/* Bit-reverse the low 8 bits of i (shifts and masks only: no table, no multiply). */
static size_t reverse8(size_t i)
{
    size_t r = ((i & 0xF0U) >> 4U) | ((i & 0x0FU) << 4U);
    r = ((r & 0xCCU) >> 2U) | ((r & 0x33U) << 2U);
    return ((r & 0xAAU) >> 1U) | ((r & 0x55U) << 1U);
}

/*
 * A run of radix-2 butterflies (WS10 D10.9 (d)). Butterfly n takes the complex values at
 * za + n * zstep and zb + n * zstep (steps in complex values) and the twiddle
 *     wr = wr_at[2 n tstep],  wi = ws_at[2 n tstep] ^ mask
 * where ^ mask flips the sign when mask is SIGN_BIT. Then, in this order,
 *     br = zbr * wr - zbi * wi;  bi = zbr * wi + zbi * wr;
 *     zb = (zar - br, zai - bi);  za = (zar + br, zai + bi).
 * count is at least 1. On the DSP the run is a hand-scheduled SPLOOP (ii = 4, one
 * butterfly every 4 cycles) with these operations in this order; tests/golden/
 * test_wnr_cycles.py proves it (translation validation in tests/c674x_emu.py). za and zb
 * are 8-byte aligned (LDDW/STDW); wr_at and ws_at are read with LDW.
 */
#ifdef __TMS320C6X__
void wnr_bfly(float *za, float *zb, size_t count, size_t zstep, const float *wr_at, size_t tstep,
              uint32_t mask, const float *ws_at);

/* Arguments: A4 za, B4 zb, A6 count, B6 zstep, A8 wr_at, B8 tstep, A10 mask, B10 ws_at.
 * Uses only caller-saved registers (A16-A31, B16-B29) and ILC. Per iteration (cycle:
 * operation): 0 LDW ws (B23); 1 LDW zbr (A18), zbi (B18); 2 LDW wr (B22); 5 XOR wi (B19);
 * 7 MPYSP zbr*wi (A21), zbi*wi (B20); 8 MPYSP zbr*wr (A20), zbi*wr (B21); 12 LDDW za
 * (A25:A24); 13 SUBSP br (A22); 14 ADDSP bi (A23); 17 zar+br; 18 zai+bi; 19 zar-br,
 * zai-bi; 22 STDW za; 23 STDW zb. Every value is read within 4 cycles of landing; each
 * unit, the T1 and T2 paths and the 1X cross path are used at most once per cycle modulo
 * 4; and no cross-path read is of a value that landed that cycle (SPRUFE8B 7.16). */
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_bfly\n"
    "wnr_bfly:\n"
    "\tmvc .s2x a6,ilc\n"
    "\t|| mv .l1x b4,a16\n"
    "\t|| add .d2 b4,4,b16\n"
    "\t|| mv .d1 a4,a30\n"
    "\tmv .l2x a8,b27\n"
    "\t|| shl .s1x b6,1,a17\n"
    "\t|| shl .s2 b6,1,b17\n"
    "\t|| mv .d1 a4,a19\n"
    "\t|| mv .d2 b10,b24\n"
    "\tmv .l1x b6,a31\n"
    "\t|| mv .s2 b4,b28\n"
    "\t|| mv .l2 b6,b29\n"
    "\t|| add .d2 b8,b8,b25\n"
    "\tmv .s2x a10,b26\n"
    "\tsploop 4\n"
    "\tldw .d2t2 *b24++[b25],b23\n"
    "\tldw .d1t1 *a16++[a17],a18\n"
    "\t|| ldw .d2t2 *b16++[b17],b18\n"
    "\tldw .d2t2 *b27++[b25],b22\n"
    "\tnop 2\n"
    "\txor .s2 b23,b26,b19\n"
    "\tnop 1\n"
    "\tmpysp .m1x a18,b19,a21\n"
    "\t|| mpysp .m2 b18,b19,b20\n"
    "\tmpysp .m1x a18,b22,a20\n"
    "\t|| mpysp .m2 b18,b22,b21\n"
    "\tnop 3\n"
    "\tlddw .d1t1 *a30++[a31],a25:a24\n"
    "\tsubsp .l1x a20,b20,a22\n"
    "\taddsp .l1x a21,b21,a23\n"
    "\tnop 2\n"
    "\taddsp .s1 a24,a22,a28\n"
    "\taddsp .s1 a25,a23,a29\n"
    "\tsubsp .l1 a24,a22,a26\n"
    "\t|| subsp .s1 a25,a23,a27\n"
    "\tnop 2\n"
    "\tstdw .d1t1 a29:a28,*a19++[a31]\n"
    "\tspkernel 5,0\n"
    "\t|| stdw .d2t1 a27:a26,*b28++[b29]\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
static float flip(float x, uint32_t mask)
{
    return mask != 0U ? -x : x;
}

static void wnr_bfly(float *za, float *zb, size_t count, size_t zstep, const float *wr_at,
                     size_t tstep, uint32_t mask, const float *ws_at)
{
    size_t n;
    for (n = 0U; n < count; n++) {
        float *a = za + 2U * n * zstep;
        float *b = zb + 2U * n * zstep;
        const float wr = wr_at[2U * n * tstep];
        const float wi = flip(ws_at[2U * n * tstep], mask);
        const float zbr = b[0];
        const float zbi = b[1];
        const float zar = a[0];
        const float zai = a[1];
        const float br = zbr * wr - zbi * wi;
        const float bi = zbr * wi + zbi * wr;
        b[0] = zar - br;
        b[1] = zai - bi;
        a[0] = zar + br;
        a[1] = zai + bi;
    }
}
#endif

/* `runs` runs of `count` butterflies each. Run r starts at z + 2 * (r * rstep) and pairs
 * each value with the one 2 * half floats on; butterfly n of it is at n * zstep (complex
 * steps) with twiddle exp(-2 pi i (q + r * qstep + n * tstep) / 512). Every run stays
 * within one quarter turn: directly from the table while q <= 128, else as
 * -i exp(-2 pi i p / 512), p = q - 128, so (re, im) = (x1, -x0) of entry p. Not inlined:
 * stage() calls it three times, and the DSP image has a few hundred bytes to spare. */
__attribute__((noinline)) static void runs(float *z, size_t half, size_t runs_, size_t rstep,
                                           size_t count, size_t zstep, size_t q, size_t qstep,
                                           size_t tstep, uint32_t mask)
{
    size_t r;
    for (r = 0U; r < runs_; r++, z += 2U * rstep, q += qstep) {
        if (q <= TW_QUARTER) { /* (wr, wi) = (x0, x1) of entry q */
            const float *t = &wnr_tw512[2U * q];
            wnr_bfly(z, z + 2U * half, count, zstep, t, tstep, mask, t + 1);
        } else { /* (wr, wi) = (x1, -x0) of entry q - 128 */
            const float *t = &wnr_tw512[2U * (q - TW_QUARTER)];
            wnr_bfly(z, z + 2U * half, count, zstep, t + 1, tstep, mask ^ SIGN_BIT, t);
        }
    }
}

/* One stage of length len = 2 * half over `points` values (stride = 256 / half: twiddle k
 * has q = k * stride). Its butterflies touch disjoint values, so their order is free.
 * With few twiddles (early stages) one run per twiddle covers every group; with few
 * groups (late stages) one run per group covers its direct twiddles (q <= 128) and one
 * its quarter-turn ones. */
static void stage(float *z, size_t points, size_t len, size_t stride, uint32_t mask)
{
    const size_t half = len >> 1U;
    const size_t direct = (len >> 2U) + 1U;
    size_t groups = points;
    size_t i;
    for (i = len; i > 1U; i >>= 1U) {
        groups >>= 1U; /* points / len, without a division */
    }
    if (half <= 2U * groups) {
        runs(z, half, half, 1U, groups, len, 0U, stride, 0U, mask);
    } else { /* here half >= 4, so 1 <= direct < half */
        runs(z, half, groups, len, direct, 1U, 0U, 0U, stride, mask);
        runs(z + 2U * direct, half, groups, len, half - direct, 1U, direct * stride, 0U, stride,
             mask);
    }
}

/* In-place radix-2 decimation-in-time FFT of `points` (at most 256) interleaved complex
 * values. conj_tw = 1 uses conjugated twiddles (an unscaled inverse transform). The float
 * operations and their order are those of every earlier version (tests/wnr_fft_ref.c). */
static void cfft(float *z, size_t points, int conj_tw)
{
    const uint32_t mask = conj_tw != 0 ? SIGN_BIT : 0U;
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
        stage(z, points, len, stride, mask);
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
