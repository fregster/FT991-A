"""Decode the newer (FTDX10-era) Yaesu .SFL container.

Layout (determined by static inspection, see ../NOTES.md):
  * boxed '*' text header, CRLF lines, 64 bytes each (8 lines = 0x200 bytes)
  * one 64-byte ID line: <2-char tag> <decimal file size> <8 hex digits checksum> CRLF
  * body from offset 0x240: bytes shifted by the 43-entry rolling key from the
    FT-991A codec, plain = (enc - KEY[k]) & 0xFF, k starting at 0 at the body start
    and advancing once per byte (no line structure in the body).

Usage: python3 -I sfl2_decode.py <in.SFL> <out_dir>
Writes <out_dir>/<name>.body.bin (decoded body) and prints checksum candidates.
"""

import sys
from pathlib import Path

KEY = (
    30, 39, 27, 18, 17, 22, 25, 23, 36, 37, 41, 28, 13, 11, 6, 4, 3, 1, 2, 5, 7, 12,
    14, 15, 24, 29, 32, 34, 42, 43, 8, 9, 10, 16, 19, 20, 21, 26, 31, 33, 40, 35, 38,
)
HDR = 0x240


def parse_id(raw: bytes):
    line = raw[0x200:HDR].decode("ascii")
    parts = line.split()
    return parts[0], int(parts[1]), int(parts[2], 16)


def decode_body(raw: bytes, k0: int = 0) -> bytes:
    body = raw[HDR:]
    n = len(KEY)
    return bytes((b - KEY[(k0 + i) % n]) & 0xFF for i, b in enumerate(body))


def main() -> None:
    src = Path(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes()
    tag, size, ck = parse_id(raw)
    dec = decode_body(raw)
    (out / (src.stem + ".body.bin")).write_bytes(dec)
    cands = {
        "sum8(raw whole)": sum(raw),
        "sum8(raw body)": sum(raw[HDR:]),
        "sum8(raw hdr+id)": sum(raw[:HDR]),
        "sum8(dec body)": sum(dec),
    }
    print(f"{src.name}: tag={tag} size_field={size} actual={len(raw)} ck=0x{ck:08X}")
    for name, v in cands.items():
        v &= 0xFFFFFFFF
        print(f"   {name:20s} 0x{v:08X} {'MATCH' if v == ck else ''}")


if __name__ == "__main__":
    main()
