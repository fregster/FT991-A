#!/usr/bin/env python3
"""Exhaustive static scan for anything that could reach the DNR v2a wrapper gap.

Question: does anything in the stock FT-991A DSP V01.12 image refer to, compute, or
transfer to the range the DNR v2a patch set loads, 0x1181EB24-0x1181EBFF (the start of
the unloaded gap 0x1181EB24-0x11821FFF, analysis/dsp/NOTES.md 7.1)?

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump (binutils 2.43.1) over the
code. Nothing from the firmware is executed. Checks, each over the whole loaded image:

 1. every 32-bit value at every byte offset of every record (pointers in .const, .cinit
    payloads, EDMA PaRAM templates, switch tables, the two blobs), as the global address
    0x118xxxxx and the local alias 0x008xxxxx;
 2. .cinit destinations and lengths (what c_int00's auto-init writes);
 3. every address formed in code: each MVKH/MVKLH is paired with the MVK/MVKL to the same
    register before it (any distance inside the function window); also lone MVKH values;
 4. every direct branch/call target (b, bnop, callp, bdec, bpos, addkpc) in the listing;
 5. DP-relative reach: B14-relative addressing uses unsigned offsets only, so nothing
    below DP (0x11835E08) is reachable through it;
 6. the nearest formed bases below the gap, so their indexed uses can be read by hand.

Usage: python3 -I gap_scan.py AH067_V0112.dat /path/to/tic6x-elf-objdump [LO HI]
(LO and HI in hex scan [LO, HI) instead; NOTES 7.4 uses 1181EB24 11822000 and
11835FC0 11838000.)
Exit status 0 when nothing reaches the range, 1 otherwise. Lab-notebook code.
"""

import re
import struct
import subprocess
import sys
import tempfile

L2 = 0x11800000
LO, HI = 0x1181EB24, 0x1181EC00          # bytes the patch set loads
GAP_HI = 0x11822000                      # end of the whole unloaded gap
if len(sys.argv) == 5:                   # optional: scan another range [LO, HI) instead
    LO = int(sys.argv[3], 16)
    HI = GAP_HI = int(sys.argv[4], 16)
ALIAS = 0x11000000                       # local L2 alias 0x008xxxxx = global - 0x11000000


def load(path):
    d = open(path, 'rb').read()
    img, recs, off = bytearray(0x40000), [], 12
    while True:
        n = struct.unpack_from('<I', d, off)[0]
        if n == 0:
            break
        a = struct.unpack_from('<I', d, off + 4)[0]
        img[a - L2:a - L2 + n] = d[off + 8:off + 8 + n]
        recs.append((a, n))
        off += 8 + n
    return img, recs


def hit(v, lo=LO, hi=GAP_HI):
    return lo <= v < hi or lo - ALIAS <= v < hi - ALIAS


