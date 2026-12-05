"""Glyph coverage of the stock TFT text fonts (WS8 D8.5, `analysis/tft/cw_text_facts.md`).

Static only. Reads the TFT V02-00 image and, for each glyph table that the font driver at
0x0C05B67E selects (sizes 7/8, 12 and 13), lists which byte values have a glyph. The tables
are 256 big-endian RAM pointers in .data (ROM 0x0C260920 is copied to RAM 0x0C3747E0); each
glyph is width x height bytes of 8-bit coverage. A NULL entry falls back to entry 0x20.

Usage: python -I font_cover.py <TFT_AH067M_V02-00.bin> [--show CHARS]
--show prints the named glyphs of the 12-pixel font as ASCII art to stdout (never commit it).
"""
import hashlib
import struct
import sys

LOAD = 0x0C000000
DATA_ROM, DATA_END, DATA_RAM = 0x0C260920, 0x0C2A0010, 0x0C3747E0
SHA = "7df2119c"  # prefix of the stock V02-00 hash (analysis/tft/NOTES.md)
# font-object size word -> (table RAM address, cell width, cell height), from 0x0C05B6BA-0x0C05B73E
FONTS = {"7/8": (0x0C383310, 8, 15), "12": (0x0C38716C, 12, 15), "13": (0x0C38CBC0, 13, 20)}
WANTED = ".,?/=+-'():;\"@!"


def rom(ram):
    return ram - DATA_RAM + DATA_ROM - LOAD


def table(img, ram):
    return struct.unpack_from(">256I", img, rom(ram))


def main():
    img = open(sys.argv[1], "rb").read()
    if not hashlib.sha256(img).hexdigest().startswith(SHA):
        sys.exit("not the stock TFT V02-00 image")
    for name, (ram, w, h) in FONTS.items():
        ent = table(img, ram)
        present = [c for c in range(256) if ent[c]]
        strides = sorted({b - a for a, b in zip(sorted(ent[c] for c in present), sorted(ent[c] for c in present)[1:])})
        blank = [c for c in present if not any(img[rom(ent[c]):rom(ent[c]) + w * h])]
        print(f"size {name}: table ROM 0x{rom(ram) + LOAD:08X}, cell {w}x{h}, glyph strides {strides}")
        print("  codes with a glyph:", " ".join(f"{c:02X}" for c in present))
        print("  blank bitmaps:", " ".join(f"{c:02X}" for c in blank) or "none")
        print("  printable ASCII without a glyph:", "".join(chr(c) for c in range(0x20, 0x7F) if not ent[c]))
        print("  CW punctuation without a glyph:", "".join(ch for ch in WANTED if not ent[ord(ch)]) or "none")
    if "--show" in sys.argv:
        ram, w, h = FONTS["12"]
        ent = table(img, ram)
        for ch in sys.argv[sys.argv.index("--show") + 1]:
            print(f"--- {ch!r}")
            p = ent[ord(ch)] or ent[0x20]
            for y in range(h):
                row = img[rom(p) + y * w:rom(p) + (y + 1) * w]
                print("".join(" .:#"[v >> 6] for v in row))


main()
