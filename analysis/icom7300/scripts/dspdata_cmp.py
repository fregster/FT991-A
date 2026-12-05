"""Compare the 'DSP Data' blob directories of two Icom images (lab tool; static).

Each DSP Data region holds a 4-byte tag, then a directory of (offset, length) LE32 pairs whose
first offset equals the directory size, then the blobs. The tag may sit in front of the
directory or not; pass the directory start explicitly.

Usage: python3 -I dspdata_cmp.py A.bin A_DIR_HEX B.bin B_DIR_HEX
"""

from __future__ import annotations

import hashlib
import pathlib
import struct
import sys


def blobs(path: str, start: int) -> list[str]:
    d = pathlib.Path(path).read_bytes()
    first = struct.unpack_from("<I", d, start)[0]
    out = []
    for k in range(first // 8):
        off, ln = struct.unpack_from("<II", d, start + 8 * k)
        out.append(hashlib.sha256(d[start + off:start + off + ln]).hexdigest())
    return out


def main() -> None:
    a = blobs(sys.argv[1], int(sys.argv[2], 16))
    b = blobs(sys.argv[3], int(sys.argv[4], 16))
    same = sum(x == y for x, y in zip(a, b, strict=False))
    diff = [k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y]
    print(f"entries A={len(a)} B={len(b)} identical={same} different={len(diff)}")
    print("different:", diff)


if __name__ == "__main__":
    main()
