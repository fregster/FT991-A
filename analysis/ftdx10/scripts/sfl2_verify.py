"""Validate the ID-line checksum of newer (FTDX10-era) Yaesu .SFL files.

Algorithm (from the FTDX10 PANEL CPU firmware, routine at 0x20114C28, table
builder 0x20100A34, update 0x20100A7C, salt literal at 0x20114CA0):
  crc = CRC-32/ISO-HDLC table step (reflected poly 0xEDB88320), init 0xFFFFFFFF,
  over the *raw, still-encoded* bytes from offset 0x240 (after the 8 header lines
  and the ID line) to EOF, then over the 4 bytes A6 EC 9E 13 (LE word 0x139EECA6), then crc ^= 0xFFFFFFFF.
  The ID line also carries the decimal file size.

Usage: python3 -I sfl2_verify.py <file.SFL>...
"""
import sys
import zlib
from pathlib import Path

SALT = bytes.fromhex("a6ec9e13")
HDR = 0x240


def id_crc(raw: bytes) -> int:
    return zlib.crc32(SALT, zlib.crc32(raw[HDR:]))


def main():
    ok = True
    for p in sys.argv[1:]:
        raw = Path(p).read_bytes()
        tag, size, ck = raw[0x200:HDR].decode("ascii").split()
        calc = id_crc(raw)
        good = int(ck, 16) == calc and int(size) == len(raw)
        ok &= good
        print(f"{Path(p).name:28s} tag={tag} size={size}/{len(raw)} stored={ck} calc={calc:08X} {'OK' if good else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
