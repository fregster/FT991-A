#include "wnr_fft.h"

#include "wnr_tables.h"

#include <stdint.h>

#define TW_POINTS  512U /* the table holds exp(-2 pi i q / 512) */
#define TW_QUARTER 128U /* for q = 0 .. 128 */

#define SIGN_BIT 0x80000000U /* a float's sign: XOR negates exactly */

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

/*
 * The bit-reversal permutation of `points` complex values (WS10 D10.9 FFT): for i <
 * points, in this order, j = reverse32(i) >> sh, and if i < j, z[i] and z[j] swap. sh is
 * 32 - log2(points), points at most 256. Each pair is visited once (at its smaller index)
 * and pairs are disjoint, so the order of the swaps is free. On the DSP it is a
 * hand-scheduled SPLOOP (ii = 2, one index every 2 cycles) with BITR; the host reverses
 * the low 8 bits, which is the same for i < 256. tests/golden/test_wnr_cycles.py proves the
 * kernel on symbolic data for both sizes.
 */
#ifdef __TMS320C6X__
void wnr_bitrev(float *z, size_t points, unsigned sh);

/* Arguments: A4 z, B4 points, A6 sh; also uses A16-A21, B0, B16-B24 and ILC. Per index i
 * (cycle: operation): 0 BITR (.M1) of a counter, 2 SHRU j (.S1), 4 LDDW z[j] (.D1T1) and
 * z[i] (.D2T2), 5 BITR (.M2) of a second counter, 7 SHRU j (.S2), 8 B0 = i < j (.L2),
 * 9 STDW both, under B0, each to the other's place. Every counter is read in the cycle
 * of its own increment, so it reads i. Every value is read within 2 cycles of landing,
 * each unit and T path is used at most once per cycle modulo 2, and nothing crosses. */
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_bitrev\n"
    "wnr_bitrev:\n"
    "\tmvc .s2 b4,ilc\n"
    "\t|| zero .l1 a16\n"
    "\t|| zero .s1 a19\n"
    "\t|| mv .l2x a4,b20\n"
    "\t|| mv .d2x a4,b24\n"
    "\tmv .l2x a6,b19\n"
    "\t|| zero .s2 b16\n"
    "\t|| zero .d2 b21\n"
    "\tnop 2\n"
    "\tsploop 2\n"
    "\tbitr .m1 a16,a17\n"
    "\t|| add .l1 1,a16,a16\n"
    "\tnop 1\n"
    "\tshru .s1 a17,a6,a18\n"
    "\tnop 1\n"
    "\tlddw .d1t1 *+a4[a18],a21:a20\n"
    "\t|| lddw .d2t2 *b24++[1],b23:b22\n"
    "\tbitr .m2 b16,b17\n"
    "\t|| add .l2 1,b16,b16\n"
    "\tnop 1\n"
    "\tshru .s2 b17,b19,b18\n"
    "\tcmpltu .l2 b21,b18,b0\n"
    "\t|| add .s2 1,b21,b21\n"
    "\tspkernel 4,0\n"
    "\t|| [b0] stdw .d1t1 a21:a20,*+a4[a19]\n"
    "\t|| [b0] stdw .d2t2 b23:b22,*+b20[b18]\n"
    "\t|| add .l1 1,a19,a19\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
/* Bit-reverse the low 8 bits of i (shifts and masks only: no table, no multiply). */
static size_t reverse8(size_t i)
{
    size_t r = ((i & 0xF0U) >> 4U) | ((i & 0x0FU) << 4U);
    r = ((r & 0xCCU) >> 2U) | ((r & 0x33U) << 2U);
    return ((r & 0xAAU) >> 1U) | ((r & 0x55U) << 1U);
}

static void wnr_bitrev(float *z, size_t points, unsigned sh)
{
    size_t i;
    for (i = 0U; i < points; i++) {
        size_t j = reverse8(i) >> (sh - 24U);
        if (i < j) {
            float re = z[2U * i];
            float im = z[2U * i + 1U];
            z[2U * i] = z[2U * j];
            z[2U * i + 1U] = z[2U * j + 1U];
            z[2U * j] = re;
            z[2U * j + 1U] = im;
        }
    }
}
#endif

/* In-place radix-2 decimation-in-time FFT of `points` (at most 256) interleaved complex
 * values. conj_tw = 1 uses conjugated twiddles (an unscaled inverse transform). The float
 * operations and their order are those of every earlier version (tests/wnr_fft_ref.c). */
