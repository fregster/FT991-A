"""Original IC-7300 `.dat` decoder (lab tool; static, read-only on the input).

Container (format per jeskko/ic7300-homebrew notes, re-verified here):
  0x00  16-byte version text ("3wfU3.112.003.16")
  0x10  7 x LE32: size1 (fixed slot), then (stored, decoded) for DSP Program, DSP Data, FPGA
  0x2C  ARM boot loader ... 0x1002C LE32 main decoded length, 0x10030 main LZSS body
  size1 + 0x3C: three components, each = LZSS(stored bytes) + 16-byte MD5 of the stored bytes
  2-byte literal footer.
No byte obfuscation (unlike the IC-7300MK2). LZSS is the Okumura variant (see
analysis/icom7300mk2/scripts/dat_decode.py, imported here).

Usage: python3 -I dat7300_decode.py FILE.dat OUTDIR
"""

from __future__ import annotations

import hashlib
import importlib.util
import pathlib
import struct
import sys

_HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "mk2", _HERE.parent.parent / "icom7300mk2" / "scripts" / "dat_decode.py")
assert _spec and _spec.loader
mk2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mk2)


def main() -> None:
    d = pathlib.Path(sys.argv[1]).read_bytes()
    out = pathlib.Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    s = struct.unpack_from("<7I", d, 0x10)
    print("version", d[:16], "sizes", [hex(x) for x in s])
    mlen = struct.unpack_from("<I", d, 0x1002C)[0]
    app, used = mk2.lzss(d[0x10030:0x10030 + 0x200000], mlen)
    (out / "app.bin").write_bytes(app)
    print(f"main: {len(app):#x} bytes (want {mlen:#x}), consumed {used:#x}")
    off = s[0] + 0x3C
    for name, st, dl in (("dsp_program", s[1], s[2]), ("dsp_data", s[3], s[4]), ("fpga", s[5], s[6])):
        stored = d[off:off + st]
        img, used = mk2.lzss(stored, dl)
        md5_ok = hashlib.md5(stored).digest() == d[off + st:off + st + 16]  # noqa: S324 container format
        (out / f"{name}.bin").write_bytes(img)
        print(f"{name}: @{off:#x} consumed {used:#x}/{st:#x} -> {len(img):#x} (want {dl:#x}) md5 {'OK' if md5_ok else 'BAD'}")
        off += st + 16
    print("end", hex(off), "file", hex(len(d)))


if __name__ == "__main__":
    main()
