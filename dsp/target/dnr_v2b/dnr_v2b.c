/*
 * DNR v2b (WS6 stage B): NOT FOR RELEASE until benched (docs/bench/dnr-v2b.md).
 *
 * Five entry points, each reached by retargeting a stock callp (the patch sets in patches/dnr-v2b/;
 * call sites in analysis/dsp/NOTES.md 7.4 and 12.3, verified); all are our own code
 * (CLAUDE.md rule 5):
 *
 *   dnr_v2b(buf)      DNR call site 0x11809294. Wiener NR (WS5) for voice, and the stock
 *                     leaky-LMS DNR with v2a's -10/+10 dB scaling ("stage A") for CW and
 *                     data, unless the user overrides it.
 *   dnf_v2b(buf)      DNF call site 0x1180928C. The stock chain's +-0.9 clip, in every mode
 *                     as stock does, then WS5's DNF in place of the stock one.
 *   dnf_v2b_reset()   Start-up call to the stock DNF init 0x11807240 (0x11814FE8, before
 *                     GIE): sets up our state.
 *   dnf_v2b_int5()    INT5 call to the same init (0x11804118). It runs in interrupt
 *                     context, on every 3 kHz INT5 block while bits 12-15 of ID 0x70 are
 *                     set, so it can pre-empt dnf_v2b or dnr_v2b mid-block (NOTES 7.4). It
 *                     only raises a flag; dnf_v2b resets the DNF at its next block boundary.
 *   params_v2b()      Start-up call to the parameter initialiser 0x1180EF84 (0x11814FC0,
 *                     before GIE): runs it, then opens the gates of our IDs at once, so
 *                     no MAIN write to them is dropped (NOTES 12.3, 12.5).
 *
 * With all three calls into the stock DNF redirected, the stock DNF never runs and nothing
 * else in the stock image touches its RAM (NOTES 7.4, verified static). The link script
 * decides whether our state borrows that RAM (dnr_v2b.ld) or not (dnr_v2b_noborrow.ld).
 * Built with -DDNR_V2B_CANARY (dnr_v2b_canary), the image also fills that RAM with a
 * canary and mutes the output for good if it ever changes (bench, docs/bench/dnr-v2b.md).
 * Built with -DDNR_V2B_NLMS (dnr_v2b_nlms, WS11 D11.3), the NLMS kernel (dsp/target/
 * feat_nlms) can run in place of lms(): for ID 0x7B value 3, and for AUTO in CW and data
 * (dnr_path); see "NLMS" below. Without the flag the code is byte for byte stage B's.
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

/* Stock leaky-LMS DNR, void dnr_process(float *buf) (NOTES 8.1), and the parameter
 * initialiser, void (void) (NOTES 12.3); the link script defines both. */
extern void dnr_process(float *buf);
extern void stock_params_init(void);

void dnr_v2b(float *buf);
void dnf_v2b(float *buf);
void dnf_v2b_reset(void);
void dnf_v2b_int5(void);
void params_v2b(void);

/* field(id) = 0x1183200C + 2 id [verified, dsp_link.md 2]. */
#define PARAM(id) (*(volatile const short *)(0x1183200Cu + 2u * (unsigned)(id)))
/* The receiver drops a write unless the halfword at 0x1183210C + 2 id is non-zero
 * [verified, NOTES 12.2]. */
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
#ifdef DNR_V2B_NLMS
#define ALGO_NLMS   3 /* WS11 D11.3; asked of WS7 in issue #192 */
#endif

#define CLIP 0.9f /* 0x3F666666, the stock chain's clip (issue #60, point 5) */

/*
 * Run-time state, NOLOAD (the link script routes the sections; the patch set reserves
 * them). Nothing clears L2 at boot, so only `ready`, which is loaded with the image, may
 * be trusted before start() has run.
 */
static wnr_state wnr __attribute__((section(".far.wnr")));
static wnr_buffers wnr_buf __attribute__((section(".far.wnrbuf")));
static dnf_state dnf __attribute__((section(".far.dnf")));
static int in_wiener __attribute__((section(".far.hook")));
static volatile int dnf_reset_pending __attribute__((section(".far.hook")));
static int ready __attribute__((section(".fardata.hook"))) = 0;

