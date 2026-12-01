"""From an objdump -m sh2a listing of the TFT image, collect the values loaded by PC-relative
mov.l (objdump prints them after '!') and histogram those in on-chip I/O / RAM space.
Usage: python -I pcrel_census.py <tft_sh2a.dis> [prefix_hex ...]   (prefix filter optional)"""
import sys, re, collections
pat = re.compile(r'^\s*([0-9a-f]+):.*\tmov\.l\t0x[0-9a-f]+,r\d+\t! ([0-9a-f]+)')
blk = collections.Counter(); exact = collections.defaultdict(list)
for line in open(sys.argv[1]):
    m = pat.match(line)
    if not m: continue
    addr, v = int(m.group(1), 16), int(m.group(2), 16)
    if v >= 0xFFF00000:
        blk[v & ~0x3FF] += 1; exact[v].append(addr)
pref = [p.lower() for p in sys.argv[2:]]
if pref:
    for v in sorted(exact):
        if any(f"{v:08x}".startswith(p) for p in pref):
            print(f"{v:08x} n={len(exact[v])} first={[hex(a) for a in exact[v][:4]]}")
else:
    for k, n in sorted(blk.items()): print(f"{k:08x} {n}")
