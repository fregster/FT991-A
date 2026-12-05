#!/usr/bin/env python3
"""Static check of the CW zero-in facts in analysis/dsp/cw_dsp_facts.md (WS2 D2.6, plan F0.8).

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump (binutils 2.43.1) over the
code. Nothing from the firmware is executed. It checks:

 1. the instruction words of the zero-in 0x1180E560 that the note relies on: the field 0x42
    base, the low-12-bit extraction of the pitch, the x10.0 scale, the 512-sample gate, the
    7.8125 Hz bin, the +-990 Hz clamp, the +-5 rounding, the x0.1 scale, the "> 10" test and
    the store of the result to field 0x22 (0x11832050) through `subaw a11,16`;
 2. that the only MVKL/MVKH pair forming field 0x42 (0x11832090) is the one in the zero-in,
    that no pair forms field 0x22 (0x11832050), and that every pair forming an address in the
    zero-in's private block 0x11832FD8-0x11832FFB is inside 0x1180E520-0x1180EB1F;
 3. optionally (third argument: the decoded MAIN V02.07 image, flat from address 0), the
    MAIN sender 0x68B8-0x68E8 of ID 0x42: high byte the constant 0x80, low byte index + 0x1E.

Usage: python3 -I cw_zeroin_check.py AH067_V0112.dat /path/to/tic6x-elf-objdump [MAIN.bin]
Exit status 0 when every check holds, 1 otherwise. Lab-notebook code.
"""

import re
import struct
import subprocess
import sys
import tempfile

L2 = 0x11800000
RX = re.compile(r'^([0-9a-f]{8}):\s+([0-9a-f]+)\s+(.*)$')

# address -> (instruction word as objdump prints it, what the note uses it for)
WORDS = {
    0x1180E56C: ('05904828', 'mvk .S1 8336,a11 (low half of field 0x42, 0x11832090)'),
    0x1180E574: ('0588c1e8', 'mvkh .S1 0x1183....,a11'),
    0x1180E568: ('0617ec2b', 'mvk .S2 12248,b12 (zero-in block 0x11832FD8: pitch shadow)'),
    0x1180E592: ('14e8', 'cmpeq: field 0x42 against its shadow'),
    0x1180E5A0: ('00829408', 'extu .S1 a0,20,20,a1: low 12 bits of field 0x42 only'),
    0x1180E5AC: ('02a09068', 'mvkh 0x4120....: 10.0f, pitch in Hz = low12 x 10'),
    0x1180E6E2: ('2a22', 'set a4,9,9: 512, the decimated-sample count that gates the FFT'),
    0x1180E730: ('c0007c11', '[a0] b 0x1180EB00: return early until 512 samples are in'),
    0x1180E9E4: ('04930ca2', 'shl 63,24: 0.5f'),
    0x1180E9F4: ('101d', 'ldw *+b4(0),b17: pitch in Hz (0x11832FDC)'),
    0x1180EA08: ('01a07d68', 'mvkh 0x40FA....: 7.8125 Hz per bin'),
    0x1180EA30: ('01c41238', 'subsp a0,b17,a3: peak frequency minus pitch'),
    0x1180E9F8: ('04223bea', 'mvkh 0x4477.... (with mvk -32768): +990.0f clamp'),
    0x1180EA54: ('03623be8', 'mvkh 0xC477.... (with mvk -32768): -990.0f clamp'),
    0x1180EA78: ('22a05068', 'mvkh 0x40A0....: 5.0f, round half away from zero'),
    0x1180EAB8: ('021ee668', 'mvkh 0x3DCC.... (with mvk -13107): 0.1f'),
    0x1180EAC4: ('000d4bda', 'cmpltu 10,b3,b0: more than 10 bins counted -> result 0'),
    0x1180EAF4: ('022e1dc1', 'subaw .D1 a11,16,a4: 0x11832090 - 64 = 0x11832050 (field 0x22)'),
    0x1180EAFA: ('0214', 'sth a1,*+a4(0): the result to field 0x22'),
}