#ifdef DNR_V2B_NLMS
/*
 * NLMS (WS11 D11.3). dnr_process calls lms() once per block, at 0x1180DC90, its only call
 * [verified, NOTES 8.1]; patches/dnr-v2b/dnr-v2b-nlms.toml retargets that callp to
 * lms_entry, which branches to the stock lms() 0x1180D900 when lms_select is 0 and to the
 * NLMS kernel otherwise. dnr_process is reached only through dnr_v2b, so lms_select is
 * always written in the same block before it is read.
 *
 * The kernel's 1,472-byte scratch is the start of wnr (the link script sets nlms_scratch
 * there). The two never run in the same block, and neither carries anything across a
 * switch: the kernel writes its scratch before reading it in every call (D11.2 proof), and
 * the first Wiener block after any other block re-initialises all of wnr (in_wiener).
 *
 * The weights and the previous error live in the stock DNR state that lms() and the NLMS
 * kernel share [verified, NOTES 8.1]. They are cleared whenever the kernel about to run is
 * not the one that adapted them last, so neither kernel inherits the other's weights.
 * Stage B never changes kernel, so with ID 0x7B at WIENER or LMS this is stage B.
 *
 * nlms_power is the kernel's smoothed regressor power ps (nlms-refined), carried across
 * blocks. The kernel takes ps at nlms_scratch+4 (dsp/target/feat_nlms/README.md), which is
 * inside wnr, so Wiener blocks overwrite it: nlms_power is the copy that persists. The NLMS
 * path writes it to scratch+4 before the call and reads it back after. (K, at scratch+0, is
 * written by lms_entry on every NLMS call.) The model zeroes ps in every full reset, with
 * the weights. The stock full reset is dnr_process's OFF->ON reset, after lms() [verified,
 * analysis/perf/NOTES.md 3.1 step 8: prev (u16 0x1182F5C6) == 0 and latched (u16
 * 0x1182F5C4) != 0]; it zeroes the weights and e_prev but cannot know ps, so the NLMS path
 * reads prev before the call and latched after it, and zeroes nlms_power exactly when that
 * reset ran. A kernel change zeroes it with the weights.
 */
#define DNR_WEIGHTS ((volatile float *)0x1182F7D8u) /* float[128] */
#define DNR_E_PREV  (*(volatile float *)0x1182F5BCu)
#define DNR_LATCHED (*(volatile unsigned short *)0x1182F5C4u) /* level used by this call */
#define DNR_PREV    (*(volatile unsigned short *)0x1182F5C6u) /* level of the call before */
#define DNR_TAPS    128
#define NLMS_PS     (((volatile float *)&wnr)[1]) /* nlms_scratch+4: the kernel's ps */

volatile int lms_select __attribute__((section(".far.hook")));     /* read by lms_entry */
static float nlms_power __attribute__((section(".far.hook")));     /* ps, between calls */
static int lms_last __attribute__((section(".far.hook")));         /* kernel that adapted last */

static void select_lms(int nlms)
{
    int i;

    if (nlms != lms_last) {
        for (i = 0; i < DNR_TAPS; i++) {
            DNR_WEIGHTS[i] = 0.0f;
        }
        DNR_E_PREV = 0.0f;
        nlms_power = 0.0f;
        lms_last = nlms;
    }
    lms_select = nlms;
}
#endif

#ifdef DNR_V2B_CANARY
/* The stock DNF's RAM, 0x11822000-0x11825C77 (NOTES 7.4), which this image leaves free. */
#define CANARY_RAM   ((volatile unsigned *)0x11822000u)
#define CANARY_WORDS (0x3C78u / 4u)
#define CANARY_SLICE 64u /* words checked per block: the whole range every 61 blocks */

static unsigned canary_pos __attribute__((section(".far.hook")));
static int canary_bad __attribute__((section(".far.hook")));

static unsigned canary_word(unsigned i)
{
    return 0xC5A50000u ^ i;
}

static void canary_fill(void)
{
    unsigned i;

    for (i = 0; i < CANARY_WORDS; i++) {
        CANARY_RAM[i] = canary_word(i);
    }
    canary_pos = 0;
    canary_bad = 0;
}

/* Check the next slice; once any word has changed, mute every block from then on. */
static void canary_check(float *buf)
{
    unsigned i;
    unsigned end = canary_pos + CANARY_SLICE;

    if (end > CANARY_WORDS) {
        end = CANARY_WORDS;
    }
    for (i = canary_pos; i < end; i++) {
        if (CANARY_RAM[i] != canary_word(i)) {
            canary_bad = 1;
        }
    }
    canary_pos = end == CANARY_WORDS ? 0u : end;
    if (canary_bad) {
        for (i = 0; i < BLOCK; i++) {
            buf[i] = 0.0f;
        }
    }
}
#endif

