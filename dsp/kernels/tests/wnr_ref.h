/*
 * TEST ORACLE, NOT PART OF THE KERNEL. A frozen copy of the Wiener NR kernel as it was
 * before issue #95 split its state (include/wnr.h and src/wnr.c at integration 7e70dc6),
 * with every public name prefixed wnr_ref_ / WNR_REF_ so that it links beside the real
 * kernel. tests/test_wnr.c and lab/tests/test_lab_wnr_c.py run both on the same input and
 * require bit-identical output in every mode the kernel still has. Do not edit, except to
 * keep it compiling; it shares src/wnr_fft.c and src/wnr_tables.c with the kernel.
 */
#ifndef WNR_REF_H
#define WNR_REF_H

#define WNR_REF_BLOCK     48
#define WNR_REF_STEPS     5
#define WNR_REF_RAMP      48
#define WNR_REF_FRAME_MAX 512
#define WNR_REF_HOP_MAX   (WNR_REF_FRAME_MAX / 2)
#define WNR_REF_BINS_MAX  (WNR_REF_HOP_MAX + 1)
/* Largest output queue (WNR_REF_MODE_512_SPREAD: 432 pre-filled + one block). */
#define WNR_REF_QUEUE_CAP 480

enum { WNR_REF_MODE_512 = 0, WNR_REF_MODE_512_SPREAD = 1, WNR_REF_MODE_256 = 2, WNR_REF_MODES = 3 };
#define WNR_REF_MODE_DEFAULT WNR_REF_MODE_512

typedef struct wnr_ref_state {
    float frame[WNR_REF_FRAME_MAX];      /* last `frame` input samples */
    float work[WNR_REF_FRAME_MAX + 2];   /* windowed frame, then its spectrum (bins complex) */
    float noise[WNR_REF_BINS_MAX];       /* noise PSD estimate */
    float spp[WNR_REF_BINS_MAX];         /* smoothed speech-presence probability */
    float prev_g2_snr[WNR_REF_BINS_MAX]; /* G^2 * gamma of the previous frame */
    float overlap[WNR_REF_HOP_MAX];      /* second half of the previous output frame */
    float queue[WNR_REF_QUEUE_CAP];      /* output ring */
    float floor;                         /* strength of the frame in work */
    float oversub;
    unsigned frame_len; /* current mode's layout */
    unsigned hop;
    unsigned bins;
    unsigned stride; /* WNR_REF_FRAME_MAX / frame_len: step through the 512-point tables */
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
} wnr_ref_state;

/* Start in `mode` (an invalid mode returns -1 and starts in WNR_REF_MODE_DEFAULT); 0 on
 * success. */
int wnr_ref_init(wnr_ref_state *st, int mode);

/*
 * Request a mode change, applied at the end of the next block processed with a level of
 * 1..15. Returns -1 (and changes nothing) for an invalid mode. Requesting the current
 * mode cancels a pending change.
 */
int wnr_ref_set_mode(wnr_ref_state *st, int mode);

/*
 * Process one WNR_REF_BLOCK-sample block. `level` is the DNR setting: 0 is bypass (out = in,
 * no delay, state untouched), 1..15 select the strength, and anything else returns -1
 * with out = in. Returns 0 otherwise. Output is delayed by wnr_ref_latency() samples.
 * `in` and `out` may be the same buffer.
 */
int wnr_ref_process(wnr_ref_state *st, const float *in, float *out, int level);

/* Current mode's output delay in samples. */
unsigned wnr_ref_latency(const wnr_ref_state *st);
/* Layout of a mode, for harnesses (0 for an invalid mode). */
unsigned wnr_ref_mode_frame(int mode);
unsigned wnr_ref_mode_steps_per_block(int mode);
unsigned wnr_ref_mode_queue(int mode);
unsigned wnr_ref_state_size(void);

#endif /* WNR_REF_H */