static void cfft(float *z, size_t points, int conj_tw)
{
    const uint32_t mask = conj_tw != 0 ? SIGN_BIT : 0U;
    size_t len;
    size_t stride = TW_POINTS / 2U; /* q step for k = 1 at len = 2 */
    unsigned shift = 0U;            /* 256 >> shift == points */

    while ((256U >> shift) > points) {
        shift++;
    }
    wnr_bitrev(z, points, 24U + shift);
    for (len = 2U; len <= points; len <<= 1U, stride >>= 1U) {
        stage(z, points, len, stride, mask);
    }
}

/* TW_POINTS / frame for frame 256 or 512, without a division. */
static size_t table_step(size_t frame)
{
    return frame == TW_POINTS ? 1U : 2U;
}

/*
 * The split step of the real transform (WS10 D10.9 FFT): for n < count, with a = lo + 2n,
 * c = hi - 2n and w = tw + 2 n tstep, in this order,
 *     er = 0.5 (ar + cr);  ei = 0.5 (ai - ci);  or = 0.5 (ai + ci);  oi = -0.5 (ar - cr);
 *     tr = wr or - wi oi;  ti = wr oi + wi or;
 *     a = (er + tr, ei + ti);  c = (er - tr, -(ei - ti)).
 * The a and c of different n are disjoint, so their order is free. count is at least 1.
 * On the DSP it is a hand-scheduled SPLOOP (ii = 4, one n every 4 cycles) with these
 * operations; tests/golden/test_wnr_cycles.py proves it (translation validation in
 * tests/c674x_emu.py). lo, hi and tw are 8-byte aligned (LDDW/STDW).
 */
#ifdef __TMS320C6X__
void wnr_rpost(float *lo, float *hi, size_t count, const float *tw, size_t tstep);

/* Arguments: A4 lo, B4 hi, A6 count, B6 tw, A8 tstep (in complex values). Uses only
 * caller-saved registers and ILC. a and c are loaded twice, the second time for er and
 * ei, so that no value has to live longer than 4 cycles. The schedule (cycle, unit, cross
 * path) comes from a constraint search over the rules tests/c674x_emu.py checks: each
 * unit, T path and cross path once per cycle modulo 4; every value read within 4 cycles
 * of landing, and never over a cross path in its landing cycle (SPRUFE8B 7.16). The search
 * missed one rule, SPRUFE8B 3.8.12: no single-cycle instruction on a unit 3 cycles (mod 4)
 * after a 4-cycle one there. The negation of ei - ti was an XOR on .L2 at that distance from
 * the ADDSP .L2X, so it now runs on .D2 one cycle after ei - ti lands, and the c store moves
 * to .D1 (pointer A2) to free .D2 in that cycle (WS10 DF Wiener dropouts). */
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_rpost\n"
    "wnr_rpost:\n"
    "\tmvc .s2x a6,ilc\n"
    "\t|| mv .l1x b4,a30\n"
    "\t|| zero .l2 b5\n"
    "\tmvkh .s2 0x3f000000,b5\n"
    "\t|| mv .s1x b6,a31\n"
    "\t|| zero .l2 b9\n"
    "\t|| mv .d2x a4,b0\n"
    "\t|| mv .d1 a30,a2\n"
    "\tmvkh .s2 0x80000000,b9\n"
    "\t|| mv .l2x a4,b1\n"
    "\txor .l2 b5,b9,b7\n"
    "\tsploop 4\n"
    "\tlddw .d1t1 *a4++[1],a17:a16\n"
    "\tlddw .d1t1 *a30--[1],a19:a18\n"
    "\tnop 4\n"
    "\taddsp .l1 a17,a19,a23\n"
    "\t|| subsp .s1 a16,a18,a22\n"
    "\tlddw .d2t2 *b4--[1],b19:b18\n"
    "\tlddw .d2t2 *b0++[1],b17:b16\n"
    "\tnop 2\n"
    "\tmpysp .m2x b7,a22,b20\n"
    "\t|| lddw .d1t1 *a31++[a8],a21:a20\n"
    "\tmpysp .m2x b5,a23,b21\n"
    "\tnop 2\n"
    "\taddsp .l2 b16,b18,b23\n"
    "\t|| subsp .s2 b17,b19,b22\n"
    "\tmpysp .m1x a20,b20,a24\n"
    "\tmpysp .m1x a21,b21,a25\n"
    "\tmpysp .m1x a21,b20,a26\n"
    "\tmpysp .m1x a20,b21,a27\n"
    "\tnop 1\n"
    "\tmpysp .m2 b5,b22,b24\n"
    "\t|| addsp .l1 a24,a25,a28\n"
    "\tmpysp .m2 b5,b23,b25\n"
    "\tsubsp .s1 a27,a26,a29\n"
    "\tnop 2\n"
    "\taddsp .s2x b24,a28,b27\n"
    "\t|| subsp .l2x b24,a28,b30\n"
    "\tnop 2\n"
    "\taddsp .l2x b25,a29,b26\n"
    "\t|| subsp .s2x b25,a29,b28\n"
    "\txor .d2 b9,b30,b29\n"
    "\tnop 2\n"
    "\tstdw .d2t2 b27:b26,*b1++[1]\n"
    "\tspkernel 7,3\n"
    "\t|| stdw .d1t2 b29:b28,*a2--[1]\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
