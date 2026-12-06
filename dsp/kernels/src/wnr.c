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
 * buffers disjoint. It replaced the run-time memcpy, which copied a byte at a time; on
 * the DSP this is a hand-scheduled SPLOOP moving two words every 2 cycles. Arguments:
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

/* 1 / (n + 1) for the first frames n where n + 1 is a power of two, else 0. On the DSP a
 * division is an RCPSP estimate refined by Newton steps (src/wnr_div.h), whose result for
 * a power of two TI does not specify; a power of two is exact by multiplication, and
 * x * 2^-k equals x / 2^k bit for bit (WS10 D10.9 (a2)). */
static const float pow2_inverse[WNR_INIT_FRAMES] = {
    1.0f, 0.5f, 0.0f, 0.25f, 0.0f, 0.0f, 0.0f, 0.125f,
};

/*
 * The per-bin work of one frame (WS10 D10.9 (f)): the noise tracker and the gain, fused
 * (each bin touches only its own values, so bin k's update and gain may run together).
 * For k < bins:
 *
 * - the speech-presence-probability noise tracker (Gerkmann and Hendriks, 2012); in a
 *   start-up frame (startup != 0, the first WNR_INIT_FRAMES frames) the noise estimate is
 *   averaged instead: (noise * seen + p) * inverse when inverse is not 0, else divided by
 *   seen + 1, and spp is left unchanged;
 * - the decision-directed a-priori SNR and the floored Wiener gain, applied to the
 *   spectrum in place.
 *
 * On the DSP this is a hand-scheduled software-pipelined loop (below) with these float
 * operations in this order, every division the C674x sequence of src/wnr_div.h and expf
 * the runtime's (dsp/target/rt/expf.c), each branch a select;
 * tests/golden/test_wnr_cycles.py proves it (translation validation). The main loop runs
 * with interrupts enabled and an interrupt completes every issued instruction early, so the
 * loop is single-assignment code: no register is read after a write to it has issued.
 */
#ifdef __TMS320C6X__
/* The runtime expf's constants (dsp/target/rt/expf.c), the same literals. */
#define EXP_LOG2E  1.44269504f
#define EXP_LN2_HI 6.93145752e-1f
#define EXP_LN2_LO 1.42860677e-6f
#define EXP_X_MAX  88.7228394f
#define EXP_X_MIN  -103.972084f
void wnr_bins(float *work, float *noise, float *spp, float *prev, size_t bins, float oversub,
              float gain_floor, int startup, float seen, float inverse);
