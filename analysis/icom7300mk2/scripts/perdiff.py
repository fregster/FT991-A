"""XOR-diff of period n vs period 0 in a padding region (static)."""
import sys
d = open(sys.argv[1], 'rb').read(); P = 2176; a = int(sys.argv[2], 16); N = int(sys.argv[3])
base = d[a:a+P]
for n in range(1, N):
    cur = d[a+n*P:a+(n+1)*P]
    diffs = [(i, base[i] ^ cur[i]) for i in range(P) if base[i] != cur[i]]
    cols = sorted(set(i % 17 for i, _ in diffs))
    vals = sorted(set(v for _, v in diffs))
    print(n, 'ndiff', len(diffs), 'cols', cols, 'xorvals', [hex(v) for v in vals][:8])
