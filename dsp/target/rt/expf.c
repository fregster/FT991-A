/*
 * expf for our C on the FT-991A DSP. Our own code (ADR 0007: no C library).
 *
 * x = k ln2 + r with |r| <= ln2/2 (ln2 split in two parts, so k ln2 is subtracted
 * without rounding error for every k that matters), e^r from its Taylor series to r^7
 * (truncation error below 6e-9 relative), then scaled by 2^k through the exponent bits.
 * dsp/target/rt/test_rt.c checks it on the host against the host's expf: within 2 ulp
 * over the whole range where the result is a normal float.
 */
#include <math.h>

#define LOG2E    1.44269504f
#define LN2_HI   6.93145752e-1f /* 0x3F317200: low 12 bits zero, so k * LN2_HI is exact */
#define LN2_LO   1.42860677e-6f /* 0x35BFBE8E: ln2 - LN2_HI */
#define X_MAX    88.7228394f    /* above: overflows to infinity */
#define X_MIN    -103.972084f   /* below: underflows to zero */
#define EXP_BIAS 127

typedef union {
    float f;
    unsigned int u;
} bits;

static float pow2(int k) /* 2^k for -126 <= k <= 127 */
{
    bits b;

    b.u = (unsigned int)(k + EXP_BIAS) << 23;
    return b.f;
}

/*
 * RT_EXPF is the function's name: expf on the DSP. A host test build that links this file
 * next to the host C library names it differently (-DRT_EXPF=wnr_rt_expf in
 * lab/ft991a_lab/wnr_c.py), so it never has to redefine a libc name.
 */
#ifndef RT_EXPF
#define RT_EXPF expf
#endif

float RT_EXPF(float x)
{
    float kf;
    float r;
    float p;
    int k;

    if (x != x) {
        return x; /* NaN */
    }
    if (x > X_MAX) {
        return pow2(127) * 2.0f; /* +inf */
    }
    if (x < X_MIN) {
        return 0.0f;
    }
    kf = x * LOG2E;
    k = (int)(kf < 0.0f ? kf - 0.5f : kf + 0.5f);
    r = (x - (float)k * LN2_HI) - (float)k * LN2_LO;
    p = 1.0f + r * (1.0f + r * (1.0f / 2.0f + r * (1.0f / 6.0f + r * (1.0f / 24.0f +
        r * (1.0f / 120.0f + r * (1.0f / 720.0f + r * (1.0f / 5040.0f)))))));
    if (k < -126) {
        return p * pow2(k + 64) * pow2(-64); /* subnormal result */
    }
    if (k > 127) {
        return p * pow2(k - 1) * 2.0f;
    }
    return p * pow2(k);
}