MAIN_SENDER = (0x68BC, bytes.fromhex(
    '5e02822c a802 4704 a803 4620'          # jsr 0x2822C; cmp.b #2/#3; bne skip
    '6a2900ff24d6 6a2800ff2c23 1c89 4710'   # r1l = 0xFF24D6; shadow 0xFF2C23; same -> skip
    '6aa900ff2c23 891e f180 f842 5e005786'  # shadow = r1l; r1l += 0x1E; r1h = 0x80; id 0x42
    .replace(' ', '')))


def load(path):
    d = open(path, 'rb').read()
    img, off = bytearray(0x40000), 12
    while True:
        n = struct.unpack_from('<I', d, off)[0]
        if n == 0:
            break
        a = struct.unpack_from('<I', d, off + 4)[0]
        img[a - L2:a - L2 + n] = d[off + 8:off + 8 + n]
        off += 8 + n
    return img


def formed_addresses(lst):
    low, formed = {}, []
    for line in lst.splitlines():
        m = RX.match(line)
        if not m:
            continue
        t = re.sub(r'^\|\|\s*', '', m[3].strip())
        t = re.sub(r'^\[!?[ab]\d+\]\s*', '', t)
        mm = re.match(r'mvk(l?)\s+\.\S+\s+(-?\d+),([ab]\d+)', t)
        if mm:
            low[mm[3]] = (int(m[1], 16), int(mm[2]) & 0xFFFF)
            continue
        mh = re.match(r'mvkl?h\s+\.\S+\s+(-?\d+),([ab]\d+)', t)
        if mh and mh[2] in low:
            site, lo = low[mh[2]]
            formed.append((site, ((int(mh[1]) & 0xFFFFFFFF) >> 16) << 16 | lo))
    return formed


def main():
    img = load(sys.argv[1])
    with tempfile.NamedTemporaryFile(suffix='.bin') as f:
        f.write(img)
        f.flush()
        lst = subprocess.run([sys.argv[2], '-b', 'binary', '-m', 'tic6x', '-EL',
                              '--adjust-vma=0x11800000', '--start-address=0x11802000',
                              '--stop-address=0x118172E0', '-D', f.name],
                             capture_output=True, text=True, check=True).stdout
    words = {int(m[1], 16): m[2] for m in map(RX.match, lst.splitlines()) if m}
    bad = []
    for a, (w, what) in sorted(WORDS.items()):
        ok = words.get(a) == w
        print(f'1. 0x{a:08X} {w}: {what}: {ok}')
        if not ok:
            bad.append(f'word at 0x{a:08X}')

    formed = formed_addresses(lst)
    f42 = sorted({s for s, v in formed if v == 0x11832090})
    f22 = sorted({s for s, v in formed if v == 0x11832050})
    blk = sorted({(s, v) for s, v in formed if 0x11832FD8 <= v <= 0x11832FFB})
    print('2. field 0x42 formed at: ' + ' '.join(f'0x{s:08X}' for s in f42))
    print('   field 0x22 formed at: ' + (' '.join(f'0x{s:08X}' for s in f22) or 'nowhere'))
    print('   zero-in block formed at: ' + ', '.join(f'0x{v:08X} at 0x{s:08X}' for s, v in blk))
    if f42 != [0x1180E56C]:
        bad.append('field 0x42 formed elsewhere')
    if f22:
        bad.append('field 0x22 formed directly')
    if not blk or any(not 0x1180E520 <= s < 0x1180EB20 for s, _ in blk):
        bad.append('zero-in block formed outside the zero-in')

    if len(sys.argv) > 3:
        main_img = open(sys.argv[3], 'rb').read()
        a, want = MAIN_SENDER
        ok = main_img[a:a + len(want)] == want
        print(f'3. MAIN 0x{a:04X}-0x{a + len(want) - 1:04X}: ID 0x42 = 0x80 << 8 | (index + 0x1E): {ok}')
        if not ok:
            bad.append('MAIN sender of ID 0x42')
    print('\nALL OK' if not bad else '\n'.join(bad))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
