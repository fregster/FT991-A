"""Find short monotonic arrays (len 10..20) of float32 or int16 that look like per-level tables.
Usage: python3 -I nr_leveltables.py IMAGE BASE_HEX"""
import sys, struct, math
d = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16)
def mono(v):
    inc = all(b >= a for a, b in zip(v, v[1:])); dec = all(b <= a for a, b in zip(v, v[1:]))
    return (inc or dec) and len(set(v)) >= len(v) * 0.6
n = len(d) // 4
f = struct.unpack_from('<%df' % n, d)
i = 0
while i < n:
    best = 0
    for L in range(20, 9, -1):
        v = f[i:i+L]
        if len(v) < L: continue
        if all(math.isfinite(x) and 1e-6 < abs(x) < 1e6 for x in v) and mono(v):
            best = L; break
    if best:
        v = f[i:i+best]
        print(f'f32 {base+4*i:08X} L={best} ' + ' '.join(f'{x:.5g}' for x in v)); i += best
    else: i += 1
