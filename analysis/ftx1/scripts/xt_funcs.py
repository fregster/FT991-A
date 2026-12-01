"""Index an Xtensa (windowed ABI) objdump listing: functions start at `entry`; collect l32r literal values
(pointers into the image and float constants) and call targets per function.
Usage: python3 -I xt_funcs.py LISTING IMG_LO IMG_HI IMAGE.bin > index.txt"""
import sys, re, struct
lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
img = open(sys.argv[4], 'rb').read()
def lit(a):
    return struct.unpack_from('<I', img, a - lo)[0] if lo <= a < hi - 3 else None
funcs = []; cur = None
pat_addr = re.compile(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$')
for line in open(sys.argv[1]):
    m = pat_addr.match(line)
    if not m: continue
    a = int(m.group(1), 16); ins = m.group(2)
    if re.search(r'\bentry\s', ins):
        cur = {'a': a, 'ptr': set(), 'flt': [], 'call': set(), 'n': 0, 'ops': set()}; funcs.append(cur)
    if cur is None: continue
    cur['n'] += 1
    op = ins.split()[0] if ins.split() else ''
    if op.startswith('{'):
        for o in re.findall(r'([a-z_][a-z0-9_.]*)\s', ins[1:]): cur['ops'].add(o)
    else: cur['ops'].add(op)
    for v in re.findall(r'l32r\s+a\d+, 0x([0-9a-f]+)', ins):
        x = lit(int(v, 16))
        if x is None: continue
        if lo <= x < hi: cur['ptr'].add(x)
        else:
            f = struct.unpack('<f', struct.pack('<I', x))[0]
            if 1e-6 < abs(f) < 1e7 and (x >> 23) & 0xFF not in (0,):
                cur['flt'].append(round(f, 7))
    for t in re.findall(r'call(?:8|4|12|0|x8)?\s+0x([0-9a-f]+)', ins):
        cur['call'].add(int(t, 16))
for f in funcs:
    fops = sorted(o for o in f['ops'] if o.startswith(('ae_', 'mul', 'madd', 'msub', 'add.s', 'mul.s', 'div', 'sqrt', 'recip', 'rsqrt', 'float', 'trunc', 'lsi', 'ssi', 'lsx', 'ssx', 'loop')))
    print(f"{f['a']:08x} n={f['n']} ptr={[hex(p) for p in sorted(f['ptr'])]} flt={sorted(set(f['flt']))[:14]} calls={len(f['call'])} ops={fops[:12]}")
