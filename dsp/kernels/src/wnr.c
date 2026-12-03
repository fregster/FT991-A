/*
 * Wiener noise reduction kernel (WS5 D5.4, run-time modes D5.4b, split state #95). See
 * include/wnr.h for the interface and lab/ft991a_lab/wiener.py for the specification
 * this follows operation by operation.
 */
#include "wnr.h"

#include <math.h>
#include <stddef.h>
#include <string.h>

#include "wnr_div.h"
#include "wnr_fft.h"
#include "wnr_tables.h"

#define LEVELS 15
#define TINY   1e-30f

/* The two placements of issue #95 (include/wnr.h). C99 has no static assertion: an array
 * of negative size fails the build. */
typedef char wnr_state_fits_its_budget[sizeof(wnr_state) <= WNR_STATE_BUDGET ? 1 : -1];
typedef char wnr_buffers_fit_their_budget[sizeof(wnr_buffers) <= WNR_BUFFERS_BUDGET ? 1 : -1];
/* The output ring holds whole blocks, so a block never wraps within it (wnr_process). */
typedef char wnr_queue_holds_whole_blocks[WNR_QUEUE_CAP % WNR_BLOCK == 0U ? 1 : -1];
/* On the DSP the FFT moves work[] with LDDW/STDW (wnr_fft.c), so work must be 8-byte
 * aligned: at a multiple of 8 in the state, which the link scripts place at ALIGN(8). */
typedef char wnr_work_is_doubleword_aligned[offsetof(wnr_state, work) % 8U == 0U ? 1 : -1];

/*
 * A windowed multiply-add (WS10 D10.9 (e)): for n < count, in this order,
 *     dst[n] = src[n] * tab[n * tstep] + add[n * astep]
 * tstep may be negative (a falling window). Every element is read and written by its own
 * n only, so dst may be add or src. With add the constant -0.0 (astep 0) this is the plain
 * product: -0.0 + x is x for every x. count may be 0. On the DSP it is a hand-scheduled
 * SPLOOP (ii = 2, one element every 2 cycles) with these operations in this order;
 * tests/golden/test_wnr_cycles.py proves it (translation validation in tests/c674x_emu.py).
 */
#ifdef __TMS320C6X__
void wnr_wmac(const float *add, float *dst, size_t astep, const float *src, const float *tab,
              ptrdiff_t tstep, size_t count);

/* Arguments: A4 add, B4 dst, A6 astep, B6 src, A8 tab, B8 tstep, A10 count; the pointer
 * arguments are stepped in place. Also uses A1, A16, A20, A21, B20-B22 and ILC; returns
 * at once when count is 0. Per iteration (cycle: operation): 0 LDW tab (.D1T1, A20), src
 * (.D2T2, B20); 5 LDW add (.D1T1, A21); 6 MPYSP (.M2X, B21); 11 ADDSP (.L2X, B22); 15 STW
 * (.D2T2). Every value is read within 2 cycles of landing; each unit, the T1 and T2 paths
 * and the 2X cross path are used at most once per cycle modulo 2; and no cross-path read
 * is of a value that landed that cycle (SPRUFE8B 7.16). */
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_wmac\n"
    "wnr_wmac:\n"
    "\tmvc .s2x a10,ilc\n"
    "\t|| mv .l1x b8,a16\n"
    "\t|| mv .d1 a10,a1\n"
    "\t[!a1] bnop .s2 b3,5\n"
    "\tsploop 2\n"
    "\tldw .d1t1 *a8++[a16],a20\n"
    "\t|| ldw .d2t2 *b6++,b20\n"
    "\tnop 4\n"
    "\tldw .d1t1 *a4++[a6],a21\n"
    "\tmpysp .m2x b20,a20,b21\n"
    "\tnop 4\n"
    "\taddsp .l2x b21,a21,b22\n"
    "\tnop 3\n"
    "\tspkernel 7,0\n"
    "\t|| stw .d2t2 b22,*b4++\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
static void wnr_wmac(const float *add, float *dst, size_t astep, const float *src, const float *tab,
                     ptrdiff_t tstep, size_t count)
{
    size_t n;
    for (n = 0U; n < count; n++) {
        dst[n] = src[n] * tab[(ptrdiff_t)n * tstep] + add[n * astep];
    }
}
#endif

