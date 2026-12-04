; WS11 D11.3: lms_entry, the dispatcher behind dnr_process's only lms() call (0x1180DC90).
;
; Our own code (CLAUDE.md rule 5). patches/dnr-v2b/dnr-v2b-nlms.toml retargets that callp
; here and links this file, then nlms_ktable.s, then dsp/target/feat_nlms/feat_nlms.s, at
; 0x11806B00 (the stock DNF's code, unreachable once stage B redirects its three calls;
; NOTES 7.4). Proof: tests/golden/test_dnr_v2b_nlms.py.
;
; dnr_v2b (dsp/target/dnr_v2b/dnr_v2b.c, -DDNR_V2B_NLMS) writes lms_select before every
; dnr_process call. 0 continues at the stock lms() 0x1180D900 (lms_stock), anything else at
; the NLMS kernel (nlms_lms, which follows the K table).
; - Stock path: entered exactly as the callp entered lms(). Every argument register (A4 B4
;   A6 B6 A8 B8 A10 B10 A11 A12), B3 (the return address), B14 and B15 are untouched; only
;   A0 is used, and stock lms(), perf-lms and perf-lms-dnroff all write A0 before reading it.
; - NLMS path: first stores K = nlms_ktable[min(level, 15)] to nlms_scratch+0, the kernel's
;   K input (dsp/target/feat_nlms/README.md). level is the u16 at *A11: A11 = 0x1182F5C4 at
;   the call, the level dnr_process latched for this block before calling lms()
;   [verified: analysis/perf/NOTES.md 3.1 step 1, patches/perf-lms/README.md]. The clamp is
;   process_block's (lab/ft991a_lab/nlms.py). It uses A0-A3 and B0, which the kernel treats
;   as scratch, and leaves every argument register, B3, B14 and B15 as they were.
; Link symbols: lms_select (dnr_v2b_nlms.layout), lms_stock = 0x1180D900, nlms_scratch
; (wnr). nlms_ktable (nlms_ktable.s) follows this code.

        .text
        .global lms_entry
lms_entry:
        mvkl    .s1     lms_select,a0
        mvkh    .s1     lms_select,a0
        ldw     .d1t1   *a0,a0
        nop     4
        [!a0]   b       .s1     lms_stock       ; stock lms() (BNOP cannot reach it)
        nop     5
        ldhu    .d1t1   *a11,a1                 ; the latched level
||      mvkl    .s1     nlms_ktable,a2
        mvkh    .s1     nlms_ktable,a2
||      mvkl    .s2     nlms_scratch,b0
        mvkh    .s2     nlms_scratch,b0
        nop     2
        cmpltu  .l1     15,a1,a0                ; level > 15: use 15
        [a0]    mvk     .s1     15,a1
        ldw     .d1t1   *+a2[a1],a3             ; K[level]
||      b       .s1     nlms_lms                ; lands after the store, over the table
        nop     4
        stw     .d2t1   a3,*b0                  ; nlms_scratch+0 = K
        .align  5
