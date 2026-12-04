; Test double of the stock dnr_process (0x1180DA0C) for tests/golden/test_dnr_v2b_nlms.py.
;
; Our own code, test only (never in a patch set). The stock routine filters its input with
; SPLOOPD biquads, which the C674x interpreter does not model, so the mode-switch tests run
; dnr_v2b against this double instead. It keeps what matters to D11.3, with stock's
; buffers and arguments at the lms() call (analysis/dsp/NOTES.md 8.1, analysis/perf/NOTES.md
; 2.1, verified): it shifts the 176-float line xl at 0x1182FDD8 by one block and appends
; the block, copies the block to d at 0x118301D8, calls lms_call (link symbol: 0x11806B00,
; lms_entry, for the NLMS image; 0x1180D900, lms(), for stage B) with taps 128, samples 48,
; beta BETA (link symbol), e_prev from 0x1182F5BC and A11 = 0x1182F5C4, stores the result
; to e_prev, and, unless the DNR level (0x11832096) is 0, writes y back to the block.
; Stock's level latch and OFF->ON reset (analysis/perf/NOTES.md 3.1 steps 1, 8 and 9,
; verified) are kept as far as lms() state goes: the level is latched at 0x1182F5C4 before
; the call; after it, if prev (u16 0x1182F5C6) is 0 and the latched level is not, the
; weights and e_prev are zeroed; then prev = latched.
; C6000 EABI: keeps A10-A15, B10-B15 and B3.

; Linked at 0x1180DA00 (a fetch packet); three NOPs put dnr_double at 0x1180DA0C.

        .text
        nop
        nop
        nop
        .global dnr_double
dnr_double:
        stw     .d2t2   b3,*b15--[2]
        stw     .d2t1   a10,*b15--[2]
        stw     .d2t1   a11,*b15--[2]
        stw     .d2t1   a12,*b15--[2]
        stw     .d2t2   b10,*b15--[2]
        stw     .d2t1   a4,*b15--[2]            ; buf
        mv      .l1     a4,a20
        mvkl    .s1     0x1182FDD8,a16          ; xl[0]
        mvkh    .s1     0x1182FDD8,a16
        mvkl    .s1     0x1182FE98,a17          ; xl[48]
        mvkh    .s1     0x1182FE98,a17
        mvk     .s2     128,b0
shift:  ldw     .d1t1   *a17++,a18
        nop     4
        stw     .d1t1   a18,*a16++
||      sub     .l2     b0,1,b0
        [b0]    bnop    .s1     shift,5
        mvkl    .s1     0x118301D8,a19          ; d[0]
        mvkh    .s1     0x118301D8,a19
        mvk     .s2     48,b0
append: ldw     .d1t1   *a20++,a18
        nop     4
        stw     .d1t1   a18,*a16++              ; xl[128 + n]
        stw     .d1t1   a18,*a19++              ; d[n]
||      sub     .l2     b0,1,b0
        [b0]    bnop    .s1     append,5
        mvkl    .s1     0x1182F5BC,a21          ; e_prev
        mvkh    .s1     0x1182F5BC,a21
        ldw     .d1t1   *a21,a10
        mvkl    .s1     0x1182FDD8,a4
        mvkh    .s1     0x1182FDD8,a4
        mvkl    .s2     0x1182F7D8,b4           ; w
        mvkh    .s2     0x1182F7D8,b4
        mvkl    .s1     0x118301D8,a6
        mvkh    .s1     0x118301D8,a6
        mvkl    .s2     0x1182FBD8,b6           ; e_out
        mvkh    .s2     0x1182FBD8,b6
        mvkl    .s1     0x1182F9D8,a8           ; y_out
        mvkh    .s1     0x1182F9D8,a8
        mvkl    .s2     BETA,b8
        mvkh    .s2     BETA,b8
        mvk     .s2     128,b10
        mvk     .s1     48,a12
        mvkl    .s1     0x1182F5C4,a11          ; the level latch, as stock's A11
        mvkh    .s1     0x1182F5C4,a11
        mvkl    .s1     0x11832094,a22          ; the word that holds the DNR level
        mvkh    .s1     0x11832094,a22
        ldw     .d1t1   *a22,a1
        nop     4
        extu    .s1     a1,0,16,a1              ; the high half: 0x11832096
        sth     .d1t1   a1,*a11                 ; latched = level (step 1)
        callp   .s2     lms_call,b3
        mvkl    .s1     0x1182F5BC,a21
        mvkh    .s1     0x1182F5BC,a21
        stw     .d1t1   a4,*a21
        mvkl    .s1     0x1182F5C4,a23
        mvkh    .s1     0x1182F5C4,a23
        ldhu    .d1t1   *a23,a1                 ; latched
        ldhu    .d1t1   *+a23[1],a2             ; prev
        nop     4
        sth     .d1t1   a1,*+a23[1]             ; prev = latched (step 9)
        [a2]    bnop    .s1     kept,5          ; prev != 0: no OFF->ON
        [!a1]   bnop    .s1     kept,5          ; latched == 0: no OFF->ON
        zero    .l1     a18                     ; OFF->ON (step 8): weights and e_prev
        stw     .d1t1   a18,*a21
        mvkl    .s1     0x1182F7D8,a19
        mvkh    .s1     0x1182F7D8,a19
        mvk     .s2     128,b0
clear:  stw     .d1t1   a18,*a19++
||      sub     .l2     b0,1,b0
        [b0]    bnop    .s1     clear,5
kept:
        mvkl    .s1     0x11832094,a22          ; the word that holds the DNR level
        mvkh    .s1     0x11832094,a22
        ldw     .d1t1   *a22,a1
        ldw     .d2t1   *+b15[2],a20            ; buf
        nop     4
        extu    .s1     a1,0,16,a1              ; the high half: 0x11832096
        [!a1]   bnop    .s1     done,5
        mvkl    .s1     0x1182F9D8,a19
        mvkh    .s1     0x1182F9D8,a19
        mvk     .s2     48,b0
output: ldw     .d1t1   *a19++,a18
        nop     4
        stw     .d1t1   a18,*a20++
||      sub     .l2     b0,1,b0
        [b0]    bnop    .s1     output,5
done:   ldw     .d2t1   *++b15[2],a4
        ldw     .d2t2   *++b15[2],b10
        ldw     .d2t1   *++b15[2],a12
        ldw     .d2t1   *++b15[2],a11
        ldw     .d2t1   *++b15[2],a10
        ldw     .d2t2   *++b15[2],b3
        nop     4
        bnop    .s2     b3,5
