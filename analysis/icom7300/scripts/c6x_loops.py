"""Classify SPLOOP bodies in a GNU tic6x listing (lab tool; static, heuristic).

For each `sploop[d|w] ... spkernel` body report: float multiplies/adds, loads, stores, and a
class: MAC (multiply-accumulate, no stores: dot product / FIR), UPDATE (multiply + add + both
loads and stores: in-place update such as an LMS coefficient update), COPY/FILL, or OTHER.
Also prints the ILC/loop count when set by a nearby `mvc ... ilc` from a constant `mvk`.

Usage: python3 -I c6x_loops.py LISTING.dis [FUNC_LO_HEX FUNC_HI_HEX]
"""

from __future__ import annotations

import re
import sys

LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]{4,8}\s+(.*)$")


def main() -> None:
    lo = int(sys.argv[2], 16) if len(sys.argv) > 3 else 0
    hi = int(sys.argv[3], 16) if len(sys.argv) > 3 else 1 << 32
    ins = []
    for raw in open(sys.argv[1], encoding="utf-8", errors="replace"):
        m = LINE.match(raw)
        if m and "fetch packet header" not in m.group(2):
            a = int(m.group(1), 16)
            if lo <= a < hi:
                ins.append((a, m.group(2)))
    i = 0
    while i < len(ins):
        a, t = ins[i]
        if re.search(r"\bsploop[dw]?\b", t):
            j = i
            while j < len(ins) and "spkernel" not in ins[j][1]:
                j += 1
            body = " ".join(x[1] for x in ins[i:j + 1])
            pre = " ".join(x[1] for x in ins[max(0, i - 12):i])
            mul = len(re.findall(r"\b(mpysp|mpydp|mpyspdp|cmpysp|dmpysp|qmpysp)\b", body))
            add = len(re.findall(r"\b(addsp|subsp|adddp|subdp|daddsp|dsubsp)\b", body))
            ld = len(re.findall(r"\b(ldw|lddw|ldndw|ldh|ldb)\b", body))
            st = len(re.findall(r"\b(stw|stdw|stndw|sth|stb)\b", body))
            if mul and add and ld and st:
                cls = "UPDATE"
            elif mul and add and ld:
                cls = "MAC"
            elif ld and st and not mul:
                cls = "COPY"
            elif st and not ld:
                cls = "FILL"
            else:
                cls = "OTHER"
            ilc = re.search(r"mvk\s+\.\w+\s+(-?\d+),(\w+).*?mvc\s+\.S2\s+\2,ilc", pre)
            print(f"{a:#010x} {cls:6s} mul={mul} add={add} ld={ld} st={st} len={j - i + 1}"
                  + (f" ilc={ilc.group(1)}" if ilc else ""))
            i = j
        i += 1


if __name__ == "__main__":
    main()
