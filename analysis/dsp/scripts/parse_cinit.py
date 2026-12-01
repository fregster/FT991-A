#!/usr/bin/env python3
"""Parse the TI C6000 COFF-ABI style .cinit section found at 0x118172E0.

Record format: u32 byte_count, u32 dest_addr, byte_count bytes, padded to 8.
A zero byte_count terminates the table.

Usage: parse_cinit.py <sec_118172E0_*.bin> [lookup_addr_hex ...]
Prints each record; for lookup addresses prints the 32-bit word (and float)
that the C runtime would place there at startup.
"""
import struct
import sys


def records(d):
    o = 0
    while o + 8 <= len(d):
        n, a = struct.unpack_from('<II', d, o)
        if n == 0:
            break
        yield o, n, a, d[o + 8:o + 8 + n]
        o += 8 + n
        o = (o + 7) & ~7


def main():
    d = open(sys.argv[1], 'rb').read()
    recs = list(records(d))
    for o, n, a, blob in recs:
        print(f'rec@+0x{o:04X}  dest 0x{a:08X}  len 0x{n:X}')
    for s in sys.argv[2:]:
        t = int(s, 16)
        for o, n, a, blob in recs:
            if a <= t < a + n and t + 4 <= a + n:
                w = struct.unpack_from('<I', blob, t - a)[0]
                f = struct.unpack('<f', struct.pack('<I', w))[0]
                print(f'0x{t:08X} = 0x{w:08X} ({f:.9g})  [record dest 0x{a:08X}]')
                break
        else:
            print(f'0x{t:08X} not initialised by .cinit (zeroed .bss or set by code)')


if __name__ == '__main__':
    main()
