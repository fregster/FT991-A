"""Parse a decoded S-record body (CRLF text) into a flat image; verify record checksums.

Usage: python3 -I srec_to_image.py <decoded_body.bin> <out_prefix>
Writes <out_prefix>.img (0xFF fill from lowest to highest address) and prints the
address ranges, record types, the S0 text and the S7/S8/S9 entry address.
"""

import sys
from pathlib import Path


def main():
    text = Path(sys.argv[1]).read_bytes().decode("ascii")
    lines = [ln for ln in text.split("\r\n") if ln]
    mem = {}
    types = {}
    bad = 0
    s0 = entry = None
    for ln in lines:
        t = ln[:2]
        types[t] = types.get(t, 0) + 1
        data = bytes.fromhex(ln[2:])
        if (sum(data) & 0xFF) != 0xFF:
            bad += 1
        alen = {"S0": 2, "S1": 2, "S2": 3, "S3": 4, "S7": 4, "S8": 3, "S9": 2, "S5": 2}[t]
        addr = int.from_bytes(data[1:1 + alen], "big")
        payload = data[1 + alen:-1]
        if t == "S0":
            s0 = payload
        elif t in ("S1", "S2", "S3"):
            for i, b in enumerate(payload):
                mem[addr + i] = b
        elif t in ("S7", "S8", "S9"):
            entry = addr
    lo, hi = min(mem), max(mem)
    img = bytearray(b"\xff" * (hi - lo + 1))
    for a, b in mem.items():
        img[a - lo] = b
    Path(sys.argv[2] + ".img").write_bytes(img)
    # contiguous runs
    runs = []
    start = prev = None
    for a in sorted(mem):
        if start is None:
            start = prev = a
        elif a == prev + 1:
            prev = a
        else:
            runs.append((start, prev))
            start = prev = a
    runs.append((start, prev))
    print(f"records={len(lines)} types={types} bad_checksums={bad}")
    print(f"S0={s0!r} entry={entry if entry is None else hex(entry)}")
    print(f"image base=0x{lo:08X} end=0x{hi:08X} bytes_defined={len(mem)}")
    for s, e in runs[:40]:
        print(f"  0x{s:08X}-0x{e:08X} ({e - s + 1} bytes)")
    if len(runs) > 40:
        print(f"  ... {len(runs)} runs total")
    print(f"sum8(defined bytes)=0x{sum(mem.values()) & 0xFFFFFFFF:08X}")


if __name__ == "__main__":
    main()
