#!/usr/bin/env python3
"""Check every row of the DNR v2 stage A specification against both firmware images.

Reads, as data only:
  * the FT-991A DSP V01.12 container AH067_V0112.dat, and
  * the FTDX10 IFDSP V01.20 file FTDX10_IFDSP_V0120.SFL (newer .SFL: rolling key from
    offset 0x240, inner sum32 container, TI AIS section loads; analysis/ftdx10/NOTES.md 1.3).

For each row of analysis/dsp/dnr_v2a.md it checks the FT-991A stock word or value, the
FTDX10 word or value, and that the replacement word computed for the FT-991A has the
same immediate as the FTDX10 instruction. It also checks the things that must be the
same in both radios (levels 9-15 of both tables, the 0.2 step scale, the OFF->ON reset
value, the +-10 clip, mu = 4.0, the six pre-filter biquads, the level clamp).

Nothing is executed. Run:
  python3 -I dnr_v2a_check.py AH067_V0112.dat FTDX10_IFDSP_V0120.SFL
Exit status 0 when every check matches, 1 otherwise. Lab-notebook code, not production.
"""

import struct
import sys

L2 = 0x11800000
KEY = (
    30, 39, 27, 18, 17, 22, 25, 23, 36, 37, 41, 28, 13, 11, 6, 4, 3, 1, 2, 5, 7, 12,
    14, 15, 24, 29, 32, 34, 42, 43, 8, 9, 10, 16, 19, 20, 21, 26, 31, 33, 40, 35, 38,
)


def load_dat(path):
    """FT-991A .dat: size, sum32, entry, then (len, addr, data) records, len 0 ends."""
    data = open(path, 'rb').read()
    assert struct.unpack_from('<I', data, 0)[0] == len(data), 'dat size'
    assert struct.unpack_from('<I', data, 4)[0] == sum(data[8:]) & 0xFFFFFFFF, 'dat sum'
    img, secs, off = bytearray(0x40000), [], 12
    while True:
        n = struct.unpack_from('<I', data, off)[0]
        if n == 0:
            break
        a = struct.unpack_from('<I', data, off + 4)[0]
        img[a - L2:a - L2 + n] = data[off + 8:off + 8 + n]
        secs.append((a, n))
        off += 8 + n
    return img, secs


def load_ifdsp(path):
    """FTDX10 IFDSP .SFL: key-shifted body from 0x240, sum32 container, AIS loads."""
    raw = open(path, 'rb').read()
    body = bytes((b - KEY[i % 43]) & 0xFF for i, b in enumerate(raw[0x240:]))
    assert struct.unpack_from('<I', body, 0)[0] == len(body), 'ifdsp size'
    assert struct.unpack_from('<I', body, 4)[0] == sum(body[8:]) & 0xFFFFFFFF, 'ifdsp sum'
    assert body[12:16] == b'TIPA', 'AIS magic'
    img, secs, p = bytearray(0x40000), [], 16
    while p < len(body):
        typ, tag = body[p], body[p + 1:p + 4]
        assert tag == b'YSX', f'AIS tag at {p:#x}'
        p += 4
        if typ == 0x01:
            a, n = struct.unpack_from('<II', body, p)
            if L2 <= a < L2 + 0x40000:
                img[a - L2:a - L2 + n] = body[p + 8:p + 8 + n]
            secs.append((a, n))
            p += 8 + n
        elif typ == 0x06:
            p += 4
            break
        elif typ == 0x0D:
            argc = struct.unpack_from('<I', body, p)[0] >> 16
            p += 4 + 4 * argc
        else:
            raise AssertionError(f'AIS type {typ:#x}')
    return img, secs


def w32(img, a):
    return struct.unpack_from('<I', img, a - L2)[0]


def f32(img, a):
    return struct.unpack_from('<f', img, a - L2)[0]


def imm16(word):
    """MVK/MVKL/MVKH (.S unit, 32-bit form): cst16 in bits 22..7."""
    return (word >> 7) & 0xFFFF


def set_imm16(word, value):
    return (word & ~(0xFFFF << 7)) | ((value & 0xFFFF) << 7)


def cinit_records(img, start, length):
    """COFF-ABI .cinit: (u32 len, u32 dest, data) records, 8-byte aligned, len 0 ends."""
    recs, p = {}, start
    while p < start + length:
        n = w32(img, p)
        if n == 0:
            break
        dest = w32(img, p + 4)
        recs[dest] = bytes(img[p + 8 - L2:p + 8 + n - L2])
        p += (8 + n + 7) & ~7
    return recs


