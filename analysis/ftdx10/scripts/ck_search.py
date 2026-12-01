"""Brute-force search for what the ID-line checksum covers.

Usage: python3 -I ck_search.py <in.SFL> <decoded_body.bin>
"""

import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sfl2_decode import HDR, parse_id  # noqa: E402


def sums(name, data, ck, hits):
    cands = {
        "sum8": sum(data),
        "crc32": zlib.crc32(data),
        "~crc32": zlib.crc32(data) ^ 0xFFFFFFFF,
        "sum16le": sum(int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data) - 1, 2)),
        "sum16be": sum(int.from_bytes(data[i:i + 2], "big") for i in range(0, len(data) - 1, 2)),
        "sum32le": sum(int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data) - 3, 4)),
        "sum32be": sum(int.from_bytes(data[i:i + 4], "big") for i in range(0, len(data) - 3, 4)),
    }
    for k, v in cands.items():
        v &= 0xFFFFFFFF
        for form, vv in (("", v), ("neg", (-v) & 0xFFFFFFFF), ("not", v ^ 0xFFFFFFFF)):
            if vv == ck:
                hits.append(f"{name}:{k}{form}")


def main():
    raw = Path(sys.argv[1]).read_bytes()
    dec = Path(sys.argv[2]).read_bytes()
    tag, size, ck = parse_id(raw)
    hits = []
    regions = {
        "raw": raw, "raw_body": raw[HDR:], "raw_from200": raw[0x200:], "raw_hdr": raw[:0x200],
        "dec": dec,
    }
    # Exclude the 8-hex-digit field itself from whole-file candidates.
    regions["raw_noid"] = raw[:0x220] + raw[0x228:]
    for skip in (4, 8, 12, 16):
        regions[f"dec+{skip}"] = dec[skip:]
    for name, data in regions.items():
        sums(name, data, ck, hits)
    print(Path(sys.argv[1]).name, f"ck=0x{ck:08X}", hits or "no hit")


if __name__ == "__main__":
    main()