/*
 * A word copy (WS10 D10.9 (e)): dst[i] = src[i] for i < 2 * pairs (pairs may be 0), the
 * buffers disjoint. The run-time memcpy (dsp/target/rt/string.c) copies a byte at a time;
 * on the DSP this is a hand-scheduled SPLOOP moving two words every 2 cycles. Arguments:
 * A4 dst, B4 src, A6 pairs; also uses A1, A16, A17, A20, B16, B20 and ILC. Per iteration:
 * 0 LDW src[2k] (.D2T2, B20), src[2k + 1] (.D1T1, A20); 5 STW both (.D2T2, .D1T1). No
 * cross path in the loop.
 */
#ifdef __TMS320C6X__
void wnr_copy(float *dst, const float *src, size_t pairs);

/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_copy\n"
    "wnr_copy:\n"
    "\tmvc .s2x a6,ilc\n"
    "\t|| add .l1x 4,b4,a16\n"
    "\t|| add .s1 4,a4,a17\n"
    "\t|| mv .d1 a6,a1\n"
    "\t[!a1] bnop .s2 b3,5\n"
    "\t|| mv .l2x a4,b16\n"
    "\tsploop 2\n"
    "\tldw .d2t2 *b4++[2],b20\n"
    "\t|| ldw .d1t1 *a16++[2],a20\n"
    "\tnop 4\n"
    "\tspkernel 2,0\n"
    "\t|| stw .d2t2 b20,*b16++[2]\n"
    "\t|| stw .d1t1 a20,*a17++[2]\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
#else
static void wnr_copy(float *dst, const float *src, size_t pairs)
{
    size_t i;
    for (i = 0U; i < 2U * pairs; i++) {
        dst[i] = src[i];
    }
}
#endif

/* Copy count floats between disjoint buffers, bit for bit. count is even: a hop and the
 * output ring are even, and wnr_process takes input in multiples of 16 samples (a block
 * is 48, a hop 128 or 256). */
static void copy(float *dst, const float *src, size_t count)
{
    wnr_copy(dst, src, count / 2U);
}

/* -0.0 (the identity of addition) and 1.0 (of multiplication), for wnr_wmac. */
static const float identity[2] = {-0.0f, 1.0f};

/* Layout of each mode, from lab/ft991a_lab/wiener.py layout() (checked by the lab
 * harness): frame length and the pre-filled output queue. */
typedef struct mode_layout {
    unsigned frame;
    unsigned queue;
} mode_layout;

static const mode_layout modes[WNR_MODES] = {
    {512U, 240U}, /* WNR_MODE_512 */
    {256U, 112U}, /* WNR_MODE_256 */
};

static int valid_mode(int mode)
{
    return mode >= 0 && mode < WNR_MODES;
}

/* Clear everything and start `mode` with a queue of zeros. After a mode change the
 * output fades in (fade = 1); a cold start matches the model and does not (fade = 0). */
static void restart(wnr_state *st, wnr_buffers *buf, int mode, int fade)
{
    const mode_layout *m = &modes[mode];
    (void)memset(st, 0, sizeof *st);
    (void)memset(buf, 0, sizeof *buf);
    st->buf = buf;
    st->frame_len = m->frame;
    st->hop = m->frame / 2U;
    st->bins = m->frame / 2U + 1U;
    st->stride = WNR_FRAME_MAX / m->frame;
    st->queue_len = m->queue;
    st->latency = m->queue + m->frame / 2U;
    st->q_count = m->queue;
    st->q_tail = m->queue;
    st->mode = mode;
    st->pending_mode = -1;
    st->since_reset = fade != 0 ? 0U : st->latency + WNR_RAMP;
}

int wnr_init(wnr_state *st, wnr_buffers *buf, int mode)
{
    int ok = valid_mode(mode);
    restart(st, buf, ok != 0 ? mode : WNR_MODE_DEFAULT, 0);
    return ok != 0 ? 0 : -1;
}

int wnr_set_mode(wnr_state *st, int mode)
{
    if (valid_mode(mode) == 0) {
        return -1;
    }
    st->pending_mode = mode == st->mode ? -1 : mode;
    return 0;
}

/* The window rises over a frame's first half, wnr_window512[n * stride], and falls over
 * its second, wnr_window512[512 - (hop + n) * stride] = wnr_window512[256 - n * stride]
 * (the two agree at the centre, n = 0). */
static const float *rise(void)
{
    return wnr_window512;
}

static const float *fall(void)
{
    return &wnr_window512[WNR_HOP_MAX];
}

/* A frame has just completed (its new half is in work[hop..]): window it in place, and
 * keep its new half, unwindowed, as the next frame's history. */