static void wnr_rpost(float *a, float *c, size_t count, const float *w, size_t tstep)
{
    size_t n;
    for (n = 0U; n < count; n++, a += 2, c -= 2, w += 2U * tstep) {
        float ar = a[0];
        float ai = a[1];
        float cr = c[0];
        float ci = c[1];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai - ci);
        float or_ = 0.5f * (ai + ci);
        float oi = -0.5f * (ar - cr);
        float tr = w[0] * or_ - w[1] * oi;
        float ti = w[0] * oi + w[1] * or_;
        a[0] = er + tr;
        a[1] = ei + ti;
        c[0] = er - tr;
        c[1] = -(ei - ti);
    }
}
#endif

/*
 * The merge step of the inverse real transform (WS10 D10.9 FFT): for n < count, with a,
 * c and w as in wnr_rpost, in this order,
 *     ci' = -ci;  er = 0.5 (ar + cr);  ei = 0.5 (ai + ci');  dr = ar - cr;  di = ai - ci';
 *     or = 0.5 (dr wr + di wi);  oi = 0.5 (di wr - dr wi);
 *     a = (er - oi, ei + or);  c = (er + oi, or - ei).
 * On the DSP it is a hand-scheduled SPLOOP (ii = 4), found and proved as wnr_rpost is.
 */
#ifdef __TMS320C6X__
void wnr_ipre(float *lo, float *hi, size_t count, const float *tw, size_t tstep);

/* Arguments and registers as for wnr_rpost; a and c are loaded twice for the same reason. */
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_ipre\n"
    "wnr_ipre:\n"
    "\tmvc .s2x a6,ilc\n"
    "\t|| mv .l1x b4,a27\n"
    "\t|| mv .s1x b4,a29\n"
    "\t|| zero .l2 b7\n"
    "\t|| zero .d1 a26\n"
    "\tmvkh .s2 0x80000000,b7\n"
    "\t|| mvkh .s1 0x3f000000,a26\n"
    "\t|| mv .l2x a4,b8\n"
    "\t|| mv .d2x a4,b9\n"
    "\t|| mv .l1x b6,a28\n"
    "\tnop 2\n"
    "\tsploop 4\n"
    "\tlddw .d2t1 *b8++[1],a17:a16\n"
    "\t|| lddw .d1t2 *a27--[1],b17:b16\n"
    "\tnop 4\n"
    "\txor .d2 b7,b17,b24\n"
    "\t|| lddw .d1t2 *a28++[a8],b19:b18\n"
    "\tlddw .d2t2 *b9++[1],b21:b20\n"
    "\t|| subsp .l2x a17,b24,b25\n"
    "\tlddw .d2t2 *b4--[1],b23:b22\n"
    "\t|| subsp .s2x a16,b16,b26\n"
    "\tnop 2\n"
    "\tmpysp .m2 b25,b18,b27\n"
    "\tmpysp .m2 b26,b19,b28\n"
    /* ai - ci, not ai + (-ci) with an XOR on .L2: that XOR wrote the register file in the
     * same cycle as an earlier iteration's ADDSP .L2 issued 3 cycles before it (SPRUFE8B
     * 3.8.12: undefined results). IEEE 754 defines x - y as x + (-y): same bits. */
    "\tmpysp .m2 b25,b19,b30\n"
    "\tsubsp .s2 b21,b23,b0\n"
    "\t|| mpysp .m2 b26,b18,b31\n"
    "\taddsp .s2 b20,b22,b1\n"
    "\tsubsp .l2 b27,b28,b2\n"
    "\tnop 1\n"
    "\taddsp .l2 b31,b30,b5\n"
    "\tnop 1\n"
    "\tmpysp .m1x a26,b0,a18\n"
    "\tmpysp .m1x a26,b1,a19\n"
    "\tmpysp .m1x a26,b2,a20\n"
    "\tmpysp .m1x a26,b5,a21\n"
    "\tnop 2\n"
    "\tsubsp .l1 a19,a20,a22\n"
    "\t|| addsp .s1 a19,a20,a24\n"
    "\taddsp .s1 a18,a21,a23\n"
    "\t|| subsp .l1 a21,a18,a25\n"
    "\tnop 1\n"
    /* nop 1 + nop 2, not nop 3: same cycles, same size as before the XOR went */
    "\tnop 2\n"
    "\tstdw .d1t1 a23:a22,*a4++[1]\n"
    "\tspkernel 7,0\n"
    "\t|| stdw .d1t1 a25:a24,*a29--[1]\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
