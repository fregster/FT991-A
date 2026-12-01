"""Find per-receiver parameter-ID reads: pattern `slli aX, aY, 12` then `addi aX, aX, ID` (within 4 insns),
with base 0x20070000 or 0x2006ff00(+0x100). Prints function(start) and IDs.
Usage: python3 -I nr_paramids.py LISTING"""
import sys, re
from collections import defaultdict
lines = []
cur = None
for line in open(sys.argv[1]):
    fm = re.match(r';; FUNC ([0-9a-f]+)', line)
    if fm: cur = int(fm.group(1), 16); continue
    m = re.match(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    a = int(m.group(1), 16); ins = m.group(2)
    if re.search(r'\bentry\s', ins) and 'FUNC' not in sys.argv[1] and False: cur = a
    lines.append((cur, a, ins))
res = defaultdict(set)
for i, (f, a, ins) in enumerate(lines):
    m = re.search(r'slli\s+(a\d+), a\d+, 12', ins)
    if not m: continue
    r = m.group(1)
    for j in range(i, min(i + 5, len(lines))):
        mm = re.search(r'addi(?:\.n)?\s+' + r + r', ' + r + r', (-?\d+)', lines[j][2])
        if mm:
            res[f].add(int(mm.group(1))); break
for f in sorted(k for k in res if k):
    print(f'{f:06x}: ' + ' '.join(hex(x) for x in sorted(res[f])))
