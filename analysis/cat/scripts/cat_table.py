"""Locate and pair the MAIN-CPU CAT command table (static).
Layout found in V0207: N big-endian 32-bit handler pointers immediately followed by N two-char ASCII codes.
Usage: python -I cat_table.py <stock.bin> [--json out.json]"""
import sys, re, json
img = open(sys.argv[1], 'rb').read()
# find the longest run of [A-Z0-9][A-Z0-9] pairs that starts with "AB"
m = None
for cand in re.finditer(rb'AB(?:[A-Z0-9]{2}){40,}', img):
    m = cand; break
start = m.start(); codes = []
p = start
while p + 1 < len(img) and all(0x30 <= c <= 0x5A and chr(c).isalnum() for c in img[p:p+2]):
    codes.append(img[p:p+2].decode()); p += 2
# trailing bytes may be code: keep only pairs whose matching pointer is plausible
n = len(codes)
ptr_base = start - 4 * n
ptrs = [int.from_bytes(img[ptr_base + 4*i: ptr_base + 4*i + 4], 'big') for i in range(n)]
# trim codes from the end until the pointer before the table looks non-pointer (sanity)
while n and not (0 < ptrs[0] < 0x80000):
    n -= 1; codes = codes[:n]; ptr_base = start - 4*n
    ptrs = [int.from_bytes(img[ptr_base + 4*i: ptr_base + 4*i + 4], 'big') for i in range(n)]
before = int.from_bytes(img[ptr_base-4:ptr_base], 'big')
print(f"codes @0x{start:05x}  count={n}  pointer table @0x{ptr_base:05x}  word before table=0x{before:08x}")
print(f"bytes after codes: {img[start+2*n:start+2*n+8].hex()}")
rows = []
for i, (c, h) in enumerate(zip(codes, ptrs)):
    rows.append({"idx": i, "code": c, "handler": f"0x{h:05x}"})
    print(f"{i:3d} {c} 0x{h:05x}")
if '--json' in sys.argv:
    json.dump(rows, open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1)
