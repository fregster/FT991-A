/*
 * TEST ORACLE, NOT PART OF THE KERNEL. A frozen copy of the Wiener NR kernel as it was
 * before issue #95 split its state (include/wnr.h and src/wnr.c at integration 7e70dc6),
 * with every public name prefixed wnr_ref_ / WNR_REF_ so that it links beside the real
 * kernel. tests/test_wnr.c and lab/tests/test_lab_wnr_c.py run both on the same input and
 * require bit-identical output in every mode the kernel still has. Do not edit, except to
 * keep it compiling; it shares src/wnr_fft.c and src/wnr_tables.c with the kernel.
 */
#include "wnr_ref.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

#include "wnr_fft.h"
#include "wnr_tables.h"

#define LEVELS 15
#define TINY   1e-30f

enum { STEP_IDLE = -1, STEP_FFT, STEP_NOISE, STEP_GAIN, STEP_IFFT, STEP_OUTPUT };

/* Layout of each mode, from lab/ft991a_lab/wiener.py layout() (checked by the lab
 * harness): frame length, steps per block and the pre-filled output queue. */
typedef struct mode_layout {
    unsigned frame;
    unsigned steps_per_block;
    unsigned queue;
} mode_layout;

static const mode_layout modes[WNR_REF_MODES] = {
    {512U, 5U, 240U}, /* WNR_REF_MODE_512 */
    {512U, 1U, 432U}, /* WNR_REF_MODE_512_SPREAD */
    {256U, 5U, 112U}, /* WNR_REF_MODE_256 */
};

static int valid_mode(int mode)
{
    return mode >= 0 && mode < WNR_REF_MODES;
}

/* Clear everything and start `mode` with a queue of zeros. After a mode change the
 * output fades in (fade = 1); a cold start matches the model and does not (fade = 0). */
static void restart(wnr_ref_state *st, int mode, int fade)
{
    const mode_layout *m = &modes[mode];
    (void)memset(st, 0, sizeof *st);
    st->frame_len = m->frame;
    st->hop = m->frame / 2U;
    st->bins = m->frame / 2U + 1U;
    st->stride = WNR_REF_FRAME_MAX / m->frame;
    st->steps_per_block = m->steps_per_block;
    st->queue_len = m->queue;
    st->latency = m->queue + m->frame / 2U;
    st->q_count = m->queue;
    st->q_tail = m->queue;
    st->step = STEP_IDLE;
    st->mode = mode;
    st->pending_mode = -1;
    st->since_reset = fade != 0 ? 0U : st->latency + WNR_REF_RAMP;
}

int wnr_ref_init(wnr_ref_state *st, int mode)
{
    int ok = valid_mode(mode);
    restart(st, ok != 0 ? mode : WNR_REF_MODE_DEFAULT, 0);
    return ok != 0 ? 0 : -1;
}

int wnr_ref_set_mode(wnr_ref_state *st, int mode)
{
    if (valid_mode(mode) == 0) {
        return -1;
    }
    st->pending_mode = mode == st->mode ? -1 : mode;
    return 0;
}

/* Analysis or synthesis window value n (0 <= n < frame_len) from the half 512-point table. */
static float window(const wnr_ref_state *st, size_t n)
{
    size_t i = n * st->stride;
    return i <= WNR_REF_HOP_MAX ? wnr_window512[i] : wnr_window512[WNR_REF_FRAME_MAX - i];
}

/* A frame has just completed: window it into the work buffer and slide the input. */
static void start_frame(wnr_ref_state *st, int level)
{
    size_t n;
    for (n = 0U; n < st->frame_len; n++) {
        st->work[n] = st->frame[n] * window(st, n);
    }
    (void)memmove(st->frame, &st->frame[st->hop], st->hop * sizeof st->frame[0]);
    st->fill = 0U;
    st->floor = wnr_gain_floor[level - 1];
    st->oversub = wnr_oversub[level - 1];
    st->step = STEP_FFT;
}

static float power(const wnr_ref_state *st, size_t k)
{
    float re = st->work[2U * k];
    float im = st->work[2U * k + 1U];
    return re * re + im * im;
}

/* The speech-presence-probability noise tracker (Gerkmann and Hendriks, 2012); the
 * first WNR_INIT_FRAMES frames are averaged instead. */
