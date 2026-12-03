; WS11 D11.3: lms_entry, the dispatcher behind dnr_process's only lms() call (0x1180DC90).
;
; Our own code (CLAUDE.md rule 5). patches/dnr-v2b/dnr-v2b-nlms.toml retargets that callp
; here and links this file, then dsp/target/feat_nlms/feat_nlms.s, at 0x11806B00 (the
; stock DNF's code, unreachable once stage B redirects its three calls; NOTES 7.4).
; Proof: tests/golden/test_dnr_v2b_nlms.py.
;
; dnr_v2b (dsp/target/dnr_v2b/dnr_v2b.c, -DDNR_V2B_NLMS) writes lms_select before every
; dnr_process call. 0 continues at the stock lms() 0x1180D900 (lms_stock), anything else at
; the NLMS kernel (nlms_lms). Both are entered exactly as the callp entered lms(): every
; argument register (A4 B4 A6 B6 A8 B8 A10 B10 A11 A12), B3 (the return address), B14 and
; B15 are untouched. Only A0 is used; stock lms(), perf-lms, perf-lms-dnroff and nlms_lms
; all write A0 before reading it.
; Link symbols: lms_select (dnr_v2b_nlms.layout), lms_stock = 0x1180D900.

        .text
        .global lms_entry
lms_entry:
        mvkl    .s1     lms_select,a0
        mvkh    .s1     lms_select,a0
        ldw     .d1t1   *a0,a0
        nop     4
        [a0]    bnop    .s1     nlms_lms,5
        b       .s1     lms_stock               ; BNOP's 12-bit offset cannot reach
        nop     5
        nop     1                               ; never runs: fills the fetch packet,
        .align  5                               ; so nlms_lms starts the next one
