"""Look for keystream periodicity / ECB block repetition in a region (static)."""
import sys, collections
d = open(sys.argv[1], 'rb').read()
a, b = int(sys.argv[2], 16), int(sys.argv[3], 16)
r = d[a:b]
n = len(r)
best = []
for P in range(1, 4097):
    eq = sum(1 for i in range(0, n - P, 7) if r[i] == r[i + P])
    best.append((eq / ((n - P) / 7), P))
best.sort(reverse=True)
print('top periods (byte-equal rate; random=0.0039):')
for f, P in best[:15]:
    print(f'  P={P:5d} ({P:#x}) rate={f:.4f}')
for bs in (8, 16):
    c = collections.Counter(r[i:i+bs] for i in range(0, n - bs, bs))
    print(f'repeated {bs}-byte aligned blocks:', sum(v for v in c.values() if v > 1), c.most_common(3))
