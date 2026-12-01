"""Cross-reference reads of the MAIN->DSP parameter block in both DSP images.

FT-991A block assumed at 0x11832080..; FTDX10 at the same offsets minus 0xBAB8
(established from matched functions: DNR level 0x11832096 <-> 0x118265DE).
For every mvk/mvkh-built address inside the window, report offset and the
function (nearest preceding callp target) that references it.

Usage: python3 -I param_xref.py <ft991a.dis> <ftdx10.dis>
"""

import re
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from c6x_funcmatch import LINE  # noqa: E402

WIN = 0x200


def scan(path, base):
    lines, targets = [], set()
    for ln in open(path):
        m = LINE.match(ln.rstrip())
        if m:
            lines.append((int(m.group(1), 16), m.group(2)))
            for t in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", m.group(2)):
                targets.add(int(t, 16))
    starts = sorted(targets)
    low = {}
    refs = {}
    for ad, t in lines:
        t2 = re.sub(r"^\|\|\s*|^\[!?[ab]\d+\]\s*", "", t)
        m = re.match(r"mvk \.\w+ (-?\d+),(\w+)", t2)
        if m:
            low[m.group(2)] = int(m.group(1)) & 0xFFFF
        m = re.match(r"mvkh \.\w+ (-?\d+),(\w+)", t2)
        if m and m.group(2) in low:
            v = (int(m.group(1)) & 0xFFFF0000) | low[m.group(2)]
            if base <= v < base + WIN:
                fn = max((s for s in starts if s <= ad), default=0)
                refs.setdefault(v - base, set()).add(fn)
    return refs


def main():
    a = scan(sys.argv[1], 0x11832000)
    b = scan(sys.argv[2], 0x11832000 - 0xBAB8)
    for off in sorted(set(a) | set(b)):
        fa = " ".join(f"{x:08x}" for x in sorted(a.get(off, ())))
        fb = " ".join(f"{x:08x}" for x in sorted(b.get(off, ())))
        print(f"+{off:03x}  991A[{0x11832000 + off:08x}]: {fa:40s} DX10[{0x11832000 - 0xBAB8 + off:08x}]: {fb}")


if __name__ == "__main__":
    main()
