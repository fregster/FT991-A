"""Call tree of a tic6x objdump listing from a root, with per-function size and float constants.

Calls are 'callp' targets plus 'b <addr>' whose execute packet region also holds an
'addkpc' (the C6000 compiler's call idiom when callp is not used). Function bodies run
from a call target to the next call target. Float constants come from mvk/mvkh pairs.

Usage: python3 -I c6x_callgraph.py <listing.dis> <root_hex> [max_depth]
"""

import bisect
import re
import struct
import sys

LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]+\s+(.*)$")


def load(path):
    lines = []
    for ln in open(path):
        m = LINE.match(ln.rstrip())
        if m:
            lines.append((int(m.group(1), 16), m.group(2)))
    targets = set()
    for i, (_ad, t) in enumerate(lines):
        targets.update(int(x, 16) for x in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", t))
        m = re.search(r"\bb \.S[12] 0x([0-9a-f]+)", t)
        if m and not t.lstrip("| ").startswith("["):
            win = " ".join(x[1] for x in lines[max(0, i - 4):i + 6])
            if "addkpc" in win:
                targets.add(int(m.group(1), 16))
    return lines, sorted(targets)


def body(lines, starts, a):
    k = bisect.bisect_right(starts, a)
    end = starts[k] if k < len(starts) else a + 0x400
    return [(ad, t) for ad, t in lines if a <= ad < end], end


def summary(lines, starts, a):
    b, end = body(lines, starts, a)
    calls, fl, low = [], [], {}
    for i, (_ad, t) in enumerate(b):
        for x in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", t):
            calls.append(int(x, 16))
        m = re.search(r"\bb \.S[12] 0x([0-9a-f]+)", t)
        if m and int(m.group(1), 16) in starts and int(m.group(1), 16) != a:
            win = " ".join(x[1] for x in b[max(0, i - 4):i + 6])
            if "addkpc" in win:
                calls.append(int(m.group(1), 16))
        t2 = re.sub(r"^\|\|\s*|^\[!?[ab]\d+\]\s*", "", t)
        mm = re.match(r"mvk \.\w+ (-?\d+),(\w+)", t2)
        if mm:
            low[mm.group(2)] = int(mm.group(1)) & 0xFFFF
        mm = re.match(r"mvkh \.\w+ (-?\d+),(\w+)", t2)
        if mm and mm.group(2) in low:
            v = (int(mm.group(1)) & 0xFFFF0000) | low.pop(mm.group(2))
            f = struct.unpack("<f", struct.pack("<I", v))[0]
            if 1e-9 < abs(f) < 1e7 and not (0x11800000 <= v < 0x11840000):
                fl.append(f"{f:.6g}")
            elif 0x11800000 <= v < 0x11840000:
                fl.append(f"@{v:08x}")
    uniq = list(dict.fromkeys(calls))
    return end - a, uniq, list(dict.fromkeys(fl))


def main():
    lines, starts = load(sys.argv[1])
    root = int(sys.argv[2], 16)
    maxd = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    seen = set()

    def walk(a, d):
        size, calls, fl = summary(lines, starts, a)
        rep = " (seen)" if a in seen else ""
        print(f"{'  ' * d}{a:08x} [{size:#x}]{rep} {' '.join(fl[:14])}")
        if a in seen or d >= maxd:
            return
        seen.add(a)
        for c in calls:
            walk(c, d + 1)

    walk(root, 0)


if __name__ == "__main__":
    main()
