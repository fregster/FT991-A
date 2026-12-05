"""Brute-force the RZ/A1-family autokey parameters on a region (static).
Model (after SQ6EMM's published description):
  plain[i] = stored[i] ^ ((prev_plain + i - KEY) & 255), i = absolute file offset.
Score: 17-byte periodicity of the decoded LZSS stream (flag byte + 8 matches)."""
import sys
d = open(sys.argv[1], 'rb').read(); a = int(sys.argv[2], 16); N = 17 * 24
res = []
for K in range(256):
    for p0 in range(256):
        prev = p0; out = bytearray()
        for i in range(a, a + N):
            v = d[i] ^ ((prev + i - K) & 255); out.append(v); prev = v
        sc = sum(1 for j in range(N - 17) if out[j] == out[j + 17])
        res.append((sc, K, p0, bytes(out[:40]).hex()))
res.sort(reverse=True)
for r in res[:6]: print(r)
