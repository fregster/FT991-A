"""Try a catalogue of CRC-32 variants on several regions of an .SFL file.

Usage: python3 -I crc_catalog.py <in.SFL> <decoded_body.bin>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sfl2_decode import HDR, parse_id  # noqa: E402


def refl(x, w):
    r = 0
    for _ in range(w):
        r = (r << 1) | (x & 1)
        x >>= 1
    return r


def make(poly, init, refin, refout, xorout):
    if refin:
        rp = refl(poly, 32)
        tab = []
        for i in range(256):
            c = i
            for _ in range(8):
                c = (c >> 1) ^ rp if c & 1 else c >> 1
            tab.append(c)

        def f(data):
            c = refl(init, 32)
            for b in data:
                c = tab[(c ^ b) & 0xFF] ^ (c >> 8)
            if not refout:
                c = refl(c, 32)
            return c ^ xorout
    else:
        tab = []
        for i in range(256):
            c = i << 24
            for _ in range(8):
                c = ((c << 1) ^ poly) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
            tab.append(c)

        def f(data):
            c = init
            for b in data:
                c = tab[((c >> 24) ^ b) & 0xFF] ^ ((c << 8) & 0xFFFFFFFF)
            if refout:
                c = refl(c, 32)
            return c ^ xorout
    return f


VARIANTS = {
    "CRC32": (0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF),
    "JAMCRC": (0x04C11DB7, 0xFFFFFFFF, True, True, 0),
    "BZIP2": (0x04C11DB7, 0xFFFFFFFF, False, False, 0xFFFFFFFF),
    "MPEG2": (0x04C11DB7, 0xFFFFFFFF, False, False, 0),
    "POSIX": (0x04C11DB7, 0, False, False, 0xFFFFFFFF),
    "XFER": (0x000000AF, 0, False, False, 0),
    "CRC32C": (0x1EDC6F41, 0xFFFFFFFF, True, True, 0xFFFFFFFF),
    "CRC32Q": (0x814141AB, 0, False, False, 0),
    "CRC32D": (0xA833982B, 0xFFFFFFFF, True, True, 0xFFFFFFFF),
    "refl0": (0x04C11DB7, 0, True, True, 0),
    "norefl0": (0x04C11DB7, 0, False, False, 0),
}


def main():
    raw = Path(sys.argv[1]).read_bytes()
    dec = Path(sys.argv[2]).read_bytes()
    _, _, ck = parse_id(raw)
    regions = {"raw": raw, "raw_body": raw[HDR:], "dec": dec, "raw_hdr": raw[:0x200],
               "raw_from200": raw[0x200:]}
    for vn, p in VARIANTS.items():
        f = make(*p)
        for rn, d in regions.items():
            v = f(d)
            for form, vv in (("", v), ("bswap", int.from_bytes(v.to_bytes(4, "little"), "big"))):
                if vv == ck:
                    print("HIT", vn, rn, form)
    print("done", hex(ck))


if __name__ == "__main__":
    main()
