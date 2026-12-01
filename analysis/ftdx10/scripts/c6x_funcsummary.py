"""Summarise tic6x functions: callees, 32-bit constants (mvk+mvkh), float views, size.

objdump prints MVKL as 'mvk' with the low 16 bits (signed) and MVKH with the value
already shifted; we pair an 'mvk X,reg' with a following 'mvkh Y,reg' on the same reg.

Usage: python3 -I c6x_funcsummary.py <listing.dis> <func_addr_hex>...
"""

import re
import struct
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from c6x_funcmatch import LINE  # noqa: E402


def main():
    lines = []
    targets = set()
    for ln in open(sys.argv[1]):
        m = LINE.match(ln.rstrip())
        if m:
            lines.append((int(m.group(1), 16), m.group(2)))
            for t in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", m.group(2)):
                targets.add(int(t, 16))
    starts = sorted(targets)
    for want in sys.argv[2:]:
        a = int(want, 16)
        nxt = min((s for s in starts if s > a), default=a + 0x400)
        body = [(ad, t) for ad, t in lines if a <= ad < nxt]
        low = {}
        consts = []
        calls = []
        imms = set()
        for ad, t in body:
            t2 = re.sub(r"^\|\|\s*|^\[!?[ab]\d+\]\s*", "", t)
            m = re.match(r"mvk \.\w+ (-?\d+),(\w+)", t2)
            if m:
                low[m.group(2)] = int(m.group(1)) & 0xFFFF
                imms.add(int(m.group(1)))
            m = re.match(r"mvkh \.\w+ (-?\d+),(\w+)", t2)
            if m and m.group(2) in low:
                v = (int(m.group(1)) & 0xFFFF0000) | low[m.group(2)]
                consts.append(v)
            m = re.match(r"callp \.S[12] 0x([0-9a-f]+)", t2)
            if m:
                calls.append(m.group(1))
        out = []
        for v in dict.fromkeys(consts):
            f = struct.unpack("<f", struct.pack("<I", v))[0]
            if 0x11800000 <= v < 0x11840000:
                out.append(f"@{v:08x}")
            elif 1e-6 < abs(f) < 1e7:
                out.append(f"{f:.6g}f")
            else:
                out.append(f"0x{v:08x}")
        small = sorted(i for i in imms if abs(i) >= 8 and i not in (-1,))
        print(f"== {a:08x} .. {nxt:08x} ({len(body)} insns)")
        print(f"   calls: {' '.join(dict.fromkeys(calls))}")
        print(f"   consts: {' '.join(out)}")
        print(f"   mvk imms: {small[:40]}")


if __name__ == "__main__":
    main()
