; WS11 D11.2: NLMS lms() kernel for the FT-991A DSP (TI C674x), hand-scheduled.
;
; Our own code (CLAUDE.md rule 5). Specification: lab/ft991a_lab/nlms.py, NlmsDnr._lms
; with the nlms-refined variant (D11.1b): the reciprocal done as RCPSP, one Newton step
; r(2 - P r) and one step r + r(1 - P r). Proof and cycle counts:
; tests/golden/test_feat_nlms.py. Design notes: dsp/target/feat_nlms/README.md.
;
; Signature: stock lms() (analysis/perf/NOTES.md section 2.1):
;   A4 xl (taps+samples floats)  B4 w (taps)   A6 d (samples)   B6 e_out   A8 y_out
;   B8 beta   A10 e_prev   B10 taps   A12 samples   B14 DP: mu at DP+404, leak at DP+400
;   returns the last clipped e in A4 (e_prev when samples <= 0).
; Scratch (nlms_scratch, 8-byte aligned, 2728 bytes):
;   +0 K (in: K[level], set by the dispatcher)   +4 ps (in/out: smoothed power, zeroed
;   by the dispatcher on the full reset)   +8 MQ[176]: (m[i], q[i+4]) pairs, m = mu*x,
;   q = x*x   +1416 energy lanes of windows 0-3, then their (t2, q) pairs   +1480 one
;   24-byte record per window (52): PE, R, R1, P, PS (pe, r, the first Newton step, P,
;   ps).
; Preconditions: 0 < taps <= 128 and taps % 4 == 0; samples <= 48; xl and w 8-byte
; aligned (stock passes xl = 0x1182FDD8 and w = 0x1182F7D8). SPRUFE8B: "No other memory
; access may be used in parallel with a nonaligned memory access", so every LDNDW (the x
; reads at odd sample offsets) is alone in its cycle and every other access is aligned
; (WS10 DF mute fix; the first version paired LDNDW/STNDW and diverged on the radio). The M pass and the
; last samples' energy lanes read up to 7 floats past xl[taps + samples - 1]; those
; values only reach windows >= samples, which nothing uses.
; Uses scratch registers only (A0-A9, A16-A31, B0-B2, B4-B9, B16-B31); reads A10, A12,
; B10, B14 and keeps B3; never touches the stack.
;
; Phases: S set-up; M the MQ pairs; E energy lanes of windows 0-3; R0, R1 their s[n]
; inputs as below; T the samples. Each sample is a SPLOOP over the taps (4 taps per 6
; cycles) that also sums the energy lanes of window n+4 from q, and a tail that, besides
; y, the clips, e and the next g1, advances three windows' s[n] by one stage each:
;   stage A (window n+4): p, t1 = a*ps, t2 = b*p, ps = t1 + t2, q = p*cinv, pe = max
;   stage B (window n+3): P = pe + FLOOR, RCPSP, r1 = r0*(2 - P*r0)
;   stage C (window n+2): r = r1 + r1*(1 - P*r1)
; and loads r[n+1] (finished by the tail before). "cN" comments are cycles in a loop
; body; "PN" cycles after the loop's epilog.

        .set    M_OFF, 8                        ; MQ pairs
        .set    L_OFF, 1416                     ; lanes and (t2, q) pairs, windows 0-3
        .set    R_OFF, 1480                     ; records, 24 bytes per window

        .text
        .global nlms_lms
nlms_lms:
; ---------------------------------------------------------------- S: set-up
        cmplt   .l1     0,a12,a1                ; S0 a1 = samples > 0
||      add     .l2x    b10,a12,b0              ;    b0 = taps + samples
||      ldw     .d2t1   *+b14(404),a20          ;    mu (A)
||      mv      .s1     a4,a16                  ;    M load pointer (A) = xl
||      mvkl    .s2     nlms_scratch+M_OFF,b16
||      mv      .d1     a6,a4                   ;    a4 = &d[0]
        [!a1]   b       .s1     empty           ; S1 no samples: return e_prev
