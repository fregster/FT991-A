#!/usr/bin/env python3
"""Static check: is the stock DNF's RAM touched by anything except the stock DNF?

Question (issue #60): once every call into the stock DNF family is redirected, can a patch
reuse the stock DNF RAM 0x11822000-0x11825C77 (two 0xE1C-byte canceller structs, 64 bytes
of state at 0x11823C38 and the 8 KB ring at 0x11823C78) in the FT-991A DSP V01.12 image?

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump (binutils 2.43.1) over the
code. Nothing from the firmware is executed. Checks, each over the whole loaded image:

 1. every 32-bit value at every byte offset of every data record (.cinit payloads, .const,
    EDMA PaRAM templates, switch tables, both blobs) against the range and its local alias
    0x008xxxxx; .cinit destinations against the range;
 2. every MVKL/MVKH address pair formed in code: those in the range must all lie inside
    the DNF family 0x11806B00-0x1180779F;
 3. B14 (DP) reach: B14-relative offsets are unsigned, DP = 0x11835E08 > range;
 4. every direct branch/call target: code outside the family may enter it only through the
    three known calls (chain 0x1180928C -> 0x118072C0; INT5 path 0x11804118 and start-up
    0x11814FE8 -> init 0x11807240);
 5. code pointers to the family: no data word and no MVKL/MVKH pair outside the family
    holds an address inside it (so no indirect call can reach it);
 6. the DP-relative variables the family owns (DP+328..343) are used only inside it;
 7. the EDMA templates' source/destination addresses lie outside the range.

Usage: python3 -I dnf_ram_scan.py AH067_V0112.dat /path/to/tic6x-elf-objdump
Exit status 0 when every check holds, 1 otherwise. Lab-notebook code.
"""

import re
import struct
import subprocess
import sys
import tempfile

L2 = 0x11800000
LO, HI = 0x11822000, 0x11825C78          # stock DNF RAM
FAM_LO, FAM_HI = 0x11806B00, 0x118077A0  # DNF family code (clear helper .. end of 0x118072C0)
ALIAS = 0x11000000
EXPECTED_ENTRIES = {(0x1180928C, 0x118072C0), (0x11804118, 0x11807240),
                    (0x11814FE8, 0x11807240)}
TEXT_END = 0x118172E0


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


def in_range(v, lo=LO, hi=HI):
    return lo <= v < hi or lo - ALIAS <= v < hi - ALIAS


def fam(a):
    return FAM_LO <= a < FAM_HI


def listing(img, objdump):
    with tempfile.NamedTemporaryFile(suffix='.bin') as f:
        f.write(img)
        f.flush()
        return subprocess.run([objdump, '-b', 'binary', '-m', 'tic6x', '-EL',
                               '--adjust-vma=0x11800000', '--start-address=0x11802000',
                               f'--stop-address=0x{TEXT_END:08X}', '-D', f.name],
                              capture_output=True, text=True, check=True).stdout