def main():
    img, recs = load(sys.argv[1])
    objdump = sys.argv[2]
    bad = []

    # 1. every 32-bit value at every byte offset of every record
    n_vals, in_code = 0, []
    for a, n in recs:
        for i in range(n - 3):
            v = struct.unpack_from('<I', img, a - L2 + i)[0]
            n_vals += 1
            if hit(v):
                if a < 0x118172E0:       # vectors and .text: instruction bytes, see 3./4.
                    in_code.append(f'0x{v:08X} at 0x{a + i:08X}')
                else:
                    bad.append(f'data value 0x{v:08X} at 0x{a + i:08X}')
            if a >= 0x118172E0 and hit(v, LO, HI):
                bad.append(f'data value 0x{v:08X} (patched range) at 0x{a + i:08X}')
    print(f'1. {n_vals} 32-bit values (every byte offset, {len(recs)} records): '
          f'{len(bad)} in data records; {len(in_code)} byte windows inside .text read as a '
          f'value in the gap or its alias (instruction encodings, decoded in 3./4.), '
          f'{sum(hit(int(x[2:10], 16), LO, HI) for x in in_code)} of them in the patched range')

    # 2. .cinit records
    p, end, dests = 0x118172E0, 0x118172E0 + 0x360C, []
    while p < end:
        n = struct.unpack_from('<I', img, p - L2)[0]
        if n == 0:
            break
        dst = struct.unpack_from('<I', img, p - L2 + 4)[0]
        dests.append((dst, n))
        if dst < GAP_HI and dst + n > LO:
            bad.append(f'.cinit writes 0x{dst:08X}+{n}')
        p += (8 + n + 7) & ~7
    print(f'2. {len(dests)} .cinit records, destinations 0x{min(d for d, _ in dests):08X}-'
          f'0x{max(d + n for d, n in dests) - 1:08X}; none overlap the gap: '
          f'{not any(d < GAP_HI and d + n > LO for d, n in dests)}')

    # 3./4. code: objdump over every record that holds code (vectors and .text)
    with tempfile.NamedTemporaryFile(suffix='.bin') as f:
        f.write(img)
        f.flush()
        lst = subprocess.run([objdump, '-b', 'binary', '-m', 'tic6x', '-EL',
                              '--adjust-vma=0x11800000', '--start-address=0x11802000',
                              '--stop-address=0x118172E0', '-D', f.name],
                             capture_output=True, text=True, check=True).stdout
    low = {}                     # register -> last MVK/MVKL low half
    formed, lone_hi, targets = [], [], []
    rx = re.compile(r'^([0-9a-f]{8}):\s+[0-9a-f]+\s+(.*)$')
    for line in lst.splitlines():
        m = rx.match(line)
        if not m:
            continue
        addr, ins = int(m[1], 16), m[2]
        ins = re.sub(r'^\|\|\s*', '', ins)
        ins = re.sub(r'^\[!?[ab]\d\]\s*', '', ins)
        mm = re.match(r'mvk(l?)\s+\.\S+\s+(-?\d+),([ab]\d+)', ins)
        if mm:
            low[mm[3]] = int(mm[2]) & 0xFFFF
            continue
        mh = re.match(r'mvkl?h\s+\.\S+\s+(-?\d+),([ab]\d+)', ins)
        if mh:
            hi16 = (int(mh[1]) & 0xFFFFFFFF) >> 16
            if mh[2] in low:
                v = (hi16 << 16) | low[mh[2]]
                formed.append((addr, v))
                if hit(v):
                    bad.append(f'code forms 0x{v:08X} at 0x{addr:08X}')
            else:
                lone_hi.append((addr, hi16))
            continue
        mb = re.search(r'\b(?:callp|bnop|b|bdec|bpos|addkpc)\s+\.\S+\s+0x([0-9a-f]+)', ins)
        if mb:
            t = int(mb[1], 16)
            targets.append((addr, t))
            if hit(t):
                bad.append(f'branch to 0x{t:08X} at 0x{addr:08X}')
    print(f'3. {len(formed)} MVKL/MVKH address pairs formed in code; '
          f'{sum(hit(v) for _, v in formed)} reach the gap; '
          f'{len(lone_hi)} MVKH without a visible low half, high halves '
          f'{sorted({h for _, h in lone_hi if h in (0x1181, 0x0081, 0x1182, 0x0082)})} '
          f'(listed below if 0x1181/0x0081)')
    for a, h in lone_hi:
        if h in (0x1181, 0x0081):
            print(f'   lone MVKH 0x{h:04X} at 0x{a:08X}: check by hand')
    print(f'4. {len(targets)} direct branch/call targets; '
          f'{sum(hit(t) for _, t in targets)} in the gap; highest '
          f'0x{max(t for _, t in targets):08X}')

    # 5. DP
    print('5. B14 = 0x11835E08; B14-relative offsets are unsigned (ucst15 scaled), so the '
          'lowest DP-reachable address is 0x11835E08: the gap is unreachable that way')

    # 6. nearest bases below the gap
    near = sorted({v for _, v in formed if 0x1181E000 <= v < LO})
    print('6. formed addresses in 0x1181E000-0x1181EB23 (bases that an index could push '
          'into the gap; read their uses):')
    for v in near:
        sites = [f'0x{a:08X}' for a, w in formed if w == v]
        print(f'   0x{v:08X} formed at {", ".join(sites[:6])}{" ..." if len(sites) > 6 else ""}')
    above = sorted({v for _, v in formed if GAP_HI <= v < 0x11822100})
    print(f'   lowest formed address above the gap: 0x{min(above):08X}' if above else '')

    print('\nNOTHING REACHES 0x%08X-0x%08X' % (LO, GAP_HI - 1) if not bad else '\n'.join(bad))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
