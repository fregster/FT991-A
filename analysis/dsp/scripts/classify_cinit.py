#!/usr/bin/env python3
"""Classify .cinit records as float tables: count, symmetric (linear-phase FIR),
sum of coefficients (DC gain), min/max.
Usage: classify_cinit.py <sec_118172E0_*.bin>"""
import math, struct, sys
sys.path.insert(0, __import__('os').path.dirname(__file__))
from parse_cinit import records

d = open(sys.argv[1], 'rb').read()
print('dest        bytes  n   sym   sum        min        max        first values')
for o, n, a, blob in records(d):
    if n % 4:
        print(f'0x{a:08X} {n:5d}  (not word-sized) {blob.hex()}'); continue
    w = struct.unpack(f'<{n//4}I', blob)
    f = struct.unpack(f'<{n//4}f', blob)
    sane = all(x == 0 or (math.isfinite(v) and 1e-9 < abs(v) < 1e6) for x, v in zip(w, f))
    if not sane:
        print(f'0x{a:08X} {n:5d} {n//4:3d}  ints: {[hex(x) for x in w[:6]]}'); continue
    sym = all(abs(f[i] - f[-1 - i]) < 1e-6 for i in range(len(f) // 2))
    print(f'0x{a:08X} {n:5d} {n//4:3d}  {str(sym):5s} {sum(f):10.5f} {min(f):10.5f} {max(f):10.5f}  '
          + ' '.join(f'{v:.5g}' for v in f[:5]))