||      add     .l2     3,b0,b0
||      ldw     .d2t2   *+b14(404),b20          ;    mu (B)
||      mvkh    .s2     nlms_scratch+M_OFF,b16
||      mv      .l1     a16,a6                  ;    a6 = xl
||      mv      .d1x    b6,a9                   ;    a9 = &e_out[0]
        shru    .s2     b0,2,b0                 ; S2 ILC for M = ceil((taps+samples)/4)
||      ldw     .d2t2   *-b16[2],b17            ;    K (scratch +0)
||      mv      .l2x    a6,b18
||      mv      .s1x    b16,a17                 ;    M store pointer (A) = MQ
        mvc     .s2     b0,ilc                  ; S3
||      add     .d2     b18,24,b18              ;    M load pointer (B) = xl + 6
        addk    .s2     16,b16                  ; S4 M store pointer (B) = MQ + 2 pairs
        nop     2                               ; S5, S6 (ILC: 4 cycles before SPLOOP)
; ---------------------------------------------------------------- M: (m[i], q[i+4])
        sploop  4                               ; pairs 4j..4j+3 (i = 4j)
        lddw    .d1t1   *a16++(16),a23:a22      ;  c0 x[i], x[i+1] (xl is 8-aligned)
||      lddw    .d2t2   *b18++(16),b25:b24      ;     x[i+6], x[i+7]
        nop     1
        lddw    .d1t2   *-a16(8),b23:b22        ;  c2 x[i+2], x[i+3]
||      lddw    .d2t1   *-b18(24),a25:a24       ;     x[i+4], x[i+5]
        nop     2
        mpysp   .m1     a20,a22,a26             ;  c5 m[i] = mu*x[i]
||      mpysp   .m2     b24,b24,b27             ;     q[i+6]
        mpysp   .m1     a20,a23,a28             ;  c6 m[i+1]
||      mpysp   .m2     b25,b25,b29             ;     q[i+7]
        mpysp   .m1     a24,a24,a27             ;  c7 q[i+4] = x[i+4]*x[i+4]
||      mpysp   .m2     b20,b22,b26             ;     m[i+2]
        mpysp   .m1     a25,a25,a29             ;  c8 q[i+5]
||      mpysp   .m2     b20,b23,b28             ;     m[i+3]
        nop     2
        stdw    .d1t1   a27:a26,*a17++[4]       ; c11 pair i
||      stdw    .d2t2   b27:b26,*b16++[4]       ;     pair i+2
        nop     1
        spkernel 2,2                            ; c13
||      stdw    .d1t1   a29:a28,*-a17[3]        ;     pair i+1
||      stdw    .d2t2   b29:b28,*-b16[3]        ;     pair i+3
; ---------------------------------------------------------------- E: lanes of windows 0-3
        shru    .s2     b10,2,b9                ; b9 = taps/4 (ILC for E)
||      mv      .l2x    a12,b1                  ; b1 = samples
||      mv      .l1     a6,a3                   ; a3 = &xl[0]
||      mvkl    .s1     nlms_scratch+L_OFF,a7   ; a7 = lanes
||      mpysp   .m2     b8,b17,b5               ; b5 = b = beta*K
||      mvk     .d1     0,a16                   ; zero the 16 lanes
||      mvk     .d2     0,b16
        zero    .s2     b0                      ; one group, no repeat
||      mvkh    .s1     nlms_scratch+L_OFF,a7
||      sub     .l1x    4,b10,a2                ; 4 - taps
||      mvk     .l2     0,b17
||      mvk     .d1     0,a17
||      mvk     .d2     0,b18
        mvc     .s2     b9,ilc
||      shl     .s1     a2,2,a2
||      mvk     .l1     0,a18
||      mvk     .l2     0,b19
||      mvk     .d1     0,a19
||      mvk     .d2     0,b20
        cmplt   .l2     4,b1,b2                 ; samples > 4?
