"""Rough call graph and per-function profile for a GNU tic6x objdump listing (lab tool; static).

Calls: `callp` targets, and `b`/`bnop` to an absolute target when a return address is set up in
b3 (`addkpc ...,b3` or `mvk[l]/mvkh ...,b3`) within 6 instructions before or after.
Function starts = call targets + the entry point. A function ends at the next start (over-merges
tail code; good enough for triage).
Profile: size, float ops (sp/dp arithmetic), SPLOOPs, loads/stores, callees.

Usage: python3 -I c6x_callgraph.py LISTING.dis ENTRY_HEX [ROOT_HEX DEPTH]
"""

from __future__ import annotations

import bisect
import re
import sys
from collections import defaultdict

LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]{4,8}\s+(.*)$")
FLOAT = re.compile(r"\b(mpysp|addsp|subsp|mpydp|adddp|subdp|mpyspdp|mpysp2dp|rcpsp|rsqrsp|rcpdp|rsqrdp|"
                   r"spdp|dpsp|intsp|spint|sptrunc|cmpgtsp|cmpltsp|cmpeqsp|cmpgtdp|cmpltdp|absp|abssp|absdp|"
                   r"cmpysp|daddsp|dsubsp|qmpysp|dmpysp|fadddp)\b")


def load(path: str) -> list[tuple[int, str]]:
    out = []
    for raw in open(path, encoding="utf-8", errors="replace"):
        m = LINE.match(raw)
        if m and "fetch packet header" not in m.group(2):
            out.append((int(m.group(1), 16), m.group(2)))
    return out


def edges(ins: list[tuple[int, str]]) -> list[tuple[int, int]]:
    res = []
    for i, (a, t) in enumerate(ins):
        m = re.search(r"\bcallp\s+\.\w+\s+0x([0-9a-f]+)", t)
        if m:
            res.append((a, int(m.group(1), 16)))
            continue
        m = re.search(r"\bb(?:nop)?\s+\.S\d\s+0x([0-9a-f]+)", t)
        if m:
            ctx = " ".join(x[1] for x in ins[max(0, i - 6):i + 7])
            if re.search(r"(addkpc|mvkl?|mvkh)\s+\.\w+\s+[^,]+,b3\b", ctx):
                res.append((a, int(m.group(1), 16)))
    return res


def main() -> None:
    ins = load(sys.argv[1])
    entry = int(sys.argv[2], 16)
    e = edges(ins)
    starts = sorted({t for _, t in e} | {entry})
    addrs = [a for a, _ in ins]
    prof: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    callees: dict[int, set[int]] = defaultdict(set)

    def owner(a: int) -> int:
        k = bisect.bisect_right(starts, a) - 1
        return starts[k] if k >= 0 else -1

    for a, t in ins:
        f = owner(a)
        p = prof[f]
        p["n"] += 1
        p["fp"] += len(FLOAT.findall(t))
        p["sploop"] += "sploop" in t
        p["ld"] += bool(re.search(r"\bld[bhwd]|ldndw|lddw", t))
        p["st"] += bool(re.search(r"\bst[bhwd]|stndw|stdw", t))
    for src, dst in e:
        callees[owner(src)].add(dst)
    if len(sys.argv) > 4:
        root, depth = int(sys.argv[3], 16), int(sys.argv[4])
        seen: set[int] = set()

        def walk(f: int, d: int) -> None:
            p = prof[f]
            print(f"{'  ' * d}{f:#010x} n={p['n']} fp={p['fp']} sploop={p['sploop']} ld={p['ld']} st={p['st']}"
                  + (" (seen)" if f in seen else ""))
            if f in seen or d >= depth:
                return
            seen.add(f)
            for c in sorted(callees[f]):
                walk(c, d + 1)
        walk(root, 0)
    else:
        for f in starts:
            p = prof[f]
            print(f"{f:#010x} n={p['n']:5d} fp={p['fp']:4d} sploop={p['sploop']:2d} ld={p['ld']:4d} st={p['st']:4d}"
                  f" callees={len(callees[f])}")


if __name__ == "__main__":
    main()
