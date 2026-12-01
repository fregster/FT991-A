#!/usr/bin/env python3
"""Dump a flat L2 image (base 0x11800000) as 32-bit LE words, showing each word
as hex, as an IEEE-754 single (if it looks like a sane float) and as int.

Usage: dump_words.py <l2_flat.bin> <start_addr_hex> <end_addr_hex>
"""
import math
import struct
import sys

BASE = 0x11800000


def fmt(w):
    f = struct.unpack('<f', struct.pack('<I', w))[0]
    fs = ''
    if w != 0 and math.isfinite(f) and 1e-12 < abs(f) < 1e9:
        fs = f'{f:.9g}'
    return fs


def main():
    img = open(sys.argv[1], 'rb').read()
    a0 = int(sys.argv[2], 16)
    a1 = int(sys.argv[3], 16)
    for a in range(a0 & ~3, a1, 4):
        w = struct.unpack_from('<I', img, a - BASE)[0]
        s = w - (1 << 32) if w & 0x80000000 else w
        print(f'{a:08X}  {w:08X}  {fmt(w):>16}  {s}')


if __name__ == '__main__':
    main()