||      mv      .s2x    a7,b7                   ; b7 = a7
||      mvk     .d1     0,a20
||      mvk     .d2     0,b21
||      mvk     .s1     0,a21
        mvk     .l1     0,a30
||      mvk     .l2     0,b30
||      mvk     .s1     0,a31
||      mvk     .s2     0,b31
        [b2]    mvk     .l2     4,b1            ; b1 = min(samples, 4): R0, R1 trip count
egroup:
        sploop  4                               ; windows 4g..4g+3, taps 4i..4i+3
        ldndw   .d1t1   *a3++(16),a23:a22       ;  c0 x0 x1   (x_t = xl[4g+4i+t])
        ldndw   .d1t1   *-a3(8),a25:a24         ;  c1 x2 x3
        ldndw   .d1t2   *-a3(4),b23:b22         ;  c2 x3 x4
        ldndw   .d1t2   *+a3(4),b25:b24         ;  c3 x5 x6
        nop     1
        mpysp   .m1     a22,a22,a26             ;  c5 q0 = x0*x0
        mpysp   .m1     a23,a23,a27             ;  c6 q1
        mpysp   .m1     a24,a24,a28             ;  c7 q2
||      mpysp   .m2     b22,b22,b26             ;     q3 (B copy)
        mpysp   .m1     a25,a25,a29             ;  c8 q3
||      mpysp   .m2     b23,b23,b27             ;     q4
        mpysp   .m2     b24,b24,b28             ;  c9 q5
||      addsp   .l1     a16,a26,a16             ;     window 0 lane 0 += q0
        mpysp   .m2     b25,b25,b29             ; c10 q6
||      addsp   .l1     a17,a27,a17             ;     w0 l1 += q1
||      addsp   .s1     a20,a27,a20             ;     w1 l0 += q1
        addsp   .l1     a18,a28,a18             ; c11 w0 l2 += q2
||      addsp   .s1     a21,a28,a21             ;     w1 l1 += q2
||      addsp   .l2     b17,b26,b17             ;     w2 l1 += q3
||      addsp   .s2     b20,b26,b20             ;     w3 l0 += q3
        addsp   .l1     a19,a29,a19             ; c12 w0 l3 += q3
||      addsp   .s1     a30,a29,a30             ;     w1 l2 += q3
||      addsp   .l2     b18,b27,b18             ;     w2 l2 += q4
||      addsp   .s2     b21,b27,b21             ;     w3 l1 += q4
        addsp   .s1x    a31,b27,a31             ; c13 w1 l3 += q4
||      addsp   .l2     b19,b28,b19             ;     w2 l3 += q5
||      addsp   .s2     b30,b28,b30             ;     w3 l2 += q5
        spkernel 2,3                            ; c14
||      addsp   .l2     b31,b29,b31             ;     w3 l3 += q6
||      addsp   .s2x    b16,a28,b16             ;     w2 l0 += q2
; SPRUFE8B 3.8.12: no single-cycle instruction on a unit 3 cycles after a 4-cycle one on
; it (both would write the register file in one cycle; the result is undefined). The
; epilog issues ADDSPs on .L1, .S1, .L2 and .S2 until c14, so P0 waits until every one has
; written (WS10 DF fix: the zeros and the b0 decrement collided with c12-c14, which
; corrupted the lanes being stored). b0 is 0, so the decrement was dead and is gone.
        nop     3
        stdw    .d1t1   a17:a16,*a7             ; P0 store lanes, zero them
||      [b0]    b       .s1     egroup          ;    never taken: b0 = 0 (one group)
||      mvc     .s2     b9,ilc
||      mvk     .l1     0,a16
        stdw    .d1t1   a21:a20,*+a7[2]         ; P1
||      stdw    .d2t2   b21:b20,*+b7[6]
||      mvk     .l1     0,a17
||      mvk     .s1     0,a20
||      mvk     .l2     0,b20
||      mvk     .s2     0,b21
        stdw    .d1t1   a19:a18,*+a7[1]         ; P2