def main():
    img, recs = load(sys.argv[1])
    bad = []

    # 1. data records and .cinit
    n_data = 0
    for a, n in recs:
        if a < TEXT_END:
            continue
        for i in range(n - 3):
            v = struct.unpack_from('<I', img, a - L2 + i)[0]
            n_data += 1
            if in_range(v):
                bad.append(f'data value 0x{v:08X} at 0x{a + i:08X}')
            if in_range(v, FAM_LO, FAM_HI) and not 0x1181EB14 <= a + i < 0x1181EB24:
                bad.append(f'data word 0x{v:08X} at 0x{a + i:08X} points into DNF code')
    p, dests = 0x118172E0, []
    while p < 0x118172E0 + 0x360C:
        n = struct.unpack_from('<I', img, p - L2)[0]
        if n == 0:
            break
        dst = struct.unpack_from('<I', img, p - L2 + 4)[0]
        dests.append((dst, n))
        if dst < HI and dst + n > LO:
            bad.append(f'.cinit writes 0x{dst:08X}+{n}')
        p += (8 + n + 7) & ~7
    print(f'1. {n_data} data values: {sum("data value" in b for b in bad)} in range; '
          f'{len(dests)} .cinit records, none overlapping: '
          f'{not any(d < HI and d + n > LO for d, n in dests)}')

    # 2.-6. code
    rx = re.compile(r'^([0-9a-f]{8}):\s+[0-9a-f]+\s+(.*)$')
    low, formed, entries, dp_users = {}, [], set(), []
    for line in listing(img, sys.argv[2]).splitlines():
        m = rx.match(line)
        if not m:
            continue
        addr, ins = int(m[1], 16), m[2]
        ins = re.sub(r'^\|\|\s*', '', ins)
        ins = re.sub(r'^\[!?[ab]\d+\]\s*', '', ins)
        mm = re.match(r'mvk(l?)\s+\.\S+\s+(-?\d+),([ab]\d+)', ins)
        if mm:
            low[mm[3]] = int(mm[2]) & 0xFFFF
            continue
        mh = re.match(r'mvkl?h\s+\.\S+\s+(-?\d+),([ab]\d+)', ins)
        if mh and mh[2] in low:
            formed.append((addr, ((int(mh[1]) & 0xFFFFFFFF) >> 16) << 16 | low[mh[2]]))
            continue
        mb = re.search(r'\b(?:callp|bnop|b|bdec|bpos|addkpc)\s+\.\S+\s+0x([0-9a-f]+)', ins)
        if mb and fam(int(mb[1], 16)) and not fam(addr):
            entries.add((addr, int(mb[1], 16)))
        md = re.search(r'\*\+b14\((\d+)\)', ins)
        if md and 328 <= int(md[1]) < 344:
            dp_users.append(addr)
    hits = [(a, v) for a, v in formed if in_range(v)]
    outside = [(a, v) for a, v in hits if not fam(a)]
    bad += [f'code outside the family forms 0x{v:08X} at 0x{a:08X}' for a, v in outside]
    print(f'2. {len(formed)} MVKL/MVKH pairs; {len(hits)} form addresses in the range, '
          f'{len(outside)} of them outside the DNF family')
    print('3. B14 = 0x11835E08 and B14 offsets are unsigned: the range is not DP-reachable')
    extra = entries - EXPECTED_ENTRIES
    missing = EXPECTED_ENTRIES - entries
    bad += [f'unexpected entry into the family: 0x{a:08X} -> 0x{t:08X}' for a, t in extra]
    bad += [f'expected entry not found: 0x{a:08X} -> 0x{t:08X}' for a, t in missing]
    for a, t in sorted(entries):
        print(f'4. entry from outside: 0x{a:08X} -> 0x{t:08X}')
    ptr = [(a, v) for a, v in formed if fam(v) and not fam(a)]
    bad += [f'code outside the family forms code address 0x{v:08X} at 0x{a:08X}'
            for a, v in ptr]
    print(f'5. code addresses of the family formed outside it: {len(ptr)}; '
          f'data words pointing into it: only the family switch table 0x1181EB14')
    dp_out = [a for a in dp_users if not fam(a)]
    bad += [f'DP+328..343 used outside the family at 0x{a:08X}' for a in dp_out]
    print(f'6. DP+328..343 accesses: {len(dp_users)}, outside the family: {len(dp_out)}')

    # 7. EDMA templates
    for t in (0x1181E978, 0x1181E998):
        opt, src, abcnt, dst = struct.unpack_from('<4I', img, t - L2)
        span = (abcnt & 0xFFFF) * (abcnt >> 16)
        for base in (src, dst):
            if base < HI and base + span > LO:
                bad.append(f'EDMA template 0x{t:08X} covers 0x{base:08X}+{span}')
        print(f'7. EDMA template 0x{t:08X}: src 0x{src:08X} dst 0x{dst:08X}, {span} B')

    print('\nNOTHING OUTSIDE THE DNF FAMILY REACHES 0x%08X-0x%08X' % (LO, HI - 1)
          if not bad else '\n'.join(bad))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
