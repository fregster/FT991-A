"""Inventory of SHARC type-17 `Ureg = imm32` instructions in VISA code blocks (lab tool; static).

VISA code is stored as LE 16-bit parcels, high parcel first. A 48-bit type-17 instruction is
parcels [0x0F<ureg>, imm[31:16], imm[15:0]]. This is a pattern scan, not a disassembler: hits
inside other instructions are possible, so treat isolated hits with care.

Usage: python3 -I sharc_imm.py BLOCKDIR [--float-only]
Prints: short-word address, ureg code, hex immediate, and float interpretation.
"""

from __future__ import annotations

import math
import pathlib
import struct
import sys


def main() -> None:
    d = pathlib.Path(sys.argv[1])
    float_only = "--float-only" in sys.argv
    for f in sorted(d.glob("blk_*_t03.bin")):
        base = int(f.name[4:12], 16)
        b = f.read_bytes()
        p = struct.unpack(f"<{len(b) // 2}H", b[: len(b) // 2 * 2])
        for i in range(len(p) - 2):
            if p[i] >> 8 != 0x0F:
                continue
            imm = (p[i + 1] << 16) | p[i + 2]
            fl = struct.unpack("<f", struct.pack("<I", imm))[0]
            isf = math.isfinite(fl) and 1e-9 < abs(fl) < 1e9
            if float_only and not isf:
                continue
            print(f"{base + i:#08x} ureg {p[i] & 0xFF:#04x} imm {imm:#010x} "
                  f"{fl:.8g}" if isf else f"{base + i:#08x} ureg {p[i] & 0xFF:#04x} imm {imm:#010x}")


if __name__ == "__main__":
    main()
