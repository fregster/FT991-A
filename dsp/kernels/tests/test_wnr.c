/*
 * Host unit tests for the Wiener NR kernel (WS5 D5.4, modes D5.4b, split state #95).
 * Self-contained: no framework.
 * Equivalence with the Python model is tested from lab/tests/test_lab_wnr_c.py.
 * Bit-identity with the kernel before the #95 split is tested here against the frozen
 * copy in tests/wnr_ref.c, and from the lab on its test signals.
 * The C674x division model (tests/c674x_div.c, WS10 D10.9 (a)) is unit-tested here; the
 * kernel built with it is compared with the model from lab/tests/test_lab_wnr_target.py.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "c674x_div.h"
#include "wnr.h"
#include "wnr_fft.h"
#include "wnr_fft_ref.h"
#include "wnr_ref.h"

static int failures;

static void check(int ok, int line, const char *what)
{
    if (ok == 0) {
        (void)fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, line, what);
        failures++;
    }
}

#define CHECK(cond) check((cond) ? 1 : 0, __LINE__, #cond)

/* Value equality of two float arrays (bit patterns are not compared: -0.0 == 0.0). */
static int same(const float *a, const float *b, size_t count)
{
    size_t n;
    for (n = 0U; n < count; n++) {
        if (a[n] != b[n]) {
            return 0;
        }
    }
    return 1;
}

/* Bit-pattern equality of two float arrays (-0.0 differs from 0.0, NaNs are compared by
 * payload). */
static int same_bits(const float *a, const float *b, size_t count)
{
    size_t n;
    for (n = 0U; n < count; n++) {
        uint32_t x;
        uint32_t y;
        (void)memcpy(&x, &a[n], sizeof x);
        (void)memcpy(&y, &b[n], sizeof y);
        if (x != y) {
            return 0;
        }
    }
    return 1;
}

static unsigned rng_state = 12345U;

/* Uniform in [-1, 1): a fixed LCG, so every run sees the same numbers. */
static float uniform(void)
{
    rng_state = rng_state * 1664525U + 1013904223U;
    return (float)(rng_state >> 8U) / 8388608.0f - 1.0f;
}

#define MODES ((size_t)WNR_MODES)

static const int all_modes[WNR_MODES] = {WNR_MODE_512, WNR_MODE_256};
/* The same modes in the pre-#95 kernel's numbering. */
static const int ref_modes[WNR_MODES] = {WNR_REF_MODE_512, WNR_REF_MODE_256};

static void test_layout(void)
{
    static wnr_state st;
    static wnr_buffers buf;
    size_t m;
    for (m = 0U; m < MODES; m++) {
        int mode = all_modes[m];
        CHECK(wnr_init(&st, &buf, mode) == 0);
        CHECK(st.mode == mode && st.frame_len == wnr_mode_frame(mode) && st.buf == &buf);
        CHECK(wnr_latency(&st) == wnr_mode_queue(mode) + wnr_mode_frame(mode) / 2U);
        CHECK(wnr_mode_queue(mode) + WNR_BLOCK <= WNR_QUEUE_CAP);
    }
    CHECK(wnr_latency(&st) == 240U); /* WNR_MODE_256 */
    /* The ring is exactly big enough for the largest mode (240 pre-filled + one block). */
    CHECK(wnr_mode_queue(WNR_MODE_512) + WNR_BLOCK == WNR_QUEUE_CAP);
}

static void test_bad_modes(void)
{
    static wnr_state st;
    static wnr_buffers buf;
    CHECK(wnr_mode_frame(WNR_MODES) == 0U && wnr_mode_frame(-1) == 0U);
    CHECK(wnr_mode_queue(WNR_MODES) == 0U && wnr_mode_queue(-1) == 0U);
    CHECK(WNR_MODE_DEFAULT == WNR_MODE_512); /* maintainer decision, 2026-12-02 */
    CHECK(wnr_init(&st, &buf, WNR_MODES) == -1 && st.mode == WNR_MODE_DEFAULT); /* falls back */
    CHECK(wnr_set_mode(&st, -1) == -1 && st.pending_mode == -1);
    CHECK(wnr_set_mode(&st, WNR_MODE_256) == 0 && st.pending_mode == WNR_MODE_256);
    CHECK(wnr_set_mode(&st, WNR_MODE_512) == 0 && st.pending_mode == -1); /* cancels */
    CHECK(wnr_state_size() == sizeof(wnr_state));
    CHECK(wnr_buffers_size() == sizeof(wnr_buffers));
    /* The #95 budgets (also a compile-time check in src/wnr.c). */
    CHECK(wnr_state_size() <= WNR_STATE_BUDGET && wnr_buffers_size() <= WNR_BUFFERS_BUDGET);
}

