#!/usr/bin/env python3
"""Check the DNR hook sites of the FT-991A DSP V01.12 image (static, data only).

Reads AH067_V0112.dat as data, rebuilds the L2 image from its section records and
checks the expected instruction words and constants that the DNR hook spec in
`analysis/dsp/NOTES.md` (section 8) relies on. Each row is decoded independently of
the disassembler (callp displacement, MVK/MVKH constants, float tables), so the
output is a second, machine check of the spec.

Nothing is executed. Run with `python3 -I dnr_hook_check.py AH067_V0112.dat`.
Exit status 0 when every check matches, 1 otherwise. This is a lab-notebook seed for
WS1's symbol drift tests (D1.4), not production code.
"""

import struct
import sys

L2 = 0x11800000


def load_image(path):
    data = open(path, 'rb').read()
    img = bytearray(0x40000)
    off = 12
    while True:
        n = struct.unpack_from('<I', data, off)[0]
        if n == 0:
            break
        addr = struct.unpack_from('<I', data, off + 4)[0]
        img[addr - L2:addr - L2 + n] = data[off + 8:off + 8 + n]
        off += 8 + n
    return img


def w32(img, a):
    return struct.unpack_from('<I', img, a - L2)[0]


def f32(img, a):
    return struct.unpack_from('<f', img, a - L2)[0]


def callp_target(word, addr):
    """CALLP (C64x+): cst21 in bits 27..7, word displacement from the fetch packet."""
    c = (word >> 7) & 0x1FFFFF
    if c & 0x100000:
        c -= 0x200000
    return (addr & ~0x1F) + 4 * c


def mvk_imm(word):
    """MVK/MVKL/MVKH (.S unit): 16-bit constant in bits 22..7."""
    return (word >> 7) & 0xFFFF


# (address, expected word, description, decoder)
CHECKS = [
    (0x11809294, 0x1008F193, 'audio chain: callp dnr_process (the hook site)', 'callp'),
    (0x11809298, 0x120302FC, '|| addaw .D1X b15,770,a4 (A4 = &buf[0], 48 floats)', None),
    (0x1180DA0C, 0x10130C10, 'dnr_process entry: callp save_regs (0x11817260)', 'callp'),
    (0x1180DA20, 0x02104B2A, 'mvk 0x2096 -> param DNR level (with next mvkh)', 'mvk'),
    (0x1180DA24, 0x0208C1EA, 'mvkh 0x1183 -> 0x11832096', 'mvk'),
    (0x1180DBE4, 0x022EE02A, 'mvk 24000,b4: fast-start limit (compare)', 'mvk'),
    (0x1180DC10, 0xC000182A, '[a0] mvk 48,b0: fast-start counter step', 'mvk'),
    (0x1180DC2C, 0x026666AA, 'mvk 0xCCCD,b4: steady-state step scale 0.2f (low)', 'mvk'),
    (0x1180DC30, 0x021F266A, 'mvkh 0x3E4C,b4: 0.2f (high)', 'mvk'),
    (0x1180DC34, 0x002EE02A, 'mvk 24000,b0: counter saturate value', 'mvk'),
    (0x1180DC90, 0x1FFF9013, 'callp lms (0x1180D900)', 'callp'),
    (0x1180DD18, 0x02DB8BA9, 'mvk 0xB717,a5: OFF->ON reset value 1e-4 (low); keep', 'mvk'),
    (0x1180DD54, 0x029C68E9, 'mvkh 0x38D1,a5: OFF->ON reset value 1e-4 (high); keep', 'mvk'),
    (0x1180DD94, 0x025B8BAB, 'mvk 0xB717,b4: fade-in step 1e-4/sample (low)', 'mvk'),
    (0x1180DDB0, 0x021C68EB, 'mvkh 0x38D1,b4: fade-in step 1e-4/sample (high)', 'mvk'),
    (0x1180DE70, 0x10127C11, 'dnr_process exit: callp restore_regs_and_return', 'callp'),
    (0x1180DE74, 0x0780C452, '|| addk 392,b15 (frame size 392)', None),
    # The other 48-sample chain call sites in 0x11808C20 (NOTES section 8.5).
    (0x11809258, 0x100A6413, 'chain: callp CW zero-in', 'callp'),
    (0x1180926C, 0x100E5613, 'chain: callp CTCSS decode', 'callp'),
    (0x11809284, 0x10070193, 'chain: callp manual notch', 'callp'),
    (0x1180928C, 0x1FFC0813, 'chain: callp DNF', 'callp'),
    (0x1180929C, 0x10118193, 'chain: callp contour', 'callp'),
    (0x118092A4, 0x1FFAD193, 'chain: callp band-pass (+0x0DE)', 'callp'),
    (0x118092AC, 0x10106513, 'chain: callp AF high-cut (in SP+0xC08, out SP+0xE48)', 'callp'),
    (0x118092B8, 0x100F5313, 'chain: callp AF low-cut (in SP+0xE48, out SP+0xC08)', 'callp'),
]


def main():
    img = load_image(sys.argv[1])
    ok = True
    print('addr        word      expect    ok  decoded            meaning')
    for a, exp, desc, dec in CHECKS:
        w = w32(img, a)
        good = w == exp
        ok &= good
        d = ''
        if dec == 'callp':
            d = f'-> 0x{callp_target(w, a):08X}'
        elif dec == 'mvk':
            d = f'imm 0x{mvk_imm(w):04X} ({mvk_imm(w)})'
        print(f'0x{a:08X}  {w:08X}  {exp:08X}  {"ok" if good else "NO"}  {d:<17}  {desc}')
    print()
    print('level  A (leak) @0x1181E8A8   B (step) @0x1181E8F0')
    for lv in range(17):
        print(f'{lv:5d}  {f32(img, 0x1181E8A8 + 4 * lv):.6f}              '
              f'{f32(img, 0x1181E8F0 + 4 * lv):.6f}')
    for name, v in (('0.2f', 0x3E4CCCCD), ('1e-4f', 0x38D1B717), ('5e-5f', 0x3851B717)):
        print(f'{name:6s} = 0x{v:08X} = {struct.unpack("<f", struct.pack("<I", v))[0]:.8g}')
    print('ALL OK' if ok else 'MISMATCH')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
