"""Crude function matcher between two tic6x objdump listings ("bindiff-lite").

Functions are delimited by callp targets. Each function becomes a sequence of
mnemonic tokens (operands, units and addresses stripped; nops and fetch-packet
headers dropped) plus a set of 32-bit constants built by mvk/mvkh pairs is NOT
attempted; similarity is difflib ratio of token sequences.

Usage: python3 -I c6x_funcmatch.py <a.dis> <b.dis> <addr_in_a_hex>...
Prints, for each given function of listing A, the top-5 most similar functions in B.
"""

import difflib
import re
import sys

LINE = re.compile(r"^([0-9a-f]{8}):\s+[0-9a-f]+\s+(.*)$")


def load(path):
    insns = []
    targets = set()
    for ln in open(path):
        m = LINE.match(ln.rstrip())
        if not m:
            continue
        addr = int(m.group(1), 16)
        text = m.group(2)
        for t in re.findall(r"callp \.S[12] 0x([0-9a-f]+)", text):
            targets.add(int(t, 16))
        text = re.sub(r"^\|\|\s*", "", text)
        text = re.sub(r"^\[!?[ab]\d+\]\s*", "", text)
        if text.startswith("<fetch") or text.startswith("nop"):
            continue
        tok = text.split()[0] if text.split() else ""
        insns.append((addr, tok))
    return insns, sorted(targets)


def split(insns, starts):
    funcs = {}
    si = 0
    cur = None
    for addr, tok in insns:
        while si < len(starts) and starts[si] <= addr:
            cur = starts[si]
            funcs[cur] = []
            si += 1
        if cur is not None:
            funcs[cur].append(tok)
    return funcs


def main():
    ia, sa = load(sys.argv[1])
    ib, sb = load(sys.argv[2])
    fa = split(ia, sa)
    fb = split(ib, sb)
    for want in sys.argv[3:]:
        w = int(want, 16)
        key = max(k for k in fa if k <= w)
        seq = fa[key]
        scores = []
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(seq)
        for k, s in fb.items():
            if not s or abs(len(s) - len(seq)) > 0.6 * max(len(s), len(seq)) + 10:
                continue
            sm.set_seq1(s)
            if sm.real_quick_ratio() < 0.4 or sm.quick_ratio() < 0.5:
                continue
            scores.append((sm.ratio(), k, len(s)))
        scores.sort(reverse=True)
        best = ", ".join(f"{k:08x}(len {n}, {r:.2f})" for r, k, n in scores[:5])
        print(f"A {key:08x} len {len(seq)} -> {best}")


if __name__ == "__main__":
    main()
