; WS11 D11.2: NLMS lms() kernel for the FT-991A DSP (TI C674x), hand-scheduled, for the
; nlms-refined specification (D11.1b, maintainer's decision 2026-12-02).
;
; Our own code (CLAUDE.md rule 5). Specification: lab/ft991a_lab/nlms.py, NLMS_REFINED:
; NlmsDnr._lms and reciprocals(), with the reciprocal done as RCPSP plus two Newton steps.
; Proof and cycle counts: tests/golden/test_feat_nlms.py. Design notes:
; dsp/target/feat_nlms/README.md.
;
; Signature: stock lms() (analysis/perf/NOTES.md section 2.1):
;   A4 xl (taps+samples floats)  B4 w (taps)   A6 d (samples)   B6 e_out   A8 y_out
;   B8 beta   A10 e_prev   B10 taps   A12 samples   B14 DP: mu at DP+404, leak at DP+400
;   A11 &latched DNR level (u16; dnr_process sets A11 = 0x1182F5C4 before the call,
;   analysis/perf/NOTES.md 3.1 step 1, patches/perf-lms/README.md)
;   returns the last clipped e in A4 (e_prev when samples <= 0).
; Preconditions: 0 < taps <= 128 and taps % 4 == 0; samples <= 48; nlms_scratch is
; 8-byte aligned and holds 1472 bytes: m[176] at +0, then 48 windows x 4 energy lanes at
; +704 (pe[n], then the reciprocals r[n], overwrite that area from its start).
; nlms_power (link symbol, one float) holds ps, the smoothed regressor power, across calls;
; the caller zeroes it with the weights (the full reset).
; Uses scratch registers only (A0-A9, A16-A31, B0-B2, B4-B9, B16-B31); reads A10, A11,
; A12, B10, B14 and keeps B3; never touches the stack.
;
; Phases: S set-up, with K = ktable[min(level, 15)]; M m[k] = mu*xl[k]; E energy lanes
; (4 windows per pass, squares on the fly); R1 per window: p, ps = a*ps + b*p,
; pe = max(ps, p/4); R2 r[n] = 1/(pe[n] + FLOOR) by RCPSP + Newton; T the samples, each a SPLOOP
; over the taps (4 taps per 6 cycles) and a tail after the loop (combine, clips, the next
; sample's set-up). "cN" comments are cycles in a loop body; "PN" cycles after the
; loop's epilog.

        .text
        .global nlms_lms
nlms_lms:
; ---------------------------------------------------------------- S: set-up
        ldhu    .d1t1   *a11,a1                 ; K0 latched DNR level
||      mvkl    .s1     nlms_ktable,a2
        mvkh    .s1     nlms_ktable,a2          ; K1
        nop     3
        cmpltu  .l1     15,a1,a0                ; K5 level > 15: use 15
        [a0]    mvk     .s1     15,a1           ; K6
        ldw     .d1t1   *+a2[a1],a17            ; K7 a17 = K[level] (lands at S4)
        cmplt   .l1     0,a12,a1                ; S0 a1 = samples > 0
||      add     .l2x    b10,a12,b0              ;    b0 = taps + samples
||      ldw     .d2t1   *+b14(404),a20          ;    mu (A)
||      mv      .s1     a4,a16                  ;    M load pointer = xl
||      mvkl    .s2     nlms_scratch,b16        ;    M store pointer = scratch
||      mv      .d1     a6,a4                   ;    a4 = &d[0]
        [!a1]   b       .s1     empty           ; S1 no samples: return e_prev
||      add     .l2     3,b0,b0
||      ldw     .d2t2   *+b14(404),b20          ;    mu (B)
||      mvkh    .s2     nlms_scratch,b16
||      mv      .l1     a16,a6                  ;    a6 = xl
||      mv      .d1x    b6,a9                   ;    a9 = &e_out[0]
        shru    .s2     b0,2,b0                 ; S2 ILC for M = ceil((taps+samples)/4)
||      mvkl    .s1     0x41200000,a5           ;    a5 = +10.0f
        mvc     .s2     b0,ilc                  ; S3
||      mvkh    .s1     0x41200000,a5
        set     .s1     a5,31,31,a0             ; S4 a0 = -10.0f
        nop     1                               ; S5
        mpysp   .m2x    b8,a17,b5               ; S6 b5 = b = beta*K[level]
; ---------------------------------------------------------------- M: m[k] = mu*xl[k]
        sploop  3                               ; 4 values per 3 cycles
        ldndw   .d1t1   *a16++[2],a23:a22       ;  c0 xl[4j], xl[4j+1]
        ldndw   .d1t2   *-a16[1],b23:b22        ;  c1 xl[4j+2], xl[4j+3]
        nop     3
        mpysp   .m1     a20,a22,a24             ;  c5 mu*x
        mpysp   .m1     a20,a23,a25             ;  c6
||      mpysp   .m2     b20,b22,b24
        mpysp   .m2     b20,b23,b25             ;  c7
        nop     2
        stdw    .d2t1   a25:a24,*b16++[2]       ; c10 m[4j], m[4j+1]
        spkernel 3,0                            ; c11
||      stdw    .d2t2   b25:b24,*-b16[1]        ;     m[4j+2], m[4j+3]
; ---------------------------------------------------------------- E: energy lanes
        shru    .s2     b10,2,b9                ; b9 = taps/4 (ILC for E)
||      add     .l2x    3,a12,b0
||      mv      .l1     a6,a3                   ; a3 = &xl[4g]
||      mvkl    .s1     nlms_scratch+704,a7     ; a7 = lanes of group g
||      mvk     .d1     0,a16                   ; zero the 16 lanes
||      mvk     .d2     0,b16
        shru    .s2     b0,2,b0                 ; groups
||      mvkh    .s1     nlms_scratch+704,a7
||      sub     .l1x    4,b10,a2                ; 4 - taps
||      mvk     .l2     0,b17
||      mvk     .d1     0,a17
||      mvk     .d2     0,b18
        mvc     .s2     b9,ilc
||      shl     .s1     a2,2,a2                 ; a2 = 16 - 4*taps: next group's x pointer
||      mvk     .l1     0,a18
||      mvk     .l2     0,b19
||      mvk     .d1     0,a19
||      mvk     .d2     0,b20
        sub     .l2     b0,1,b0                 ; b0 = groups - 1
||      mv      .s2x    a7,b7                   ; b7 = a7
||      mvk     .d1     0,a20
||      mvk     .d2     0,b21
||      mvk     .s1     0,a21
        mvk     .l1     0,a30
||      mvk     .l2     0,b30
||      mvk     .s1     0,a31
||      mvk     .s2     0,b31
        nop     1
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
        stdw    .d1t1   a17:a16,*a7             ; P0 store lanes, zero them
||      [b0]    b       .s1     egroup
||      mvc     .s2     b9,ilc
||      mvk     .l1     0,a16
||      sub     .l2     b0,1,b0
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
; ---------------------------------------------------------------- R1: pe[n]
        mvkl    .s1     nlms_scratch+704,a3     ; a3 = lanes of window n
||      mvkl    .s2     nlms_scratch+704,b7     ; b7 = &pe[0] (over the lanes already read)
||      mv      .l2x    a12,b9
        mvkh    .s1     nlms_scratch+704,a3
||      mvkh    .s2     nlms_scratch+704,b7
        mvc     .s2     b9,ilc                  ; ILC = samples
||      mvkl    .s1     nlms_power,a29
        mvkh    .s1     nlms_power,a29
||      mvkl    .s2     0x3e800000,b22          ; b22 = 1/C = 0.25f
        ldw     .d1t1   *a29,a24                ; a24 = ps (lands before c15)
||      mvkh    .s2     0x3e800000,b22
||      mvkl    .s1     0x392ec000,a27          ; a27 = b = float32(1 - a)
        mvkh    .s1     0x392ec000,a27
        mvkl    .s1     0x3f7ff514,a28          ; a28 = a = float32(exp(-1/(0.5*12000)))
        mvkh    .s1     0x3f7ff514,a28
        sploop  8                               ; one window per iteration; ps is carried
        lddw    .d1t1   *a3++[2],a19:a18        ;  c0 lanes 0,1 of window n
        lddw    .d1t2   *-a3[1],b19:b18         ;  c1 lanes 2,3
        nop     3
        addsp   .l1     a18,a19,a20             ;  c5 l0 + l1
        addsp   .l2     b18,b19,b20             ;  c6 l2 + l3
        nop     3
        nop     1
        addsp   .s1x    a20,b20,a21             ; c11 p (b20 landed at c10: no fresh cross read)
        nop     3
        mpysp   .m1     a27,a21,a22             ; c15 t2 = b*p
        mpysp   .m2x    b22,a21,b21             ; c16 q = p/C
||      mpysp   .m1     a28,a24,a23             ;     t1 = a*ps (the previous window's ps)
        nop     3
        addsp   .l1     a23,a22,a24             ; c20 ps = t1 + t2 (lands at the next c16+8)
        nop     3
        mv      .l1     a24,a25                 ; c24 pe = ps
        cmpgtsp .s2x    b21,a24,b0              ; c25 q > ps?
        [b0]    mv      .l1x    b21,a25         ; c26 pe = q: pe = max(ps, q)
        spkernel 2,4                            ; c27
||      stw     .d2t1   a25,*b7++               ;     pe[n]
        stw     .d1t1   a24,*a29                ; ps for the next call
; ---------------------------------------------------------------- R2: r[n]
        mvkl    .s1     nlms_scratch+704,a3     ; a3 = &pe[n]
||      mvkl    .s2     nlms_scratch+704,b2
||      mv      .l2x    a12,b9
||      mvk     .l1     0,a28
        mvkh    .s1     nlms_scratch+704,a3
||      mvkh    .s2     nlms_scratch+704,b2     ; b2 = r[] (kept for T)
        mvc     .s2     b9,ilc                  ; ILC = samples
||      mvkh    .s1     0x40000000,a28          ; a28 = 2.0f
||      mv      .l1     a3,a7                   ; a7 = &r[0] (over pe[0])
        mvkl    .s1     0x3756bf95,a26          ; FLOOR = float32(128 * 1e-7)
        mvkh    .s1     0x3756bf95,a26
        nop     2
        sploop  6
        ldw     .d1t1   *a3++,a21               ;  c0 pe[n]
        nop     4
        addsp   .l1     a21,a26,a22             ;  c5 P = pe + FLOOR
        nop     3
        rcpsp   .s1     a22,a23                 ;  c9 r0
        mpysp   .m1     a22,a23,a24             ; c10 P*r0
        nop     1
        mv      .l1     a23,a25                 ; c12 keep r0
        mv      .d1     a22,a27                 ; c13 keep P
        subsp   .l1     a28,a24,a29             ; c14 2 - P*r0
        nop     3
        mpysp   .m1     a25,a29,a30             ; c18 r1 = r0*(2 - P*r0)
||      mv      .s1     a27,a31                 ;     keep P
        nop     4
        mpysp   .m1     a31,a30,a16             ; c23 P*r1
        nop     2
        mv      .s1     a30,a17                 ; c26 keep r1
        subsp   .l1     a28,a16,a2              ; c27 2 - P*r1
        nop     3
        mpysp   .m1     a17,a2,a1               ; c31 r2 = r1*(2 - P*r1)
        nop     3
        spkernel 5,0                            ; c35
||      stw     .d1t1   a1,*a7++                ;     r[n]
; ---------------------------------------------------------------- T: set-up
        ldw     .d2t2   *b2++,b29               ; r[0]; b2 = &r[1]
||      mvkl    .s1     nlms_scratch,a16        ; pmA = &m[0]
||      mvkl    .s2     0x41200000,b6
||      mv      .l1     a6,a18                  ; pxA = &xl[0]
||      add     .l2x    8,a6,b18                ; pxB
||      mv      .d1     a10,a27                 ; e_prev (A)
        ldw     .d2t1   *+b14(400),a21          ; leak (A)
||      mvkh    .s1     nlms_scratch,a16
||      mvkh    .s2     0x41200000,b6           ; b6 = +10.0f
||      mv      .l1x    b4,a17                  ; pwA = w
||      add     .l2     8,b4,b17                ; pwB
        ldw     .d2t2   *+b14(400),b21          ; leak (B)
||      shru    .s2     b10,2,b30               ; taps/4
||      add     .l2x    8,a16,b16               ; pmB
||      mv      .l1     a16,a7                  ; a7 = mn = &m[0]
||      mv      .d1x    b4,a19                  ; psA
        set     .s2     b6,31,31,b7             ; b7 = -10.0f
||      add     .d2     b4,8,b19                ; psB
||      mvk     .l1     0,a2                    ; lanes = +0.0
||      mvk     .s1     0,a3
||      mvk     .l2     0,b8
        mvk     .l2     0,b9
||      add     .s2x    -1,a12,b0               ; b0 = samples - 1
        mpysp   .m2     b5,b29,b28              ; s[0] = b*r[0]
||      mvc     .s2     b30,ilc                 ; ILC = taps/4
||      mv      .l2x    a10,b27                 ; e_prev (B)
        nop     3
        mpysp   .m2     b27,b28,b20             ; g1B = e_prev*s[0]
        mv      .l1x    b28,a28                 ; s[0] (A)
        mpysp   .m1     a27,a28,a20             ; g1A = e_prev*s[0]
; ---------------------------------------------------------------- T: one sample
tsample:
        sploop  6                               ; taps 4k..4k+3 (A: 4k, 4k+1; B: 4k+2, 4k+3)
        ldndw   .d1t1   *a16++[2],a23:a22       ;  c0 m[n+4k], m[n+4k+1]
||      ldndw   .d2t2   *b16++[2],b23:b22
        nop     3
        ldndw   .d1t1   *a17++[2],a25:a24       ;  c4 w
||      ldndw   .d2t2   *b17++[2],b25:b24
        mpysp   .m1     a20,a22,a28             ;  c5 g1*m
||      mpysp   .m2     b20,b22,b28
        mpysp   .m1     a20,a23,a29             ;  c6
||      mpysp   .m2     b20,b23,b29
        nop     2
        addsp   .l1     a24,a28,a30             ;  c9 t = w + g1*m
||      addsp   .l2     b24,b28,b30
        addsp   .l1     a25,a29,a31             ; c10
||      addsp   .l2     b25,b29,b31
        nop     2
        ldndw   .d1t1   *a18++[2],a25:a24       ; c13 x[n+4k], x[n+4k+1]
||      ldndw   .d2t2   *b18++[2],b25:b24
        nop     1
        mpysp   .m1     a21,a30,a26             ; c15 w' = leak*t
||      mpysp   .m2     b21,b30,b26
        mpysp   .m1     a21,a31,a27             ; c16
||      mpysp   .m2     b21,b31,b27
        nop     2
        mpysp   .m1     a26,a24,a28             ; c19 w'*x
||      mpysp   .m2     b26,b24,b28
        mpysp   .m1     a27,a25,a29             ; c20
||      mpysp   .m2     b27,b25,b29
||      stndw   .d1t1   a27:a26,*a19++[2]       ;     store w'
||      stndw   .d2t2   b27:b26,*b19++[2]
        nop     2
        addsp   .l1     a2,a28,a2               ; c23 lane 0 (A), lane 2 (B)
||      addsp   .l2     b8,b28,b8
        spkernel 3,1                            ; c24
||      addsp   .l1     a3,a29,a3               ;     lane 1 (A), lane 3 (B)
||      addsp   .l2     b9,b29,b9
; tail: lanes land at P2 (lanes 0, 2) and P3 (lanes 1, 3)
        ldw     .d1t1   *a4++,a22               ; P0 d[n] (A)
||      ldw     .d2t2   *b2++,b29               ;    r[n+1]
||      shru    .s2     b10,2,b30
||      add     .l1     4,a6,a6                 ;    xn += 4
||      add     .s1     4,a7,a7                 ;    mn += 4
        ldw     .d1t2   *-a4[1],b22             ; P1 d[n] (B)
||      mvc     .s2     b30,ilc                 ;    ILC = taps/4
||      mv      .l1     a6,a18                  ;    pxA
||      mv      .s1     a7,a16                  ;    pmA
        add     .l2x    8,a6,b18                ; P2 pxB
||      mv      .l1x    b4,a17                  ;    pwA
||      add     .d2     b4,8,b19                ;    psB
        addsp   .l1     a2,a3,a25               ; P3 u = l0 + l1
||      addsp   .l2     b8,b9,b25               ;    v = l2 + l3
||      add     .s2     8,b4,b17                ;    pwB
||      mvk     .s1     0,a3
||      mvk     .d2     0,b8
        mvk     .l2     0,b9                    ; P4
||      mv      .s1x    b4,a19                  ;    psA
||      add     .s2x    8,a7,b16                ;    pmB
        mpysp   .m2     b5,b29,b28              ; P5 s[n+1] = b*r[n+1]
||      subsp   .l1     a22,a5,a23              ;    d - 10
||      subsp   .s1     a22,a0,a24              ;    d + 10
        subsp   .l2     b22,b6,b23              ; P6 (B copies)
||      subsp   .s2     b22,b7,b24
        nop     1                               ; P7
        addsp   .l1x    a25,b25,a26             ; P8 y = u + v
        nop     1                               ; P9
        mv      .l1x    b28,a28                 ; P10 s[n+1] (A)
        nop     1                               ; P11
        cmpgtsp .s1     a26,a5,a1               ; P12 clip y (stock order)
||      subsp   .l1     a22,a26,a27             ;     e = d - y, before the clip
        [a1]    mv      .l1     a5,a26          ; P13
||      subsp   .l2x    b22,a26,b27
        cmpltsp .s1     a26,a0,a2               ; P14
        [a2]    mv      .l1     a0,a26          ; P15
        stw     .d1t1   a26,*a8++               ; P16 y[n]
||      [a1]    mv      .l1     a23,a27         ;     e = d - clip(y): select
        [a2]    mv      .l1     a24,a27         ; P17
||      [a1]    mv      .l2     b23,b27
||      [b0]    b       .s1     tsample
        cmpgtsp .s1     a27,a5,a1               ; P18 clip e (stock order)
||      [a2]    mv      .l2     b24,b27
||      sub     .d2     b0,1,b0
        [a1]    mv      .l1     a5,a27          ; P19
||      [a1]    mv      .l2     b6,b27
        cmpltsp .s1     a27,a0,a2               ; P20
        [a2]    mv      .l1     a0,a27          ; P21
||      [a2]    mv      .l2     b7,b27
        mpysp   .m1     a27,a28,a20             ; P22 g1 = e*s[n+1]
||      mpysp   .m2     b27,b28,b20
||      stw     .d1t1   a27,*a9++               ;     e[n]
||      mvk     .l1     0,a2                    ;     lane 0 = +0.0
; ---------------------------------------------------------------- return
        bnop    .s2     b3,5
||      mv      .l1     a27,a4                  ; A4 = last e
empty:
        bnop    .s2     b3,5
||      mv      .l1     a10,a4                  ; A4 = e_prev

; K[level] = float32(128 * 10^(P_ref[level]/10)), levels 0..15 (NLMS_REFINED.scale; level 0
; is the base -34 dB). Data, after the code: the listing stops before it.
        .align  3
nlms_ktable:
        .word   0x3d50b90a, 0x3cd137ea, 0x3cd137ea, 0x3cd137ea
        .word   0x3cd137ea, 0x3cd137ea, 0x3d25cb5f, 0x3d83621b
        .word   0x3dd03a77, 0x3e1310b1, 0x3e4fbc31, 0x3e1310b1
        .word   0x3dd03a77, 0x3e4fbc31, 0x3ecf3e37, 0x3f4ec08a