/* The real FFT against a direct DFT in double precision, and the round trip. */
static void check_fft(size_t frame)
{
    static float x[WNR_FRAME_MAX];
    static float buf[WNR_FRAME_MAX + 2];
    size_t n;
    size_t k;
    double worst = 0.0;
    double scale = 0.0;

    for (n = 0U; n < frame; n++) {
        x[n] = uniform();
        buf[n] = x[n];
    }
    wnr_rfft(buf, frame);
    for (k = 0U; k <= frame / 2U; k++) {
        double re = 0.0;
        double im = 0.0;
        for (n = 0U; n < frame; n++) {
            double angle = -2.0 * 3.14159265358979323846 * (double)(k * n % frame) / (double)frame;
            re += (double)x[n] * cos(angle);
            im += (double)x[n] * sin(angle);
        }
        worst = fmax(worst, fabs(re - (double)buf[2U * k]));
        worst = fmax(worst, fabs(im - (double)buf[2U * k + 1U]));
        scale = fmax(scale, hypot(re, im));
    }
    CHECK(worst < 1e-5 * scale);

    wnr_irfft(buf, frame);
    worst = 0.0;
    for (n = 0U; n < frame; n++) {
        worst = fmax(worst, fabs((double)buf[n] - (double)x[n]));
    }
    CHECK(worst < 1e-5);
}

static void test_fft(void)
{
    check_fft(256U);
    check_fft(512U);
}

static void test_bypass_and_bad_levels(void)
{
    static wnr_state st;
    static wnr_buffers buf;
    float in[WNR_BLOCK];
    float out[WNR_BLOCK];
    size_t n;

    (void)wnr_init(&st, &buf, WNR_MODE_512);
    for (n = 0U; n < WNR_BLOCK; n++) {
        in[n] = uniform();
    }
    CHECK(wnr_process(&st, in, out, 0) == 0);
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(wnr_process(&st, in, out, 16) == -1);
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(wnr_process(&st, in, in, -1) == -1); /* in place */
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(st.fill == 0U && st.q_head == 0U); /* state untouched */

    /* A change requested while bypassed is applied at once, with a fade-in. */
    CHECK(wnr_set_mode(&st, WNR_MODE_256) == 0);
    CHECK(wnr_process(&st, in, out, 16) == -1 && st.mode == WNR_MODE_512);
    CHECK(wnr_process(&st, in, out, 0) == 0 && same(in, out, WNR_BLOCK));
    CHECK(st.mode == WNR_MODE_256 && st.pending_mode == -1 && st.since_reset == 0U);
}

#define BLOCKS  ((size_t)400)
#define SAMPLES (BLOCKS * WNR_BLOCK)

/* Silence, then noise with a strong steady tone: exercises the noise initialisation,
 * the all-zero noise floor, the presence cap and every gain clamp. */
static void make_input(float *x)
{
    size_t t;
    for (t = 0U; t < SAMPLES; t++) {
        float tone = 0.5f * sinf(0.5f * (float)t);
        x[t] = t < (size_t)40 * WNR_BLOCK ? 0.0f : 0.01f * uniform() + tone;
    }
}

/* Process blocks [first, last) of x into y. A mode change is requested before block
 * `switch_at` (none if it is out of range). */
static void run(wnr_state *st, const float *x, float *y, size_t first, size_t last,
                size_t switch_at, int new_mode)
{
    size_t b;
    for (b = first; b < last; b++) {
        if (b == switch_at) {
            CHECK(wnr_set_mode(st, new_mode) == 0);
        }
        CHECK(wnr_process(st, &x[b * WNR_BLOCK], &y[b * WNR_BLOCK], 15) == 0);
        CHECK(st->q_count <= st->queue_len); /* the ring never overflows */
    }
}

