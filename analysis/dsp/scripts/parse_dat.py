#!/usr/bin/env python3
"""Parse a Yaesu FT-991A DSP firmware container (AH067_Vxxxx.dat).

Format (derived from AH067_V0112.dat, verified on stock and patched files):

  off  size  field
  0x00 u32le total file size in bytes
  0x04 u32le checksum = sum of all bytes from offset 0x08 to EOF (unsigned 8-bit
             bytes added into a 32-bit accumulator)
  0x08 u32le entry point (DSP address; 0x11816DE0 in V01.12)
  0x0C ...   section records, repeated:
               u32le byte_count, u32le load_address, byte_count bytes of data
             terminated by a record with byte_count == 0 (4 zero bytes at EOF)

All DSP data is little-endian (TI C674x, little-endian mode).

Usage: parse_dat.py <file.dat> [out_dir]
  Without out_dir it only prints the header, sections and checksum check.
  With out_dir it also writes one .bin per section and a flat L2 image.
"""
import os
import struct
import sys


def parse(data):
    size, cksum, entry = struct.unpack_from('<III', data, 0)
    secs = []
    off = 12
    while True:
        n, addr = struct.unpack_from('<I', data, off)[0], None
        if n == 0:
            term = off
            break
        n, addr = struct.unpack_from('<II', data, off)
        secs.append((off, off + 8, n, addr))
        off += 8 + n
    return dict(size=size, cksum=cksum, entry=entry, sections=secs, terminator=term)


def checksum(data):
    return sum(data[8:]) & 0xFFFFFFFF


def main():
    path = sys.argv[1]
    data = open(path, 'rb').read()
    h = parse(data)
    calc = checksum(data)
    print(f'file            {path}')
    print(f'length          {len(data)} (header says {h["size"]}) '
          f'{"OK" if len(data) == h["size"] else "MISMATCH"}')
    print(f'checksum stored 0x{h["cksum"]:08X}  computed 0x{calc:08X}  '
          f'{"OK" if calc == h["cksum"] else "MISMATCH"}')
    print(f'entry point     0x{h["entry"]:08X}')
    print(f'terminator at   0x{h["terminator"]:X} (EOF 0x{len(data):X})')
    print('rec_off  data_off  length    load_addr   end_addr')
    for ro, do, n, a in h['sections']:
        print(f'0x{ro:05X}  0x{do:05X}   0x{n:06X}  0x{a:08X}  0x{a + n:08X}')

    if len(sys.argv) > 2:
        out = sys.argv[2]
        os.makedirs(out, exist_ok=True)
        base = 0x11800000
        flat = bytearray(0x40000)  # 256 KB C674x L2 RAM window 0x11800000-0x1183FFFF
        for ro, do, n, a in h['sections']:
            blob = data[do:do + n]
            open(os.path.join(out, f'sec_{a:08X}_{n:06X}.bin'), 'wb').write(blob)
            flat[a - base:a - base + n] = blob
        open(os.path.join(out, 'l2_flat_11800000.bin'), 'wb').write(flat)
        print(f'wrote sections + l2_flat_11800000.bin to {out}')


if __name__ == '__main__':
    main()
