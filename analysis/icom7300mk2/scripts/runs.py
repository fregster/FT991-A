"""Map runs where d[i]==d[i+P] (static)."""
import sys
d = open(sys.argv[1], 'rb').read(); P = int(sys.argv[2]); a, b = int(sys.argv[3], 16), int(sys.argv[4], 16)
runs = []; cur = None; start = a
for i in range(a, b):
    e = d[i] == d[i + P]
    if e != cur:
        if cur is not None: runs.append((start, i - start, cur))
        cur, start = e, i
runs.append((start, b - start, cur))
for s, n, e in runs[:80]:
    print(f'{s:#08x} {n:6d} {"EQ" if e else "ne"}')