||      stdw    .d2t2   b19:b18,*+b7[5]
||      mvk     .l1     0,a21
||      mvk     .s1     0,a18
||      mvk     .l2     0,b18
||      mvk     .s2     0,b19
        stdw    .d1t1   a31:a30,*+a7[3]         ; P3
||      stdw    .d2t2   b17:b16,*+b7[4]
||      mvk     .l1     0,a19
||      mvk     .s1     0,a30
||      mvk     .l2     0,b16
||      mvk     .s2     0,b17
        stdw    .d2t2   b31:b30,*+b7[7]         ; P4
||      mvk     .l1     0,a31
||      mvk     .l2     0,b30
||      mvk     .s2     0,b31
||      add     .d1     a3,a2,a3                ;     next group's x pointer
||      addk    .s1     64,a7
        addk    .s2     64,b7                   ; P5 (the branch lands after this)
; ---------------------------------------------------------------- R0: p, t2, q (windows 0-3)
        mvkl    .s1     nlms_scratch+L_OFF,a3   ; a3 = lanes of window n
||      mvkl    .s2     nlms_scratch+L_OFF,b21  ; b21 = (t2, q) of window n
        mvkh    .s1     nlms_scratch+L_OFF,a3
||      mvkh    .s2     nlms_scratch+L_OFF,b21
        mvc     .s2     b1,ilc                  ; ILC = min(samples, 4)
||      mvkl    .s1     0x392ec000,a24          ; a24 = b = float32(1 - a)
        mvkh    .s1     0x392ec000,a24
||      zero    .l1     a25
||      mvkl    .s2     nlms_scratch+R_OFF,b2   ; b2 = records (kept for T)
        mvkh    .s1     0x3e800000,a25          ; a25 = cinv = 0.25f
||      mvkh    .s2     nlms_scratch+R_OFF,b2
        nop     1
        sploop  3
        lddw    .d1t1   *a3++[2],a19:a18        ;  c0 lanes 0,1 of window n
        lddw    .d1t2   *-a3[1],b19:b18         ;  c1 lanes 2,3
        nop     3
        addsp   .l1     a18,a19,a20             ;  c5 u = l0 + l1
        addsp   .l2     b18,b19,b20             ;  c6 v = l2 + l3
        nop     4
        addsp   .s1x    a20,b20,a21             ; c11 p = u + v
        nop     3
        mpysp   .m1     a24,a21,a22             ; c15 t2 = b*p
        mpysp   .m1     a21,a25,a23             ; c16 q = p*cinv
        nop     3
        spkernel 6,0                            ; c20
||      stdw    .d2t1   a23:a22,*b21++[1]       ;     (t2, q) of window n
; ---------------------------------------------------------------- R1: ps, r (windows 0-3)
        mvkl    .s1     nlms_scratch+L_OFF,a3   ; a3 = (t2, q) of window n
||      mvkl    .s2     0x40000000,b20          ; b20 = 2.0f
||      add     .l2     4,b2,b19                ; b19 = &R[0]
||      zero    .l1     a27
        mvkh    .s1     nlms_scratch+L_OFF,a3
||      mvkh    .s2     0x40000000,b20
||      zero    .l2     b21
||      add     .d2     b2,8,b18                ; b18 = &(R1, P)[0]
        mvc     .s2     b1,ilc                  ; ILC = min(samples, 4)
||      mvkl    .s1     nlms_scratch,a29        ; a29 = &ps
||      mv      .l1x    b2,a30                  ; a30 = &PE[0]
        mvkh    .s1     nlms_scratch,a29
||      mvkh    .s2     0x3f800000,b21          ; b21 = 1.0f
||      mv      .l1x    b2,a31
        ldw     .d1t1   *+a29[1],a28            ; a28 = ps
||      mvkl    .s1     0x3f7ff514,a27          ; a27 = a = float32(exp(-1/6000))
||      mv      .l1x    b2,a5                   ; a5 = records (kept for T)
        mvkh    .s1     0x3f7ff514,a27
