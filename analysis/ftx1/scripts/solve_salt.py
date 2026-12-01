"""Solve for the 4-byte suffix s with zlib.crc32(body + s) == target (CRC-32 is invertible over 4 bytes),
then search given images for s. Usage: python3 -I solve_salt.py FILE.SFL [IMAGES...]"""
import sys, zlib
POLY = 0xEDB88320
tab = []
for i in range(256):
    c = i
    for _ in range(8):
        c = (c >> 1) ^ POLY if c & 1 else c >> 1
    tab.append(c)
top = {t >> 24: i for i, t in enumerate(tab)}
raw = open(sys.argv[1], 'rb').read()
target = int(raw[0x200:0x240].split()[2], 16)
body = raw[0x240:]
state = zlib.crc32(body) ^ 0xFFFFFFFF          # register after body (pre-final-xor)
want = target ^ 0xFFFFFFFF                     # register required after the 4 suffix bytes
# walk backwards 4 steps: reg_{n+1} = (reg_n >> 8) ^ tab[(reg_n ^ b) & 0xff]
reg = want
idx = []
for _ in range(4):
    j = top[reg >> 24]; idx.append(j)
    reg = ((reg ^ tab[j]) << 8) & 0xFFFFFFFF
idx.reverse()
# forward: choose bytes so that (cur ^ b) & 0xff == idx[k]
cur = state; s = bytearray()
for k in range(4):
    b = (cur ^ idx[k]) & 0xFF; s.append(b)
    cur = (cur >> 8) ^ tab[idx[k]]
assert zlib.crc32(body + bytes(s)) == target
print('salt bytes', s.hex(), 'as LE u32 0x%08X' % int.from_bytes(s, 'little'))
for img in sys.argv[2:]:
    d = open(img, 'rb').read(); i = d.find(bytes(s))
    hits = []
    while i >= 0 and len(hits) < 5:
        hits.append(hex(i)); i = d.find(bytes(s), i + 1)
    print(img, hits)
