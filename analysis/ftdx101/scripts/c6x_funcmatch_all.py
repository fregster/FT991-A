"""Best match in listing B for every function of listing A (reuses ../ftdx10/scripts/c6x_funcmatch.py).

Prints one line per A function with at least MIN instructions: address, length, best B
function and difflib ratio, then a histogram of best ratios.

Usage: python3 -I c6x_funcmatch_all.py <a.dis> <b.dis> [MIN]
"""

import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ftdx10" / "scripts"))
from c6x_funcmatch import load, split  # noqa: E402


def main():
    fa = split(*load(sys.argv[1]))
    fb = split(*load(sys.argv[2]))
    mn = int(sys.argv[3]) if len(sys.argv) > 3 else 20
    hist = {}
    for ka, seq in sorted(fa.items()):
        if len(seq) < mn:
            continue
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(seq)
        best = (0.0, 0, 0)
        for kb, s in fb.items():
            if not s or abs(len(s) - len(seq)) > 0.6 * max(len(s), len(seq)) + 10:
                continue
            sm.set_seq1(s)
            if sm.real_quick_ratio() <= best[0] or sm.quick_ratio() <= best[0]:
                continue
            r = sm.ratio()
            if r > best[0]:
                best = (r, kb, len(s))
        b = round(best[0], 1)
        hist[b] = hist.get(b, 0) + 1
        print(f"{ka:08x} len {len(seq):4d} -> {best[1]:08x} len {best[2]:4d} r {best[0]:.2f}")
    print("histogram of best ratio:", dict(sorted(hist.items())))


if __name__ == "__main__":
    main()
