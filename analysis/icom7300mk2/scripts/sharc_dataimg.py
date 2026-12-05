"""Assemble SHARC 32-bit data blocks (tags 0x1 zero, 0x4 init in 0xB2000.. space) into one image.
Byte offset = (word_addr - BASE) * 4. Usage: python3 -I sharc_dataimg.py BLOCKDIR OUT.bin"""
import pathlib, sys
BASE = 0xB2000
d = pathlib.Path(sys.argv[1]); img = bytearray()
for line in (d / 'blocks.txt').read_text().splitlines():
    f = line.split(); tag, cnt, addr = int(f[2], 16), int(f[4], 16), int(f[6], 16)
    if tag not in (1, 4) or not (BASE <= addr < 0x100000):
        continue
    end = (addr - BASE + cnt) * 4
    if len(img) < end: img.extend(bytes(end - len(img)))
    if tag == 4:
        img[(addr - BASE) * 4:end] = (d / f'blk_{addr:08x}_t04.bin').read_bytes()
pathlib.Path(sys.argv[2]).write_bytes(img); print(len(img), hex(len(img)))
