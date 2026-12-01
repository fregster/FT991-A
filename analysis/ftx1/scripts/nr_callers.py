"""Reverse call graph: who calls each TARGET (Xtensa listing, functions start at `entry`).
Usage: python3 -I nr_callers.py LISTING TARGET_HEX [TARGET_HEX ...]"""
import sys, re
cur = None; callers = {}
for line in open(sys.argv[1]):
    m = re.match(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    a = int(m.group(1), 16); ins = m.group(2)
    if re.search(r'\bentry\s', ins): cur = a
    for t in re.findall(r'call(?:8|4|12)\s+0x([0-9a-f]+)', ins):
        callers.setdefault(int(t, 16), []).append((cur, a))
for t in sys.argv[2:]:
    t = int(t, 16)
    print(f'{t:06x} <- ' + ', '.join(f'{f:06x}@{a:06x}' for f, a in callers.get(t, []) if f is not None))
