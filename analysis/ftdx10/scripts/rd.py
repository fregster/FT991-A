"""Print little-endian 32-bit words from a flat image at given virtual addresses.

Usage: python3 -I rd.py <image> <base_hex> <addr_hex> [count]
"""
import struct
import sys

img = open(sys.argv[1], "rb").read()
base = int(sys.argv[2], 16)
a = int(sys.argv[3], 16)
n = int(sys.argv[4]) if len(sys.argv) > 4 else 8
for i in range(n):
    o = a - base + 4 * i
    print(f"{a + 4 * i:08x}: {struct.unpack_from('<I', img, o)[0]:08x}")
