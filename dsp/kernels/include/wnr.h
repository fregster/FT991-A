/*
 * Wiener noise reduction (FT-991A DNR v2 stage B), C99 kernel. WS5 D5.4.
 *
 * Specification: lab/ft991a_lab/wiener.py (the Python reference model). This kernel
 * matches it within the tolerances stated in lab/reports/d5.4-wiener-c-kernel.md.
 *
 * - float32 only, fixed sizes, no heap, no recursion, no global mutable state: all
 *   state lives in a caller-owned wnr_state.
 * - Deterministic: the same input gives the same output on a given build.
 * - 48-sample blocks in and out. Each frame's work is split into WNR_STEPS steps, and
 *   WNR_STEPS_PER_BLOCK of them run per block, so the cost of any one block is bounded.
 *
 * Build-time configuration (defaults in brackets):
 *   WNR_FRAME            256 or 512 [512]: frame size (hop is half of it).
 *   WNR_STEPS_PER_BLOCK  1..5 [1]: work steps per block; fewer means a lower worst-case
 *                        block cost and a longer latency (see wnr_latency()).
 */
#ifndef WNR_H
#define WNR_H

#ifndef WNR_FRAME
#define WNR_FRAME 512
#endif
#ifndef WNR_STEPS_PER_BLOCK
#define WNR_STEPS_PER_BLOCK 1
#endif

#define WNR_BLOCK 48
#define WNR_HOP   (WNR_FRAME / 2)
#define WNR_BINS  (WNR_HOP + 1)
#define WNR_STEPS 5
/* Blocks between a frame completing and its output being queued. */
#define WNR_DELAY ((WNR_STEPS + WNR_STEPS_PER_BLOCK - 1) / WNR_STEPS_PER_BLOCK - 1)
/* Pre-filled output queue: the least that never runs dry (gcd(HOP, 48) is 16 for both
 * frame sizes). The lab tests check it against the model's simulation. */
#define WNR_QUEUE   (WNR_HOP - 16 + WNR_BLOCK * WNR_DELAY)
#define WNR_LATENCY (WNR_QUEUE + WNR_HOP)
/* Before each block's output is taken the queue holds 48..QUEUE + 48 samples. */
#define WNR_QUEUE_CAP (WNR_QUEUE + WNR_BLOCK)

#if WNR_FRAME != 256 && WNR_FRAME != 512
#error "WNR_FRAME must be 256 or 512"
#endif
#if WNR_STEPS_PER_BLOCK < 1 || WNR_STEPS_PER_BLOCK > WNR_STEPS
#error "WNR_STEPS_PER_BLOCK must be 1..5"
#endif
#if WNR_DELAY >= WNR_HOP / WNR_BLOCK
#error "a frame must finish before the next one completes: raise WNR_STEPS_PER_BLOCK"
#endif

typedef struct wnr_state {
    float frame[WNR_FRAME];      /* last FRAME input samples */
    float work[WNR_FRAME + 2];   /* windowed frame, then its spectrum (BINS complex) */
    float power[WNR_BINS];       /* |X|^2 of the frame in work */
    float gain[WNR_BINS];        /* per-bin gain of the frame in work */
    float noise[WNR_BINS];       /* noise PSD estimate */
    float spp[WNR_BINS];         /* smoothed speech-presence probability */
    float prev_g2_snr[WNR_BINS]; /* G^2 * gamma of the previous frame */
    float overlap[WNR_HOP];      /* second half of the previous output frame */
    float queue[WNR_QUEUE_CAP];  /* output ring */
    float floor;                 /* strength of the frame in work */
    float oversub;
    unsigned fill; /* new samples in frame since it last completed */
    unsigned frames_seen;
    unsigned q_head; /* index of the oldest queued sample */
    unsigned q_tail; /* index where the next sample is queued */
    unsigned q_count;
    int step; /* next step of the frame in work; -1 when idle */
} wnr_state;

/* Reset to the start-up state: zero history, uninitialised noise estimate. */
void wnr_init(wnr_state *st);

/*
 * Process one WNR_BLOCK-sample block. `level` is the DNR setting: 0 is bypass (out = in,
 * no delay, state untouched), 1..15 select the strength, and anything else returns -1
 * with out = in. Returns 0 otherwise. Output is delayed by WNR_LATENCY samples.
 * `in` and `out` may be the same buffer.
 */
int wnr_process(wnr_state *st, const float *in, float *out, int level);

/* Build-time layout, for harnesses that load the kernel as a library. */
unsigned wnr_latency(void);
unsigned wnr_queue(void);
unsigned wnr_frame(void);
unsigned wnr_steps_per_block(void);
unsigned wnr_state_size(void);

#endif /* WNR_H */
