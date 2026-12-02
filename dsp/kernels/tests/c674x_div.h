/*
 * Host model of a float division as GCC compiles it for the C674x (WS10 D10.9 (a)).
 *
 * GCC's c6x port (-freciprocal-math, always on) expands a / b as
 *     x0 = RCPSP(b); x1 = x0 * (2 - b * x0); x2 = x1 * (2 - b * x1); a * x2
 * with every step a separate single-precision MPYSP or SUBSP, rounded to nearest
 * (config/c6x/c6x.md, "divsf3"; the dnr_v2b listing shows exactly this sequence).
 * TI SPRUFE8B specifies RCPSP only as "the correct exponent, and the mantissa is
 * accurate to the eighth binary position (mantissa error less than 2^-8)": its bits are
 * not specified. So this model takes the estimate from a chosen seed model, each within
 * that specification, and can add k ulp to the refined reciprocal as a further margin.
 *
 * Used by the target-semantics build of the Wiener NR kernel (src/wnr_div.h with
 * WNR_C674X_DIV) through lab/ft991a_lab/wnr_c.py.
 */
#ifndef C674X_DIV_H
#define C674X_DIV_H

/* Models of the RCPSP estimate. Each has the exact result's exponent and a mantissa
 * within 2^-8 of the exact mantissa, as SPRUFE8B promises. For a power of two every
 * model gives the exact reciprocal: SPRUFE8B's example has RCPSP(4.0) = 0.25 (0x3E800000),
 * and the estimate is taken to depend on the mantissa only (it has "the correct
 * exponent"), so every power of two shares that table entry. */
enum {
    C674X_SEED_EXACT = 0, /* the correctly rounded reciprocal */
    C674X_SEED_HIGH = 1,  /* the mantissa 2^-8 - 2^-23 too large (clamped below 2) */
    C674X_SEED_LOW = 2,   /* the mantissa 2^-8 - 2^-23 too small (clamped at 1) */
    C674X_SEED_TRUNC = 3, /* the exact mantissa truncated to 8 fraction bits */
    C674X_SEED_HASH = 4,  /* a pseudo-random error in (-2^-8, 2^-8), fixed per divisor */
    /* Adversarial: of 127 estimates spread over the allowed window (mantissa errors
     * j * 2^-14, |j| <= 63), the one whose refined reciprocal is largest (MAX) or
     * smallest (MIN) in magnitude. The worst a table inside the specification can do. */
    C674X_SEED_MAX = 5,
    C674X_SEED_MIN = 6,
    C674X_SEEDS = 7
};

/* Choose the seed model and the extra ulp added to the refined reciprocal x2 (signed:
 * -3 moves it three floats toward zero) of every divisor that is not a power of two. Returns -1
 * (and changes nothing) for an unknown seed model, 0 otherwise. The default is C674X_SEED_EXACT, 0
 * ulp. */
int c674x_div_config(int seed, int ulp);

/* on = 0 drops the power-of-two exception above: a power of two is then treated like any
 * other divisor (seed model and margin apply). The default is on. */
void c674x_div_pow2_exact(int on);

/* The RCPSP estimate of 1 / b under the current seed model, with RCPSP's special cases:
 * signed infinity for a zero or denormal b, signed zero for an infinite b or one whose
 * reciprocal underflows (|b| > 2^126), and a NaN for a NaN. */
float c674x_rcpsp(float b);

/* a / b as the C674x build computes it. */
float wnr_c674x_div(float a, float b);

#endif /* C674X_DIV_H */
