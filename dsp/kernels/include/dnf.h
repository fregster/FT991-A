/*
 * Digital notch filter (DNF, automatic notch): FTX-1-style normalised leaky LMS line
 * enhancer at 12 kHz, C99 kernel. WS5 D5.5.
 *
 * Specification: lab/ft991a_lab/dnf.py, class FtxDnf with FtxParams(taps=64, delay=128,
 * interpolate=False) (the Python reference model). This kernel matches it within the
 * tolerances stated in lab/reports/d5.5-dnf-c-kernel.md.
 *
 * For each sample n the predictor estimates x[n] from x[n-DELAY-TAPS+1 .. n-DELAY]. Steady
 * tones are predictable across the delay and voice and noise are not, so the prediction
 * error is the input with its tones removed. The update is normalised by the regressor
 * energy:  e = x[n] - w.r,  w = leak * w + (mu * e / max(r.r, floor)) * r.
 *
 * - float32 only, fixed sizes, no heap, no recursion, no global data (builds with GCC's
 *   -msdata=none; ADR 0007) and no library calls: all state lives in a caller-owned
 *   dnf_state.
 * - Deterministic: the same input gives the same output on a given build.
 * - 48-sample blocks in and out, no added delay.
 * - Switching on zeroes the predictor and fades from the dry input to the DNF output over
 *   DNF_FADE_SAMPLES (1 s). Switching off passes the input through at once.
 * - The speed (step size) can change at any time without a reset, for a menu setting.
 */
#ifndef DNF_H
#define DNF_H

#define DNF_BLOCK 48
#define DNF_TAPS  64
#define DNF_DELAY 128
/* Predictor input, oldest first: the regressor span plus the current block. */
#define DNF_LINE         (DNF_DELAY + DNF_TAPS - 1 + DNF_BLOCK)
#define DNF_FADE_SAMPLES 12000
/* Regressor-energy floor: below about -68 dBFS RMS adaptation slows. */
#define DNF_POWER_FLOOR 1e-5f

/* Speed setting: the normalised step mu, with leak 1 - mu / 1000. */
enum {
    DNF_SPEED_SLOW = 0,   /* mu 1e-4 */
    DNF_SPEED_NORMAL = 1, /* mu 3e-4, the default */
    DNF_SPEED_FAST = 2    /* mu 1e-3 */
};

typedef struct dnf_state {
    float weights[DNF_TAPS];
    float line[DNF_LINE];
    float gain; /* dry-to-wet fade, 0..1 */
    float mu;
    float leak;
    int on; /* the setting seen on the previous block */
    int speed;
} dnf_state;

/* sizeof(dnf_state), for the host tests' layout check. */
unsigned dnf_state_size(void);

/* Reset to the power-up state: off, speed DNF_SPEED_NORMAL, zero history. */
void dnf_init(dnf_state *st);

/*
 * Select the speed (one of DNF_SPEED_*). Takes effect from the next sample processed and
 * keeps the predictor as it is. Returns 0, or -1 (and changes nothing) for any other
 * value.
 */
int dnf_set_speed(dnf_state *st, int speed);

/*
 * Process one DNF_BLOCK-sample block. `on` is the DNF setting: 0 is off (out = in, state
 * untouched), 1 is on (a change from off zeroes the predictor and starts the fade), and
 * anything else returns -1 with out = in and the state untouched. Returns 0 otherwise.
 * `in` and `out` may be the same buffer.
 */
int dnf_process(dnf_state *st, const float *in, float *out, int on);

#endif /* DNF_H */
