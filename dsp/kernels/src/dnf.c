/*
 * Digital notch filter kernel (WS5 D5.5). See include/dnf.h for the interface and
 * lab/ft991a_lab/dnf.py (FtxDnf) for the specification this follows operation by
 * operation. No library calls, so it builds freestanding for the C674x (ADR 0007).
 */
#include "dnf.h"

#include <stddef.h>

/* float32 of 1/12000, as the model's FTX_FADE_STEP. */
#define FADE_STEP (1.0f / 12000.0f)

/* Each speed's step and leak, written as the model computes them:
 * np.float32(mu) and np.float32(1.0 - mu / 1000.0), the latter in double first. */
static int speed_params(int speed, float *mu, float *leak)
{
    if (speed == DNF_SPEED_SLOW) {
        *mu = (float)1e-4;
        *leak = (float)(1.0 - 1e-4 / 1000.0);
    } else if (speed == DNF_SPEED_NORMAL) {
        *mu = (float)3e-4;
        *leak = (float)(1.0 - 3e-4 / 1000.0);
    } else if (speed == DNF_SPEED_FAST) {
        *mu = (float)1e-3;
        *leak = (float)(1.0 - 1e-3 / 1000.0);
    } else {
        return -1;
    }
    return 0;
}

/* Zero the predictor and its history, and restart the fade from dry. */
static void reset(dnf_state *st)
{
    size_t k;
    for (k = 0U; k < DNF_TAPS; k++) {
        st->weights[k] = 0.0f;
    }
    for (k = 0U; k < DNF_LINE; k++) {
        st->line[k] = 0.0f;
    }
    st->gain = 0.0f;
}

unsigned dnf_state_size(void)
{
    return (unsigned)sizeof(dnf_state);
}

void dnf_init(dnf_state *st)
{
    reset(st);
    st->on = 0;
    st->speed = DNF_SPEED_NORMAL;
    (void)speed_params(DNF_SPEED_NORMAL, &st->mu, &st->leak);
}

int dnf_set_speed(dnf_state *st, int speed)
{
    float mu;
    float leak;
    if (speed_params(speed, &mu, &leak) != 0) {
        return -1;
    }
    st->speed = speed;
    st->mu = mu;
    st->leak = leak;
    return 0;
}

static void copy_through(const float *in, float *out)
{
    if (in != out) {
        size_t n;
        for (n = 0U; n < DNF_BLOCK; n++) {
            out[n] = in[n];
        }
    }
}

#if DNF_TAPS % 4 != 0
#error "DNF_TAPS must be a multiple of 4 (the loops are unrolled by 4)"
#endif

/*
 * One predictor step on line[pos]; returns the prediction error.
 *
 * The loops are unrolled by 4, with four partial sums each for the prediction and the
 * regressor energy. GCC's c6x back end does not software-pipeline these float loops, and
 * a single accumulator would wait out the add latency on every tap; this shape lets it
 * overlap four taps (about half the cycles in its -O2 listing). The model sums in its
 * own order, so the results agree to rounding, not bit for bit.
 */
static float predict(dnf_state *st, size_t pos)
{
    const float *r = &st->line[pos - DNF_DELAY - DNF_TAPS + 1U];
    float *w = st->weights;
    float y0 = 0.0f;
    float y1 = 0.0f;
    float y2 = 0.0f;
    float y3 = 0.0f;
    float p0 = 0.0f;
    float p1 = 0.0f;
    float p2 = 0.0f;
    float p3 = 0.0f;
    float power;
    float e;
    float step;
    float leak = st->leak;
    size_t k;
    for (k = 0U; k < DNF_TAPS; k += 4U) {
        y0 += w[k] * r[k];
        y1 += w[k + 1U] * r[k + 1U];
        y2 += w[k + 2U] * r[k + 2U];
        y3 += w[k + 3U] * r[k + 3U];
        p0 += r[k] * r[k];
        p1 += r[k + 1U] * r[k + 1U];
        p2 += r[k + 2U] * r[k + 2U];
        p3 += r[k + 3U] * r[k + 3U];
    }
    e = st->line[pos] - ((y0 + y1) + (y2 + y3));
    power = (p0 + p1) + (p2 + p3);
    if (power < DNF_POWER_FLOOR) {
        power = DNF_POWER_FLOOR;
    }
    step = st->mu * e / power;
    for (k = 0U; k < DNF_TAPS; k += 4U) {
        float a0 = w[k] * leak + step * r[k];
        float a1 = w[k + 1U] * leak + step * r[k + 1U];
        float a2 = w[k + 2U] * leak + step * r[k + 2U];
        float a3 = w[k + 3U] * leak + step * r[k + 3U];
        w[k] = a0;
        w[k + 1U] = a1;
        w[k + 2U] = a2;
        w[k + 3U] = a3;
    }
    return e;
}

int dnf_process(dnf_state *st, const float *in, float *out, int on)
{
    const size_t base = DNF_LINE - DNF_BLOCK;
    float g;
    size_t n;
    if (on != 0 && on != 1) {
        copy_through(in, out);
        return -1;
    }
    if (on == 1 && st->on == 0) {
        reset(st);
    }
    st->on = on;
    if (on == 0) {
        copy_through(in, out);
        return 0;
    }
    for (n = 0U; n < base; n++) {
        st->line[n] = st->line[n + DNF_BLOCK];
    }
    for (n = 0U; n < DNF_BLOCK; n++) {
        st->line[base + n] = in[n];
    }
    /* The dry input is still in line[], so out may alias in. */
    g = st->gain;
    for (n = 0U; n < DNF_BLOCK; n++) {
        float dry = st->line[base + n];
        float wet = predict(st, base + n);
        out[n] = dry * (1.0f - g) + wet * g;
        if (g < 1.0f) {
            g += FADE_STEP;
            if (g > 1.0f) {
                g = 1.0f;
            }
        }
    }
    st->gain = g;
    return 0;
}