/* WNR_BINS_KERNEL begin (generated) */
static const union {
    float f;
    unsigned u;
} wnr_bin_k[] __attribute__((used)) = {
    {.f = WNR_ALPHA_DD},                   /* ALPHA */
    {.f = 1.0f / 120.0f},                  /* C120 */
    {.f = 1.0f / 24.0f},                   /* C24 */
    {.f = 1.0f / 5040.0f},                 /* C5040 */
    {.f = 1.0f / 6.0f},                    /* C6 */
    {.f = 1.0f / 720.0f},                  /* C720 */
    {.f = WNR_SPP_CAP},                    /* CAP */
    {.f = 0.5f},                           /* HALF */
    {.u = 0x7F800000U},                    /* INF */
    {.f = EXP_LN2_HI},                     /* LN2HI */
    {.f = EXP_LN2_LO},                     /* LN2LO */
    {.f = EXP_LOG2E},                      /* LOG2E */
    {.f = WNR_NOISE_SMOOTH},               /* NS */
    {.f = 1.0f + WNR_XI_H1},               /* ONEXI */
    {.f = 1.0f - WNR_ALPHA_DD},            /* ONE_ALPHA */
    {.f = 1.0f - WNR_NOISE_SMOOTH},        /* ONE_NS */
    {.f = 1.0f - WNR_SPP_SMOOTH},          /* ONE_SPPS */
    {.u = 0x1F800000U},                    /* P2M64 */
    {.f = WNR_XI_H1 / (1.0f + WNR_XI_H1)}, /* RATIO */
    {.u = 0x80000000U},                    /* SIGN */
    {.f = WNR_SPP_SMOOTH},                 /* SPPS */
    {.f = TINY},                           /* TINY */
    {.f = WNR_XI_MIN},                     /* XIMIN */
    {.f = EXP_X_MAX},                      /* XMAX */
    {.f = EXP_X_MIN},                      /* XMIN */
    {.f = 0.0f},                           /* ZERO */
};
/* clang-format off */
__asm__(
    "\t.pushsection .text\n"
    "\t.global wnr_bins\n"
    "wnr_bins:\n"
    "\taddk .s2 -56,b15\n"
    "\t|| mvkl .s1 wnr_bin_k,a29\n"
    "\t|| mvk .l1 0,a31\n"
    "\t|| mvk .l2 0,b31\n"
    "\tstdw .d2t2 b3:b2,*+b15[1]\n"
    "\t|| mvkh .s1 wnr_bin_k,a29\n"
    "\t|| mvk .l1 0,a30\n"
    "\t|| mvk .l2 0,b30\n"
    "\tset .s1 a31,23,29,a31\n"
    "\tset .s1 a30,30,30,a30\n"
    "\tmvk .s1 -24,a26\n"
    "\t|| addsp .l1 a12,a31,a3\n"
    "\tmvk .s1 -20,a27\n"
    "\tadd .l1x a27,b4,a27\n"
    "\tmvk .l2 0,b3\n"
    "\trcpsp .s1 a3,a5\n"
    "\tmpysp .m1 a3,a5,a7\n"
    "\tstdw .d2t1 a11:a10,*+b15[2]\n"
    "\tstdw .d2t1 a13:a12,*+b15[3]\n"
    "\tstdw .d2t1 a15:a14,*+b15[4]\n"
    "\tsubsp .l1 a30,a7,a7\n"
    "\tstdw .d2t2 b11:b10,*+b15[5]\n"
    "\tstdw .d2t2 b13:b12,*+b15[6]\n"
    "\tmv .l2x a29,b29\n"
    "\tmpysp .m1 a5,a7,a5\n"
    "\tset .s2 b31,23,29,b31\n"
    "\tset .s2 b30,30,30,b30\n"
    "\tmv .l2x a10,b28\n"
    "\tmpysp .m1 a3,a5,a7\n"
    "\tmv .l1 a8,a28\n"
    "\tmv .l2 b8,b27\n"
    "\tmv .l1 a12,a24\n"
    "\tsubsp .l1 a30,a7,a7\n"
    "\tmv .s2 b10,b1\n"
    "\tadd .s2x 6,a8,b0\n"
    "\tadd .l2x -16,a6,b26\n"
    "\tmpysp .m1 a5,a7,a25\n"
    "\tadd .l2x -8,a4,b25\n"
    "\tadd .l1x a26,b6,a26\n"
    "\tcmpeqsp .s2 b12,b3,b2\n"
    "\t[!b2] mv .l1x b12,a25\n"
    ".Lwnr_bins_loop:\n"
    "\t[!a0] mv .l1 a16,a12\n"
    "\t|| mpysp .m2 b23,b13,b10\n"
    "\t|| ldw .d1t2 *a27++[1],b5\n"
    "\t|| subsp .l2 b30,b5,b11\n"
    "\trcpsp .s1 a12,a7\n"
    "\t|| ldw .d1t1 *+a29[9],a15\n"
    "\tmpysp .m1 a12,a7,a17\n"
    "\t|| intsp .l1 a8,a4\n"
    "\t|| ldw .d1t1 *+a29[10],a5\n"
    "\t|| addsp .s1 a4,a5,a16\n"
    "\tmpysp .m2x b9,a9,b13\n"
    "\t|| mpysp .m1 a14,a6,a14\n"
    "\taddsp .l2 b31,b10,b9\n"
    "\t|| ldw .d1t2 *+a29[12],b10\n"
    "\t|| mpysp .m2 b17,b11,b11\n"
    "\tldw .d1t2 *+a29[15],b5\n"
    "\t|| mpysp .m2x b5,a24,b17\n"
    "\tsubsp .l1 a30,a17,a6\n"
    "\t|| mpysp .m1 a4,a15,a10\n"
    "\t|| mv .d2x a10,b12\n"
    "\t|| ldw .d1t2 *+a29[7],b18\n"
    "\tmpysp .m1 a4,a5,a15\n"
    "\t|| mpysp .m2x b12,a16,b4\n"
    "\t|| addsp .l2 b13,b4,b13\n"
    "\trcpsp .s2 b9,b11\n"
    "\t|| mpysp .m2 b16,b11,b3\n"
    "\t|| mpysp .m1 a11,a14,a4\n"
    "\t|| mv .d1x b3,a11\n"
    "\tmpysp .m2 b9,b11,b17\n"
    "\t|| addsp .l2x b17,a9,b16\n"
    "\t|| ldw .d1t1 *a26++[1],a16\n"
    "\tmpysp .m1 a7,a6,a13\n"
    "\t|| subsp .l1 a3,a10,a10\n"
    "\t|| mpysp .m2x b10,a13,b19\n"
    "\t|| ldw .d1t2 *+a29[0],b10\n"
    "\taddsp .l2 b18,b4,b5\n"
    "\t|| mpysp .m2 b5,b13,b13\n"
    "\t|| ldw .d1t2 *+a29[25],b4\n"
    "\tlddw .d2t1 *b25++[1],a7:a6\n"
    "\t|| subsp .l2x b3,a31,b18\n"
    "\t|| subsp .l1 a30,a4,a17\n"
    "\tlddw .d2t1 *-b25[1],a5:a4\n"
    "\t|| subsp .l2 b30,b17,b17\n"
    "\t|| ldw .d1t2 *+a29[14],b20\n"
    "\tmpysp .m1 a12,a13,a15\n"
    "\t|| subsp .l1 a10,a15,a10\n"
    "\t|| ldw .d1t1 *+a29[3],a12\n"
    "\t|| mpysp .m2x b16,a25,b16\n"
    "\tmpysp .m2 b12,b5,b13\n"
    "\t|| addsp .l2 b19,b13,b5\n"
    "\tcmpltsp .s2 b18,b4,b2\n"
    "\t|| mpysp .m2x b10,a16,b19\n"
    "\t|| mpysp .m1 a14,a17,a14\n"
    "\tmpysp .m1 a7,a7,a6\n"
    "\t|| mpysp .m2 b11,b17,b17\n"
    "\t|| [b2] mv .l2 b4,b18\n"
    "\tsubsp .l1 a30,a15,a15\n"
    "\t|| mpysp .m1 a4,a4,a16\n"
    "\t|| ldw .d1t1 *+a29[5],a7\n"
    "\t|| add .s1x -2,b0,a4\n"
    "\t|| mpysp .m2 b20,b18,b4\n"
    "\tmpysp .m1 a10,a12,a12\n"
    "\t|| addsp .l2 b31,b13,b11\n"
    "\t|| [b1] mv .s2 b16,b5\n"
    "\t|| cmpltu .l1 a4,a28,a0\n"
    "\t|| ldw .d1t2 *+a29[21],b13\n"
    "\t|| mv .s1x b7,a4\n"
    "\t[a0] stw .d1t2 b5,*-a27[1]\n"
    "\t|| mpysp .m2 b27,b5,b10\n"
    "\t|| mpysp .m1 a4,a14,a14\n"
    "\tmpysp .m2 b9,b17,b16\n"
    "\t|| lddw .d2t1 *-b25[7],a5:a4\n"
    "\t|| mvk .s2 191,b23\n"
    "\tmpysp .m1 a13,a15,a6\n"
    "\t|| addsp .l1 a16,a6,a13\n"
    "\t|| addsp .l2 b19,b4,b7\n"
    "\t|| lddw .d2t2 *-b25[7],b5:b4\n"
    "\taddsp .l1 a7,a12,a12\n"
    "\t|| mpysp .m2 b12,b11,b19\n"
    "\t|| ldw .d1t1 *+a29[22],a7\n"
    "\t|| ldw .d2t2 *+b29[22],b12\n"
    "\tldw .d1t1 *+a29[1],a15\n"
    "\t|| ldw .d2t2 *b26++[1],b11\n"
    "\t|| cmpltsp .s2 b10,b13,b2\n"
    "\t|| cmpltsp .s1x a14,b28,a0\n"
    "\tldw .d1t1 *+a29[19],a16\n"
    "\t|| subsp .l2 b30,b16,b16\n"
    "\t|| ldw .d2t2 *+b29[20],b13\n"
    "\t|| [b2] mv .s2 b13,b10\n"
    "\t|| [a0] mv .s1x b28,a14\n" /* not .L1: ADDSP .L1 3 cycles before (SPRUFE8B 3.8.12) */
    "\tmpysp .m1 a13,a6,a6\n"
    "\t|| ldw .d1t1 *+a29[18],a4\n"
    "\t|| rcpsp .s2 b10,b18\n"
    "\tmpysp .m1 a10,a12,a12\n"
    "\t|| addsp .l2 b31,b19,b5\n"
    "\t|| mvk .s2 126,b22\n"
    "\t|| mpysp .m2 b10,b18,b20\n"
    "\t|| mv .d1x b7,a13\n"
    "\t|| add .d2 b8,b23,b23\n" /* .D2 and early: no ADDSP 3 cycles before (SPRUFE8B 3.8.12) */
    "\tmvk .s2 127,b19\n"
    "\t|| ldw .d1t2 *+a29[6],b4\n"
    "\t|| cmpltsp .s1 a13,a7,a0\n"
    "\t|| mpysp .m1 a14,a14,a7\n"
    "\t|| mpysp .m2x b4,a14,b21\n"
    "\t|| add .l1x 0,b0,a13\n"
    "\tadd .l2 b8,b19,b17\n"
    "\t|| mpysp .m2 b17,b16,b12\n"
    "\t|| ldw .d1t2 *+a29[16],b16\n"
    "\t|| [a0] mv .d2 b12,b7\n"
    "\t|| mpysp .m1 a5,a14,a13\n"
    "\t|| cmpltu .l1 a13,a28,a0\n"
    "\txor .l1 a6,a16,a5\n"
    "\t|| ldw .d1t1 *+a29[11],a14\n"
    "\t|| shl .s2 b17,23,b6\n"
    "\t|| mv .d2 b6,b13\n"
    "\t|| mpysp .m2 b13,b11,b17\n"
    "\tmpysp .m1 a5,a4,a3\n"
    "\t|| addsp .s1 a15,a12,a12\n"
    "\t|| mpysp .m2 b5,b6,b9\n"
    "\t|| shl .s2 b23,23,b22\n"
    "\t|| ldw .d1t2 *+a29[17],b23\n"
    "\t|| add .l2 b8,b22,b24\n"
    "\t|| mv .d2x a3,b6\n"
    "\t|| mv .l1x b9,a4\n"
    "\tmpysp .m2 b5,b22,b24\n"
    "\t|| shl .s2 b24,23,b20\n"
    "\t|| cmpeqsp .s1 a4,a31,a1\n"
    "\t|| lddw .d2t1 *-b25[4],a7:a6\n"
    "\t|| subsp .l2 b30,b20,b22\n"
    "\t|| addsp .l1x a31,b7,a11\n"
    "\t|| mpysp .m1 a7,a11,a15\n"
    "\tmpysp .m2 b5,b20,b5\n"
    "\t|| [a1] mv .l2x a31,b12\n"
    "\t|| lddw .d2t1 *-b25[4],a5:a4\n"
    "\t|| add .l1x 0,b0,a16\n"
    "\tldw .d1t1 *+a29[7],a16\n"
    "\t|| mpysp .m2 b16,b12,b16\n"
    "\t|| cmpgtsp .s2 b12,b4,b2\n"
    "\t|| mv .d2 b12,b20\n"
    "\t|| cmpltu .l1 a16,a28,a1\n"
    "\tmpysp .m1 a3,a14,a17\n"
    "\t|| ldw .d1t1 *+a29[2],a20\n"
    "\t|| add .s1x 0,b0,a13\n"
    "\t|| [a1] stw .d2t2 b21,*-b25[14]\n"
    "\t|| mv .s2x a13,b21\n"
    "\tmpysp .m1 a10,a12,a12\n"
    "\t|| mpysp .m2 b24,b23,b21\n"
    "\t|| ldw .d1t1 *+a27[0],a13\n"
    "\t|| rcpsp .s1 a11,a14\n"
    "\t|| cmpltu .l1 a13,a28,a0\n"
    "\t|| [a0] stw .d2t2 b21,*-b25[13]\n"
    "\t|| [b2] mv .l2 b4,b20\n"
    "\tldw .d1t1 *+a29[25],a6\n"
    "\t|| mpysp .m2x b5,a30,b23\n"
    "\t|| ldw .d2t2 *+b29[24],b5\n"
    "\t|| mpysp .m1 a7,a7,a7\n"
    "\t|| add .l1x -3,b0,a18\n"
    "\tmvk .s1 -126,a22\n"
    "\t|| ldw .d1t2 *+a29[25],b18\n"
    "\t|| ldw .d2t1 *+b29[23],a4\n"
    "\t|| addsp .s2 b17,b16,b22\n"
    "\t|| mpysp .m1 a4,a4,a5\n"
    "\t|| cmpltu .l1 a18,a28,a1\n"
    "\t|| mpysp .m2 b18,b22,b17\n"
    "\tldw .d1t1 *+a29[21],a16\n"
    "\t|| subsp .l1 a17,a16,a21\n"
    "\t|| addsp .s1 a17,a16,a19\n"
    "\t|| cmpgt .l2 b8,b19,b2\n"
    "\t|| ldw .d2t2 *+b29[8],b19\n"
    "\t|| mpysp .m1 a11,a14,a18\n"
    "\tldw .d1t1 *+a27[4],a12\n"
    "\t|| addsp .l1 a20,a12,a20\n"
    "\t|| mv .s1x b8,a23\n"
    "\t[b0] b .s2 .Lwnr_bins_loop\n" /* ii = 47: this cycle was added for SPRUFE8B 3.8.12 */
    "\t|| add .l2 -1,b0,b0\n"
    "\t|| cmplt .l1 a23,a22,a2\n"
    "\t[b2] mv .s2 b23,b9\n"
    "\t|| ldw .d1t2 *+a29[13],b23\n"
    "\t|| mv .d2x a9,b16\n"
    "\tcmpltsp .s1 a17,a6,a2\n"
    "\t|| [a2] mv .l2 b21,b9\n"
    "\t|| cmpltsp .s2 b13,b5,b2\n"
    "\t|| mv .d1x b13,a5\n"
    "\t|| addsp .l1 a5,a7,a9\n"
    "\t|| [!b1] mv .d2 b22,b11\n"
    "\t|| mpysp .m2 b10,b17,b5\n"
    "\t[a2] mv .l1 a21,a19\n"
    "\t|| ldw .d1t1 *+a29[4],a4\n"
    "\t|| [b2] mv .l2 b18,b9\n"
    "\t|| cmpgtsp .s1 a5,a4,a1\n"
    "\t|| cmpgtsp .s2 b22,b4,b2\n"
    "\t|| [a1] stw .d2t2 b11,*-b26[1]\n"
    "\tsptrunc .l1 a19,a8\n"
    "\t|| mpysp .m1 a10,a20,a5\n"
    "\t|| mv .d2x a8,b8\n"
    "\t|| [a1] mv .l2 b19,b9\n"
    "\t|| cmpeqsp .s1 a5,a5,a0\n"
    "\t|| [b2] mv .s2 b20,b12\n"
    "\t|| [a0] stw .d1t1 a15,*-a26[2]\n"
    "\tcmpgtsp .s1 a12,a16,a0\n"
    "\t|| [a0] mv .l2 b9,b13\n"
    "\t|| subsp .s2 b31,b12,b9\n"
    "\t|| mpysp .m2x b12,a13,b4\n"
    "\t|| subsp .l1 a30,a18,a6\n"
    "\tlddw .d2t2 *+b15[1],b3:b2\n"
    "\tlddw .d2t1 *+b15[2],a11:a10\n"
    "\tlddw .d2t1 *+b15[3],a13:a12\n"
    "\tlddw .d2t1 *+b15[4],a15:a14\n"
    "\tlddw .d2t2 *+b15[5],b11:b10\n"
    "\tlddw .d2t2 *+b15[6],b13:b12\n"
    "\t|| addk .s2 56,b15\n"
    "\tbnop .s2 b3,5\n"
    "\t.popsection\n");
