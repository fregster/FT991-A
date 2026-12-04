"""Entropy / structure survey of an ICOM .dat firmware file (static, read-only)."""
import math, struct, sys, collections
p = sys.argv[1]
d = open(p, 'rb').read()
print('size', len(d), hex(len(d)))
print('hdr', d[:0x20])
for i in range(0x20, 0x40, 4):
    v = struct.unpack_from('<I', d, i)[0]
    print(hex(i), hex(v), v)
B = 0x10000
def ent(b):
    c = collections.Counter(b); n = len(b)
    return -sum(v/n*math.log2(v/n) for v in c.values())
row = []
for off in range(0, len(d), B):
    row.append(f'{off:07x}:{ent(d[off:off+B]):.2f}')
for i in range(0, len(row), 8):
    print(' '.join(row[i:i+8]))
