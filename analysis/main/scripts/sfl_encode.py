#!/usr/bin/env python3
"""
Reverse of sfl_decode: turn Motorola S-record text lines back into .SFL lines.

Inverse of YFSW024.exe decoder @0x48492c:
    encoded_char = srec_char + K[k]   (mod 256)
with the same 43-entry rolling key K and continuous index k (0..42, wraps).
The first S-record (an S0 "HEW mot" header) is emitted as a "VS" line:
    "VS" + encode(S0_record_text[2:])   with k starting at 0.

Also recomputes the ';'-header "CHECK SUM" = 32-bit byte sum over 0x00000-0x5FFFF
of the decoded image, so a rebuilt image can carry a correct header.
"""
import sys
from sfl_decode import KEY, parse_srecords, checksum_sum32

def encode_srec_lines(srec_lines):
    """srec_lines: list of ascii S-record strings (as sfl_decode.decode_lines emits).
    Returns list of .SFL data-line byte strings."""
    k = 0
    out = []
    first = True
    for rec in srec_lines:
        t = rec.decode('ascii') if isinstance(rec, (bytes, bytearray)) else rec
        if first:
            # must be the S0 header -> becomes "VS"+encoded(payload after "S0")
            assert t[:2] == 'S0', 'first record must be S0, got %r' % t
            payload = t[2:]
            enc = bytearray(b'VS')
            for ch in payload:
                enc.append((ord(ch) + KEY[k]) & 0xFF)
                k = k + 1 if k < 42 else 0
            out.append(bytes(enc))
            first = False
        else:
            enc = bytearray()
            for ch in t:
                enc.append((ord(ch) + KEY[k]) & 0xFF)
                k = k + 1 if k < 42 else 0
            out.append(bytes(enc))
    return out

if __name__ == '__main__':
    # Round-trip self-test: decode a .SFL, re-encode, compare to original data lines.
    from sfl_decode import decode_lines
    path = sys.argv[1]
    sfl = open(path, 'rb').read()
    orig_data_lines = [l for l in sfl.split(b'\r\n') if l and not l.startswith(b';')]
    srecs = decode_lines(sfl)
    re_enc = encode_srec_lines(srecs)
    ok = (re_enc == orig_data_lines)
    print('round-trip encode == original data lines:', ok)
    if not ok:
        for i,(a,b) in enumerate(zip(re_enc, orig_data_lines)):
            if a != b:
                print('  first mismatch at line', i); print('   got ', a); print('   want', b); break
    img, _ = parse_srecords(srecs)
    print('rebuilt header CHECK SUM = %08X (00000-5FFFF)' % checksum_sum32(img, 0, 0x5FFFF))