static void test_streaming(void)
{
    static float x[SAMPLES];
    static float out_a[SAMPLES];
    static float out_b[SAMPLES];
    static wnr_state a;
    static wnr_state b;
    static wnr_buffers a_buf;
    static wnr_buffers b_buf;
    size_t m;
    size_t n;

    make_input(x);
    for (m = 0U; m < MODES; m++) {
        float peak = 0.0f;
        (void)wnr_init(&a, &a_buf, all_modes[m]);
        run(&a, x, out_a, 0U, BLOCKS, BLOCKS, 0);
        (void)wnr_init(&b, &b_buf, all_modes[m]);
        (void)memcpy(out_b, x, sizeof x);
        run(&b, out_b, out_b, 0U, BLOCKS, BLOCKS, 0); /* in place */
        CHECK(same(out_a, out_b, SAMPLES));           /* deterministic, in place or not */
        for (n = 0U; n < SAMPLES; n++) {
            CHECK(isfinite(out_a[n]));
            peak = fmaxf(peak, fabsf(out_a[n]));
        }
        CHECK(peak > 0.1f && peak < 1.2f);
        for (n = 0U; n < wnr_latency(&a); n++) {
            CHECK(out_a[n] == 0.0f); /* nothing before the latency */
        }
    }
}

static float max_step(const float *y, size_t from, size_t to)
{
    float worst = 0.0f;
    size_t n;
    for (n = from + 1U; n < to; n++) {
        worst = fmaxf(worst, fabsf(y[n] - y[n - 1U]));
    }
    return worst;
}

static float max_abs(const float *y, size_t from, size_t to)
{
    float worst = 0.0f;
    size_t n;
    for (n = from; n < to; n++) {
        worst = fmaxf(worst, fabsf(y[n]));
    }
    return worst;
}

/* The documented fade-in after a restart (include/wnr.h). */
static float fade_in(size_t since, unsigned latency)
{
    if (since < latency) {
        return 0.0f;
    }
    if (since - latency >= WNR_RAMP) {
        return 1.0f;
    }
    return (float)(since - latency + 1U) / (float)(WNR_RAMP + 1);
}

/*
 * Switch from `from` to `to` before block `at`, mid-stream. Afterwards the output must be
 * exactly a fresh `to` kernel started on the next block, times the fade-in; and no
 * sample-to-sample step anywhere may exceed the larger of the two kernels' own steady
 * steps plus peak / (WNR_RAMP + 1), the most a linear fade can add.
 */
static void check_switch(int from, int to, size_t at, const float *x)
{
    static float y[SAMPLES];
    static float fresh[SAMPLES];
    static float again[SAMPLES];
    static wnr_state st;
    static wnr_state ref;
    static wnr_buffers st_buf;
    static wnr_buffers ref_buf;
    const size_t start = (at + 1U) * WNR_BLOCK; /* first sample of the new mode */
    size_t n;
    float steady;
    float peak;
    float bound;

    (void)wnr_init(&st, &st_buf, from);
    run(&st, x, y, 0U, BLOCKS, at, to);
    CHECK(st.mode == to);
    (void)wnr_init(&ref, &ref_buf, to);
    (void)memset(fresh, 0, sizeof fresh);
    run(&ref, x, fresh, at + 1U, BLOCKS, BLOCKS, 0);
    for (n = start; n < SAMPLES; n++) {
        CHECK(y[n] == fresh[n] * fade_in(n - start, wnr_latency(&ref)));
    }
    for (n = 0U; n < SAMPLES; n++) {
        CHECK(isfinite(y[n]));
    }
    steady =
        fmaxf(max_step(y, (size_t)60 * WNR_BLOCK, at * WNR_BLOCK), max_step(fresh, start, SAMPLES));
    peak = fmaxf(max_abs(y, 0U, SAMPLES), max_abs(fresh, start, SAMPLES));
    bound = steady + peak / (float)(WNR_RAMP + 1) + 1e-6f;
    CHECK(max_step(y, at * WNR_BLOCK - 1U, SAMPLES) <= bound);

    (void)wnr_init(&st, &st_buf, from); /* deterministic */
    run(&st, x, again, 0U, BLOCKS, at, to);
    CHECK(same(y, again, SAMPLES));
}

