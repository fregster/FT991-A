"""Find byte runs shared verbatim between two images (lab tool; static).

Used to compare the IC-7300 C674x L2 image (A, little-endian floats) with the IC-7300MK2 SHARC
data image (B). Runs of at least MIN bytes that are not all zero and that start on a 4-byte
boundary in both images are reported, with the first four words of A read as float32.

Usage: python3 -I shared_runs.py A.bin A_BASE_HEX B.bin [MIN=16]
"""

from __future__ import annotations

import pathlib
import struct
import sys

K = 16


def main() -> None:
    a = pathlib.Path(sys.argv[1]).read_bytes()
    base = int(sys.argv[2], 16)
    b = pathlib.Path(sys.argv[3]).read_bytes()
    minlen = int(sys.argv[4]) if len(sys.argv) > 4 else K
    idx: dict[bytes, list[int]] = {}
    for j in range(0, len(b) - K + 1, 4):
        w = b[j:j + K]
        if any(w):
            idx.setdefault(w, []).append(j)
    i = 0
    total = runs = 0
    while i <= len(a) - K:
        w = a[i:i + K]
        hits = idx.get(w) if any(w) else None
        if not hits:
            i += 4
            continue
        best_len, best_j = 0, 0
        for j in hits[:64]:
            n = K
            while i + n < len(a) and j + n < len(b) and a[i + n] == b[j + n]:
                n += 1
            if n > best_len:
                best_len, best_j = n, j
        if best_len >= minlen:
            words = struct.unpack_from("<4f", a, i) if best_len >= 16 else ()
            print(f"A {base + i:08X} len {best_len:5d} B {best_j:08X} first {words}")
            total += best_len
            runs += 1
        i += (best_len + 3) & ~3
    print(f"# {runs} runs, {total} bytes shared")


if __name__ == "__main__":
    main()