||      add     .d1     a31,16,a31              ; a31 = &PS[0]
        mvkl    .s1     0x3756bf95,a26          ; FLOOR = float32(128 * 1e-7)
        mvkh    .s1     0x3756bf95,a26
        nop     1
        sploop  8                               ; the ps chain: 8 cycles per window
        lddw    .d1t1   *a3++[1],a17:a16        ;  c0 t2, q
        mpysp   .m1     a27,a28,a18             ;  c1 t1 = a*ps
        nop     3
        addsp   .l1     a18,a16,a28             ;  c5 ps = t1 + t2
        nop     3
        cmpgtsp .s1     a17,a28,a1              ;  c9 q > ps
||      mv      .l1     a28,a19                 ;     pe = ps
||      stw     .d1t1   a28,*a31++(24)          ;     PS[n]
        [a1]    mv      .l1     a17,a19         ; c10 pe = max(ps, q)
        addsp   .l1     a19,a26,a20             ; c11 P = pe + FLOOR
||      stw     .d1t1   a19,*a30++(24)          ;     PE[n]
        nop     3
        rcpsp   .s1     a20,a21                 ; c15 r0
        mpysp   .m1     a20,a21,a22             ; c16 P*r0
||      mv      .d2x    a20,b23                 ;     keep P (not .L2: c21's SUBSP, 3.8.12)
        mv      .s2x    a21,b24                 ; c17 keep r0
        nop     3
        subsp   .l2x    b20,a22,b25             ; c21 2 - P*r0
        nop     2
        mv      .s2     b23,b27                 ; c24 keep P
        mpysp   .m2     b24,b25,b26             ; c25 r1 = r0*(2 - P*r0)
        nop     3
        mpysp   .m2     b27,b26,b28             ; c29 P*r1
||      stdw    .d2t2   b27:b26,*b18++[3]       ;     (R1, P)[n]
        mv      .s2     b26,b31                 ; c30 keep r1
        nop     2
        subsp   .l2     b21,b28,b29             ; c33 1 - P*r1
        nop     4
        mpysp   .m2     b31,b29,b30             ; c38 r1*(1 - P*r1)
||      mv      .l2     b31,b17                 ;     keep r1
        nop     3
        addsp   .l2     b17,b30,b16             ; c42 r = r1 + r1*(1 - P*r1)
        nop     3
        spkernel 4,7                            ; c46
||      stw     .d2t2   b16,*b19++(24)          ;     R[n]
; ---------------------------------------------------------------- T: set-up
        ldw     .d2t2   *+b2[1],b29             ; R[0]
||      mvkl    .s1     nlms_scratch+M_OFF,a16  ; pmA = MQ
||      mvkl    .s2     nlms_scratch+M_OFF+16,b16
||      mv      .l1     a6,a18                  ; pxA = &xl[0]
||      add     .l2x    8,a6,b18                ; pxB
||      mv      .d1     a10,a27                 ; e_prev (A)
        ldw     .d2t1   *+b14(400),a21          ; leak (A)
||      mvkh    .s1     nlms_scratch+M_OFF,a16
||      mvkh    .s2     nlms_scratch+M_OFF+16,b16 ; pmB = MQ + 2 pairs
||      mv      .l1x    b4,a17                  ; pwA = w
||      add     .l2     8,b4,b17                ; pwB
||      zero    .d1     a0                      ; energy lanes = +0.0
        ldw     .d2t2   *+b14(400),b21          ; leak (B)
||      shru    .s2     b10,2,b30               ; taps/4
||      mv      .l1x    b4,a19                  ; psA
||      zero    .s1     a1
||      zero    .d1     a2                      ; y lanes = +0.0
        add     .d2     b4,8,b19                ; psB
||      zero    .l1     a3
||      zero    .l2     b8
        zero    .l2     b9
||      add     .s2x    -1,a12,b0               ; b0 = samples - 1
||      zero    .d2     b1
        mpysp   .m2     b5,b29,b28              ; s[0] = b*R[0]
||      mvc     .s2     b30,ilc                 ; ILC = taps/4
||      mv      .l2x    a10,b27                 ; e_prev (B)
||      zero    .d2     b4
        nop     3
        mpysp   .m2     b27,b28,b20             ; g1B = e_prev*s[0]
        mv      .l1x    b28,a28                 ; s[0] (A)
        mpysp   .m1     a27,a28,a20             ; g1A = e_prev*s[0]
; ---------------------------------------------------------------- T: one sample
tsample:
        sploop  6                               ; taps 4k..4k+3 (A: 4k, 4k+1; B: 4k+2, 4k+3)
        lddw    .d1t1   *a16++[4],a23:a22       ;  c0 (m, q) of tap 4k: m[n+4k], q[n+4k+4]
||      lddw    .d2t2   *b16++[4],b23:b22       ;     tap 4k+2
        lddw    .d1t1   *-a16[3],a7:a6          ;  c1 tap 4k+1
||      lddw    .d2t2   *-b16[3],b7:b6          ;     tap 4k+3
        nop     2
        lddw    .d1t1   *a17++[2],a25:a24       ;  c4 w (8-aligned; B side in b23:b22)
||      lddw    .d2t2   *b17++[2],b23:b22
        mpysp   .m1     a20,a22,a28             ;  c5 g1*m
||      mpysp   .m2     b20,b22,b28
||      addsp   .s1     a0,a23,a0               ;     energy lane 0 of window n+4 (A)
||      addsp   .s2     b4,b23,b4               ;     lane 2 (B)
        mpysp   .m1     a20,a6,a29              ;  c6
||      mpysp   .m2     b20,b6,b29
||      addsp   .s1     a1,a7,a1                ;     lane 1
||      addsp   .s2     b1,b7,b1                ;     lane 3
        nop     2
        addsp   .l1     a24,a28,a30             ;  c9 t = w + g1*m
||      addsp   .l2     b22,b28,b30
        addsp   .l1     a25,a29,a31             ; c10
||      addsp   .l2     b23,b29,b31
        ldndw   .d2t2   *b18++[2],b25:b24       ; c11 x[n+4k+2], x[n+4k+3]: alone (nonaligned)
        nop     2
        ldndw   .d1t1   *a18++[2],a25:a24       ; c14 x[n+4k], x[n+4k+1]: alone (nonaligned)
        mpysp   .m1     a21,a30,a26             ; c15 w' = leak*t
||      mpysp   .m2     b21,b30,b26
        mpysp   .m1     a21,a31,a27             ; c16
||      mpysp   .m2     b21,b31,b27
        nop     2
        mpysp   .m1     a26,a24,a28             ; c19 w'*x
||      mpysp   .m2     b26,b24,b28
        mpysp   .m1     a27,a25,a29             ; c20
||      mpysp   .m2     b27,b25,b29
        stdw    .d1t1   a27:a26,*a19++[2]       ; c21 store w' (8-aligned)
||      stdw    .d2t2   b27:b26,*b19++[2]
        nop     1
        addsp   .l1     a2,a28,a2               ; c23 y lane 0 (A), lane 2 (B)
||      addsp   .l2     b8,b28,b8
        spkernel 3,1                            ; c24
||      addsp   .l1     a3,a29,a3               ;     y lane 1 (A), lane 3 (B)
||      addsp   .l2     b9,b29,b9
; tail: stages A (window n+4) and C (window n+2) on the A side, B (window n+3) on the B
; side; y lanes land at P2 (lanes 0, 2) and P3 (lanes 1, 3), energy lanes before P0.
; Units avoid SPRUFE8B 3.8.12 (no single-cycle instruction on a unit 3 cycles after a
; 4-cycle one there), counting the epilog's ADDSPs at c23 and c24 (WS10 DF fix).
        lddw    .d1t1   *+a5[7],a23:a22         ; P0 C: R1, P of window n+2
||      ldw     .d2t2   *+b2(72),b26            ;    B: PE[n+3]
||      addsp   .l1     a0,a1,a6                ;    A: uE = e0 + e1
||      addsp   .l2     b4,b1,b4                ;    A: vE = e2 + e3
||      mvkl    .s1     0x3f7ff514,a27          ;    a = float32(exp(-1/6000))
        ldw     .d1t1   *a4++,a25               ; P1 d[n] (A)
||      ldw     .d2t2   *+b2(28),b29            ;    R[n+1]
||      mvkh    .s1     0x3f7ff514,a27
||      mvkl    .s2     0x3756bf95,b7           ;    FLOOR
        ldw     .d1t2   *-a4[1],b22             ; P2 d[n] (B)
||      mvk     .d2     0,b1                    ;    energy lane 3 = +0.0
||      mvkl    .s1     0x41200000,a30
||      mvkh    .s2     0x3756bf95,b7
        ldw     .d1t1   *+a5(88),a26            ; P3 A: PS[n+3]
||      addsp   .l1     a2,a3,a20               ;    u = l0 + l1
||      addsp   .l2     b8,b9,b25               ;    v = l2 + l3
||      mvkh    .s1     0x41200000,a30          ;    a30 = +10.0f
||      subaw   .d2     b17,b10,b17             ;    pwB -= 4*taps
        zero    .l1     a3                      ; P4 (ONE)
||      zero    .l2     b8                      ;    y lane 2 = +0.0
||      set     .s1     a30,31,31,a31           ;    a31 = -10.0f
||      mvk     .d1     0,a1                    ;    (cinv)
||      subaw   .d2     b19,b10,b19             ;    psB
        addsp   .l1x    a6,b4,a7                ; P5 A: p = uE + vE
||      addsp   .l2     b26,b7,b31              ;    B: P = pe + FLOOR
||      mpysp   .m1     a23,a22,a24             ;    C: P*r1
||      mvkl    .s1     0x392ec000,a28          ;    b = float32(1 - a)
||      subaw   .d2     b18,b10,b18             ;    pxB
        subsp   .l1     a25,a30,a29             ; P6 d - 10
||      mpysp   .m2     b5,b29,b28              ;    s[n+1] = b*R[n+1]
||      mvkh    .s1     0x3f800000,a3           ;    a3 = 1.0f
||      zero    .s2     b7                      ;    (TWO)
||      subaw   .d2     b16,b10,b16             ;    pmB -= 8*taps
        subsp   .l1     a25,a31,a23             ; P7 d + 10
||      subsp   .l2x    b22,a30,b23             ;    (B copies)
||      mvkh    .s1     0x392ec000,a28
||      mvkh    .s2     0x40000000,b7           ;    b7 = 2.0f
||      subaw   .d2     b16,b10,b16
        addsp   .l1x    a20,b25,a26             ; P8 y = u + v
||      subsp   .l2x    b22,a31,b24
||      mpysp   .m1     a27,a26,a6              ;    A: t1 = a*ps
||      mvkh    .s1     0x3e800000,a1           ;    a1 = cinv = 0.25f
||      shru    .s2     b10,2,b29               ;    taps/4
||      mvk     .d2     0,b9                    ;    y lane 3 = +0.0
        mpysp   .m1     a28,a7,a0               ; P9 A: t2 = b*p
||      subsp   .l1     a3,a24,a24              ;    C: 1 - P*r1
||      rcpsp   .s2     b31,b26                 ;    B: r0
||      zero    .l2     b4                      ;    energy lane 2 = +0.0
        mpysp   .m1     a7,a1,a7                ; P10 A: q = p*cinv
||      mpysp   .m2     b31,b26,b6              ;    B: P*r0
||      mv      .s1x    b10,a20                 ;    taps (A)
||      mvc     .s2     b29,ilc                 ;    ILC = taps/4
        mv      .s1x    b28,a28                 ; P11 s[n+1] (A)
||      subaw   .d1     a17,a20,a17             ;    pwA -= 4*taps
||      addk    .s2     4,b18                   ;    pxB: next sample
        cmpgtsp .s1     a26,a30,a1              ; P12 clip y (stock order)
||      subsp   .l1     a25,a26,a27             ;     e = d - y, before the clip
||      subaw   .d1     a19,a20,a19             ;     psA
||      addk    .s2     8,b16                   ;     pmB: next sample
        [a1]    mv      .l1     a30,a26         ; P13
||      subsp   .l2x    b22,a26,b27
||      mpysp   .m1     a22,a24,a24             ;     C: r1*(1 - P*r1)
||      addsp   .s1     a6,a0,a6                ;     A: ps = t1 + t2
||      subaw   .d1     a18,a20,a18             ;     pxA
        cmpltsp .s1     a26,a31,a2              ; P14
||      subsp   .l2     b7,b6,b6                ;     B: 2 - P*r0
||      zero    .l1     a3                      ;     y lane 1 = +0.0
||      subaw   .d1     a16,a20,a16             ;     pmA -= 8*taps
        [a2]    mv      .d1     a31,a26         ; P15
||      addk    .s1     4,a18                   ;     pxA: next sample
        stw     .d1t1   a26,*a8++               ; P16 y[n]
||      [a1]    mv      .l1     a29,a27         ;     e = d - clip(y): select
        [a2]    mv      .d1     a23,a27         ; P17
||      [a1]    mv      .d2     b23,b27
||      addsp   .l1     a22,a24,a24             ;     C: r = r1 + r1*(1 - P*r1)
||      cmpgtsp .s1     a7,a6,a0                ;     A: q > ps
||      [b0]    b       .s2     tsample
        cmpgtsp .s1     a27,a30,a1              ; P18 clip e (stock order)
||      [a2]    mv      .l2     b24,b27
||      mv      .d1     a6,a26                  ;     A: pe = ps
||      stw     .d2t1   a6,*+b2(112)            ;     A: PS[n+4]
||      mpysp   .m2     b26,b6,b30              ;     B: r1 = r0*(2 - P*r0)
||      sub     .s2     b0,1,b0
||      add     .l1     8,a16,a16               ;     pmA: next sample
        [a1]    mv      .l1     a30,a27         ; P19
||      [a1]    mv      .l2x    a30,b27
||      [a0]    mv      .s1     a7,a26          ;     A: pe = max(ps, q)
||      subaw   .d1     a16,a20,a16
        cmpltsp .s1     a27,a31,a2              ; P20
||      mvk     .d1     0,a1                    ;     energy lane 1 = +0.0
||      stw     .d2t1   a26,*+b2(96)            ;     A: PE[n+4]
        [a2]    mv      .l1     a31,a27         ; P21
||      [a2]    mv      .l2x    a31,b27
||      stw     .d1t1   a24,*+a5(52)            ;     C: R[n+2]
||      zero    .s1     a0                      ;     energy lane 0 = +0.0
        mpysp   .m1     a27,a28,a20             ; P22 g1 = e*s[n+1]
||      mpysp   .m2     b27,b28,b20
||      stw     .d1t1   a27,*a9++               ;     e[n]
||      stdw    .d2t2   b31:b30,*+b2[10]        ;     B: (R1, P)[n+3]
||      mvk     .l1     0,a2                    ;     y lane 0 = +0.0
||      addk    .s1     24,a5                   ;     next window's records
||      addk    .s2     24,b2
; ---------------------------------------------------------------- return
        b       .s2     b3
||      ldw     .d1t1   *-a5[2],a6              ; PS[samples - 1]: the final ps
||      mvkl    .s1     nlms_scratch,a7
||      mv      .l1     a27,a4                  ; A4 = last e
        mvkh    .s1     nlms_scratch,a7
        nop     3
        stw     .d1t1   a6,*+a7[1]              ; ps
empty:
        bnop    .s2     b3,5
||      mv      .l1     a10,a4                  ; A4 = e_prev
