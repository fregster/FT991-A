"""Hex-decode two Yaesu SDR (.SFL body) files and compare their Xilinx 7-series bitstreams.

Prints prefix, pad length, sync offset, the type-1/type-2 packet header sequence up to the
FDRI payload, FDRI word counts, configuration register writes after the payload, and a
coarse frame-data similarity (identical 4 KB blocks, byte-equality ratio).

Usage: python3 -I sdr_compare.py <sdr_a.body.bin> <sdr_b.body.bin> [out_a.bin out_b.bin]
"""

import struct
import sys

REG = {0: "CRC", 1: "FAR", 2: "FDRI", 3: "FDRO", 4: "CMD", 5: "CTL0", 6: "MASK", 7: "STAT",
       8: "LOUT", 9: "COR0", 10: "MFWR", 11: "CBC", 12: "IDCODE", 13: "AXSS", 14: "COR1",
       16: "WBSTAR", 17: "TIMER", 19: "RBCRC_SW", 22: "BOOTSTS", 24: "CTL1", 31: "BSPI"}


def load(path):
    txt = open(path, "rb").read().strip()
    return bytes.fromhex(txt.decode("ascii"))


def packets(b, start):
    """Yield (offset, reg, op, words) for 7-series packets from the sync word on."""
    i = start
    last = None
    while i + 4 <= len(b):
        w = struct.unpack(">I", b[i:i + 4])[0]
        typ = w >> 29
        if typ == 1:
            op = (w >> 27) & 3
            reg = (w >> 13) & 0x3FFF
            n = w & 0x7FF
            last = reg
            yield i, reg, op, list(struct.unpack(">%dI" % n, b[i + 4:i + 4 + 4 * n]))
            i += 4 + 4 * n
        elif typ == 2:
            n = w & 0x7FFFFFF
            yield i, last, -2, n
            i += 4 + 4 * n
        else:
            i += 4


def describe(path):
    b = load(path)
    sync = b.find(b"\xaa\x99\x55\x66")
    pad = len(b[4:sync]) - len(b[4:sync].lstrip(b"\xff"))
    print(f"== {path}: {len(b)} bytes, prefix {b[:4].hex()}, 0xFF pad {pad}, sync @0x{sync:X}")
    fdri = None
    rows = []
    for off, reg, op, data in packets(b, sync + 4):
        name = REG.get(reg, f"r{reg}")
        if op == -2:
            rows.append(f"  0x{off:06X} type2 {name} words={data}")
            if name == "FDRI":
                fdri = (off + 4, data)
        elif op == 2 and data:
            rows.append(f"  0x{off:06X} W {name} = " + " ".join(f"{x:08X}" for x in data[:4]))
    for r in rows:
        print(r)
    return b, fdri


def main():
    a, fa = describe(sys.argv[1])
    b, fb = describe(sys.argv[2])
    if len(sys.argv) > 4:
        open(sys.argv[3], "wb").write(a)
        open(sys.argv[4], "wb").write(b)
    if fa and fb:
        da = a[fa[0]:fa[0] + 4 * fa[1]]
        db = b[fb[0]:fb[0] + 4 * fb[1]]
        n = min(len(da), len(db))
        eq = sum(1 for x, y in zip(da[:n], db[:n]) if x == y)
        blk = 4096
        same = sum(1 for k in range(0, n, blk) if da[k:k + blk] == db[k:k + blk])
        zero_a = sum(1 for k in range(0, len(da), blk) if da[k:k + blk].count(0) == len(da[k:k + blk]))
        zero_b = sum(1 for k in range(0, len(db), blk) if db[k:k + blk].count(0) == len(db[k:k + blk]))
        print(f"FDRI bytes a={len(da)} b={len(db)}; byte-equal {eq}/{n} = {eq / n:.4f}; "
              f"identical 4K blocks {same}/{(n + blk - 1) // blk}; all-zero 4K blocks a={zero_a} b={zero_b}")
        nz_a = sum(1 for x in da if x)
        nz_b = sum(1 for x in db if x)
        print(f"non-zero bytes a={nz_a} b={nz_b}")


if __name__ == "__main__":
    main()
