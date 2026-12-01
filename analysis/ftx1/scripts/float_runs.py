"""List runs of plausible IEEE-754 float32 values (LE) in a binary. Exploratory.
Usage: python3 -I float_runs.py FILE BASE_HEX [MINRUN]"""
import sys, struct, math
d = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16)
minrun = int(sys.argv[3]) if len(sys.argv) > 3 else 8
def ok(w):
    if w == 0: return True
    f = struct.unpack('<f', struct.pack('<I', w))[0]
    return math.isfinite(f) and 1e-7 < abs(f) < 1e7
i = 0; n = len(d) // 4
w = struct.unpack_from('<%dI' % n, d)
while i < n:
    j = i
    while j < n and ok(w[j]): j += 1
    if j - i >= minrun and any(w[k] for k in range(i, j)):
        fl = [struct.unpack('<f', struct.pack('<I', w[k]))[0] for k in range(i, j)]
        nz = [x for x in fl if x]
        print(f'{base+4*i:08X} n={j-i:5d} min={min(fl):+.4g} max={max(fl):+.4g} first: ' +
              ' '.join(f'{x:.6g}' for x in fl[:10]))
        i = j
    else:
        i = max(j, i + 1)
