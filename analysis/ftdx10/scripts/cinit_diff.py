"""Compare .cinit records of the FTDX10 IFDSP with the FT-991A DSP by content.

Usage: python3 -I cinit_diff.py <ftdx10_cinit.bin> <ft991a_cinit.bin> <ft991a_l2_flat.bin>
For every FTDX10 record: IDENT (byte-identical record exists in FT-991A cinit),
INL2 (blob found anywhere in the FT-991A L2 image), CLOSE (same length, max |delta|
of float32 values < 2 percent of max), or NEW. Then lists FT-991A-only records.
"""

import math
import struct
import sys
from pathlib import Path


def records(d):
    o = 0
    while o + 8 <= len(d):
        n, a = struct.unpack_from("<II", d, o)
        if n == 0:
            break
        yield n, a, d[o + 8:o + 8 + n]
        o = (o + 8 + n + 7) & ~7


def floats(b):
    if len(b) % 4:
        return None
    f = struct.unpack(f"<{len(b) // 4}f", b)
    if not all(math.isfinite(v) and (v == 0 or 1e-9 < abs(v) < 1e7) for v in f):
        return None
    return f


def main():
    x = list(records(Path(sys.argv[1]).read_bytes()))
    f = list(records(Path(sys.argv[2]).read_bytes()))
    l2 = Path(sys.argv[3]).read_bytes()
    fblobs = {blob: a for _, a, blob in f}
    used = set()
    for n, a, blob in x:
        tag = "NEW"
        ref = ""
        if blob in fblobs:
            tag, ref = "IDENT", f"{fblobs[blob]:08X}"
            used.add(fblobs[blob])
        elif len(blob) >= 16 and l2.find(blob) >= 0:
            tag, ref = "INL2", f"{0x11800000 + l2.find(blob):08X}"
        else:
            fx = floats(blob)
            if fx:
                for _, fa, fb in f:
                    if len(fb) == len(blob):
                        ff = floats(fb)
                        if ff:
                            m = max(abs(v) for v in ff) or 1
                            d = max(abs(p - q) for p, q in zip(fx, ff))
                            if d < 0.02 * m:
                                tag, ref = "CLOSE", f"{fa:08X} maxdiff={d:.3g}"
                                used.add(fa)
                                break
        fx = floats(blob)
        desc = " ".join(f"{v:.5g}" for v in fx[:4]) if fx else blob[:12].hex()
        print(f"{a:08X} {n:5d}  {tag:5s} {ref:28s} {desc}")
    print("\nFT-991A records with no identical/close FTDX10 counterpart:")
    xblobs = {blob for _, _, blob in x}
    for n, a, blob in f:
        if a not in used and blob not in xblobs:
            fx = floats(blob)
            desc = " ".join(f"{v:.5g}" for v in fx[:4]) if fx else blob[:12].hex()
            print(f"  {a:08X} {n:5d}  {desc}")


if __name__ == "__main__":
    main()
