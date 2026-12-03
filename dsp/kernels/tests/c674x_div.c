/*
 * Host model of the C674x float division (WS10 D10.9 (a)); see c674x_div.h.
 */
#include "c674x_div.h"

#include <float.h>
#include <math.h>
#include <stdint.h>
#include <string.h>

#define GRID  8388608.0 /* 2^23: steps of a float mantissa */
#define STEP8 256.0     /* 2^8 */
#define SPAN  32767     /* HASH errors are -SPAN..SPAN steps of 2^-23 (< 2^-8) */
#define SWEEP 63        /* MAX and MIN try mantissa errors j * 2^-14, |j| <= SWEEP */

static int seed_model = C674X_SEED_EXACT;
static int extra_ulp = 0;
static int pow2_exact = 1;

void c674x_div_pow2_exact(int on)
{
    pow2_exact = on != 0 ? 1 : 0;
}

static uint32_t bits_of(float f)
{
    uint32_t u;
    (void)memcpy(&u, &f, sizeof u);
    return u;
}

/* A power of two, kept exact (when pow2_exact is on). */
static int exempt(float mag)
{
    return pow2_exact != 0 && (bits_of(mag) & 0x7FFFFFU) == 0U;
}

int c674x_div_config(int seed, int ulp)
{
    if (seed < 0 || seed >= C674X_SEEDS) {
        return -1;
    }
    seed_model = seed;
    extra_ulp = ulp;
    return 0;
}

/* A fixed pseudo-random error in -SPAN..SPAN for divisor bits u (a 32-bit mix). */
static int hash_error(uint32_t u)
{
    u ^= u >> 16U;
    u *= 0x7FEB352DU;
    u ^= u >> 15U;
    u *= 0x846CA68BU;
    u ^= u >> 16U;
    return (int)(u % (2U * SPAN + 1U)) - SPAN;
}

/* The estimate's mantissa, in [1, 2) on the 2^-23 grid, for the exact mantissa m. */
static double seed_mantissa(double m, uint32_t u)
{
    const double top = 2.0 - 1.0 / GRID;
    double s;
    switch (seed_model) {
    case C674X_SEED_HIGH:
        s = floor((m + 1.0 / STEP8 - 1.0 / GRID) * GRID) / GRID;
        return s > top ? top : s;
    case C674X_SEED_LOW:
        s = ceil((m - 1.0 / STEP8 + 1.0 / GRID) * GRID) / GRID;
        return s < 1.0 ? 1.0 : s;
    case C674X_SEED_TRUNC:
        return floor(m * STEP8) / STEP8;
    case C674X_SEED_HASH:
        s = floor((m + (double)hash_error(u) / GRID) * GRID + 0.5) / GRID;
        if (s < 1.0) {
            return 1.0;
        }
        return s > top ? top : s;
    default: /* C674X_SEED_EXACT: not reached (handled by the caller) */
        return m;
    }
}

/* The estimate with mantissa m + j * 2^-14 (clamped to [1, 2)) times 2^(e - 1). */
static float swept(double m, int e, int j)
{
    double s = m + (double)j / 16384.0;
    const double top = 2.0 - 1.0 / GRID;
    s = floor(s * GRID + 0.5) / GRID;
    if (s < 1.0) {
        s = 1.0;
    }
    return (float)ldexp(s > top ? top : s, e - 1);
}

/* Two Newton-Raphson steps from estimate x of 1 / b, as GCC's divsf3 expansion. */
static float refine(float b, float x)
{
    const float two = 2.0f;
    x = x * (two - b * x);
    return x * (two - b * x);
}

/* MAX and MIN: the swept estimate whose refined reciprocal is largest or smallest. */
static float adversarial(float b, double m, int e)
{
    float best = swept(m, e, 0);
    float best_x2 = refine(b, best);
    int j;
    for (j = -SWEEP; j <= SWEEP; j++) {
        float x0 = swept(m, e, j);
        float x2 = refine(b, x0);
        if (seed_model == C674X_SEED_MAX ? x2 > best_x2 : x2 < best_x2) {
            best = x0;
            best_x2 = x2;
        }
    }
    return best;
}

float c674x_rcpsp(float b)
{
    const float mag = fabsf(b);
    const float sign = signbit(b) != 0 ? -1.0f : 1.0f;
    double r;
    double m;
    int e;
    if (isnan(b)) {
        return b;
    }
    if (mag < FLT_MIN) {
        return sign * INFINITY; /* zero or denormal (read as zero) */
    }
    if (isinf(b) || mag > 0x1p126f) {
        return sign * 0.0f; /* the reciprocal is zero or underflows */
    }
    r = 1.0 / (double)mag;
    if (seed_model == C674X_SEED_EXACT || exempt(mag) != 0) {
        return sign * (float)r;
    }
    m = 2.0 * frexp(r, &e); /* r = m * 2^(e - 1), 1 <= m < 2 */
    if (seed_model >= C674X_SEED_MAX) {
        return sign * adversarial(mag, m, e);
    }
    return sign * (float)ldexp(seed_mantissa(m, bits_of(mag)), e - 1);
}

float wnr_c674x_div(float a, float b)
{
    float x = refine(b, c674x_rcpsp(b));
    int k;
    if (exempt(fabsf(b)) != 0) {
        return a * x; /* a power of two: exact (c674x_div.h), no margin */
    }
    for (k = 0; k < extra_ulp; k++) {
        x = nextafterf(x, copysignf(INFINITY, x));
    }
    for (k = 0; k > extra_ulp; k--) {
        x = nextafterf(x, 0.0f);
    }
    return a * x;
}