static void start(void)
{
#ifdef DNR_V2B_CANARY
    canary_fill();
#endif
    dnf_init(&dnf);
    dnf_reset_pending = 0;
    in_wiener = 0; /* the first Wiener block initialises wnr */
#ifdef DNR_V2B_NLMS
    lms_last = 0; /* the stock lms() is the one stock has been running */
    lms_select = 0;
    nlms_power = 0.0f;
#endif
    ready = 1;
}

#ifdef DNR_V2B_NLMS
#define PATH_STAGE_A 0
#define PATH_NLMS    1
#define PATH_WIENER  2

/* This block's path, from one read of each ID. AUTO (maintainer's decision, D11.3): Wiener
 * for voice, NLMS for CW and data, and stage A, as stock, while the class has not arrived.
 * LMS (2) is stage A always, NLMS (3) is NLMS always. */
static int dnr_path(int algo)
{
    int mode_class;

    if (algo == ALGO_WIENER) {
        return PATH_WIENER;
    }
    if (algo == ALGO_LMS) {
        return PATH_STAGE_A;
    }
    if (algo == ALGO_NLMS) {
        return PATH_NLMS;
    }
    mode_class = PARAM(ID_CLASS); /* AUTO, and any value we do not know */
    if (mode_class == CLASS_VOICE) {
        return PATH_WIENER;
    }
    return mode_class == 0 ? PATH_STAGE_A : PATH_NLMS;
}
#else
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
#endif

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

static void noise_reduction(float *buf)
{
#ifdef DNR_V2B_NLMS
    int path = dnr_path(PARAM(ID_ALGO)); /* decided once: MAIN may write meanwhile */

    if (path != PATH_WIENER) {
        in_wiener = 0; /* wnr may now be overwritten by the NLMS scratch */
        if (path == PATH_NLMS && PARAM(ID_DNR_LEVEL) != 0) {
            unsigned prev = DNR_PREV;

            select_lms(1);
            NLMS_PS = nlms_power;
            dnr_process(buf); /* no v2a wrapper: the kernel normalises its step */
            nlms_power = (prev == 0 && DNR_LATCHED != 0) ? 0.0f /* stock's OFF->ON reset ran */
                                                         : NLMS_PS;
            return;
        }
        select_lms(0); /* DNR off with NLMS selected runs as stage A, which bypasses */
        stage_a(buf);
        return;
    }
#else
    if (!use_wiener()) {
        in_wiener = 0;
        stage_a(buf);
        return;
    }
#endif
    if (!in_wiener) { /* entering Wiener: start clean, in the selected response */
        (void)wnr_init(&wnr, &wnr_buf, wiener_mode());
        in_wiener = 1;
    } else {
        (void)wnr_set_mode(&wnr, wiener_mode()); /* applied by the kernel between frames */
    }
    /* level 0 is a bypass; anything outside 0..15 leaves the block unchanged */
    (void)wnr_process(&wnr, buf, buf, PARAM(ID_DNR_LEVEL));
}

__attribute__((section(".text.hook"))) void dnr_v2b(float *buf)
{
    if (!ready) {
        start();
    }
    noise_reduction(buf);
#ifdef DNR_V2B_CANARY
    canary_check(buf); /* the DNR call is the chain's later one (0x11809294) */
#endif
}

void dnf_v2b(float *buf)
{
    int i;

    if (!ready) {
        start();
    }
    if (dnf_reset_pending) { /* raised by INT5 (dnf_v2b_int5); acted on between blocks */
        dnf_reset_pending = 0;
        dnf_init(&dnf);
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
    start();
}

/* Interrupt context: a single store, no call, no other state (NOTES 7.4). A set that lands
 * between dnf_v2b's test and its clear is covered by the reset that follows. */
void dnf_v2b_int5(void)
{
    dnf_reset_pending = 1;
}

/* Our IDs' gates, opened right after the stock initialiser has cleared the whole table and
 * opened its own 53 (NOTES 12.3), before GIE and the main loop. */
void params_v2b(void)
{
    stock_params_init();
    GATE(ID_CLASS) = 1;
    GATE(ID_ALGO) = 1;
    GATE(ID_RESPONSE) = 1;
    GATE(ID_DNF_SPEED) = 1;
}
