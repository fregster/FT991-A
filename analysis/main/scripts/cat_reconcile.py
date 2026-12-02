#!/usr/bin/env python3
"""Reconcile the FT-991A MAIN V02-07 CAT dispatch tables with analysis/cat/commands.yaml.

Static analysis only. Reads the decoded MAIN image and prints one row per firmware code:
index, code, port-1 handler, port-2 handler (or '?;'), documented in the manual, and the
class (stub / documented / undocumented). Service commands are printed at deny-list level
only (code, handler, class), as the public notes require.

Usage: python3 -I cat_reconcile.py MAIN.bin path/to/commands.yaml
"""

import re
import struct
import sys

CODES = 0x20626  # 113 two-letter codes
PORT1 = 0x20462  # 113 longword handlers (switch after jsr 0x2C38E)
PORT2 = 0x2551E
COUNT = 113
REJECT = 0x203FA  # port-1 "?;" reply
REJECT2 = 0x254CA  # port-2 "?;" reply
STUB = bytes.fromhex("5800")  # bra/l ... a 4-byte branch to REJECT
SERVICE = {"SP", "JP", "ZZ", "E0", "E8"}


def main() -> int:
    img = open(sys.argv[1], "rb").read()
    yaml_text = open(sys.argv[2]).read()
    documented = set(re.findall(r"^\s+- code: ([A-Z0-9]{2})\s*$", yaml_text, re.M))
    codes = [img[CODES + 2 * i : CODES + 2 * i + 2].decode() for i in range(COUNT)]
    # Sanity checks on the dispatcher constants.
    assert img[0x203AC:0x203AE] == bytes.fromhex("f071"), "port-1 scan count"
    assert img[0x2546C:0x2546E] == bytes.fromhex("f0e2"), "port-2 scan count"
    assert img[0x20460:0x20462] == img[0x2551C:0x2551E] == b"\x00\x70", "max index"
    counts = {"documented": 0, "undocumented": 0, "stub": 0}
    for i, code in enumerate(codes):
        (h1,) = struct.unpack_from(">I", img, PORT1 + 4 * i)
        (h2,) = struct.unpack_from(">I", img, PORT2 + 4 * i)
        # A stub handler is a single branch to the shared "?;" reply.
        is_stub = img[h1 : h1 + 2] == STUB and (
            h1 + 4 + struct.unpack_from(">h", img, h1 + 2)[0] == REJECT
        )
        if code in documented:
            kind = "documented"
        elif is_stub:
            kind = "stub"
        else:
            kind = "undocumented"
        counts[kind] += 1
        p2 = "?;" if h2 == REJECT2 else ("same" if h2 == h1 else f"{h2:#x}")
        risk = " DENY-LIST" if code in SERVICE else ""
        print(f"{i:3d} {code} {h1:#07x} port2={p2:<7} {kind}{risk}")
    missing = documented - set(codes)
    print(f"\n{counts}; documented but missing from firmware: {sorted(missing) or 'none'}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