static void window_frame(wnr_state *st)
{
    const ptrdiff_t stride = (ptrdiff_t)st->stride;
    wnr_wmac(identity, st->work, 0U, st->history, rise(), stride, st->hop);
    copy(st->history, &st->work[st->hop], st->hop);
    wnr_wmac(identity, &st->work[st->hop], 0U, &st->work[st->hop], fall(), -stride, st->hop);
    st->fill = 0U;
}

static float power(const wnr_state *st, size_t k)
{
    float re = st->work[2U * k];
    float im = st->work[2U * k + 1U];
    return re * re + im * im;
}

/* 1 / (n + 1) for the first frames n where n + 1 is a power of two, else 0. On the DSP a
 * division is an RCPSP estimate refined by Newton steps (src/wnr_div.h), whose result for
 * a power of two TI does not specify; a power of two is exact by multiplication, and
 * x * 2^-k equals x / 2^k bit for bit (WS10 D10.9 (a2)). */
static const float pow2_inverse[WNR_INIT_FRAMES] = {
    1.0f, 0.5f, 0.0f, 0.25f, 0.0f, 0.0f, 0.0f, 0.125f,
};

/* The speech-presence-probability noise tracker (Gerkmann and Hendriks, 2012); the
 * first WNR_INIT_FRAMES frames are averaged instead. */
