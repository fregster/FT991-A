/*
 * Host unit tests for the Wiener NR kernel (WS5 D5.4). Self-contained: no framework.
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

static void test_layout(void)
{
    CHECK(wnr_frame() == WNR_FRAME);
    CHECK(wnr_steps_per_block() == WNR_STEPS_PER_BLOCK);
    CHECK(wnr_queue() == WNR_QUEUE);
    CHECK(wnr_latency() == WNR_QUEUE + WNR_HOP);
    CHECK(wnr_state_size() == sizeof(wnr_state));
}

/* The real FFT against a direct DFT in double precision, and the round trip. */
static void test_fft(void)
{
    static float x[WNR_FRAME];
    static float buf[WNR_FRAME + 2];
    size_t n;
    size_t k;
    double worst = 0.0;
    double scale = 0.0;

    for (n = 0U; n < WNR_FRAME; n++) {
        x[n] = uniform();
        buf[n] = x[n];
    }
    wnr_rfft(buf);
    for (k = 0U; k <= WNR_FRAME / 2U; k++) {
        double re = 0.0;
        double im = 0.0;
        for (n = 0U; n < WNR_FRAME; n++) {
            double angle =
                -2.0 * 3.14159265358979323846 * (double)(k * n % WNR_FRAME) / (double)WNR_FRAME;
            re += (double)x[n] * cos(angle);
            im += (double)x[n] * sin(angle);
        }
        worst = fmax(worst, fabs(re - (double)buf[2U * k]));
        worst = fmax(worst, fabs(im - (double)buf[2U * k + 1U]));
        scale = fmax(scale, hypot(re, im));
    }
    CHECK(worst < 1e-5 * scale);

    wnr_irfft(buf);
    worst = 0.0;
    for (n = 0U; n < WNR_FRAME; n++) {
        worst = fmax(worst, fabs((double)buf[n] - (double)x[n]));
    }
    CHECK(worst < 1e-5);
}

static void test_bypass_and_bad_levels(void)
{
    static wnr_state st;
    float in[WNR_BLOCK];
    float out[WNR_BLOCK];
    size_t n;

    wnr_init(&st);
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
}

/* Silence, then noise with a strong steady tone: exercises the noise initialisation,
 * the all-zero noise floor, the presence cap and every gain clamp. */
static void run(wnr_state *st, float *out, size_t blocks, int level, int in_place)
{
    size_t b;
    size_t n;
    for (b = 0U; b < blocks; b++) {
        float *y = &out[b * WNR_BLOCK];
        float in[WNR_BLOCK];
        for (n = 0U; n < WNR_BLOCK; n++) {
            size_t t = b * WNR_BLOCK + n;
            float tone = 0.5f * sinf(0.5f * (float)t);
            in[n] = b < 40U ? 0.0f : 0.01f * uniform() + tone;
        }
        if (in_place != 0) {
            (void)memcpy(y, in, sizeof in);
            CHECK(wnr_process(st, y, y, level) == 0);
        } else {
            CHECK(wnr_process(st, in, y, level) == 0);
        }
        CHECK(st->q_count <= WNR_QUEUE); /* the ring never overflows */
    }
}

#define BLOCKS ((size_t)400)

static void test_streaming(void)
{
    static wnr_state a;
    static wnr_state b;
    static float out_a[BLOCKS * WNR_BLOCK];
    static float out_b[BLOCKS * WNR_BLOCK];
    size_t n;
    float peak = 0.0f;
    unsigned saved = rng_state;

    wnr_init(&a);
    run(&a, out_a, BLOCKS, 15, 0);
    rng_state = saved;
    wnr_init(&b);
    run(&b, out_b, BLOCKS, 15, 1);
    CHECK(same(out_a, out_b, BLOCKS * WNR_BLOCK)); /* deterministic, in place or not */
    for (n = 0U; n < BLOCKS * WNR_BLOCK; n++) {
        CHECK(isfinite(out_a[n]));
        peak = fmaxf(peak, fabsf(out_a[n]));
    }
    CHECK(peak > 0.1f && peak < 1.2f);
    for (n = 0U; n < WNR_LATENCY; n++) {
        CHECK(out_a[n] == 0.0f); /* nothing before the latency */
    }
}

int main(void)
{
    test_layout();
    test_fft();
    test_bypass_and_bad_levels();
    test_streaming();
    if (failures != 0) {
        (void)fprintf(stderr, "%d check(s) failed\n", failures);
        return EXIT_FAILURE;
    }
    (void)printf("wnr tests passed (frame %u, %u step(s) per block, latency %u)\n", wnr_frame(),
                 wnr_steps_per_block(), wnr_latency());
    return EXIT_SUCCESS;
}
