; DNR v2 stage A: fixed -10 dB input and +10 dB output scaling around the FT-991A's
; stock DNR, dnr_process (0x1180DA0C) in DSP V01.12. Our own code (CLAUDE.md rule 5);
; the behaviour, not the code, follows the FTDX10. Spec: analysis/dsp/dnr_v2a.md.
;
; Reached from the audio chain by retargeting the single `callp 0x1180DA0C` at
; 0x11809294. Contract on entry (analysis/dsp/NOTES.md 8.2): A4 = buf, 48 float32
; samples processed in place; B3 = return address; B15 = SP (8-byte aligned).
; TI C6000 ABI: A10-A15 and B10-B14 are callee-saved, everything used here is scratch
; except A10, which is saved.
;
; With the DNR level at 0 (off) the wrapper only calls dnr_process, so DNR off stays
; bit-exact with stock. Otherwise:
;   buf *= 0.31622776 (0x3EA1E89B); dnr_process(buf); buf *= 3.1622777 (0x404A62C2)
;
; Assemble (GNU binutils 2.43.1, tic6x-elf):
;   tic6x-elf-as -march=c674x -mlittle-endian -o wrapper.o wrapper.s
;   tic6x-elf-ld -EL -Ttext=0x1181EB40 --defsym=dnr_process=0x1180DA0C -o wrapper.elf wrapper.o
; and check every word with tic6x-elf-objdump -d wrapper.elf.

        .text
        .global dnr_v2a_wrap
dnr_v2a_wrap:
        stw     .d2t2   b3, *b15--(8)           ; push B3; SP stays 8-byte aligned
        stw     .d2t1   a10, *+b15(4)           ; push A10 (callee-saved)
        mvkl    .s2     0x11832096, b5          ; &param_dnr_level (s16, 0 = off)
        mvkh    .s2     0x11832096, b5
        ldhu    .d2t1   *b5, a2                 ; A2 = DNR level (4 delay slots)
        mv      .l1     a4, a10                 ; A10 = buf
        nop     3
  [!a2] b       .s1     off                     ; level 0: no scaling at all
        mvkl    .s2     0x3EA1E89B, b4          ; delay slots 1-5 (harmless if taken)
        mvkh    .s2     0x3EA1E89B, b4          ; B4 = 0.31622776f (-10 dB)
        mvk     .s1     48, a1                  ; A1 = sample count
        nop     2

in_loop:                                        ; 11 cycles per sample
        ldw     .d1t1   *a4, a3
        sub     .l1     a1, 1, a1
        nop     3
        mpysp   .m1x    a3, b4, a3
||[a1]  b       .s1     in_loop
        nop     3
        stw     .d1t1   a3, *a4++
        nop     1

        mv      .l1     a10, a4
        callp   .s2     dnr_process, b3         ; stock DNR on the scaled buffer
        mv      .l1     a10, a4                 ; A10 survives (callee-saved)
        mvkl    .s2     0x404A62C2, b4
        mvkh    .s2     0x404A62C2, b4          ; B4 = 3.1622777f (+10 dB)
        mvk     .s1     48, a1

out_loop:
        ldw     .d1t1   *a4, a3
        sub     .l1     a1, 1, a1
        nop     3
        mpysp   .m1x    a3, b4, a3
||[a1]  b       .s1     out_loop
        nop     3
        stw     .d1t1   a3, *a4++
        nop     1

        b       .s1     done
        nop     5

off:
        mv      .l1     a10, a4
        callp   .s2     dnr_process, b3         ; level 0: stock behaviour

done:
        ldw     .d2t1   *+b15(4), a10           ; pop A10
        ldw     .d2t2   *++b15(8), b3           ; pop B3, SP restored
        nop     4
        b       .s2     b3
        nop     5
