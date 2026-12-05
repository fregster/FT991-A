"""Parse a TI AIS boot script (IC-7300 'DSP Program') into a flat L2 image (lab tool; static).

AIS opcodes handled (TI SPRAB04): 0x41504954 magic; 0x58535963 sequential read enable;
0x5853590D function execute (idx | nargs << 16, then nargs words); 0x58535901 section load
(addr, size, data padded to 4); 0x58535907 section fill (addr, size, type, pattern);
0x58535903/04 CRC enable/disable; 0x58535902 request CRC (crc, seek); 0x58535906 jump & close.

Writes BASE-relative image (gaps zero), a section list and the entry point.
Usage: python3 -I ais2img.py DSP_PROGRAM.bin OUT_IMAGE.bin [BASE_HEX=11800000]
"""

from __future__ import annotations

import pathlib
import struct
import sys


def parse(b: bytes) -> tuple[list[tuple[int, bytes]], int, list[str]]:
    pos = 0

    def w() -> int:
        nonlocal pos
        v = struct.unpack_from("<I", b, pos)[0]
        pos += 4
        return v

    assert w() == 0x41504954, "not AIS"
    secs: list[tuple[int, bytes]] = []
    log: list[str] = []
    entry = -1
    while pos + 4 <= len(b):
        op = w()
        if op == 0x58535963:
            log.append("seq-read-enable")
        elif op == 0x5853590D:
            a = w()
            args = [w() for _ in range(a >> 16)]
            log.append(f"function-exec idx {a & 0xFFFF} args {[hex(x) for x in args]}")
        elif op == 0x58535901:
            addr, size = w(), w()
            secs.append((addr, b[pos:pos + size]))
            log.append(f"section-load {addr:#010x} size {size:#x}")
            pos += (size + 3) & ~3
        elif op == 0x58535907:
            addr, size, typ, pat = w(), w(), w(), w()
            secs.append((addr, struct.pack("<I", pat) * (size // 4)))
            log.append(f"section-fill {addr:#010x} size {size:#x} type {typ} pattern {pat:#x}")
        elif op in (0x58535903, 0x58535904):
            log.append("crc-enable" if op == 0x58535903 else "crc-disable")
        elif op == 0x58535902:
            crc, seek = w(), w()
            log.append(f"request-crc {crc:#x} seek {seek}")
        elif op == 0x58535906:
            entry = w()
            log.append(f"jump-and-close {entry:#010x}")
            break
        else:
            log.append(f"unknown opcode {op:#x} at {pos - 4:#x}; stop")
            break
    return secs, entry, log


def main() -> None:
    b = pathlib.Path(sys.argv[1]).read_bytes()
    base = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x11800000
    secs, entry, log = parse(b)
    print("\n".join(log))
    end = max(a + len(d) for a, d in secs if a >= base)
    img = bytearray(end - base)
    for a, d in secs:
        if a >= base:
            img[a - base:a - base + len(d)] = d
    pathlib.Path(sys.argv[2]).write_bytes(img)
    print(f"image {base:#x}..{end:#x}, entry {entry:#x}")


if __name__ == "__main__":
    main()
