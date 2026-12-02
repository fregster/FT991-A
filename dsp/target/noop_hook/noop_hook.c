/*
 * WS6 D6.3 no-op hook: the DNR call site's callp is retargeted here (the same one-word
 * patch WS4's v2a wrapper uses, analysis/dsp/NOTES.md 8.4). It is our own code.
 *
 * It runs the stock DNR, then an empty kernel, in the shape stage B will have: a real
 * call out to stock code (B3 and buf held across it in callee-saved state), then our
 * kernel on the same buffer. The kernel does nothing, so the audio must be bit-identical
 * to stock; any audible difference is an integration fault (boot loader, placement,
 * calling convention), isolated before any real kernel exists.
 *
 * Built by dsp/target/build.sh with GCC for tic6x-elf (ADR 0007).
 */

/* Stock DNR, void dnr_process(float *buf), at 0x1180DA0C (NOTES 8.1); the link script
 * defines the symbol. buf = 48 float32 samples, processed in place. */
extern void dnr_process(float *buf);

void noop_hook(float *buf);

/* The kernel slot. noipa keeps GCC from proving the call useless and deleting it, so
 * the hook's code has the same call structure a real kernel will. */
__attribute__((noipa)) static void kernel(float *buf)
{
    (void)buf;
}

/* The entry, in its own input section: the link script puts .text.hook first, so the
 * call site targets the start of the section (build.sh checks the entry address). */
__attribute__((section(".text.hook"))) void noop_hook(float *buf)
{
    dnr_process(buf);
    kernel(buf);
}
