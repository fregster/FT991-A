"""Decode the TI EABI .cinit copy table of the FTDX101 AF DSP and build a run-time L2 image.

The AF DSP (unlike the FT-991A DSP and the FTDX10 IFDSP, which use COFF-ABI .cinit) is
built with the EABI scheme:
  __TI_Handler_Table_Base 0x1182AC00: [0] 0x118138A0 RLE (calls core 0x11813040 with rle24=1)
                                      [1] 0x11813880 zero-init (u32 size at load+3)
  __TI_CINIT_Base 0x1182AC08 .. 0x1182AC50: (load_addr, run_addr) pairs.
Each load record starts with one handler-index byte.
RLE (read from 0x11813040): delim = first byte; then
  b != delim          -> literal b
  delim, n (1..255)   -> n < 4: n copies of delim; else: next byte c, n copies of c
  delim, 0, hi, lo    -> v = hi<<8|lo; v == 0: end; v > 255: next byte c, v copies;
                         else (rle24): two more bytes x, y, n = v<<16|x<<8|y, next byte c, n copies.

Usage: python3 -I afdsp_cinit.py <afdsp_l2_11800000.bin> <out_run_image.bin>
Prints each record (load, run, handler, decoded length). Writes the L2 image with the
initialised data applied (base 0x11800000).
"""

import struct
import sys
from pathlib import Path

BASE = 0x11800000
HANDLERS = 0x1182AC00
TABLE = (0x1182AC08, 0x1182AC50)


def rle(b, p):
    delim = b[p]
    p += 1
    out = bytearray()
    while True:
        c = b[p]
        p += 1
        if c != delim:
            out.append(c)
            continue
        n = b[p]
        p += 1
        if n:
            if n < 4:
                out += bytes([delim]) * n
            else:
                out += bytes([b[p]]) * n
                p += 1
            continue
        v = (b[p] << 8) | b[p + 1]
        p += 2
        if v == 0:
            return bytes(out)
        if v <= 255:
            v = (v << 16) | (b[p] << 8) | b[p + 1]
            p += 2
        out += bytes([b[p]]) * v
        p += 1


def main():
    img = bytearray(Path(sys.argv[1]).read_bytes())
    run = bytearray(img) + bytes(max(0, 0x40000 - len(img)))
    h = struct.unpack_from("<2I", img, HANDLERS - BASE)
    print("handlers", [hex(x) for x in h])
    for t in range(TABLE[0], TABLE[1], 8):
        load, dst = struct.unpack_from("<II", img, t - BASE)
        idx = img[load - BASE]
        if idx == 0:
            data = rle(img, load - BASE + 1)
            kind = "rle"
        else:
            n = struct.unpack_from("<I", img, load - BASE + 3)[0]
            data = bytes(n)
            kind = "zero"
        run[dst - BASE:dst - BASE + len(data)] = data
        print(f"load 0x{load:08X} -> run 0x{dst:08X}..0x{dst + len(data):08X} {kind} len 0x{len(data):X}")
    Path(sys.argv[2]).write_bytes(bytes(run))


if __name__ == "__main__":
    main()
