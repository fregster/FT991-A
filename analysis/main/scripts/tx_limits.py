#!/usr/bin/env python3
"""Pin the stock FT-991A MAIN V02-07 transmit-limit selection (WS3 D3.5).

Static analysis only. Checks the instruction bytes of the selection routine 0x284C2 and
decodes the limit tables it can select, so a later patch (WS7 D7.5, opt-in menu flag) can
prove that "flag off" is byte-identical to stock. It does not describe or support any other
way of changing the limits.

Usage: python3 -I tx_limits.py MAIN.bin
"""

import struct
import sys

# (address, expected bytes, meaning)
SELECT_CHECKS = [
    (0x284C2, "7a020002 8898", "er2 <- special table (0xFF201D bit 7 path)"),
    (0x284D4, "5e0281fe", "band class r6l <- 0xFF2072 & 7 (0x281FE)"),
    (0x284DC, "aa024748", "class 2 -> no TX (carry clear)"),
    (0x284E8, "6a3000ff20057370", "btst #7,@0xFF2005 (class 0/1/5-7)"),
    (0x284F0, "471a", "beq -> region-indexed table"),
    (0x284F2, "7a020002854c", "er2 <- wide table A"),
    (0x284FA, "6a3000ff20057330", "btst #3,@0xFF2005 (class 3/4)"),
    (0x28502, "4708", "beq -> region-indexed table"),
    (0x28504, "7a020002855e", "er2 <- wide table B"),
    (0x2850C, "6a2a00ff2005ea07", "index = 0xFF2005 & 7"),
    (0x2851A, "78a06b220002852c", "er2 <- pointer table 0x2852C[index]"),
    (0x28522, "6d24 0401 5470", "r4 <- count; carry set; rts"),
]
POINTERS = 0x2852C
WIDE = {"A": 0x2854C, "B": 0x2855E, "special": 0x28898}


def table(img: bytes, ptr: int) -> list[tuple[int, int]]:
    (count,) = struct.unpack_from(">H", img, ptr)
    return [struct.unpack_from(">II", img, ptr + 2 + 8 * i) for i in range(count)]


def fmt(ranges: list[tuple[int, int]]) -> str:
    return ", ".join(f"{lo / 1e6:g}-{(hi + 1) / 1e6:g}" for lo, hi in ranges)


def main() -> int:
    img = open(sys.argv[1], "rb").read()
    ok = True
    for addr, hexbytes, what in SELECT_CHECKS:
        want = bytes.fromhex(hexbytes.replace(" ", ""))
        got = img[addr : addr + len(want)]
        ok &= got == want
        print(f"{'ok ' if got == want else 'BAD'} {addr:#07x} {got.hex():<22} {what}")
    print("\nregion-indexed tables (MHz, upper edge exclusive):")
    for i in range(8):
        (ptr,) = struct.unpack_from(">I", img, POINTERS + 4 * i)
        print(f"  [{i}] {ptr:#07x}: {fmt(table(img, ptr))}")
    for name, ptr in WIDE.items():
        print(f"  {name:<8}{ptr:#07x}: {fmt(table(img, ptr))}")
    print("\nall checks passed" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
