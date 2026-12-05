#!/usr/bin/env python3
"""Static check of the DSP side of the MAIN parameter link (NOTES 12, issue #8).

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump (binutils 2.43.1) over the
code. Nothing from the firmware is executed. It:

 1. replays the straight-line stores of the start-up initialiser 0x1180EF84 (after its
    memset of 0x11832008, 538 bytes) with a small register model that honours parallel
    execute packets, and prints the default parameters and the gate ids it enables;
 2. replays the uncalled duplicate 0x1180EEB4 and checks that it enables the same ids;
 3. lists every MVKL/MVKH address formed in the parameter array 0x1183200C-0x1183210B
    (as ids) and in the gate table 0x1183210C-0x1183220B, with their sites;
 4. checks the facts NOTES 12 relies on: the memset length, that ids 0x7A-0x7D (v2b) and
    0x73-0x75 (CW decoder, NOTES 12.6) are neither gated nor addressed, and the 0xF0 reply
    bytes.

Usage: python3 -I param_link_check.py AH067_V0112.dat /path/to/tic6x-elf-objdump
Exit status 0 when every check holds, 1 otherwise. Lab-notebook code.
"""

import re
import struct
import subprocess
import sys
import tempfile

L2 = 0x11800000
PARAM, GATE, GATE_END = 0x1183200C, 0x1183210C, 0x1183220C
RX = re.compile(r'^([0-9a-f]{8}):\s+([0-9a-f]+)\s+(.*)$')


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


def parse(listing):
    """[(addr, [instructions in the execute packet])]."""
    packets = []
    for line in listing.splitlines():
        m = RX.match(line)
        if not m or 'fetch packet' in line:
            continue
        text = m[3].strip()
        parts = [p.strip() for p in text.split('||') if p.strip() and p.strip() != 'nop 5']
        if text.startswith('||') and packets:
            packets[-1][1].extend(parts)
        else:
            packets.append((int(m[1], 16), parts))
    return packets


def replay(packets, lo, hi):
    """Straight-line register model: mvk, mvkh, add, sub, set, mv, or 0; halfword stores."""
    reg, stores = {}, {}

    def val(x):
        return int(x) if re.fullmatch(r'-?\d+', x) else reg[x]

    for addr, ins in packets:
        if not lo <= addr < hi:
            continue
        new = {}
        for p in ins:
            if p.startswith('['):
                continue                      # predicated: not used on these paths
            op, _, rest = re.sub(r'\s+\.\w+', ' ', p, count=1).partition(' ')
            a = [x.strip() for x in rest.split(',')]
            try:
                if op == 'mvk':
                    new[a[1]] = int(a[0]) & 0xFFFFFFFF
                elif op == 'mvkh':
                    new[a[1]] = (reg.get(a[1], 0) & 0xFFFF) | (int(a[0]) & 0xFFFF0000)
                elif op == 'add':
                    new[a[2]] = (val(a[0]) + val(a[1])) & 0xFFFFFFFF
                elif op == 'sub':
                    new[a[2]] = (val(a[0]) - val(a[1])) & 0xFFFFFFFF
                elif op == 'mv':
                    new[a[1]] = reg[a[0]]
                elif op == 'or' and a[0] == '0':
                    new[a[2]] = reg[a[1]]
                elif op == 'set':
                    width = int(a[2]) - int(a[1]) + 1
                    new[a[3]] = reg[a[0]] | (((1 << width) - 1) << int(a[1]))
                elif op == 'sth':
                    m = re.match(r'([ab]\d+),\*\+([ab]\d+)\((\d+)\)', ','.join(a))
                    if m:
                        stores[reg[m[2]] + int(m[3])] = reg[m[1]] & 0xFFFF
            except KeyError:
                pass                          # value from memory or the caller: unmodelled
        reg.update(new)
    return stores


