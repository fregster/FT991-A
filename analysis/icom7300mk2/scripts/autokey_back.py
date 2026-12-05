"""Run the autokey chain backwards from anchor offset A with seed p0 (plain[A-1]) to `lo` (static).
Writes plaintext for [lo, A+fwd) where forward part is decoded normally."""
import sys
d = open(sys.argv[1], 'rb').read()
A, p0, key, lo, fwd = (int(x, 16) for x in sys.argv[2:7])
# plain[A-1] = p0. Backwards: plain[i-1] = ((stored[i] ^ plain[i]) - i + key) & 255
plain = {A - 1: p0}
for i in range(A - 1, lo, -1):
    plain[i - 1] = ((d[i] ^ plain[i]) - i + key) & 255
prev = p0
for i in range(A, A + fwd):
    v = d[i] ^ ((prev + i - key) & 255); plain[i] = v; prev = v
out = bytes(plain[i] for i in range(lo, A + fwd))
open(sys.argv[7], 'wb').write(out)
