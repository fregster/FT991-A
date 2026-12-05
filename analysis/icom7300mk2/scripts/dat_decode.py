"""IC-7300MK2 `.dat` container decoder (lab tool; static, read-only on the input).

Container model (derived in analysis/icom7300mk2/NOTES.md section 1):
  0x00  "DU3\\0" + version text (literal)
  0x20  six LE32 header fields (literal)
  0x38  domain 1 (main CPU), stored length = hdr[0x20]
  ...   256-byte field (signature or digest, not decoded)
  +     domain 2, stored length = hdr[0x30]
  ...   two 256-byte fields + 2-byte literal footer

Byte transform per domain (an autokey with plaintext feedback):
  plain[n] = stored[n] ^ ((prev_plain + n + 0x1E) & 255), n = index within the domain,
  so each domain's counter starts at 0x1E. The initial prev_plain is the per-domain IV.
Payload: Okumura LZSS (4096 ring, zero-filled, cursor 0xFEE, LSB-first flags,
1 = literal, 0 = (lo, hi) match: index lo | (hi & 0xF0) << 4, length (hi & 15) + 3).

Initial feedback values for 7300MK2_102.dat: IV1 = 0x81, IV2 = 0x49. They were recovered by
running the transform backwards from LZSS padding runs (autokey_search.py, autokey_back.py) and are
confirmed by exact LZSS consumption of each stored length and exact output sizes (header 0x24/0x34).

Usage: python3 -I dat_decode.py FILE.dat OUTDIR [--iv1 HEX] [--iv2 HEX]
"""

from __future__ import annotations

import hashlib
import pathlib
import struct
import sys

CTR0 = 0x1E


def autokey(buf: bytes, iv: int) -> bytes:
    prev = iv
    out = bytearray(len(buf))
    for n, s in enumerate(buf):
        v = s ^ ((prev + n + CTR0) & 255)
        out[n] = v
        prev = v
    return bytes(out)


def lzss(src: bytes, limit: int | None = None) -> tuple[bytes, int]:
    """Decode until input is exhausted (or `limit` output bytes). Returns (out, consumed)."""
    ring = bytearray(4096)
    r = 0xFEE
    out = bytearray()
    pos = 0
    flags = 0
    n = len(src)
    while pos < n and (limit is None or len(out) < limit):
        flags >>= 1
        if not flags & 0x100:
            flags = src[pos] | 0xFF00
            pos += 1
            if pos >= n:
                break
        if flags & 1:
            b = src[pos]
            pos += 1
            out.append(b)
            ring[r] = b
            r = (r + 1) & 0xFFF
        else:
            if pos + 1 >= n:
                break
            lo, hi = src[pos], src[pos + 1]
            pos += 2
            idx = lo | ((hi & 0xF0) << 4)
            for k in range((hi & 15) + 3):
                b = ring[(idx + k) & 0xFFF]
                out.append(b)
                ring[r] = b
                r = (r + 1) & 0xFFF
    return bytes(out), pos


def main() -> None:
    path, outdir = sys.argv[1], pathlib.Path(sys.argv[2])
    args = sys.argv[3:]
    iv1 = int(args[args.index("--iv1") + 1], 16) if "--iv1" in args else 0x81
    iv2 = int(args[args.index("--iv2") + 1], 16) if "--iv2" in args else 0x49
    d = pathlib.Path(path).read_bytes()
    outdir.mkdir(parents=True, exist_ok=True)
    hdr = struct.unpack_from("<6I", d, 0x20)
    print("magic", d[:4], "version", d[4:0x20].split(b"\0")[0])
    print("hdr", [hex(x) for x in hdr])
    s1, e1 = 0x38, 0x38 + hdr[0]
    s2 = e1 + 0x100
    e2 = s2 + hdr[4]
    print(f"domain1 [{s1:#x},{e1:#x})  field [{e1:#x},{s2:#x})  domain2 [{s2:#x},{e2:#x})"
          f"  tail {len(d) - e2:#x} bytes")
    doms = [("main", s1, e1, iv1, hdr[1]), ("dom2", s2, e2, iv2, hdr[5])]
    for name, s, e, iv, want in doms:
        p = autokey(d[s:e], iv)
        img, used = lzss(p)
        ok = used == len(p) and len(img) == want
        (outdir / f"{name}.lz").write_bytes(p)
        (outdir / f"{name}.bin").write_bytes(img)
        print(f"{name}: iv {iv:#04x} consumed {used:#x}/{len(p):#x} -> {len(img):#x}"
              f" (header says {want:#x}) {'EXACT' if ok else 'MISMATCH'},"
              f" sha256 {hashlib.sha256(img).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
