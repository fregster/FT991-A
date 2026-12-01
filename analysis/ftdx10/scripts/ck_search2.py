"""Wider search for the ID-line checksum: hashes, CRC variants, masked ID field.

Usage: python3 -I ck_search2.py <in.SFL> <decoded_body.bin>
"""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crc_catalog import VARIANTS, make  # noqa: E402
from sfl2_decode import HDR, parse_id  # noqa: E402

raw = Path(sys.argv[1]).read_bytes()
dec = Path(sys.argv[2]).read_bytes()
_, _, ck = parse_id(raw)
cks = {ck, int.from_bytes(ck.to_bytes(4, "little"), "big")}
regions = {"raw": raw, "body": raw[HDR:], "dec": dec}
for fill in (b" ", b"0", b"\0", b"F"):
    regions["mask" + repr(fill)] = raw[:0x220] + fill * 8 + raw[0x228:]
regions["hdr+dec"] = raw[:HDR] + dec
regions["idline"] = raw[0x200:0x220]
for rn, d in regions.items():
    for alg in ("md5", "sha1", "sha256"):
        h = hashlib.new(alg, d).digest()
        for i in range(0, len(h) - 3):
            for e in ("big", "little"):
                if int.from_bytes(h[i:i + 4], e) in cks:
                    print("HIT", rn, alg, i, e)
    for vn, p in VARIANTS.items():
        if make(*p)(d) in cks:
            print("HIT", rn, vn)
    s = sum(d)
    for v in (s, -s, ~s):
        if v & 0xFFFFFFFF in cks:
            print("HIT sum", rn)
print("done", hex(ck))
