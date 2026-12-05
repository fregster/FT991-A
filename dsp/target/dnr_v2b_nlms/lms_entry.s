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
;   process_block's (lab/ft991a_lab/nlms.py). The kernel is then called, not jumped to,
;   so that this code can put back what dnr_process keeps in registers across the call.
; - Registers dnr_process keeps across the call: A2, A16, A17, B19 and B20. They are
;   ABI scratch, but the TI compiler allocated them across the call because stock lms()
;   never writes them (stock lms() writes only A0, A1, A3-A9, B0-B9, B16-B18, and B3/B10,
;   which it restores) [verified: dnr_process 0x1180DA0C-0x1180DE77 sets A2, A16, A17,
;   B19 and B20 before 0x1180DC90 and reads them after it, and names no other register
;   outside that set; analysis/perf/NOTES.md 2.1a; tests/golden/test_perf_lms.py,
;   test_dnr_process_keeps_these_registers_across_the_call]. The kernel writes all five
;   (A0-A9, A16-A31, B0-B2, B4-B9, B16-B31 are its scratch), so the NLMS path saves them,
;   with B3, in a 24-byte stack frame and restores them after the kernel returns. Every
;   argument register, A10-A15, B10-B14 and B15 (after the frame is popped) are as they
;   were; the stock path leaves the five alone itself (perf-lms, perf-lms-dnroff).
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
        addk    .s2     -24,b15                 ; the frame: six words, B15 stays 8-aligned
        stw     .d2t2   b3,*+b15(24)
        stw     .d2t1   a2,*+b15(20)
        stw     .d2t1   a16,*+b15(16)
        stw     .d2t1   a17,*+b15(12)
        stw     .d2t2   b19,*+b15(8)
        stw     .d2t2   b20,*+b15(4)
        ldhu    .d1t1   *a11,a1                 ; the latched level
||      mvkl    .s1     nlms_ktable,a2
        mvkh    .s1     nlms_ktable,a2
||      mvkl    .s2     nlms_scratch,b0
        mvkh    .s2     nlms_scratch,b0
        nop     2
        cmpltu  .l1     15,a1,a0                ; level > 15: use 15
        [a0]    mvk     .s1     15,a1
        ldw     .d1t1   *+a2[a1],a3             ; K[level]
||      b       .s1     nlms_lms                ; the kernel returns to back
        mvkl    .s2     back,b3
        mvkh    .s2     back,b3
        nop     2
        stw     .d2t1   a3,*b0                  ; nlms_scratch+0 = K
back:
        ldw     .d2t2   *+b15(24),b3
        ldw     .d2t1   *+b15(20),a2
        ldw     .d2t1   *+b15(16),a16
        ldw     .d2t1   *+b15(12),a17
        ldw     .d2t2   *+b15(8),b19
        ldw     .d2t2   *+b15(4),b20
        add     .d2     b15,24,b15              ; pop the frame
||      b       .s2     b3                      ; B3 has landed
        nop     5
        .align  5
