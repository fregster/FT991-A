"""Map accesses to the shared parameter block (0x2006FF00) in the FTX-1 HiFi4 listing.
Crude register tracking: an l32r that loads 0x2006FF00 marks the register; following loads/stores
with that base register (until the register is overwritten) are recorded with their offset.
Usage: python3 -I agc_params.py LISTING IMAGE.bin > out"""
import sys, re, struct
from collections import defaultdict
img = open(sys.argv[2], 'rb').read(); LO = 0x200000
def lit(a):
    o = a - LO
    return struct.unpack_from('<I', img, o)[0] if 0 <= o < len(img) - 3 else None
BASE = 0x2006FF00
func = None; marked = {}; acc = defaultdict(set)
for line in open(sys.argv[1]):
    m = re.match(r'\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    a = int(m.group(1), 16); ins = m.group(2)
    parts = [p.strip() for p in re.split(r';', ins.strip('{} '))]
    for p in parts:
        if p.startswith('entry'):
            func = a; marked = {}
        mm = re.match(r'l32r\s+(a\d+), 0x([0-9a-f]+)', p)
        if mm:
            v = lit(int(mm.group(2), 16))
            if v is not None and BASE <= v < BASE + 0x400: marked[mm.group(1)] = v - BASE
            else: marked.pop(mm.group(1), None)
            continue
        mm = re.match(r'(l16si|l16ui|l32i|l8ui|s16i|s32i|s8i)(?:\.n)?\s+(a\d+), (a\d+), (0x[0-9a-f]+|-?\d+)', p)
        if mm and mm.group(3) in marked and func is not None:
            off = marked[mm.group(3)] + int(mm.group(4), 0)
            acc[off].add((func, mm.group(1)[0]))
        mm = re.match(r'[a-z0-9_.]+\s+(a\d+),', p)
        if mm and not p.startswith(('s16i', 's32i', 's8i')) and mm.group(1) in marked and not p.startswith('l32r'):
            marked.pop(mm.group(1), None)
for off in sorted(acc):
    print(f'+0x{off:03x}: ' + ' '.join(sorted(f'{f:06x}{t}' for f, t in acc[off])))
