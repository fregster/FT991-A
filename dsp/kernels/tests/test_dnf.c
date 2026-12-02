/*
 * Host unit tests for the DNF kernel (WS5 D5.5). Self-contained: no framework.
 * Equivalence with the Python model is tested from lab/tests/test_lab_dnf_c.py.
 */
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dnf.h"

#define FS     12000.0
#define BLOCKS ((size_t)750U) /* 3 s */

static int failures;

static void check(int ok, int line, const char *what)
{
    if (ok == 0) {
        (void)fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, line, what);
        failures++;
    }
}

#define CHECK(cond) check((cond) ? 1 : 0, __LINE__, #cond)

/* Value equality of two float arrays. */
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

/* Every member of two states equal (the struct may have padding, so not memcmp). */
static int same_state(const dnf_state *a, const dnf_state *b)
{
    return same(a->weights, b->weights, DNF_TAPS) != 0 && same(a->line, b->line, DNF_LINE) != 0 &&
           a->gain == b->gain && a->mu == b->mu && a->leak == b->leak && a->on == b->on &&
           a->speed == b->speed;
}

static unsigned rng_state = 12345U;

/* Uniform in [-1, 1): a fixed LCG, so every run sees the same numbers. */
static float uniform(void)
{
    rng_state = rng_state * 1664525U + 1013904223U;
    return (float)(rng_state >> 8U) / 8388608.0f - 1.0f;
}

/* `count` samples of a tone of amplitude `amp` at `hz` plus uniform noise of peak `noise`,
 * starting at sample `start`. */
static void make_signal(float *x, size_t start, size_t count, double hz, double amp, float noise)
{
    size_t n;
    for (n = 0U; n < count; n++) {
        double t = (double)(start + n) / FS;
        x[n] = (float)(amp * sin(2.0 * 3.14159265358979323846 * hz * t)) + noise * uniform();
    }
}

/* Amplitude of the `hz` component of x[0..count) (projection; count spans whole cycles). */
static double tone_amp(const float *x, size_t start, size_t count, double hz)
{
    double re = 0.0;
    double im = 0.0;
    size_t n;
    for (n = 0U; n < count; n++) {
        double phase = 2.0 * 3.14159265358979323846 * hz * (double)(start + n) / FS;
        re += (double)x[n] * cos(phase);
        im += (double)x[n] * sin(phase);
    }
    return 2.0 * sqrt(re * re + im * im) / (double)count;
}

static void test_init_and_speed(void)
{
    dnf_state st;
    float mu;
    float leak;
    CHECK(dnf_state_size() == sizeof st);
    dnf_init(&st);
    CHECK(st.on == 0);
    CHECK(st.speed == DNF_SPEED_NORMAL);
    CHECK(st.gain == 0.0f);
    mu = st.mu;
    leak = st.leak;
    CHECK(mu > 2.9e-4f && mu < 3.1e-4f);
    CHECK(leak < 1.0f && leak > 0.9999990f);
    CHECK(dnf_set_speed(&st, DNF_SPEED_SLOW) == 0);
    CHECK(st.speed == DNF_SPEED_SLOW && st.mu < mu && st.leak > leak);
    CHECK(dnf_set_speed(&st, DNF_SPEED_FAST) == 0);
    CHECK(st.speed == DNF_SPEED_FAST && st.mu > mu && st.leak < leak);
    CHECK(dnf_set_speed(&st, 3) == -1);
    CHECK(dnf_set_speed(&st, -1) == -1);
    CHECK(st.speed == DNF_SPEED_FAST); /* unchanged */
}

/* Off and bad settings copy the input and leave the state as it was. */
static void test_off_and_bad_setting(void)
{
    static dnf_state st;
    static dnf_state before;
    float x[DNF_BLOCK];
    float y[DNF_BLOCK];
    size_t k;
    dnf_init(&st);
    make_signal(x, 0U, DNF_BLOCK, 1000.0, 0.5, 0.1f);
    for (k = 0U; k < 4U; k++) {
        CHECK(dnf_process(&st, x, y, 1) == 0);
    }
    before = st;
    CHECK(dnf_process(&st, x, y, 2) == -1);
    CHECK(same(x, y, DNF_BLOCK));
    CHECK(dnf_process(&st, x, y, -1) == -1);
    CHECK(same(x, y, DNF_BLOCK));
    CHECK(same_state(&st, &before));
    CHECK(dnf_process(&st, x, y, 0) == 0);
    CHECK(same(x, y, DNF_BLOCK));
    CHECK(st.on == 0);
    CHECK(same(st.weights, before.weights, DNF_TAPS)); /* off does not touch the predictor */
    (void)memcpy(y, x, sizeof y);
    CHECK(dnf_process(&st, y, y, 0) == 0); /* in place */
    CHECK(same(x, y, DNF_BLOCK));
    CHECK(dnf_process(&st, y, y, 7) == -1);
    CHECK(same(x, y, DNF_BLOCK));
}

