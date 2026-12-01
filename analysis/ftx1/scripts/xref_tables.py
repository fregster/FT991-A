"""Cross-reference: which 16-byte windows (4 consecutive words) of non-trivial float data in image A occur in image B?
Reports matching runs. Usage: python3 -I xref_tables.py A A_BASE B B_BASE"""
import sys, struct
a = open(sys.argv[1], 'rb').read(); abase = int(sys.argv[2], 16)
b = open(sys.argv[3], 'rb').read(); bbase = int(sys.argv[4], 16)
idx = {}
for i in range(0, len(b) - 16, 4):
    idx.setdefault(b[i:i+16], []).append(i)
i = 0; runs = []
while i < len(a) - 16:
    w = a[i:i+16]
    if w in idx and len(set(w)) > 6:
        j = i
        while j < len(a) - 16 and a[j:j+16] in idx: j += 4
        runs.append((i, j + 12 - i, idx[w][0])); i = j + 4
    else:
        i += 4
for s, n, t in runs:
    v = struct.unpack_from('<4f', a, s)
    print(f'A {abase+s:08X} len {n:5d} B {bbase+t:08X}  first {v}')
