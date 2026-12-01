"""For each function, list offsets read/written relative to registers loaded with a given base (l32r value).
Heuristic: tracks `l32r aX, ... (BASE)` then l8ui/l16ui/l16si/l32i/s8i/s16i/s32i/ae_l32.i with aX as base until aX is redefined.
Usage: python3 -I nr_paramrefs.py LISTING IMAGE.bin IMG_LO BASE_HEX"""
import sys, re, struct
from collections import defaultdict
img = open(sys.argv[2], 'rb').read(); lo = int(sys.argv[3], 16); base = int(sys.argv[4], 16)
def lit(a):
    return struct.unpack_from('<I', img, a - lo)[0] if 0 <= a - lo < len(img) - 3 else None
cur = None; live = {}; uses = defaultdict(set)
for line in open(sys.argv[1]):
    m = re.match(r'^\s*([0-9a-f]+):\s+[0-9a-f]+\s+(.*)$', line)
    if not m: continue
    ins = m.group(2)
    if re.search(r'\bentry\s', ins): cur = int(m.group(1), 16); live = {}
    for slot in re.split(r';', ins.strip('{} ')):
        slot = slot.strip()
        mm = re.match(r'l32r\s+(a\d+), 0x([0-9a-f]+)', slot)
        if mm:
            v = lit(int(mm.group(2), 16))
            if v is not None and base <= v < base + 0x1000: live[mm.group(1)] = v - base
            else: live.pop(mm.group(1), None)
            continue
        mm = re.match(r'(l8ui|l16ui|l16si|l32i|s8i|s16i|s32i|ae_l32\.i|ae_s32\.l\.i|l32i\.n|s32i\.n)\s+(\w+), (a\d+), (-?(?:0x[0-9a-f]+|\d+))', slot)
        if mm and mm.group(3) in live:
            off = live[mm.group(3)] + int(mm.group(4), 0)
            uses[off].add((mm.group(1)[0] if mm.group(1)[0] in 'ls' else '?') + ':' + f'{cur:06x}')
        mm = re.match(r'\w[\w.]*\s+(a\d+),', slot)
        if mm and mm.group(1) in live and not slot.startswith(('s8i', 's16i', 's32i', 'l32r', 'ae_s')):
            if not re.match(r'(l8ui|l16ui|l16si|l32i|ae_l32)', slot) or mm.group(1) != None:
                if re.match(r'(mov|addi|add|l32i|l16ui|l8ui|movi|addmi|l16si|sub|or)', slot): live.pop(mm.group(1), None)
for off in sorted(uses):
    print(f'+0x{off:03x}: ' + ' '.join(sorted(uses[off])))
