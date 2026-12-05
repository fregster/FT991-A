"""Walk the SHARC boot stream of the IC-7300MK2 'DSP Program' (lab tool; static).

Input: the DSP Program component (dom2.bin[0:0x3FF00]) as stored, i.e. bit-reversed bytes.
Layout found empirically (analysis/icom7300mk2/NOTES.md section 3):
  0x000  256 x 48-bit boot kernel (first word carries 0xA5)
  0x600  blocks: header = 3 LE32 (tag, count, address), then payload
Tags (widths verified by header chaining): 0x1/0x2 zero-fill (no payload), 0x3 16-bit VISA code
parcels at short-word addresses, 0x4 32-bit data, 0x5 48-bit code; payloads padded to 4 bytes (48-bit payloads to 12 bytes).
Tag 0x0 is the final block.
Writes one file per block and a block list.

Usage: python3 -I sharc_ldr.py DSP_PROGRAM.bin OUTDIR
"""

from __future__ import annotations

import pathlib
import struct
import sys

RV = bytes(int(f"{b:08b}"[::-1], 2) for b in range(256))
UNIT = {0x1: 0, 0x2: 0, 0x3: 2, 0x4: 4, 0x5: 6}


def walk(r: bytes) -> list[tuple[int, int, int, int, int]]:
    off = 0x600
    blocks = []
    while off + 12 <= len(r):
        tag, count, addr = struct.unpack_from("<3I", r, off)
        if tag not in UNIT:
            blocks.append((off, tag, count, addr, -1))
            break
        w = UNIT[tag]
        blocks.append((off, tag, count, addr, w))
        size = w * count
        pad = 12 if w == 6 else 4
        off += 12 + -(-size // pad) * pad
    return blocks


def main() -> None:
    raw = pathlib.Path(sys.argv[1]).read_bytes()
    out = pathlib.Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    r = bytes(RV[b] for b in raw)
    (out / "kernel48.bin").write_bytes(r[:0x600])
    lines = []
    for off, tag, count, addr, w in walk(r):
        data = r[off + 12 : off + 12 + w * count]
        lines.append(f"{off:#08x} tag {tag:#04x} count {count:#8x} addr {addr:#09x} unit {w}")
        if w > 0 and data:
            (out / f"blk_{addr:08x}_t{tag:02x}.bin").write_bytes(data)
    (out / "blocks.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