static void step_noise(wnr_ref_state *st)
{
    const float ratio = WNR_XI_H1 / (1.0f + WNR_XI_H1);
    size_t k;
    for (k = 0U; k < st->bins; k++) {
        float p = power(st, k);
        float noise = st->noise[k];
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

/* Decision-directed a-priori SNR and the floored Wiener gain, applied to the spectrum in
 * place (so neither the power nor the gain needs its own array). */
static void step_gain(wnr_ref_state *st)
{
    size_t k;
    for (k = 0U; k < st->bins; k++) {
        float noise = st->oversub * st->noise[k];
        float gamma;
        float ml;
        float xi;
        float g;
        if (noise < TINY) {
            noise = TINY;
        }
        gamma = power(st, k) / noise;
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
        st->work[2U * k] *= g;
        st->work[2U * k + 1U] *= g;
    }
    if (st->frames_seen < WNR_INIT_FRAMES) {
        st->frames_seen++; /* only its first values matter; saturating avoids wrap-around */
    }
}

/* Next index in the output ring (no modulo: integer division is a library call on the
 * C674x). */
static size_t next(size_t index)
{
    return index + 1U == WNR_REF_QUEUE_CAP ? 0U : index + 1U;
}

/* Synthesis window, overlap-add, and queue the finished hop. */
static void step_output(wnr_ref_state *st)
{
    size_t n;
    size_t tail = st->q_tail;
    for (n = 0U; n < st->hop; n++) {
        float first = st->work[n] * window(st, n);
        float second = st->work[st->hop + n] * window(st, st->hop + n);
        st->queue[tail] = st->overlap[n] + first;
        st->overlap[n] = second;
        tail = next(tail);
    }
    st->q_tail = (unsigned)tail;
    st->q_count += st->hop;
}

static void run_step(wnr_ref_state *st)
{
    switch (st->step) {
    case STEP_FFT:
        wnr_rfft(st->work, st->frame_len);
        break;
    case STEP_NOISE:
        step_noise(st);
        break;
    case STEP_GAIN:
        step_gain(st);
        break;
    case STEP_IFFT:
        wnr_irfft(st->work, st->frame_len);
        break;
    default: /* STEP_OUTPUT */
        step_output(st);
        st->step = STEP_IDLE;
        return;
    }
    st->step++;
}

/* Output gain for the sample `since` samples after a restart: zero until the new latency
 * has passed (the queue holds zeros), then a linear ramp over WNR_REF_RAMP samples. */
static float fade_in(const wnr_ref_state *st, unsigned since)
{
    if (since < st->latency) {
        return 0.0f;
    }
    if (since - st->latency >= WNR_REF_RAMP) {
        return 1.0f;
    }
    return (float)(since - st->latency + 1U) / (float)(WNR_REF_RAMP + 1);
}

int wnr_ref_process(wnr_ref_state *st, const float *in, float *out, int level)
{
    size_t i = 0U;
    size_t n;

    if (level < 1 || level > LEVELS) {
        if (out != in) {
            (void)memmove(out, in, WNR_REF_BLOCK * sizeof in[0]);
        }
        if (level == 0 && st->pending_mode >= 0) {
            restart(st, st->pending_mode, 1); /* nothing of the old mode is being heard */
        }
        return level == 0 ? 0 : -1;
    }
    while (i < WNR_REF_BLOCK) {
        size_t room = (size_t)st->hop - (size_t)st->fill;
        size_t take = WNR_REF_BLOCK - i < room ? WNR_REF_BLOCK - i : room;
        (void)memcpy(&st->frame[st->hop + st->fill], &in[i], take * sizeof in[0]);
        st->fill += (unsigned)take;
        i += take;
        if (st->fill == st->hop) {
            start_frame(st, level);
        }
    }
    for (n = 0U; n < st->steps_per_block && st->step != STEP_IDLE; n++) {
        run_step(st);
    }
    i = st->q_head;
    for (n = 0U; n < WNR_REF_BLOCK; n++) {
        float g = fade_in(st, st->since_reset);
        out[n] = st->queue[i] * g;
        if (g < 1.0f) {
            st->since_reset++; /* stops counting once fully faded in */
        }
        i = next(i);
    }
    st->q_head = (unsigned)i;
    st->q_count -= WNR_REF_BLOCK;
    if (st->pending_mode >= 0) {
        /* Fade this block out, then start the new mode from the next block. */
        for (n = 0U; n < WNR_REF_BLOCK; n++) {
            out[n] *= (float)(WNR_REF_BLOCK - n) / (float)(WNR_REF_BLOCK + 1);
        }
        restart(st, st->pending_mode, 1);
    }
    return 0;
}

unsigned wnr_ref_latency(const wnr_ref_state *st)
{
    return st->latency;
}

unsigned wnr_ref_mode_frame(int mode)
{
    return valid_mode(mode) != 0 ? modes[mode].frame : 0U;
}

unsigned wnr_ref_mode_steps_per_block(int mode)
{
    return valid_mode(mode) != 0 ? modes[mode].steps_per_block : 0U;
}

unsigned wnr_ref_mode_queue(int mode)
{
    return valid_mode(mode) != 0 ? modes[mode].queue : 0U;
}

unsigned wnr_ref_state_size(void)
{
    return (unsigned)sizeof(wnr_ref_state);
}
