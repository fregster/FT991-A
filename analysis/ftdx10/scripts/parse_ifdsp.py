"""Parse the FTDX10 IFDSP inner container (decoded .SFL body).

Layout (little-endian):
  0x00 u32 total size (== body length)
  0x04 u32 sum of every byte from 0x08 to end (same rule as the FT-991A DSP .dat)
  0x08 u32 0x21 (unknown; record-format version?)
  0x0C 'TIPA'
  then records, each starting with a 4-byte tag <type:u8> 'YSX':
    This is TI AIS (Application Image Script), magic 'TIPA' = 0x41504954, commands 0x585359xx.
    type 0x0D: Function Execute: u32 (argc<<16 | function index) then argc u32 args
    type 0x01: Section Load: u32 load_addr, u32 len, len bytes
    type 0x06: Jump & Close: u32 entry address (last record)
Usage: python3 -I parse_ifdsp.py <ifdsp.body.bin> <out_dir>
Writes the L2 flat image (base 0x11800000) as ifdsp_l2_11800000.bin.
"""

import struct
import sys
from pathlib import Path


def main():
    b = Path(sys.argv[1]).read_bytes()
    out = Path(sys.argv[2])
    size, ck, ver = struct.unpack_from("<III", b, 0)
    print(f"size=0x{size:X} (body {len(b):#x}) sum8_from_8: stored=0x{ck:08X} calc=0x{sum(b[8:]) & 0xFFFFFFFF:08X} w2=0x{ver:X} magic={b[12:16]!r}")
    p = 16
    secs = []
    entry = None
    while p < len(b):
        typ = b[p]
        if b[p + 1:p + 4] != b"YSX":
            print(f"unexpected tag at {p:#x}: {b[p:p + 4]!r}")
            break
        p += 4
        if typ == 0x01:
            addr, ln = struct.unpack_from("<II", b, p)
            p += 8
            secs.append((addr, b[p:p + ln]))
            print(f"  load 0x{addr:08X} len 0x{ln:X}")
            p += ln
        elif typ == 0x06:
            entry = struct.unpack_from("<I", b, p)[0]
            p += 4
            print(f"  entry 0x{entry:08X}")
        elif typ == 0x0D:  # AIS Function Execute: u32 (argc<<16 | func index), argc u32 args
            w = struct.unpack_from("<I", b, p)[0]
            argc = w >> 16
            args = struct.unpack_from(f"<{argc}I", b, p + 4)
            print(f"  function-execute idx={w & 0xFFFF} args={[hex(a) for a in args]}")
            p += 4 + 4 * argc
        else:
            print(f"  unknown type {typ:#x} at {p - 4:#x}")
            break
    print(f"end at {p:#x} of {len(b):#x}")
    l2 = [s for s in secs if 0x11800000 <= s[0] < 0x11840000]
    top = max(a + len(d) for a, d in l2)
    img = bytearray(top - 0x11800000)
    for a, d in l2:
        img[a - 0x11800000:a - 0x11800000 + len(d)] = d
    (out / "ifdsp_l2_11800000.bin").write_bytes(img)
    for a, d in secs:
        if not 0x11800000 <= a < 0x11840000:
            (out / f"ifdsp_sec_{a:08X}.bin").write_bytes(d)


if __name__ == "__main__":
    main()