/* clang-format on */
/* WNR_BINS_KERNEL end */
#else
static void wnr_bins(float *work, float *noise, float *spp, float *prev, size_t bins, float oversub,
                     float gain_floor, int startup, float seen, float inverse)
{
    const float ratio = WNR_XI_H1 / (1.0f + WNR_XI_H1);
    size_t k;
    for (k = 0U; k < bins; k++) {
        float re = work[2U * k];
        float im = work[2U * k + 1U];
        float p = re * re + im * im;
        float n = noise[k];
        float gamma;
        float ml;
        float xi;
        float g;
        if (startup != 0) {
            float sum = n * seen + p;
            n = inverse != 0.0f ? sum * inverse : WNR_DIV(sum, seen + 1.0f);
        } else {
            float snr = WNR_DIV(p, n > TINY ? n : TINY);
            float denominator = 1.0f + (1.0f + WNR_XI_H1) * WNR_EXPF(-snr * ratio);
            /* At a click expf underflows and the denominator is exactly 1; the presence
             * must then be exactly 1 too, or (1 - presence) * p leaks a huge power into
             * the noise estimate (analysis/perf/NOTES.md §9.4). */
            float presence = denominator == 1.0f ? 1.0f : WNR_DIV(1.0f, denominator);
            float expected;
            spp[k] = WNR_SPP_SMOOTH * spp[k] + (1.0f - WNR_SPP_SMOOTH) * presence;
            if (spp[k] > WNR_SPP_CAP && presence > WNR_SPP_CAP) {
                presence = WNR_SPP_CAP; /* never let the estimate freeze */
            }
            expected = (1.0f - presence) * p + presence * n;
            n = WNR_NOISE_SMOOTH * n + (1.0f - WNR_NOISE_SMOOTH) * expected;
        }
        noise[k] = n;
        n = oversub * n;
        if (n < TINY) {
            n = TINY;
        }
        gamma = WNR_DIV(p, n);
        ml = gamma - 1.0f;
        if (ml < 0.0f) {
            ml = 0.0f;
        }
        xi = WNR_ALPHA_DD * prev[k] + (1.0f - WNR_ALPHA_DD) * ml;
        if (xi < WNR_XI_MIN) {
            xi = WNR_XI_MIN;
        }
        g = WNR_DIV(xi, 1.0f + xi);
        if (g < gain_floor) {
            g = gain_floor;
        }
        prev[k] = g * g * gamma;
        work[2U * k] = re * g;
        work[2U * k + 1U] = im * g;
    }
}
#endif

/* The per-bin work of a frame; the start-up average runs for the first WNR_INIT_FRAMES
 * frames (frames_seen saturates there). */
static void per_bin(wnr_state *st, int level)
{
    unsigned seen = st->frames_seen;
    unsigned startup = seen < WNR_INIT_FRAMES ? 1U : 0U;
    /* outside start-up wnr_bins ignores seen and inverse; one call path keeps the code small */
    wnr_bins(st->work, st->noise, st->spp, st->prev_g2_snr, st->bins, wnr_oversub[level - 1],
             wnr_gain_floor[level - 1], (int)startup, (float)seen,
             pow2_inverse[startup != 0U ? seen : 0U]);
    st->frames_seen =
        seen + startup; /* only its first values matter; saturating avoids wrap-around */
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
    per_bin(st, level);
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
