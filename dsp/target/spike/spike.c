/*
 * WS6 D6.1 toolchain spike: a C version of WS4's DNR wrapper logic (patches/dnr-v2a/,
 * analysis/dsp/dnr_v2a.md 4.2). It is our own code. It is a compiler test, not a patch:
 * it exercises every part of the DNR call-site convention (analysis/dsp/NOTES.md 8.2):
 *
 *   - argument 1 in A4: 48 float32 samples, processed in place;
 *   - return address in B3, which must survive the call to dnr_process;
 *   - a callee-saved register that holds buf across that call;
 *   - float constants, a loop and a read of an absolute address (the DNR level).
 *
 * Built by dsp/target/build.sh with GCC for tic6x-elf (ADR 0007).
 */

#define BLOCK 48

/* Stock DNR, void dnr_process(float *buf), at 0x1180DA0C (NOTES 8.1); the link script
 * defines the symbol. */
extern void dnr_process(float *buf);

/* DNR level from MAIN, s16, 0 = off (NOTES 8.1, param_dnr_level). */
#define DNR_LEVEL (*(volatile const short *)0x11832096u)

void spike_wrap(float *buf);

void spike_wrap(float *buf)
{
    int i;

    if (DNR_LEVEL == 0) {
        dnr_process(buf);
        return;
    }
    for (i = 0; i < BLOCK; i++) {
        buf[i] *= 0.31622776f; /* -10 dB */
    }
    dnr_process(buf);
    for (i = 0; i < BLOCK; i++) {
        buf[i] *= 3.1622777f; /* +10 dB */
    }
}
