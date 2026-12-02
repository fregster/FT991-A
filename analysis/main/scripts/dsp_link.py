#!/usr/bin/env python3
"""MAIN->DSP parameter link of the FT-991A (MAIN V02-07, DSP V01-12): byte-level checks.

Static analysis only. Reads the decoded MAIN image (``ft991a extract``) and, optionally,
the flat DSP L2 image (``analysis/dsp/scripts/parse_dat.py``). Prints the evidence used in
``analysis/main/dsp_link.md`` and the table of parameter IDs that MAIN sends.

Usage: python3 -I dsp_link.py MAIN.bin [DSP_L2_11800000.bin]
"""

import struct
import sys

PARAM_BASE = 0x1183200C  # DSP halfword array: field(id) = PARAM_BASE + 2 * id
ENQUEUE = 0x5786  # MAIN: enqueue (id=r0l, value=r1) into the 100-entry DSP ring

# (address, expected bytes, meaning) in the MAIN image
MAIN_CHECKS = [
    (0x58AE, "f8006aa800ffff62", "SCI2 SCR <- 0 (stop)"),
    (0x58B6, "f8006aa800ffff60", "SCI2 SMR <- 0x00 (async, 8N1, clock P/1)"),
    (0x58BE, "f8116aa800ffff61", "SCI2 BRR <- 0x11 (38400 baud at 22.1184 MHz)"),
    (0x58E2, "f8f26aa800ffff66", "SCI2 SCMR <- 0xF2 (plain UART, LSB first)"),
    (0x56C4, "6aa000ffff63", "query/one-byte path: TDR <- id"),
    (0x56EC, "6a3800ffff627070", "normal path: SCR.TIE <- 1 (TXI sends 3 bytes)"),
    (0x6998, "78106a2800ff2d69", "TXI ISR: byte from message buffer 0xFF2D69"),
    (0x5E28, "6a3000ff20707340", "DNR sender: test NR on (bit 4 of 0xFF2070)"),
    (0x5E38, "e90f", "DNR sender: level = low nibble"),
    (0x5E4A, "f845", "DNR sender: id 0x45"),
    (0x5E4E, "5e005786", "DNR sender: jsr enqueue"),
    (0x23A98, "6a2800ff2070", "CAT RL: read 0xFF2070"),
    (0x23AA2, "6aa800ff2070", "CAT RL: write 0xFF2070"),
    (0x148F6, "7a0100ff2070", "MULTI knob item 0x10: er1 <- 0xFF2070"),
    (0x1425C, "000148e8", "MULTI knob switch table entry 0x10 -> 0x148E8"),
    (0x27C2C, "5e005e1c", "apply routine calls the DNR sender"),
]

# (address, expected little-endian word, meaning) in the DSP L2 image (base 0x11800000)
DSP_CHECKS = [
    (0x1180EB2C, 0x05900428, "mvk 8200,a11 (0x2008: parser state block)"),
    (0x1180EB34, 0x0588C1E8, "mvkh 0x11830000,a11"),
    (0x1180EBC8, 0x00003A40, "addah a0,a1,a0 (4 + 2*id)"),
    (0x1180EBD4, 0x00100255, "sth a0,*+a4(0) (store (hi<<8)|lo)"),
    (0x118110B4, 0x0090062A, "mvk 8204,b1 (0x200C: param array base)"),
]


def check_main(img: bytes) -> bool:
    ok = True
    for addr, hexbytes, what in MAIN_CHECKS:
        want = bytes.fromhex(hexbytes)
        got = img[addr : addr + len(want)]
        flag = "ok " if got == want else "BAD"
        ok &= got == want
        print(f"{flag} MAIN {addr:#07x} {got.hex():<18} {what}")
    return ok


def check_dsp(l2: bytes) -> bool:
    ok = True
    for addr, word, what in DSP_CHECKS:
        off = addr - 0x11800000
        (got,) = struct.unpack_from("<I", l2, off)
        flag = "ok " if got == word else "BAD"
        ok &= got == word
        print(f"{flag} DSP  {addr:#010x} {got:08x} {what}")
    return ok


def sender_ids(img: bytes) -> list[tuple[int, int]]:
    """Return (call site, id) for every `jsr @ENQUEUE:24` with a preceding `mov.b #id,r0l`."""
    pat = b"\x5e" + ENQUEUE.to_bytes(3, "big")
    out = []
    pos = img.find(pat)
    while pos >= 0:
        ident = -1
        for back in range(2, 40, 2):
            if img[pos - back] == 0xF8:  # mov.b #imm,r0l
                ident = img[pos - back + 1]
                break
        out.append((pos, ident))
        pos = img.find(pat, pos + 2)
    return out


def main() -> int:
    img = open(sys.argv[1], "rb").read()
    ok = check_main(img)
    if len(sys.argv) > 2:
        ok &= check_dsp(open(sys.argv[2], "rb").read())
    print("\nid    DSP field    call sites")
    by_id: dict[int, list[int]] = {}
    for site, ident in sender_ids(img):
        by_id.setdefault(ident, []).append(site)
    for ident in sorted(by_id):
        field = f"{PARAM_BASE + 2 * ident:#010x}" if 0 <= ident < 0x80 else "(query)   "
        sites = " ".join(f"{s:#x}" for s in by_id[ident])
        print(f"{ident:#04x}  {field}  {sites}")
    print("\nall checks passed" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
