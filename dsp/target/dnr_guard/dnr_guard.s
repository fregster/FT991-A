; dnr_guard: DIAGNOSTIC, NOT FOR RELEASE. A finite-value check on the DNR output.
;
; Our own code (CLAUDE.md rule 5). patches/dnr-guard/dnr-guard.toml retargets the audio
; chain's contour call (0x1180929C, the call right after the DNR call 0x11809294) here and
; places this file at 0x11807220, in the stock DNF's code after the NLMS kernel (dead once
; dnr-v2b redirects all three calls into the DNF family; NOTES 7.4). Proof:
; tests/golden/test_dnr_guard.py.
;
; Entered exactly as the callp entered contour 0x11811E8C: A4 = the 48-sample block the
; DNR has just written, B3 = the return address in the chain. For each sample x, if the
; bits of |x| are not below those of 4.0 (that is, x is a NaN, an infinity, or |x| >= 4.0),
; the sample is set to +0.0 and a flag is raised. Every other sample is written back with
; the bits it was read with. If the flag is up, dnr_v2b's state is put back to start:
; in_wiener = 0 (Wiener re-initialises on its next block), lms_last = 2 (select_lms then
; clears the shared LMS/NLMS weights, e_prev and nlms_power) and dnf_reset_pending = 1
; (dnf_v2b re-initialises the DNF before its next block), and guard_count is incremented.
; guard_count is valid only while guard_magic holds MAGIC (L2 is not cleared at power-on):
; the first event after power-on writes MAGIC and sets the count to 1.
;
; Then every register this code used is restored and it branches to contour with B3, A4
; and every other register as they were at the call, so contour runs exactly as it did.
; The frame is ten words below B15 (B15 stays 8-aligned; *B15 itself is not written).
; Link symbols: contour, in_wiener, lms_last, dnf_reset_pending, guard_count, guard_magic.

        .set    MAGIC_LO, 0x4152                ; MAGIC = 0x47554152
        .set    MAGIC_HI, 0x4755

        .text
        .global dnr_guard
dnr_guard:
        addk    .s2     -40,b15                 ; the frame
        stw     .d2t1   a0,*+b15(4)
        stw     .d2t1   a1,*+b15(8)
        stw     .d2t1   a3,*+b15(12)
        stw     .d2t1   a5,*+b15(16)
        stw     .d2t1   a6,*+b15(20)
        stw     .d2t1   a7,*+b15(24)
        stw     .d2t2   b0,*+b15(28)
        stw     .d2t2   b4,*+b15(32)
        stw     .d2t2   b5,*+b15(36)
        mv      .l1     a4,a5                   ; sample pointer
||      mvk     .s2     48,b0                   ; samples left
        mvkl    .s1     0x81000000,a6           ; bits of 4.0 (0x40800000), shifted left 1
||      mvk     .l1     0,a1                    ; flag
        mvkh    .s1     0x81000000,a6
loop:
        ldw     .d1t1   *a5,a3
        nop     4
        shl     .s1     a3,1,a7                 ; |x| bits, shifted left 1 (sign dropped)
        cmpltu  .l1     a7,a6,a0                ; a0 = 1 if |x| < 4.0; 0 for NaN, Inf, huge
        [!a0]   mvk     .s1     0,a3            ; bad: +0.0
||      [!a0]   mvk     .l1     1,a1            ;      and raise the flag
        stw     .d1t1   a3,*a5++
||      sub     .l2     b0,1,b0
        [b0]    b       .s2     loop
        nop     5
        [!a1]   b       .s1     done            ; no bad sample: state untouched
        nop     5
        mvkl    .s2     in_wiener,b4            ; reset dnr_v2b's state
||      mvk     .s1     0,a0
        mvkh    .s2     in_wiener,b4
        stw     .d2t1   a0,*b4                  ; in_wiener = 0
||      mvkl    .s2     lms_last,b5
        mvkh    .s2     lms_last,b5
||      mvk     .s1     2,a0
        stw     .d2t1   a0,*b5                  ; lms_last = 2
||      mvkl    .s2     dnf_reset_pending,b4
        mvkh    .s2     dnf_reset_pending,b4
        stw     .d2t1   a1,*b4                  ; dnf_reset_pending = 1 (A1 is 1)
||      mvkl    .s2     guard_magic,b4
        mvkh    .s2     guard_magic,b4
||      mvkl    .s1     MAGIC_LO,a7
        ldw     .d2t1   *b4,a0
||      mvkh    .s1     MAGIC_HI << 16,a7
||      mvkl    .s2     guard_count,b5
        mvkh    .s2     guard_count,b5
        ldw     .d2t1   *b5,a3
        nop     3
        cmpeq   .l1     a0,a7,a1                ; the count is valid
        [!a1]   mvk     .s1     0,a3            ; no: start from 0
||      [!a1]   stw     .d2t1   a7,*b4          ;     and mark it valid
        add     .l1     1,a3,a3
        stw     .d2t1   a3,*b5                  ; guard_count += 1
done:
        ldw     .d2t1   *+b15(4),a0
        ldw     .d2t1   *+b15(8),a1
        ldw     .d2t1   *+b15(12),a3
        ldw     .d2t1   *+b15(16),a5
        ldw     .d2t1   *+b15(20),a6
        ldw     .d2t1   *+b15(24),a7
        ldw     .d2t2   *+b15(28),b0
        ldw     .d2t2   *+b15(32),b4
        ldw     .d2t2   *+b15(36),b5
||      b       .s1     contour                 ; B3 untouched: contour returns to the chain
        addk    .s2     40,b15                  ; pop the frame (the loads have issued)
        nop     4