def main():
    img = load(sys.argv[1])
    with tempfile.NamedTemporaryFile(suffix='.bin') as f:
        f.write(img)
        f.flush()
        lst = subprocess.run([sys.argv[2], '-b', 'binary', '-m', 'tic6x', '-EL',
                              '--adjust-vma=0x11800000', '--start-address=0x11802000',
                              '--stop-address=0x118172E0', '-D', f.name],
                             capture_output=True, text=True, check=True).stdout
    packets = parse(lst)
    bad = []

    init = replay(packets, 0x1180EF84, 0x1180F0F4)
    dup = replay(packets, 0x1180EEB4, 0x1180EF84)
    gates = sorted((a - GATE) // 2 for a in init if GATE <= a < GATE_END)
    dup_gates = sorted((a - GATE) // 2 for a in dup if GATE <= a < GATE_END)
    print('1. defaults written by 0x1180EF84 (id: value):')
    for a in sorted(x for x in init if PARAM <= x < GATE):
        v = init[a]
        print(f'   0x{(a - PARAM) // 2:02X} (+0x{a - 0x11832000:03X}): {v - 0x10000 if v & 0x8000 else v}'
              f' (0x{v:04X})')
    print(f'   gate ids enabled ({len(gates)}): ' + ' '.join(f'{g:02X}' for g in gates))
    print(f'2. duplicate 0x1180EEB4 enables the same ids: {dup_gates == gates}')
    if dup_gates != gates:
        bad.append('duplicate gate setter differs')

    low, formed = {}, []
    for line in lst.splitlines():
        m = RX.match(line)
        if not m:
            continue
        t = re.sub(r'^\|\|\s*', '', m[3].strip())
        t = re.sub(r'^\[!?[ab]\d+\]\s*', '', t)
        mm = re.match(r'mvk(l?)\s+\.\S+\s+(-?\d+),([ab]\d+)', t)
        if mm:
            low[mm[3]] = int(mm[2]) & 0xFFFF
            continue
        mh = re.match(r'mvkl?h\s+\.\S+\s+(-?\d+),([ab]\d+)', t)
        if mh and mh[2] in low:
            formed.append((int(m[1], 16), ((int(mh[1]) & 0xFFFFFFFF) >> 16) << 16 | low[mh[2]]))
    ids = {}
    for a, v in formed:
        if PARAM <= v < GATE:
            ids.setdefault((v - PARAM) // 2, []).append(a)
    print('3. parameter ids addressed directly in code: '
          + ' '.join(f'{i:02X}' for i in sorted(ids)))
    in_gate = sorted({(a, v) for a, v in formed if GATE <= v < GATE_END})
    print('   addresses formed in the gate table: '
          + ', '.join(f'0x{v:08X} at 0x{a:08X}' for a, v in in_gate))
    if {v for _, v in in_gate} != {GATE, 0x1183212C}:
        bad.append('unexpected gate-table address')

    # 4. facts NOTES 12 relies on
    words = {a: w for a, w in (
        (int(m[1], 16), m[2]) for m in map(RX.match, lst.splitlines()) if m)}
    checks = {
        'memset length 538 (mvk 26 | set bit 9) at 0x1180EF86/0x1180EFA0':
            words.get(0x1180EF86) == '5b12' and words.get(0x1180EFA0) == '2b22',
        'ids 0x7A-0x7D not gated': not set(range(0x7A, 0x7E)) & set(gates),
        'ids 0x7A-0x7D not addressed': not set(range(0x7A, 0x7E)) & set(ids),
        # CW decoder ids proposed by WS2 D2.6 (NOTES 12.6): C, Q and A
        'ids 0x73-0x75 not gated': not set(range(0x73, 0x76)) & set(gates),
        'ids 0x73-0x75 not addressed': not set(range(0x73, 0x76)) & set(ids),
        'ids 0x73-0x75 have no start-up default': not {PARAM + 2 * i for i in range(0x73, 0x76)} & set(init),
        '0xF0 reply 0x0C then 0x01 (mvk 12 at 0x1180EC94, mvk 1 at 0x1180EC96)':
            words.get(0x1180EC94) == '8e26' and words.get(0x1180EC96) == '2626',
    }
    for k, ok in checks.items():
        print(f'4. {k}: {ok}')
        if not ok:
            bad.append(k)
    print('\nALL OK' if not bad else '\n'.join(bad))
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