static void update_noise(wnr_state *st)
{
    const float ratio = WNR_XI_H1 / (1.0f + WNR_XI_H1);
    size_t k;
    for (k = 0U; k < st->bins; k++) {
        float p = power(st, k);
        float noise = st->noise[k];
        if (st->frames_seen < WNR_INIT_FRAMES) {
            float seen = (float)st->frames_seen;
            float inverse = pow2_inverse[st->frames_seen];
            float sum = noise * seen + p;
            st->noise[k] = inverse != 0.0f ? sum * inverse : WNR_DIV(sum, seen + 1.0f);
        } else {
            float snr = WNR_DIV(p, noise > TINY ? noise : TINY);
            float denominator = 1.0f + (1.0f + WNR_XI_H1) * WNR_EXPF(-snr * ratio);
            /* At a click expf underflows and the denominator is exactly 1; the presence
             * must then be exactly 1 too, or (1 - presence) * p leaks a huge power into
             * the noise estimate (analysis/perf/NOTES.md §9.4). */
            float presence = denominator == 1.0f ? 1.0f : WNR_DIV(1.0f, denominator);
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
static void apply_gain(wnr_state *st, int level)
{
    const float gain_floor = wnr_gain_floor[level - 1];
    const float oversub = wnr_oversub[level - 1];
    size_t k;
    for (k = 0U; k < st->bins; k++) {
        float noise = oversub * st->noise[k];
        float gamma;
        float ml;
        float xi;
        float g;
        if (noise < TINY) {
            noise = TINY;
        }
        gamma = WNR_DIV(power(st, k), noise);
        ml = gamma - 1.0f;
        if (ml < 0.0f) {
            ml = 0.0f;
        }
        xi = WNR_ALPHA_DD * st->prev_g2_snr[k] + (1.0f - WNR_ALPHA_DD) * ml;
        if (xi < WNR_XI_MIN) {
            xi = WNR_XI_MIN;
        }
        g = WNR_DIV(xi, 1.0f + xi);
        if (g < gain_floor) {
            g = gain_floor;
        }
        st->prev_g2_snr[k] = g * g * gamma;
        st->work[2U * k] *= g;
        st->work[2U * k + 1U] *= g;
    }
    if (st->frames_seen < WNR_INIT_FRAMES) {
        st->frames_seen++; /* only its first values matter; saturating avoids wrap-around */
    }
}

/* The ring index `count` samples after `index` (no modulo: integer division is a library
 * call on the C674x). count is at most WNR_QUEUE_CAP. */
static size_t ahead(size_t index, size_t count)
{
    return index + count >= WNR_QUEUE_CAP ? index + count - WNR_QUEUE_CAP : index + count;
}

/* How many of `count` samples from ring index `index` lie before the ring wraps. */
static size_t before_wrap(size_t index, size_t count)
{
    return WNR_QUEUE_CAP - index < count ? WNR_QUEUE_CAP - index : count;
}

/* A frame has just completed: move the overlap (the previous output frame's second half,
 * kept in work[0..hop) between frames) to the free end of the output ring, where this
 * frame's first half is added to it. The ring has room: it never holds more than
 * WNR_QUEUE_CAP samples once this frame's hop is queued. */
static void stage_overlap(wnr_state *st)
{
    float *queue = st->buf->queue;
    size_t tail = st->q_tail;
    size_t first = before_wrap(tail, st->hop);
    copy(&queue[tail], st->work, first);
    copy(queue, &st->work[first], st->hop - first);
}

/* Synthesis window, overlap-add, and queue the finished hop. The second half becomes the
 * next overlap, in work[0..hop), once the first half has been added to the ring. */
static void queue_output(wnr_state *st)
{
    float *queue = st->buf->queue;
    const ptrdiff_t stride = (ptrdiff_t)st->stride;
    size_t tail = st->q_tail;
    size_t first = before_wrap(tail, st->hop);
    wnr_wmac(&queue[tail], &queue[tail], 1U, st->work, rise(), stride, first);
    wnr_wmac(queue, queue, 1U, &st->work[first], &rise()[first * st->stride], stride,
             st->hop - first);
    wnr_wmac(identity, st->work, 0U, &st->work[st->hop], fall(), -stride, st->hop);
    st->q_tail = (unsigned)ahead(tail, st->hop);
    st->q_count += st->hop;
}

/* All the work for one completed frame, in the block that completes it. */
static void process_frame(wnr_state *st, int level)
{
    stage_overlap(st);
    window_frame(st);
    wnr_rfft(st->work, st->frame_len);
    update_noise(st);
    apply_gain(st, level);
    wnr_irfft(st->work, st->frame_len);
    queue_output(st);
}

/* Output gain for the sample `since` samples after a restart: zero until the new latency
 * has passed (the queue holds zeros), then a linear ramp over WNR_RAMP samples, until
 * since = latency + WNR_RAMP, from which it is 1.0 (wnr_process stops asking). */
static float fade_in(const wnr_state *st, unsigned since)
{
    if (since < st->latency) {
        return 0.0f;
    }
    return WNR_DIV_CONST((float)(since - st->latency + 1U), (float)(WNR_RAMP + 1));
}

int wnr_process(wnr_state *st, const float *in, float *out, int level)
{
    const float *queue = st->buf->queue;
    size_t i = 0U;
    size_t n;

    if (level < 1 || level > LEVELS) {
        if (out != in) {
            (void)memmove(out, in, WNR_BLOCK * sizeof in[0]);
        }
        if (level == 0 && st->pending_mode >= 0) {
            restart(st, st->buf, st->pending_mode, 1); /* nothing of the old mode is heard */
        }
        return level == 0 ? 0 : -1;
    }
    /* A hop is longer than a block, so at most one frame completes per block. Its work
     * is done before the rest of the block is collected into work. */
    while (i < WNR_BLOCK) {
        size_t room = (size_t)st->hop - (size_t)st->fill;
        size_t take = WNR_BLOCK - i < room ? WNR_BLOCK - i : room;
        copy(&st->work[st->hop + st->fill], &in[i], take);
        st->fill += (unsigned)take;
        i += take;
        if (st->fill == st->hop) {
            process_frame(st, level);
        }
    }
    /* Queue a block out at gain 1.0: out = queue * 1.0 (+ -0.0). The head is a multiple of
     * WNR_BLOCK, which divides WNR_QUEUE_CAP, so the block does not wrap. Then, until the
     * output has faded in (since_reset stops there), scale by the fade-in gain: (q * 1.0)
     * * g is q * g, bit for bit. */
    wnr_wmac(identity, out, 0U, &queue[st->q_head], &identity[1], 0, WNR_BLOCK);
    st->q_head = (unsigned)ahead(st->q_head, WNR_BLOCK);
    for (n = 0U; n < WNR_BLOCK && st->since_reset < st->latency + WNR_RAMP; n++) {
        out[n] *= fade_in(st, st->since_reset);
        st->since_reset++;
    }
    st->q_count -= WNR_BLOCK;
    if (st->pending_mode >= 0) {
        /* Fade this block out, then start the new mode from the next block. */
        for (n = 0U; n < WNR_BLOCK; n++) {
            out[n] *= WNR_DIV_CONST((float)(WNR_BLOCK - n), (float)(WNR_BLOCK + 1));
        }
        restart(st, st->buf, st->pending_mode, 1);
    }
    return 0;
}

unsigned wnr_latency(const wnr_state *st)
{
    return st->latency;
}

unsigned wnr_mode_frame(int mode)
{
    return valid_mode(mode) != 0 ? modes[mode].frame : 0U;
}

unsigned wnr_mode_queue(int mode)
{
    return valid_mode(mode) != 0 ? modes[mode].queue : 0U;
}

unsigned wnr_state_size(void)
{
    return (unsigned)sizeof(wnr_state);
}

unsigned wnr_buffers_size(void)
{
    return (unsigned)sizeof(wnr_buffers);
}
