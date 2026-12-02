/*
 * D6.2 placement image: links WS5's Wiener NR and DNF kernels, our runtime (dsp/target/rt)
 * and libgcc into the L2 layout of placement.ld, so the sizes, addresses and overlap
 * checks are real. It is a link-only image: no patch set loads it. Stage B (dnr-v2b)
 * replaces this entry with the real dispatcher and keeps the link script.
 */
#include "dnf.h"
#include "wnr.h"

/*
 * Run-time state, NOLOAD: the section names route it in placement.ld. Nothing clears L2
 * at boot, so its contents start undefined; the kernels' init functions set it up.
 */
static wnr_state wnr __attribute__((section(".far.wnr")));
static dnf_state dnf __attribute__((section(".far.dnf")));
/* Must start at 0, so it is loaded (with the image), not reserved. */
static int ready __attribute__((section(".fardata.hook"))) = 0;

/* Called in place of the stock DNR with the 48-sample block, like the no-op hook. */
__attribute__((section(".text.hook"))) void placement_hook(float *buf)
{
    if (!ready) {
        (void)wnr_init(&wnr, WNR_MODE_512);
        dnf_init(&dnf);
        ready = 1;
    }
    (void)wnr_process(&wnr, buf, buf, 10);
    (void)dnf_process(&dnf, buf, buf, 1);
}
