/*
 * Wiener noise reduction kernel (WS5 D5.4). See include/wnr.h for the interface and
 * lab/ft991a_lab/wiener.py for the specification this follows operation by operation.
 */
#include "wnr.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

#include "wnr_fft.h"
#include "wnr_tables.h"

#define LEVELS 15
#define TINY   1e-30f

enum { STEP_IDLE = -1, STEP_FFT, STEP_NOISE, STEP_GAIN, STEP_IFFT, STEP_OUTPUT };

void wnr_init(wnr_state *st)
{
    (void)memset(st, 0, sizeof *st);
    st->q_count = WNR_QUEUE; /* the queue starts full of zeros */
    st->q_tail = WNR_QUEUE;
    st->step = STEP_IDLE;
}

/* A frame has just completed: window it into the work buffer and slide the input. */
static void start_frame(wnr_state *st, int level)
{
    size_t n;
    for (n = 0U; n < WNR_FRAME; n++) {
        st->work[n] = st->frame[n] * wnr_window[n];
    }
    (void)memmove(st->frame, &st->frame[WNR_HOP], WNR_HOP * sizeof st->frame[0]);
    st->fill = 0U;
    st->floor = wnr_gain_floor[level - 1];
    st->oversub = wnr_oversub[level - 1];
    st->step = STEP_FFT;
}

/* Power spectrum and the speech-presence-probability noise tracker (Gerkmann and
 * Hendriks, 2012); the first WNR_INIT_FRAMES frames are averaged instead. */
static void step_noise(wnr_state *st)
{
    const float ratio = WNR_XI_H1 / (1.0f + WNR_XI_H1);
    size_t k;
    for (k = 0U; k < WNR_BINS; k++) {
        float re = st->work[2U * k];
        float im = st->work[2U * k + 1U];
        float p = re * re + im * im;
        float noise = st->noise[k];
        st->power[k] = p;
        if (st->frames_seen < WNR_INIT_FRAMES) {
            float seen = (float)st->frames_seen;
            st->noise[k] = (noise * seen + p) / (seen + 1.0f);
        } else {
            float snr = p / (noise > TINY ? noise : TINY);
            float presence = 1.0f / (1.0f + (1.0f + WNR_XI_H1) * expf(-snr * ratio));
            float expected;
            st->spp[k] = WNR_SPP_SMOOTH * st->spp[k] + (1.0f - WNR_SPP_SMOOTH) * presence;
            if (st->spp[k] > WNR_SPP_CAP && presence > WNR_SPP_CAP) {
                presence = WNR_SPP_CAP; /* never let the estimate freeze */
            }
            expected = (1.0f - presence) * p + presence * noise;
            st->noise[k] = WNR_NOISE_SMOOTH * noise + (1.0f - WNR_NOISE_SMOOTH) * expected;
        }
    }
}

/* Decision-directed a-priori SNR and the floored Wiener gain. */
static void step_gain(wnr_state *st)
{
    size_t k;
    for (k = 0U; k < WNR_BINS; k++) {
        float noise = st->oversub * st->noise[k];
        float gamma;
        float ml;
        float xi;
        float g;
        if (noise < TINY) {
            noise = TINY;
        }
        gamma = st->power[k] / noise;
        ml = gamma - 1.0f;
        if (ml < 0.0f) {
            ml = 0.0f;
        }
        xi = WNR_ALPHA_DD * st->prev_g2_snr[k] + (1.0f - WNR_ALPHA_DD) * ml;
        if (xi < WNR_XI_MIN) {
            xi = WNR_XI_MIN;
        }
        g = xi / (1.0f + xi);
        if (g < st->floor) {
            g = st->floor;
        }
        st->prev_g2_snr[k] = g * g * gamma;
        st->gain[k] = g;
    }
    if (st->frames_seen < WNR_INIT_FRAMES) {
        st->frames_seen++; /* only its first values matter; saturating avoids wrap-around */
    }
}

static void step_ifft(wnr_state *st)
{
    size_t k;
    for (k = 0U; k < WNR_BINS; k++) {
        st->work[2U * k] *= st->gain[k];
        st->work[2U * k + 1U] *= st->gain[k];
    }
    wnr_irfft(st->work);
}

/* Next index in the output ring (no modulo: integer division is a library call on the
 * C674x). */
static size_t next(size_t index)
{
    return index + 1U == WNR_QUEUE_CAP ? 0U : index + 1U;
}

/* Synthesis window, overlap-add, and queue the finished hop. */
static void step_output(wnr_state *st)
{
    size_t n;
    size_t tail = st->q_tail;
    for (n = 0U; n < WNR_HOP; n++) {
        float first = st->work[n] * wnr_window[n];
        float second = st->work[WNR_HOP + n] * wnr_window[WNR_HOP + n];
        st->queue[tail] = st->overlap[n] + first;
        st->overlap[n] = second;
        tail = next(tail);
    }
    st->q_tail = (unsigned)tail;
    st->q_count += WNR_HOP;
}

static void run_step(wnr_state *st)
{
    switch (st->step) {
    case STEP_FFT:
        wnr_rfft(st->work);
        break;
    case STEP_NOISE:
        step_noise(st);
        break;
    case STEP_GAIN:
        step_gain(st);
        break;
    case STEP_IFFT:
        step_ifft(st);
        break;
    default: /* STEP_OUTPUT */
        step_output(st);
        st->step = STEP_IDLE;
        return;
    }
    st->step++;
}

int wnr_process(wnr_state *st, const float *in, float *out, int level)
{
    size_t i = 0U;
    size_t n;

    if (level < 1 || level > LEVELS) {
        if (out != in) {
            (void)memmove(out, in, WNR_BLOCK * sizeof in[0]);
        }
        return level == 0 ? 0 : -1;
    }
    while (i < WNR_BLOCK) {
        size_t room = WNR_HOP - (size_t)st->fill;
        size_t take = WNR_BLOCK - i < room ? WNR_BLOCK - i : room;
        (void)memcpy(&st->frame[WNR_HOP + st->fill], &in[i], take * sizeof in[0]);
        st->fill += (unsigned)take;
        i += take;
        if (st->fill == WNR_HOP) {
            start_frame(st, level);
        }
    }
    for (n = 0U; n < WNR_STEPS_PER_BLOCK && st->step != STEP_IDLE; n++) {
        run_step(st);
    }
    i = st->q_head;
    for (n = 0U; n < WNR_BLOCK; n++) {
        out[n] = st->queue[i];
        i = next(i);
    }
    st->q_head = (unsigned)i;
    st->q_count -= WNR_BLOCK;
    return 0;
}

unsigned wnr_latency(void)
{
    return WNR_LATENCY;
}
unsigned wnr_queue(void)
{
    return WNR_QUEUE;
}
unsigned wnr_frame(void)
{
    return WNR_FRAME;
}
unsigned wnr_steps_per_block(void)
{
    return WNR_STEPS_PER_BLOCK;
}
unsigned wnr_state_size(void)
{
    return (unsigned)sizeof(wnr_state);
}
