/*
 * Wiener noise reduction (FT-991A DNR v2 stage B), C99 kernel. WS5 D5.4.
 *
 * Specification: lab/ft991a_lab/wiener.py (the Python reference model). This kernel
 * matches it within the tolerances stated in lab/reports/d5.4-wiener-c-kernel.md.
 *
 * - float32 only, fixed sizes, no heap, no recursion, no global mutable state: all
 *   state lives in a caller-owned wnr_state, sized for the largest mode.
 * - Deterministic: the same input and calls give the same output on a given build.
 * - 48-sample blocks in and out. Each frame's work is split into WNR_STEPS steps; a
 *   mode runs some or all of them per block, which bounds the cost of any one block.
 *
 * Modes (a menu choice; wnr_set_mode). The default, WNR_MODE_DEFAULT, is WNR_MODE_512
 * (maintainer decision, 2026-12-02); it is also the menu default.
 *   WNR_MODE_512        512-point frames, whole frame in one block: 496 samples (41.3 ms).
 *   WNR_MODE_512_SPREAD 512-point frames, one step per block:     688 samples (57.3 ms).
 *   WNR_MODE_256        256-point frames, whole frame in one block: 240 samples (20.0 ms).
 *
 * A mode change is latched and applied at the end of the next processed block: that
 * block's output fades linearly to zero, the kernel restarts in the new mode (history,
 * noise estimate and output queue cleared), and its output fades in over WNR_RAMP samples
 * once the new latency has passed. See lab/reports/d5.4-wiener-c-kernel.md for why a
 * restart rather than a cross-fade.
 */
#ifndef WNR_H
#define WNR_H

#define WNR_BLOCK     48
#define WNR_STEPS     5
#define WNR_RAMP      48
#define WNR_FRAME_MAX 512
#define WNR_HOP_MAX   (WNR_FRAME_MAX / 2)
#define WNR_BINS_MAX  (WNR_HOP_MAX + 1)
/* Largest output queue (WNR_MODE_512_SPREAD: 432 pre-filled + one block). */
#define WNR_QUEUE_CAP 480

enum { WNR_MODE_512 = 0, WNR_MODE_512_SPREAD = 1, WNR_MODE_256 = 2, WNR_MODES = 3 };
#define WNR_MODE_DEFAULT WNR_MODE_512

typedef struct wnr_state {
    float frame[WNR_FRAME_MAX];      /* last `frame` input samples */
    float work[WNR_FRAME_MAX + 2];   /* windowed frame, then its spectrum (bins complex) */
    float noise[WNR_BINS_MAX];       /* noise PSD estimate */
    float spp[WNR_BINS_MAX];         /* smoothed speech-presence probability */
    float prev_g2_snr[WNR_BINS_MAX]; /* G^2 * gamma of the previous frame */
    float overlap[WNR_HOP_MAX];      /* second half of the previous output frame */
    float queue[WNR_QUEUE_CAP];      /* output ring */
    float floor;                     /* strength of the frame in work */
    float oversub;
    unsigned frame_len; /* current mode's layout */
    unsigned hop;
    unsigned bins;
    unsigned stride; /* WNR_FRAME_MAX / frame_len: step through the 512-point tables */
    unsigned steps_per_block;
    unsigned queue_len;
    unsigned latency;
    unsigned fill; /* new samples in frame since it last completed */
    unsigned frames_seen;
    unsigned q_head; /* index of the oldest queued sample */
    unsigned q_tail; /* index where the next sample is queued */
    unsigned q_count;
    unsigned since_reset; /* output samples since the last (re)start, saturating */
    int step;             /* next step of the frame in work; -1 when idle */
    int mode;
    int pending_mode; /* -1 when no change is waiting */
} wnr_state;

/* Start in `mode` (an invalid mode returns -1 and starts in WNR_MODE_DEFAULT); 0 on
 * success. */
int wnr_init(wnr_state *st, int mode);

/*
 * Request a mode change, applied at the end of the next block processed with a level of
 * 1..15. Returns -1 (and changes nothing) for an invalid mode. Requesting the current
 * mode cancels a pending change.
 */
int wnr_set_mode(wnr_state *st, int mode);

/*
 * Process one WNR_BLOCK-sample block. `level` is the DNR setting: 0 is bypass (out = in,
 * no delay, state untouched), 1..15 select the strength, and anything else returns -1
 * with out = in. Returns 0 otherwise. Output is delayed by wnr_latency() samples.
 * `in` and `out` may be the same buffer.
 */
int wnr_process(wnr_state *st, const float *in, float *out, int level);

/* Current mode's output delay in samples. */
unsigned wnr_latency(const wnr_state *st);
/* Layout of a mode, for harnesses (0 for an invalid mode). */
unsigned wnr_mode_frame(int mode);
unsigned wnr_mode_steps_per_block(int mode);
unsigned wnr_mode_queue(int mode);
unsigned wnr_state_size(void);

#endif /* WNR_H */