static void wnr_ipre(float *a, float *c, size_t count, const float *w, size_t tstep)
{
    size_t n;
    for (n = 0U; n < count; n++, a += 2, c -= 2, w += 2U * tstep) {
        float ar = a[0];
        float ai = a[1];
        float cr = c[0];
        float ci = -c[1];
        float er = 0.5f * (ar + cr);
        float ei = 0.5f * (ai + ci);
        float dr = ar - cr;
        float di = ai - ci;
        float or_ = 0.5f * (dr * w[0] + di * w[1]);
        float oi = 0.5f * (di * w[0] - dr * w[1]);
        a[0] = er - oi;
        a[1] = ei + or_;
        c[0] = er + oi;
        c[1] = or_ - ei;
    }
}
#endif

/* -0.0, then the inverse transform's scale 2 / frame for frame 512 and 256: exact,
 * folded at compile time, with no runtime division whose rounding on the DSP TI does not
 * specify (WS10 D10.9 (a2)). Indexed by table_step(frame). */
static const float irfft_scale[3] = {-0.0f, 2.0f / (float)TW_POINTS, 4.0f / (float)TW_POINTS};

#ifdef __TMS320C6X__
/* The windowed multiply-add of wnr.c (WS10 D10.9 (e)): dst[n] = src[n] * tab[n * tstep] +
 * add[n * astep] for n < count, a proved SPLOOP. */
void wnr_wmac(const float *add, float *dst, size_t astep, const float *src, const float *tab,
              ptrdiff_t tstep, size_t count);
#endif

/* buf[n] = buf[n] * s[0] + -0.0 for n < frame, which is buf[n] * s[0] bit for bit. On the
 * DSP it is wnr_wmac with a constant add and table; the host loop is the same definition
 * (the host wnr_wmac is private to wnr.c, and the frozen reference kernel has none). */
static void scale_frame(float *buf, const float *s, size_t frame)
{
#ifdef __TMS320C6X__
    wnr_wmac(irfft_scale, buf, 0U, buf, s, 0, frame);
#else
    size_t n;
    for (n = 0U; n < frame; n++) {
        buf[n] = buf[n] * s[0] + irfft_scale[0];
    }
#endif
}

void wnr_rfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = table_step(frame);
    float z0r;
    float z0i;

    cfft(buf, points, 0);
    z0r = buf[0];
    z0i = buf[1];
    /* Bin M/2 of the real transform is the conjugate of bin M/2 of the complex one. */
    buf[points + 1U] = -buf[points + 1U];
    wnr_rpost(&buf[2], &buf[2U * points - 2U], points / 2U - 1U, &wnr_tw512[2U * scale], scale);
    buf[0] = z0r + z0i;
    buf[1] = 0.0f;
    buf[2U * points] = z0r - z0i;
    buf[2U * points + 1U] = 0.0f;
}

void wnr_irfft(float *buf, size_t frame)
{
    const size_t points = frame / 2U;
    const size_t scale = table_step(frame);
    float y0 = buf[0];
    float ym = buf[2U * points];

    buf[0] = 0.5f * (y0 + ym);
    buf[1] = 0.5f * (y0 - ym);
    buf[points + 1U] = -buf[points + 1U];
    wnr_ipre(&buf[2], &buf[2U * points - 2U], points / 2U - 1U, &wnr_tw512[2U * scale], scale);
    cfft(buf, points, 1);
    scale_frame(buf, &irfft_scale[scale], frame);
}
