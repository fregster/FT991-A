"""Split printable-ASCII runs of two flat images into tokens (runs separated by 2+ spaces)
and print the tokens unique to each image. Used to diff FTDX101 vs FTDX10 MAIN menu text.

Usage: python3 -I menu_tokens.py <a.img> <b.img> [minlen]
"""

import re
import sys
from pathlib import Path


def tokens(path, minlen):
    data = Path(path).read_bytes()
    out = {}
    for m in re.finditer(rb"[\x20-\x7e]{%d,}" % minlen, data):
        for t in re.split(rb" {2,}", m.group()):
            t = t.strip()
            if len(t) >= 3:
                out.setdefault(t.decode(), m.start())
    return out


def main():
    minlen = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    a, b = tokens(sys.argv[1], minlen), tokens(sys.argv[2], minlen)
    print(f"# only in {sys.argv[1]} ({len(set(a) - set(b))})")
    for t in sorted(set(a) - set(b), key=a.get):
        print(f"0x{a[t]:06X} {t}")
    print(f"# only in {sys.argv[2]} ({len(set(b) - set(a))})")
    for t in sorted(set(b) - set(a), key=b.get):
        print(f"0x{b[t]:06X} {t}")


if __name__ == "__main__":
    main()