static void test_switching(void)
{
    static float x[SAMPLES];
    static wnr_state st;
    static wnr_buffers buf;
    size_t i;
    size_t j;

    make_input(x);
    for (i = 0U; i < MODES; i++) {
        for (j = 0U; j < MODES; j++) {
            if (i != j) {
                check_switch(all_modes[i], all_modes[j], 150U + 7U * (3U * i + j), x);
            }
        }
    }
    /* A switch at the end of a block that completes a 512-point frame (160 blocks are
     * 30 hops). */
    check_switch(WNR_MODE_512, WNR_MODE_256, 159U, x);
    /* Re-requesting the current mode cancels a pending change. */
    (void)wnr_init(&st, &buf, WNR_MODE_512);
    CHECK(wnr_set_mode(&st, WNR_MODE_256) == 0 && wnr_set_mode(&st, WNR_MODE_512) == 0);
    CHECK(wnr_process(&st, x, x, 1) == 0 && st.mode == WNR_MODE_512);
}

/*
 * Bit-identity with the pre-#95 kernel (tests/wnr_ref.c): the same calls on both, on
 * several signals, every remaining mode, fixed and changing levels, bypass and invalid
 * levels, and mode changes; every output sample and return value must match bit for bit.
 */
#define SIGNALS ((size_t)6)

/* Signal `which` (0..SIGNALS-1) into x. */
static void make_signal(size_t which, float *x)
{
    size_t t;
    float pink = 0.0f;
    rng_state = 777U + (unsigned)which;
    for (t = 0U; t < SAMPLES; t++) {
        float u = uniform();
        float v;
        float ft = (float)t;
        switch (which) {
        case 0U: /* silence, then noise and a strong tone */
            v = t < (size_t)40 * WNR_BLOCK ? 0.0f : 0.01f * u + 0.5f * sinf(0.5f * ft);
            break;
        case 1U: /* white noise at full scale */
            v = u;
            break;
        case 2U: /* low-passed ("pink-ish") noise */
            pink = 0.95f * pink + 0.05f * u;
            v = 4.0f * pink;
            break;
        case 3U: /* voice-like: three harmonics, syllable envelope, in noise */
            v = 0.02f * u +
                (sinf(0.004f * ft) > 0.0f ? 0.3f : 0.0f) *
                    (sinf(0.11f * ft) + 0.5f * sinf(0.22f * ft) + 0.25f * sinf(0.33f * ft));
            break;
        case 4U: /* impulsive: sparse full-scale clicks on quiet noise */
            v = 0.001f * u + (t % 997U == 0U ? 1.0f : 0.0f);
            break;
        default: /* very quiet noise (about -120 dBFS) */
            v = 1e-6f * u;
            break;
        }
        x[t] = v;
    }
}

/* Level for block b in schedule `sched`: fixed 15, 1 or 8, or one that changes every
 * block and includes bypass (0) and invalid (16, -1) blocks. */
static int level_for(size_t sched, size_t b)
{
    static const int changing[] = {1, 5, 9, 15, 15, 0, 7, 16, 3, 12, -1, 8, 15, 2};
    switch (sched) {
    case 0U:
        return 15;
    case 1U:
        return 1;
    case 2U:
        return 8;
    default:
        return changing[(b * 7U + b / 5U) % (sizeof changing / sizeof changing[0])];
    }
}

#define SCHEDULES ((size_t)4)

/* Run both kernels from `m` over x; with `switches` != 0 the mode changes every 37
 * blocks (requested while processing, while bypassed, and re-requested to cancel). */
