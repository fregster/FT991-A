"""Address cross-reference for a GNU tic6x objdump listing (lab tool; static).

Recovers 32-bit constants built by `mvk[l] lo, reg` ... `mvkh hi, reg` pairs (same register,
within WINDOW instructions) and reports where each constant in [LO, HI) is built. Also lists
call/branch targets and a rough function index (targets of `callp`, or of `b` with an
`addkpc`/`mvkl` return-address set-up).

Usage: python3 -I c6x_xref.py LISTING.dis [LO_HEX HI_HEX] [--calls]
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict

WINDOW = 24
LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]{8}\s+(.*)$")
MVK = re.compile(r"\bmvk(?:l)?\s+\.\w+\s+(-?\d+),(\w+)")
MVKH = re.compile(r"\bmvkh\s+\.\w+\s+(-?\d+),(\w+)")


def main() -> None:
    path = sys.argv[1]
    lo = int(sys.argv[2], 16) if len(sys.argv) > 3 and not sys.argv[2].startswith("--") else 0
    hi = int(sys.argv[3], 16) if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else 1 << 32
    pending: dict[str, tuple[int, int]] = {}
    refs: dict[int, list[int]] = defaultdict(list)
    calls: dict[int, list[int]] = defaultdict(list)
    n = 0
    for raw in open(path, encoding="utf-8", errors="replace"):
        m = LINE.match(raw)
        if not m:
            continue
        addr, ins = int(m.group(1), 16), m.group(2)
        n += 1
        if mh := MVKH.search(ins):
            reg = mh.group(2)
            if reg in pending and n - pending[reg][1] <= WINDOW:
                val = (int(mh.group(1)) & 0xFFFF0000) | (pending[reg][0] & 0xFFFF)
                if lo <= val < hi:
                    refs[val].append(addr)
            continue
        if mk := MVK.search(ins):
            pending[mk.group(2)] = (int(mk.group(1)), n)
        if cm := re.search(r"\bcallp\s+\.\w+\s+(?:0x)?([0-9a-f]+)", ins):
            calls[int(cm.group(1), 16)].append(addr)
    if "--calls" in sys.argv:
        for t in sorted(calls):
            print(f"call {t:#010x} from {len(calls[t])}: {' '.join(hex(x) for x in calls[t][:8])}")
    for v in sorted(refs):
        print(f"{v:#010x} built at {' '.join(hex(x) for x in refs[v][:10])}")


if __name__ == "__main__":
    main()
