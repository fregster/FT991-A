/*
 * Wiener noise reduction (FT-991A DNR v2 stage B), C99 kernel. WS5 D5.4.
 *
 * Specification: lab/ft991a_lab/wiener.py (the Python reference model). This kernel
 * matches it within the tolerances stated in lab/reports/d5.4-wiener-c-kernel.md.
 *
 * - float32 only, fixed sizes, no heap, no recursion, no global mutable state: all
 *   state lives in two caller-owned objects, sized for the largest mode (below).
 * - Deterministic: the same input and calls give the same output on a given build.
 * - 48-sample blocks in and out. A frame is processed whole in the block that completes
 *   it.
 *
 * Modes (a menu choice, item 160 DNR RESPONSE; wnr_set_mode). The default,
 * WNR_MODE_DEFAULT, is WNR_MODE_512 (maintainer decision, 2026-12-02).
 *   WNR_MODE_512  NORMAL: 512-point frames: 496 samples (41.3 ms).
 *   WNR_MODE_256  FAST:   256-point frames: 240 samples (20.0 ms).
 *
 * A mode change is latched and applied at the end of the next processed block: that
 * block's output fades linearly to zero, the kernel restarts in the new mode (history,
 * noise estimate and output queue cleared), and its output fades in over WNR_RAMP samples
 * once the new latency has passed. See lab/reports/d5.4-wiener-c-kernel.md for why a
 * restart rather than a cross-fade.
 *
 * Memory (issue #95). The state is split in two objects so that an integration can place
 * them in two separate free regions: a wnr_state (the core: input history, FFT work area
 * and the per-bin estimates) and a wnr_buffers (the output ring). wnr_init stores the
 * wnr_buffers pointer in the wnr_state; it is the only link between the two, and nothing
 * else ever points from one into the other. Neither object needs more than 4-byte
 * alignment.
 *
 *   object        sizeof, GCC 16.2.0 tic6x -O2   alignment   budget (issue #95)
 *   wnr_state     6,224 B                        4           WNR_STATE_BUDGET   7,020 B
 *   wnr_buffers   1,152 B                        4           WNR_BUFFERS_BUDGET 2,040 B
 *
 * Before #95 one wnr_state of 10,204 B held both. The 2,828 B saved come from (1) dropping
 * the internal 512-point "spread" mode (maintainer decision, #95), whose 432-sample queue
 * set the ring at 480 floats (now 288); and (2) using the FFT work area between frames,
 * which is free now that a frame is processed in the block that completes it: its second
 * half collects the new input (so the 512-float input frame becomes a 256-float history)
 * and its first half keeps the overlap (so there is no overlap buffer). The output is
 * bit-identical to the pre-#95 kernel in both remaining modes (tests).
 */
#ifndef WNR_H
#define WNR_H

#define WNR_BLOCK     48
#define WNR_RAMP      48
#define WNR_FRAME_MAX 512
#define WNR_HOP_MAX   (WNR_FRAME_MAX / 2)
#define WNR_BINS_MAX  (WNR_HOP_MAX + 1)
/* Largest output queue (WNR_MODE_512: 240 pre-filled + one block). */
#define WNR_QUEUE_CAP 288

/* The two placements of issue #95 without the stock DNF's RAM, checked at compile time in
 * src/wnr.c. Region B (0x11835FC0-0x11837FFF, 8,256 B) less dnf_state (1,232 B) and the
 * dispatcher's 4-B flag; and what region A (0x1181EC00-0x11821FFF, 13,312 B) has left
 * after the 11,268 loaded bytes of WS6's dnr_v2b image built with this kernel, rounded up
 * to 8-byte alignment. (#95 assumed 10,300 loaded bytes, from the D6.2 stand-in; the real
 * image is larger.) */
#define WNR_STATE_BUDGET   7020
#define WNR_BUFFERS_BUDGET 2040

enum { WNR_MODE_512 = 0, WNR_MODE_256 = 1, WNR_MODES = 2 };
#define WNR_MODE_DEFAULT WNR_MODE_512

/* The output side: placed by the caller, linked to its wnr_state by wnr_init. */
typedef struct wnr_buffers {
    float queue[WNR_QUEUE_CAP]; /* output ring */
} wnr_buffers;

/* The core. */
typedef struct wnr_state {
    float history[WNR_HOP_MAX]; /* the previous hop of input */
    /* Between frames, [0, hop) holds the overlap (the second half of the last output
     * frame, windowed) and [hop, hop + fill) collects the new input. When a frame
     * completes: the windowed frame, then its spectrum (bins complex), then the output
     * frame. */
    float work[WNR_FRAME_MAX + 2];
    float noise[WNR_BINS_MAX];       /* noise PSD estimate */
    float spp[WNR_BINS_MAX];         /* smoothed speech-presence probability */
    float prev_g2_snr[WNR_BINS_MAX]; /* G^2 * gamma of the previous frame */
    wnr_buffers *buf;                /* set by wnr_init, never changed */
    unsigned frame_len;              /* current mode's layout */
    unsigned hop;
    unsigned bins;
    unsigned stride; /* WNR_FRAME_MAX / frame_len: step through the 512-point tables */
    unsigned queue_len;
    unsigned latency;
    unsigned fill; /* new samples in work since the last frame */
    unsigned frames_seen;
    unsigned q_head; /* index of the oldest queued sample */
    unsigned q_tail; /* index where the next sample is queued */
    unsigned q_count;
    unsigned since_reset; /* output samples since the last (re)start, saturating */
    int mode;
    int pending_mode; /* -1 when no change is waiting */
} wnr_state;

/* Start in `mode` with the output side in `buf` (an invalid mode returns -1 and starts in
 * WNR_MODE_DEFAULT); 0 on success. `buf` must stay valid while `st` is in use. */
int wnr_init(wnr_state *st, wnr_buffers *buf, int mode);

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
unsigned wnr_mode_queue(int mode);
/* sizeof(wnr_state) and sizeof(wnr_buffers). */
unsigned wnr_state_size(void);
unsigned wnr_buffers_size(void);

#endif /* WNR_H */