static void compare(size_t m, const float *x, size_t sched, int switches)
{
    static float y_new[SAMPLES];
    static float y_ref[SAMPLES];
    static wnr_state st;
    static wnr_buffers buf;
    static wnr_ref_state ref;
    size_t b;
    size_t cur = m;
    int r_new = wnr_init(&st, &buf, all_modes[m]);
    int r_ref = wnr_ref_init(&ref, ref_modes[m]);
    CHECK(r_new == r_ref && wnr_latency(&st) == wnr_ref_latency(&ref));
    for (b = 0U; b < BLOCKS; b++) {
        int level = level_for(sched, b);
        if (switches != 0 && b % 37U == 36U) {
            cur = (cur + 1U) % MODES;
            CHECK(wnr_set_mode(&st, all_modes[cur]) == wnr_ref_set_mode(&ref, ref_modes[cur]));
            if (b % 74U == 73U) { /* cancel it again */
                cur = (cur + 1U) % MODES;
                CHECK(wnr_set_mode(&st, all_modes[cur]) == wnr_ref_set_mode(&ref, ref_modes[cur]));
            }
        }
        r_new = wnr_process(&st, &x[b * WNR_BLOCK], &y_new[b * WNR_BLOCK], level);
        r_ref = wnr_ref_process(&ref, &x[b * WNR_BLOCK], &y_ref[b * WNR_BLOCK], level);
        CHECK(r_new == r_ref);
        CHECK(wnr_latency(&st) == wnr_ref_latency(&ref));
    }
    CHECK(same_bits(y_new, y_ref, SAMPLES)); /* bit patterns, not just values */
}

static void test_bit_identical_to_the_pre_split_kernel(void)
{
    static float x[SAMPLES];
    size_t which;
    size_t m;
    size_t sched;
    CHECK(wnr_mode_frame(WNR_MODE_512) == wnr_ref_mode_frame(WNR_REF_MODE_512));
    CHECK(wnr_mode_frame(WNR_MODE_256) == wnr_ref_mode_frame(WNR_REF_MODE_256));
    CHECK(wnr_mode_queue(WNR_MODE_512) == wnr_ref_mode_queue(WNR_REF_MODE_512));
    CHECK(wnr_mode_queue(WNR_MODE_256) == wnr_ref_mode_queue(WNR_REF_MODE_256));
    for (which = 0U; which < SIGNALS; which++) {
        make_signal(which, x);
        for (m = 0U; m < MODES; m++) {
            for (sched = 0U; sched < SCHEDULES; sched++) {
                compare(m, x, sched, 0);
            }
            compare(m, x, 0U, 1);
            compare(m, x, SCHEDULES - 1U, 1);
        }
    }
}

/* Distance in floats between two finite floats of the same sign. */
static long ulps_apart(float a, float b)
{
    int32_t x;
    int32_t y;
    (void)memcpy(&x, &a, sizeof x);
    (void)memcpy(&y, &b, sizeof y);
    return labs((long)x - (long)y);
}

/* One seed model on random divisors: the estimate meets SPRUFE8B's RCPSP specification
 * (the exact exponent, mantissa error below 2^-8); returns the worst distance of the
 * modelled quotient from the correctly rounded one, in ulp. */
static long check_seed_model(int seed)
{
    long worst = 0;
    int n;
    CHECK(c674x_div_config(seed, 0) == 0);
    for (n = 0; n < 20000; n++) {
        float b = ldexpf(1.0f + 0.5f * (uniform() + 1.0f), (n % 200) - 100);
        float a = uniform();
        float s = c674x_rcpsp(b);
        int e_exact;
        int e_seed;
        double exact = frexp(1.0 / (double)b, &e_exact);
        double mant = frexp((double)s, &e_seed);
        long d = ulps_apart(wnr_c674x_div(a, b), a / b);
        CHECK(e_seed == e_exact || (seed == C674X_SEED_EXACT && e_seed == e_exact + 1));
        CHECK(e_seed != e_exact || fabs(2.0 * mant - 2.0 * exact) < 1.0 / 256.0);
        CHECK(c674x_rcpsp(-b) == -s);
        worst = d > worst ? d : worst;
    }
    return worst;
}

/* WS10 D10.9 (a): the C674x division model. After the two Newton steps every seed model
 * gives a quotient within 3 ulp of the correctly rounded one (measured: 3). */
static void test_c674x_div(void)
{
    int seed;
    long worst = 0;
    CHECK(c674x_div_config(-1, 0) == -1);
    CHECK(c674x_div_config(C674X_SEEDS, 0) == -1);
    for (seed = 0; seed < C674X_SEEDS; seed++) {
        long w = check_seed_model(seed);
        worst = w > worst ? w : worst;
    }
    CHECK(worst <= 3);
    (void)printf("c674x division model: worst %ld ulp from a / b over %d seed models\n", worst,
                 C674X_SEEDS);
}

