; WS11 D11.3: the NLMS kernel's K per DNR level, read by lms_entry (lms_entry.s).
;
; K[level] = float32(128 * 10^(P_ref[level]/10)), levels 0..15: NLMS_REFINED.scale(level)
; (lab/ft991a_lab/nlms.py, the maintainer's nlms-refined, #196). Data: linked between
; lms_entry and the kernel, two whole fetch packets, so that the kernel is the last thing in
; the section and assembles to exactly the bytes it has alone (feat_nlms.pin).
; tests/golden/test_dnr_v2b_nlms.py checks every word against the lab module.

        .text
        .global nlms_ktable
nlms_ktable:
        .word   0x3d50b90a, 0x3cd137ea, 0x3cd137ea, 0x3cd137ea
        .word   0x3cd137ea, 0x3cd137ea, 0x3d25cb5f, 0x3d83621b
        .word   0x3dd03a77, 0x3e1310b1, 0x3e4fbc31, 0x3e1310b1
        .word   0x3dd03a77, 0x3e4fbc31, 0x3ecf3e37, 0x3f4ec08a
