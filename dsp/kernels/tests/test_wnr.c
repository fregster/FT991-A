/*
 * Host unit tests for the Wiener NR kernel (WS5 D5.4, modes D5.4b). Self-contained: no
 * framework.
 * Equivalence with the Python model is tested from lab/tests/test_lab_wnr_c.py.
 */
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "wnr.h"
#include "wnr_fft.h"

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

static unsigned rng_state = 12345U;

/* Uniform in [-1, 1): a fixed LCG, so every run sees the same numbers. */
static float uniform(void)
{
    rng_state = rng_state * 1664525U + 1013904223U;
    return (float)(rng_state >> 8U) / 8388608.0f - 1.0f;
}

#define MODES ((size_t)WNR_MODES)

static const int all_modes[WNR_MODES] = {WNR_MODE_512, WNR_MODE_512_SPREAD, WNR_MODE_256};

static void test_layout(void)
{
    static wnr_state st;
    size_t m;
    for (m = 0U; m < MODES; m++) {
        int mode = all_modes[m];
        CHECK(wnr_init(&st, mode) == 0);
        CHECK(st.mode == mode && st.frame_len == wnr_mode_frame(mode));
        CHECK(st.steps_per_block == wnr_mode_steps_per_block(mode));
        CHECK(wnr_latency(&st) == wnr_mode_queue(mode) + wnr_mode_frame(mode) / 2U);
        CHECK(wnr_mode_queue(mode) + WNR_BLOCK <= WNR_QUEUE_CAP);
    }
    CHECK(wnr_latency(&st) == 240U); /* WNR_MODE_256 */
}

static void test_bad_modes(void)
{
    static wnr_state st;
    CHECK(wnr_mode_frame(WNR_MODES) == 0U && wnr_mode_frame(-1) == 0U);
    CHECK(wnr_mode_steps_per_block(WNR_MODES) == 0U && wnr_mode_queue(WNR_MODES) == 0U);
    CHECK(WNR_MODE_DEFAULT == WNR_MODE_512); /* maintainer decision, 2026-12-02 */
    CHECK(wnr_init(&st, WNR_MODES) == -1 && st.mode == WNR_MODE_DEFAULT); /* falls back */
    CHECK(wnr_set_mode(&st, -1) == -1 && st.pending_mode == -1);
    CHECK(wnr_set_mode(&st, WNR_MODE_256) == 0 && st.pending_mode == WNR_MODE_256);
    CHECK(wnr_set_mode(&st, WNR_MODE_512) == 0 && st.pending_mode == -1); /* cancels */
    CHECK(wnr_state_size() == sizeof(wnr_state));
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
    float in[WNR_BLOCK];
    float out[WNR_BLOCK];
    size_t n;

    (void)wnr_init(&st, WNR_MODE_512);
    for (n = 0U; n < WNR_BLOCK; n++) {
        in[n] = uniform();
    }
    CHECK(wnr_process(&st, in, out, 0) == 0);
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(wnr_process(&st, in, out, 16) == -1);
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(wnr_process(&st, in, in, -1) == -1); /* in place */
    CHECK(same(in, out, WNR_BLOCK));
    CHECK(st.fill == 0U && st.step == -1); /* state untouched */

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
    size_t m;
    size_t n;

    make_input(x);
    for (m = 0U; m < MODES; m++) {
        float peak = 0.0f;
        (void)wnr_init(&a, all_modes[m]);
        run(&a, x, out_a, 0U, BLOCKS, BLOCKS, 0);
        (void)wnr_init(&b, all_modes[m]);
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
    const size_t start = (at + 1U) * WNR_BLOCK; /* first sample of the new mode */
    size_t n;
    float steady;
    float peak;
    float bound;

    (void)wnr_init(&st, from);
    run(&st, x, y, 0U, BLOCKS, at, to);
    CHECK(st.mode == to);
    (void)wnr_init(&ref, to);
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

    (void)wnr_init(&st, from); /* deterministic */
    run(&st, x, again, 0U, BLOCKS, at, to);
    CHECK(same(y, again, SAMPLES));
}

static void test_switching(void)
{
    static float x[SAMPLES];
    static wnr_state st;
    float y[WNR_BLOCK];
    size_t i;
    size_t j;
    size_t b;

    make_input(x);
    for (i = 0U; i < MODES; i++) {
        for (j = 0U; j < MODES; j++) {
            if (i != j) {
                check_switch(all_modes[i], all_modes[j], 150U + 7U * (3U * i + j), x);
            }
        }
    }
    /* A change in the spread mode while a frame is half done: after block b a frame has
     * just started (1 of 5 steps run), so at the end of block b + 1 it is still in flight
     * and is dropped. */
    (void)wnr_init(&st, WNR_MODE_512_SPREAD);
    for (b = 0U; b < 100U || st.step != 1; b++) {
        CHECK(wnr_process(&st, &x[b * WNR_BLOCK], y, 15) == 0);
    }
    b--;
    CHECK(b < 120U);
    check_switch(WNR_MODE_512_SPREAD, WNR_MODE_256, b + 1U, x);
    /* Re-requesting the current mode cancels a pending change. */
    (void)wnr_init(&st, WNR_MODE_512);
    CHECK(wnr_set_mode(&st, WNR_MODE_256) == 0 && wnr_set_mode(&st, WNR_MODE_512) == 0);
    CHECK(wnr_process(&st, x, x, 1) == 0 && st.mode == WNR_MODE_512);
}

int main(void)
{
    test_layout();
    test_bad_modes();
    test_fft();
    test_bypass_and_bad_levels();
    test_streaming();
    test_switching();
    if (failures != 0) {
        (void)fprintf(stderr, "%d check(s) failed\n", failures);
        return EXIT_FAILURE;
    }
    (void)printf("wnr tests passed (modes 512, 512 spread, 256; state %u bytes)\n",
                 wnr_state_size());
    return EXIT_SUCCESS;
}