def u16(img, a):
    return struct.unpack_from('<H', img, a - L2)[0]


def main():
    fa, fa_secs = load_dat(sys.argv[1])
    dx, dx_secs = load_ifdsp(sys.argv[2])
    ok = True

    def check(cond, text):
        nonlocal ok
        ok &= bool(cond)
        print(f'{"ok" if cond else "NO"}  {text}')

    print('== 1. DNR tables, index = level (FT-991A A 0x1181E8A8, B 0x1181E8F0; '
          'FTDX10 A 0x11832538, B 0x11832580)')
    print('lvl  A 991A      A FTDX10    B 991A      B FTDX10    diff')
    diffs = []
    for lv in range(17):
        a1 = w32(fa, 0x1181E8A8 + 4 * lv)
        a2 = w32(dx, 0x11832538 + 4 * lv)
        b1 = w32(fa, 0x1181E8F0 + 4 * lv)
        b2 = w32(dx, 0x11832580 + 4 * lv)
        d = []
        if a1 != a2:
            d.append('A')
            diffs.append(('A', lv, 0x1181E8A8 + 4 * lv, a1, a2))
        if b1 != b2:
            d.append('B')
            diffs.append(('B', lv, 0x1181E8F0 + 4 * lv, b1, b2))
        print(f'{lv:3d}  {f32(fa, 0x1181E8A8 + 4 * lv):.6f}  {f32(dx, 0x11832538 + 4 * lv):.6f}'
              f'    {f32(fa, 0x1181E8F0 + 4 * lv):.6f}  {f32(dx, 0x11832580 + 4 * lv):.6f}'
              f'    {"".join(d) or "-"}')
    check([(b, lv) for b, lv, *_ in diffs]
          == [('A', 1), ('B', 1), ('A', 2), ('B', 2), ('A', 3), ('B', 3), ('A', 4), ('B', 4),
              ('A', 5), ('A', 6), ('A', 7), ('A', 8)],
          'tables differ exactly at A levels 1-8 and B levels 1-4 (12 words)')
    check(all(w32(fa, 0x1181E8A8 + 4 * lv) == w32(dx, 0x11832538 + 4 * lv)
              and w32(fa, 0x1181E8F0 + 4 * lv) == w32(dx, 0x11832580 + 4 * lv)
              for lv in range(9, 16)),
          'levels 9-15 are bit-identical in both tables of both radios')
    check(all(w32(fa, 0x1181E8A8 + 4 * lv) == w32(dx, 0x11832538 + 4 * lv)
              and w32(fa, 0x1181E8F0 + 4 * lv) == w32(dx, 0x11832580 + 4 * lv)
              for lv in (0, 16)),
          'index 0 and the unreachable index 16 are identical too')
    print('table patch words (FT-991A address: stock -> FTDX10 bytes, file order):')
    for bank, lv, a, s, n in diffs:
        print(f'   {bank} L{lv:<2d} 0x{a:08X}: {struct.pack("<I", s).hex()} -> '
              f'{struct.pack("<I", n).hex()}  ({struct.unpack("<f", struct.pack("<I", s))[0]:.6g}'
              f' -> {struct.unpack("<f", struct.pack("<I", n))[0]:.6g})')

    print('\n== 2. Table users (code loads the table base by MVKL/MVKH)')
    check(imm16(w32(fa, 0x1180DBF0)) == 0xE8F0 and imm16(w32(fa, 0x1180DBF4)) == 0x1181,
          'FT-991A 0x1180DBF0/F4: mvkl/mvkh 0x1181E8F0 (B table)')
    check(imm16(w32(fa, 0x1180DC48)) == 0xE8A8, 'FT-991A 0x1180DC48: mvkl 0xE8A8 (A table, low half)')
    check(imm16(w32(dx, 0x1180AA40)) == 0x2580 and imm16(w32(dx, 0x1180AA44)) == 0x1183,
          'FTDX10 0x1180AA40/44: mvkl/mvkh 0x11832580 (B table)')
    check(imm16(w32(dx, 0x1180AA94)) == 0x2538 and imm16(w32(dx, 0x1180AA98)) == 0x1183,
          'FTDX10 0x1180AA94/98: mvkl/mvkh 0x11832538 (A table)')

    print('\n== 3. Fast-start limit 24000 -> 15000 (two MVK sites in each radio)')
    for fa_a, dx_a, reg in ((0x1180DBE4, 0x1180AA24, 'b4'), (0x1180DC34, 0x1180AA68, 'b0')):
        s, d = w32(fa, fa_a), w32(dx, dx_a)
        new = set_imm16(s, 15000)
        check(imm16(s) == 24000, f'FT-991A 0x{fa_a:08X} {s:08X} mvk 24000,{reg}')
        check(imm16(d) == 15000, f'FTDX10  0x{dx_a:08X} {d:08X} mvk 15000,{reg}')
        check(new == d, f'replacement {new:08X} ({struct.pack("<I", new).hex()}) '
                        f'equals the FTDX10 word bit for bit (same unit and register)')

    print('\n== 4. Fade-in step per sample 1e-4 -> 5e-5 (MVKH half only)')
    s = w32(fa, 0x1180DDB0)
    new = set_imm16(s, 0x3851)
    check(imm16(w32(fa, 0x1180DD94)) == 0xB717, 'FT-991A 0x1180DD94 mvkl 0xB717,b4 (kept)')
    check(imm16(s) == 0x38D1, f'FT-991A 0x1180DDB0 {s:08X} mvkh 0x38D1,b4')
    check(new == 0x021C28EB, f'replacement {new:08X} ({struct.pack("<I", new).hex()})')
    for lo, hi, what in ((0x1180AC88, 0x1180ACA8, 'a3 (per-sample loop)'),
                         (0x1180ACA0, 0x1180AD34, 'b17 (SPLOOP path)')):
        check(imm16(w32(dx, lo)) == 0xB717 and imm16(w32(dx, hi)) == 0x3851,
              f'FTDX10 0x{lo:08X}/0x{hi:08X} mvkl/mvkh 0x3851B717 = 5e-5 into {what}')

    print('\n== 5. -10 dB in / +10 dB out (FTDX10 only)')
    for lo, hi, val, what in ((0x1180A7F4, 0x1180A800, 0x3EA1E89B, 'input x0.31622776 (loop 1)'),
                              (0x1180A828, 0x1180A82C, 0x3EA1E89B, 'input x0.31622776 (loop 2)'),
                              (0x1180AC94, 0x1180ACA4, 0x404A62C2, 'output x3.1622777 (loop 1)'),
                              (0x1180ACB4, 0x1180ACBC, 0x404A62C2, 'output x3.1622777 (loop 2)')):
        got = (imm16(w32(dx, hi)) << 16) | imm16(w32(dx, lo))
        check(got == val, f'FTDX10 0x{lo:08X}/0x{hi:08X} = 0x{got:08X} '
                          f'= {struct.unpack("<f", struct.pack("<I", got))[0]:.8g}: {what}')
    check(imm16(w32(dx, 0x1180A7D4)) == 0x29B8 and imm16(w32(dx, 0x1180A7D8)) == 0x1182,
          'FTDX10 scaled copy goes to 0x118229B8 (A11), original buffer kept in A12')
    # 32-bit MVKH .S words have bits 6..2 = 11010 (0x68 under mask 0x7C).
    hits = {v: [a for a in range(0x11802200, 0x118172E0, 4)
                if (w32(fa, a) & 0x7C) == 0x68 and imm16(w32(fa, a)) == v >> 16]
            for v in (0x3EA1E89B, 0x404A62C2)}
    check(hits[0x3EA1E89B] == [], 'FT-991A .text has no MVKH 0x3EA1 (no -10 dB constant)')
    check(hits[0x404A62C2] == [0x11804A68]
          and imm16(w32(fa, 0x11804A60)) == 0x62C2 and w32(fa, 0x11804A74) == 0x0000137E,
          'FT-991A builds 3.1622777 only once, at 0x11804A60/68 -> DP+76, outside dnr_process '
          '(read by the INT5 path at 0x11804308); stock DNR has no scaling')
    prod = struct.unpack('<f', struct.pack('<f', 0.31622776 * 3.1622777))[0]
    print(f'    float32(0.31622776 * 3.1622777) = {prod!r}')

    print('\n== 6. Must stay the same (checked equal in both radios)')
    check(imm16(w32(fa, 0x1180DC2C)) == 0xCCCD and imm16(w32(fa, 0x1180DC30)) == 0x3E4C
          and imm16(w32(dx, 0x1180AA4C)) == 0xCCCD and imm16(w32(dx, 0x1180AA50)) == 0x3E4C,
          'steady-state step scale 0.2f: FT-991A 0x1180DC2C/30, FTDX10 0x1180AA4C/50')
    check(imm16(w32(fa, 0x1180DD18)) == 0xB717 and imm16(w32(fa, 0x1180DD54)) == 0x38D1
          and imm16(w32(dx, 0x1180A574)) == 0xB717 and imm16(w32(dx, 0x1180A580)) == 0x38D1,
          'OFF->ON reset value 1e-4: FT-991A 0x1180DD18/54, FTDX10 0x1180A574/80')
    check(imm16(w32(fa, 0x1180D8C0)) == 0xBE77 and imm16(w32(fa, 0x1180D8CC)) == 0x3F7F
          and imm16(w32(dx, 0x1180A6AC)) == 0xBE77 and imm16(w32(dx, 0x1180A6B0)) == 0x3F7F,
          'default leak 0.999 before the first block: FT-991A 0x1180D8C0/CC, FTDX10 0x1180A6AC/B0')
    check(imm16(w32(dx, 0x1180AAE4)) == 0x4120, 'FTDX10 clip bound 10.0f (mvkh 0x4120 at 0x1180AAE4)')
    fa_c = cinit_records(fa, 0x118172E0, 0x360C)
    dx_c = cinit_records(dx, 0x11827CE0, 0x4674)
    fa_mu = next(v for k, v in fa_c.items() if k <= 0x11835F9C < k + len(v))
    dx_mu = next(v for k, v in dx_c.items() if k <= 0x11832898 < k + len(v))
    mu1 = struct.unpack_from('<f', fa_mu, 0x11835F9C - next(k for k, v in fa_c.items() if v is fa_mu))[0]
    mu2 = struct.unpack_from('<f', dx_mu, 0x11832898 - next(k for k, v in dx_c.items() if v is dx_mu))[0]
    check(mu1 == mu2 == 4.0, f'LMS mu: FT-991A DP+404 (0x11835F9C) = {mu1}, '
                             f'FTDX10 DP+400 (0x11832898, B14 = 0x11832708) = {mu2}')
    check(fa_c.get(0x11833158) == dx_c.get(0x11827A30) and len(fa_c[0x11833158]) == 72,
          'DNR pre-filter b coefficients: FT-991A 0x11833158 == FTDX10 0x11827A30 (72 B)')
    check(fa_c.get(0x118331A0) == dx_c.get(0x11827A78) and len(fa_c[0x118331A0]) == 48,
          'DNR pre-filter a coefficients: FT-991A 0x118331A0 == FTDX10 0x11827A78 (48 B)')
    check(w32(fa, 0x1180DA58) == 0x00800828 and imm16(w32(fa, 0x1180DA88)) == 15
          and u16(dx, 0x1180A884) == 0x1012 and w32(dx, 0x1180A888) == 0xD53CA35A,
          'level clamp to 15 (mvk 16; cmplt; [!a0] mvk 15): FT-991A 0x1180DA58/88, '
          'FTDX10 0x1180A884/88 (.L2 form)')

    print('\n== 7. Hook site and wrapper placement (FT-991A)')
    check(w32(fa, 0x11809294) == 0x1008F193, 'callp dnr_process at 0x11809294 = 1008F193')
    end = {a + n: (a, n) for a, n in fa_secs}
    check(0x1181EB24 in end and end[0x1181EB24] == (0x1181EAC4, 0x60),
          'record 0x1181EAC4 len 0x60 ends exactly at 0x1181EB24')
    nxt = min(a for a, _ in fa_secs if a >= 0x1181EB24)
    check(nxt == 0x11833528, f'next loaded address after 0x1181EB24 is 0x{nxt:08X}')
    wrap = 0x1181EB40
    word = 0x10000013 | ((((wrap - 0x11809280) >> 2) & 0x1FFFFF) << 7)
    print(f'    callp to a wrapper at 0x{wrap:08X}: word {word:08X} '
          f'(bytes {struct.pack("<I", word).hex()})')

    print('\nALL OK' if ok else '\nMISMATCH')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
