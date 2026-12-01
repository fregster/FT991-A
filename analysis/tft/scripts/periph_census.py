"""Census of aligned big-endian 32-bit words in the TFT image that fall in SH-2A on-chip I/O
space (0xFFFC0000-0xFFFFFFFF) or on-chip RAM (0xFFF00000-0xFFFBFFFF), grouped by 2 KiB block.
Literal pools hold peripheral base addresses, so this identifies the peripherals in use.
Usage: python -I periph_census.py <image.bin>"""
import sys, collections
img = open(sys.argv[1], 'rb').read()
io = collections.Counter(); ram = collections.Counter(); exact = collections.Counter()
for o in range(0, len(img) - 3, 4):
    v = int.from_bytes(img[o:o+4], 'big')
    if v >= 0xFFFC0000: io[v & ~0x7FF] += 1; exact[v] += 1
    elif 0xFFF00000 <= v < 0xFFFC0000: ram[v & ~0xFFFF] += 1
print("I/O blocks (2 KiB):")
for k, n in sorted(io.items()): print(f"  {k:08x} {n}")
print("RAM 64 KiB blocks:")
for k, n in sorted(ram.items()): print(f"  {k:08x} {n}")
print("Top exact I/O words:")
for k, n in exact.most_common(60): print(f"  {k:08x} {n}")
