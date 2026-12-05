"""List every 32-bit constant built by an mvk(l)/mvkh pair in a tic6x objdump listing.

objdump prints MVKL as 'mvk' with the signed low 16 bits and MVKH with the value already
shifted. A pair is the mvk followed (within 12 lines) by an mvkh on the same register.
Each output line: address of the mvkh, the enclosing function (nearest preceding callp
target), the value in hex and as float32.

Usage: python3 -I c6x_consts.py <listing.dis> [--float] [--addr LO HI]
  --float   print only values that look like ordinary floats (1e-9 < |f| < 1e7)
  --addr    print only values inside [LO, HI) (hex), e.g. RAM/param windows
"""

import bisect
import re
import struct
import sys

LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]+\s+(.*)$")


def main():
    args = sys.argv[2:]
    only_float = "--float" in args
    rng = None
    if "--addr" in args:
        i = args.index("--addr")
        rng = (int(args[i + 1], 16), int(args[i + 2], 16))
    lines = []
    targets = set()
    for ln in open(sys.argv[1]):
        m = LINE.match(ln.rstrip())
        if m:
            lines.append((int(m.group(1), 16), m.group(2)))
            targets.update(int(t, 16) for t in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", m.group(2)))
    starts = sorted(targets)
    pending = {}
    for idx, (ad, t) in enumerate(lines):
        t2 = re.sub(r"^\|\|\s*|^\[!?[ab]\d+\]\s*", "", t)
        m = re.match(r"mvk \.\w+ (-?\d+),(\w+)", t2)
        if m:
            pending[m.group(2)] = (idx, int(m.group(1)) & 0xFFFF)
            continue
        m = re.match(r"mvkh \.\w+ (-?\d+),(\w+)", t2)
        if m and m.group(2) in pending and idx - pending[m.group(2)][0] <= 12:
            v = (int(m.group(1)) & 0xFFFF0000) | pending.pop(m.group(2))[1]
            f = struct.unpack("<f", struct.pack("<I", v))[0]
            isf = 1e-9 < abs(f) < 1e7
            if only_float and not isf:
                continue
            if rng and not (rng[0] <= v < rng[1]):
                continue
            k = bisect.bisect_right(starts, ad) - 1
            fn = starts[k] if k >= 0 else 0
            print(f"{ad:08x} fn {fn:08x} {v:08x} {f:.9g}")


if __name__ == "__main__":
    main()
