/*
 * DNR v2b (WS6 stage B): NOT FOR RELEASE until benched (docs/bench/dnr-v2b.md).
 *
 * Three entry points, each reached by retargeting a stock callp
 * (patches/dnr-v2b/dnr-v2b.toml); all are our own code (CLAUDE.md rule 5):
 *
 *   dnr_v2b(buf)      DNR call site 0x11809294. Wiener NR (WS5) for voice, and the stock
 *                     leaky-LMS DNR with v2a's -10/+10 dB scaling ("stage A") for CW and
 *                     data, unless the user overrides it.
 *   dnf_v2b(buf)      DNF call site 0x1180928C. The stock chain's +-0.9 clip, in every mode
 *                     as stock does, then WS5's DNF in place of the stock one.
 *   dnf_v2b_reset()   The two other calls to the stock DNF init 0x11807240 (0x11804118 and
 *                     0x11814FE8, in the start-up sequence): they now reset our DNF and
 *                     open the gates for our IDs, so the stock DNF's RAM is free.
 *
 * Every block is 48 float32 samples at 12 kHz in A4, processed in place (NOTES 8.2).
 * MAIN's values come from the parameter array (analysis/main/dsp_link.md): the DNR level
 * (ID 0x45, 0..15) and the DNF switch (ID 0x46) are stock; the four IDs 0x7A-0x7D are
 * agreed with WS7 in issue #84 (menu items 160 DNR RESPONSE, 161 DNF SPEED, 162 DNR
 * ALGORITHM), and 0 always means the default, so a value that has not arrived yet does
 * what stock does.
 */
#include "dnf.h"
#include "wnr.h"

#define BLOCK 48

/* Stock leaky-LMS DNR, void dnr_process(float *buf) (NOTES 8.1); dnr_v2b.ld defines it. */
extern void dnr_process(float *buf);

void dnr_v2b(float *buf);
void dnf_v2b(float *buf);
void dnf_v2b_reset(void);

/* field(id) = 0x1183200C + 2 id [verified, dsp_link.md 2]. */
#define PARAM(id) (*(volatile const short *)(0x1183200Cu + 2u * (unsigned)(id)))
/* The receiver drops a write unless the halfword at 0x1183210C + 2 id is non-zero
 * [inferred, dsp_link.md 2; WS2 issue #8]. */
#define GATE(id) (*(volatile short *)(0x1183210Cu + 2u * (unsigned)(id)))

#define ID_DNR_LEVEL 0x45 /* 0 = off, 1..15 */
#define ID_DNF       0x46 /* 0 = off, else on (the stock DNF tests non-zero) */
#define ID_CLASS     0x7A /* agreed (#84): 0 not sent, 1 voice, 2 CW, 3 data */
#define ID_ALGO      0x7B /* agreed (#84): 0 AUTO, 1 WIENER, 2 LMS */
#define ID_RESPONSE  0x7C /* agreed (#84): 0 NORMAL (512), 1 FAST (256) */
#define ID_DNF_SPEED 0x7D /* agreed (#84): 0 NORMAL, 1 SLOW, 2 FAST */

#define CLASS_VOICE 1
#define ALGO_WIENER 1
#define ALGO_LMS    2

#define CLIP 0.9f /* 0x3F666666, the stock chain's clip (issue #60, point 5) */

/*
 * Run-time state, NOLOAD (dnr_v2b.ld routes the sections; the patch set reserves them).
 * Nothing clears L2 at boot, so only `ready`, which is loaded with the image, may be
 * trusted before start() has run.
 */
static wnr_state wnr __attribute__((section(".far.wnr")));
static dnf_state dnf __attribute__((section(".far.dnf")));
static int in_wiener __attribute__((section(".far.hook")));
static int ready __attribute__((section(".fardata.hook"))) = 0;

/*
 * Let the link receiver accept our IDs. The stock start-up sequence clears the gate table
 * (the parameter initialiser, called at 0x11814FC0) and then calls the DNF init at
 * 0x11814FE8, which now reaches dnf_v2b_reset: so the gates are opened again every time,
 * before MAIN's first values arrive [call order verified; gate meaning inferred].
 */
static void open_gates(void)
{
    GATE(ID_CLASS) = 1;
    GATE(ID_ALGO) = 1;
    GATE(ID_RESPONSE) = 1;
    GATE(ID_DNF_SPEED) = 1;
}

static void start(void)
{
    open_gates();
    dnf_init(&dnf);
    in_wiener = 0; /* the first Wiener block initialises wnr */
    ready = 1;
}

static int use_wiener(void)
{
    int algo = PARAM(ID_ALGO);

    if (algo == ALGO_WIENER) {
        return 1;
    }
    if (algo == ALGO_LMS) {
        return 0;
    }
    return PARAM(ID_CLASS) == CLASS_VOICE; /* AUTO, and any value we do not know */
}

static int wiener_mode(void)
{
    return PARAM(ID_RESPONSE) == 1 ? WNR_MODE_256 : WNR_MODE_512;
}

static int dnf_speed(void)
{
    switch (PARAM(ID_DNF_SPEED)) {
    case 1:
        return DNF_SPEED_SLOW;
    case 2:
        return DNF_SPEED_FAST;
    default:
        return DNF_SPEED_NORMAL;
    }
}

/* Stage A: WS4's v2a wrapper (patches/dnr-v2a), in C as in dsp/target/spike. */
static void stage_a(float *buf)
{
    int i;

    if (PARAM(ID_DNR_LEVEL) == 0) {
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

__attribute__((section(".text.hook"))) void dnr_v2b(float *buf)
{
    if (!ready) {
        start();
    }
    if (!use_wiener()) {
        in_wiener = 0;
        stage_a(buf);
        return;
    }
    if (!in_wiener) { /* entering Wiener: start clean, in the selected response */
        (void)wnr_init(&wnr, wiener_mode());
        in_wiener = 1;
    } else {
        (void)wnr_set_mode(&wnr, wiener_mode()); /* applied by the kernel between frames */
    }
    /* level 0 is a bypass; anything outside 0..15 leaves the block unchanged */
    (void)wnr_process(&wnr, buf, buf, PARAM(ID_DNR_LEVEL));
}

void dnf_v2b(float *buf)
{
    int i;

    if (!ready) {
        start();
    }
    for (i = 0; i < BLOCK; i++) { /* strict, as stock: exactly +-0.9 passes unchanged */
        if (buf[i] > CLIP) {
            buf[i] = CLIP;
        } else if (buf[i] < -CLIP) {
            buf[i] = -CLIP;
        }
    }
    (void)dnf_set_speed(&dnf, dnf_speed());
    (void)dnf_process(&dnf, buf, buf, PARAM(ID_DNF) != 0);
}

void dnf_v2b_reset(void)
{
    if (!ready) {
        start();
        return;
    }
    open_gates();
    dnf_init(&dnf);
}