/* Run `blocks` blocks of a 1 kHz tone (amplitude 0.1) in noise, from sample `start`. */
static void run(dnf_state *st, float *out, size_t start, size_t blocks, int in_place)
{
    float x[DNF_BLOCK];
    size_t b;
    for (b = 0U; b < blocks; b++) {
        float *y = &out[b * DNF_BLOCK];
        make_signal(x, start + b * DNF_BLOCK, DNF_BLOCK, 1000.0, 0.1, 0.01f);
        if (in_place != 0) {
            (void)memcpy(y, x, sizeof x);
            CHECK(dnf_process(st, y, y, 1) == 0);
        } else {
            CHECK(dnf_process(st, x, y, 1) == 0);
        }
    }
}

/* Switching on fades from dry; the tone is notched; in place equals out of place. */
static void test_notch_and_fade(void)
{
    static dnf_state a;
    static dnf_state b;
    static float out_a[BLOCKS * DNF_BLOCK];
    static float out_b[BLOCKS * DNF_BLOCK];
    float x[DNF_BLOCK];
    const size_t tail = 6000U; /* the last 0.5 s: whole cycles of 1 kHz */
    unsigned saved = rng_state;
    size_t n;
    double level;

    dnf_init(&a);
    run(&a, out_a, 0U, BLOCKS, 0);
    rng_state = saved;
    dnf_init(&b);
    run(&b, out_b, 0U, BLOCKS, 1);
    CHECK(same(out_a, out_b, BLOCKS * DNF_BLOCK)); /* deterministic, in place or not */

    rng_state = saved;
    make_signal(x, 0U, DNF_BLOCK, 1000.0, 0.1, 0.01f);
    CHECK(out_a[0] == x[0]); /* the fade starts fully dry */
    CHECK(a.gain == 1.0f);   /* and is complete after 1 s */
    for (n = 0U; n < BLOCKS * DNF_BLOCK; n++) {
        CHECK(isfinite(out_a[n]));
    }
    level = tone_amp(&out_a[BLOCKS * DNF_BLOCK - tail], BLOCKS * DNF_BLOCK - tail, tail, 1000.0);
    CHECK(level < 0.1 * 0.03); /* over 30 dB down after 3 s at normal speed (about 40) */

    /* Off then on again restarts: zero predictor and a dry first sample. */
    CHECK(dnf_process(&a, x, out_b, 0) == 0);
    CHECK(dnf_process(&a, x, out_b, 1) == 0);
    CHECK(out_b[0] == x[0]);
    CHECK(a.gain > 0.0f && a.gain < 0.01f);
}

/* A speed change mid-stream keeps the predictor and changes the adaptation. */
static void test_speed_change_mid_stream(void)
{
    static dnf_state a;
    static dnf_state b;
    static float out_a[BLOCKS * DNF_BLOCK];
    static float out_b[BLOCKS * DNF_BLOCK];
    unsigned saved = rng_state;

    dnf_init(&a);
    run(&a, out_a, 0U, 100U, 0);
    rng_state = saved;
    dnf_init(&b);
    run(&b, out_b, 0U, 100U, 0);
    CHECK(dnf_set_speed(&b, DNF_SPEED_FAST) == 0);
    CHECK(same(a.weights, b.weights, DNF_TAPS));
    CHECK(same(a.line, b.line, DNF_LINE));
    saved = rng_state;
    run(&a, out_a, (size_t)100U * DNF_BLOCK, 1U, 0);
    rng_state = saved;
    run(&b, out_b, (size_t)100U * DNF_BLOCK, 1U, 0);
    CHECK(!same(out_a, out_b, DNF_BLOCK));
}

/* One block of full-scale random +-1 samples, or of silence. */
static void full_scale_block(float *x, int silent)
{
    size_t n;
    for (n = 0U; n < DNF_BLOCK; n++) {
        float sign = uniform() < 0.0f ? -1.0f : 1.0f;
        x[n] = silent != 0 ? 0.0f : sign;
    }
}

/* Largest |y| of a block, or infinity if any sample is not finite. */
static float block_peak(const float *y)
{
    float peak = 0.0f;
    size_t n;
    for (n = 0U; n < DNF_BLOCK; n++) {
        if (!isfinite(y[n])) {
            return INFINITY;
        }
        peak = fmaxf(peak, fabsf(y[n]));
    }
    return peak;
}

/* Full-scale noise, then silence: always finite and bounded. */
static void test_full_scale_and_silence(void)
{
    static dnf_state st;
    float x[DNF_BLOCK];
    float y[DNF_BLOCK];
    float peak = 0.0f;
    size_t b;
    dnf_init(&st);
    CHECK(dnf_set_speed(&st, DNF_SPEED_FAST) == 0);
    for (b = 0U; b < 500U; b++) {
        full_scale_block(x, b >= 400U ? 1 : 0);
        CHECK(dnf_process(&st, x, y, 1) == 0);
        peak = fmaxf(peak, block_peak(y));
    }
    CHECK(peak < 2.0f);
    CHECK(fabsf(y[DNF_BLOCK - 1U]) < 1e-3f); /* silence in, (nearly) silence out */
}

int main(void)
{
    test_init_and_speed();
    test_off_and_bad_setting();
    test_notch_and_fade();
    test_speed_change_mid_stream();
    test_full_scale_and_silence();
    if (failures != 0) {
        (void)fprintf(stderr, "%d check(s) failed\n", failures);
        return EXIT_FAILURE;
    }
    (void)printf("dnf tests passed (%d taps, delay %d)\n", DNF_TAPS, DNF_DELAY);
    return EXIT_SUCCESS;
}
