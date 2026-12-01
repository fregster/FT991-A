"""Decoder / validator for the newer (FTX-1 era) Yaesu .SFL container.

File layout (verified on all five FTX-1 / SPA-1 files, see analysis/ftx1/NOTES.md):
  0x000  8 lines x 64 bytes (62 chars + CRLF): '*' box header:
         stars, title, [FILE NAME], [PRODUCT NAME], [FIRM VERSION], [DATE], COPYRIGHT, stars
  0x200  ID line, 64 bytes: TAG at column 0, decimal file size at column 16, 8 hex digit CRC
         at column 32, space padded, CRLF
         TAG: MC=MAIN, PC=DISPLAY(panel), ID=IFDSP, SR=SDR(FPGA), CR=accessory controller (SPA-1)
  0x240  body: payload bytes shifted by the same 43-entry rolling key as the FT-991A codec,
         plain = (enc - KEY[k]) & 0xFF, k = 0 at the first body byte, +1 per byte, mod 43.
         CR/LF inside the payload are encoded like any other byte.
  CRC:   ID-line value = zlib.crc32(encoded_body + SALT), SALT = 4 bytes appended after the body.
         Radio files: SALT = 8F 93 C6 35. Accessory (CR) files: per-accessory salt from a table in
         the DISPLAY firmware; SPA-1 = C8 6D 61 86. (DISPLAY V01.10, 0x60413B00 / 0x60413B7C.)

Payload kinds after unshifting:
  MC, CR : Motorola S-record text (S3 / S1-S2)          -> flat binary image(s)
  PC, ID : raw binary                                   -> written as is
  SR     : one line of hex text (Xilinx bitstream + 4 KiB prefix) -> binary

Usage: python3 -I sfl2_decode.py OUTDIR FILE.SFL [FILE.SFL ...]
Never writes next to the inputs.
"""
from __future__ import annotations

import binascii
import os
import sys
import zlib

KEY = (30, 39, 27, 18, 17, 22, 25, 23, 36, 37, 41, 28, 13, 11, 6, 4, 3, 1, 2, 5, 7, 12,
       14, 15, 24, 29, 32, 34, 42, 43, 8, 9, 10, 16, 19, 20, 21, 26, 31, 33, 40, 35, 38)
HDR = 0x240
SALTS = {
    'radio': bytes.fromhex('8f93c635'),
    'SPA-1': bytes.fromhex('c86d6186'),
}


def unshift(body: bytes) -> bytes:
    rep = (bytes(KEY) * (len(body) // len(KEY) + 1))[:len(body)]
    return bytes((b - k) & 0xFF for b, k in zip(body, rep))


def parse_id(raw: bytes) -> tuple[str, int, int]:
    line = raw[0x200:HDR]
    if not line.endswith(b'\r\n'):
        raise ValueError('ID line is not CRLF terminated at 0x23E')
    tag, size, crc = line.split()
    return tag.decode('ascii'), int(size), int(crc, 16)


def srec_to_image(text: bytes) -> tuple[int, bytes, list[tuple[int, int]]]:
    """Return (base, flat image filled with 0xFF, list of (start, end) contiguous ranges)."""
    recs = []
    for line in text.split(b'\r\n'):
        if not line:
            continue
        t = line[:2]
        if t not in (b'S1', b'S2', b'S3'):
            continue
        alen = {b'S1': 2, b'S2': 3, b'S3': 4}[t]
        b = binascii.unhexlify(line[2:])
        n = b[0]
        if (sum(b[:-1]) + b[-1]) & 0xFF != 0xFF:
            raise ValueError(f'S-record checksum error: {line[:20]!r}')
        addr = int.from_bytes(b[1:1 + alen], 'big')
        recs.append((addr, b[1 + alen:n]))
    lo = min(a for a, _ in recs)
    hi = max(a + len(d) for a, d in recs)
    img = bytearray(b'\xff' * (hi - lo))
    for a, d in recs:
        img[a - lo:a - lo + len(d)] = d
    ranges: list[list[int]] = []
    for a, d in sorted(recs):
        if ranges and ranges[-1][1] == a:
            ranges[-1][1] = a + len(d)
        else:
            ranges.append([a, a + len(d)])
    return lo, bytes(img), [(a, b) for a, b in ranges]


def main() -> None:
    outdir = sys.argv[1]
    os.makedirs(outdir, exist_ok=True)
    for src in sys.argv[2:]:
        raw = open(src, 'rb').read()
        tag, size, crc = parse_id(raw)
        body = raw[HDR:]
        salt_name = 'SPA-1' if tag == 'CR' else 'radio'
        calc = zlib.crc32(body + SALTS[salt_name])
        base = os.path.splitext(os.path.basename(src))[0]
        print(f'{base}: tag={tag} size={size} (actual {len(raw)}, {"OK" if size == len(raw) else "BAD"}) '
              f'crc={crc:08X} calc={calc:08X} salt={salt_name} -> {"OK" if calc == crc else "MISMATCH"}')
        plain = unshift(body)
        open(os.path.join(outdir, base + '.plain'), 'wb').write(plain)
        if tag in ('MC', 'CR'):
            lo, img, ranges = srec_to_image(plain)
            print(f'   S-records: {len(ranges)} ranges:', ', '.join(f'{a:08X}-{b:08X}' for a, b in ranges))
            # write clusters separated by > 1 MiB gaps (e.g. RX option-setting memory vs code flash)
            clusters: list[list[int]] = []
            for a, b in ranges:
                if clusters and a - clusters[-1][1] < 0x100000:
                    clusters[-1][1] = b
                else:
                    clusters.append([a, b])
            for a, b in clusters:
                open(os.path.join(outdir, f'{base}_{a:08X}.bin'), 'wb').write(img[a - lo:b - lo])
                print(f'   wrote cluster 0x{a:08X}-0x{b:08X} ({b - a} bytes)')
        elif tag == 'SR':
            bits = binascii.unhexlify(plain.strip())
            open(os.path.join(outdir, base + '.bin'), 'wb').write(bits)
            print(f'   hex text -> {len(bits)} bytes; Xilinx sync at 0x{bits.find(bytes.fromhex("aa995566")):X}')


if __name__ == '__main__':
    main()