/* RCPSP's special cases. */
static void test_c674x_div_edges(void)
{
    (void)c674x_div_config(C674X_SEED_EXACT, 0);
    CHECK(wnr_c674x_div(3.0f, 512.0f) == 3.0f / 512.0f);
    CHECK(isinf(c674x_rcpsp(0.0f)) && c674x_rcpsp(-0.0f) < 0.0f);
    CHECK(isinf(c674x_rcpsp(1e-40f)));
    CHECK(c674x_rcpsp(INFINITY) == 0.0f && c674x_rcpsp(1e38f) == 0.0f);
    CHECK(isnan(c674x_rcpsp(NAN)));
}

/* The extra-ulp margin moves the reciprocal away from (+) or toward (-) zero. */
static void test_c674x_div_ulps(void)
{
    CHECK(c674x_div_config(C674X_SEED_EXACT, 2) == 0);
    CHECK(ulps_apart(wnr_c674x_div(1.0f, 3.0f), 1.0f / 3.0f) == 2);
    CHECK(wnr_c674x_div(1.0f, 3.0f) > 1.0f / 3.0f);
    CHECK(c674x_div_config(C674X_SEED_EXACT, -2) == 0);
    CHECK(wnr_c674x_div(1.0f, 3.0f) < 1.0f / 3.0f);
    CHECK(ulps_apart(wnr_c674x_div(-1.0f, 3.0f), -1.0f / 3.0f) == 2);
    /* A power of two stays exact under every model and margin. */
    CHECK(c674x_div_config(C674X_SEED_MIN, -2) == 0);
    CHECK(wnr_c674x_div(1.0f, 1.0f) == 1.0f && wnr_c674x_div(5.0f, 0.25f) == 20.0f);
    /* ... unless that exception is dropped: MIN then takes 1 / 1 below 1. */
    c674x_div_pow2_exact(0);
    CHECK(c674x_div_config(C674X_SEED_MIN, 0) == 0);
    CHECK(wnr_c674x_div(1.0f, 1.0f) < 1.0f);
    c674x_div_pow2_exact(1);
    (void)c674x_div_config(C674X_SEED_EXACT, 0);
}

/* WS10 D10.9 (c): the restructured FFT is bit-identical to the one before it
 * (tests/wnr_fft_ref.c) on 20,000 random transforms of both sizes and directions, with
 * magnitudes over 16 octaves and signed zeros. */
static void test_fft_bit_identical_to_the_reference(void)
{
    static float x[WNR_FRAME_MAX + 2];
    static float y[WNR_FRAME_MAX + 2];
    long differ = 0;
    unsigned t;
    for (t = 0U; t < 20000U; t++) {
        const size_t frame = (t & 1U) != 0U ? 512U : 256U;
        size_t n;
        for (n = 0U; n < WNR_FRAME_MAX + 2U; n++) {
            x[n] = ldexpf(uniform(), (int)(rng_state % 16U) - 8);
        }
        if (t % 97U == 0U) {
            x[(size_t)t % frame] = -0.0f;
        }
        (void)memcpy(y, x, sizeof x);
        if ((t & 2U) != 0U) {
            wnr_irfft(x, frame);
            wnr_fft_ref_irfft(y, frame);
        } else {
            wnr_rfft(x, frame);
            wnr_fft_ref_rfft(y, frame);
        }
        differ += same_bits(x, y, WNR_FRAME_MAX + 2U) == 0 ? 1 : 0;
    }
    CHECK(differ == 0);
}

int main(void)
{
    test_layout();
    test_bad_modes();
    test_fft();
    test_fft_bit_identical_to_the_reference();
    test_bypass_and_bad_levels();
    test_streaming();
    test_switching();
    test_bit_identical_to_the_pre_split_kernel();
    test_c674x_div();
    test_c674x_div_edges();
    test_c674x_div_ulps();
    if (failures != 0) {
        (void)fprintf(stderr, "%d check(s) failed\n", failures);
        return EXIT_FAILURE;
    }
    (void)printf("wnr tests passed (modes 512, 256; bit-identical to the pre-#95 kernel; "
                 "state %u + buffers %u bytes)\n",
                 wnr_state_size(), wnr_buffers_size());
    return EXIT_SUCCESS;
}
