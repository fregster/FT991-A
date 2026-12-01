#!/usr/bin/env python3
"""
Decode a Yaesu .SFL (FT-991A MAIN) into a flat binary image.

Encoding recovered by static analysis of YFSW024.exe (function @0x48492c):
  * Each data line is a Motorola S-record whose characters have been shifted:
        encoded_char = srec_char + K[k]   (so srec_char = encoded_char - K[k])
    where K is a 43-entry permutation table (VA 0x48cb38) and k is a running
    index 0..42 that advances one step per *output* character across the whole
    file (wraps after index 42). It is NOT reset per line.
  * The first data record begins with "VS" (version). The decoder drops the
    leading "VS" and emits an "S0" record instead; decoding of the shifted
    payload starts at the 3rd character. The rolling index k starts at 0 at the
    first decoded character (the skipped "VS" does not advance k).
  * Decoded S-records are parsed (S0/S1/S2/S3 data, S7/S8/S9 term) into a
    0x80000-byte image initialised to 0xFF.
"""
import sys

KEY = [30,39,27,18,17,22,25,23,36,37,41,28,13,11,6,4,3,1,2,5,7,12,14,15,24,29,
       32,34,42,43,8,9,10,16,19,20,21,26,31,33,40,35,38]
assert len(KEY) == 43 and sorted(KEY) == list(range(1,44))

IMG_SIZE = 0x80000

def decode_lines(sfl_bytes):
    """Return (srec_text_lines, raw_data_lines). Applies the char transform."""
    lines = sfl_bytes.split(b'\r\n')
    k = 0
    out = []
    started = False
    for ln in lines:
        if ln.startswith(b';') or ln == b'':
            continue
        s = ln
        if not started and s[:2] == b'VS':
            # VS version line -> emit "S0" + decode(payload from index 2)
            res = bytearray(b'S0')
            for i in range(2, len(s)):
                res.append((s[i] - KEY[k]) & 0xFF)
                k = k + 1 if k < 42 else 0
            out.append(bytes(res))
            started = True
        else:
            started = True
            res = bytearray()
            for i in range(len(s)):
                res.append((s[i] - KEY[k]) & 0xFF)
                k = k + 1 if k < 42 else 0
            out.append(bytes(res))
    return out

def parse_srecords(srec_lines):
    img = bytearray(b'\xff' * IMG_SIZE)
    touched = []  # (addr, len)
    for rec in srec_lines:
        try:
            t = rec.decode('ascii')
        except UnicodeDecodeError:
            raise ValueError('non-ascii in decoded record: %r' % rec)
        if not t or t[0] != 'S':
            raise ValueError('bad srecord (no S): %r' % rec)
        typ = t[1]
        count = int(t[2:4], 16)
        body = t[4:4 + count * 2]
        allb = bytes.fromhex(t[2:4 + count * 2])
        # checksum validation
        cks = allb[-1]
        s = (sum(allb[:-1])) & 0xFF
        if (s ^ 0xFF) != cks:
            raise ValueError('srec checksum fail: %r sum=%02x cks=%02x' % (rec, s, cks))
        if typ in '123':
            alen = {'1':2,'2':3,'3':4}[typ]
            addr = int(t[4:4+alen*2], 16)
            data = bytes.fromhex(t[4+alen*2:4+count*2-2])
            img[addr:addr+len(data)] = data
            touched.append((addr, len(data)))
        # S0 header, S7/8/9 term -> ignore for image
    return img, touched

def checksum_sum32(img, lo, hi):
    """32-bit sum of bytes over [lo, hi] inclusive."""
    return sum(img[lo:hi+1]) & 0xFFFFFFFF

if __name__ == '__main__':
    path = sys.argv[1]
    outbin = sys.argv[2] if len(sys.argv) > 2 else None
    sfl = open(path, 'rb').read()
    srecs = decode_lines(sfl)
    img, touched = parse_srecords(srecs)
    addrs = sorted(a for a,_ in touched)
    mn = min(a for a,_ in touched); mx = max(a+l for a,l in touched)
    print('records:', len(srecs), 'data span: 0x%05x .. 0x%05x' % (mn, mx))
    print('first 3 decoded records:')
    for r in srecs[:3]:
        print('   ', r.decode('ascii', 'replace'))
    cs = checksum_sum32(img, 0x00000, 0x5FFFF)
    print('CHECK SUM over 0x00000-0x5FFFF (32-bit byte sum) = %08X' % cs)
    full = checksum_sum32(img, 0x00000, 0x7FFFF)
    print('sum over full 0x00000-0x7FFFF                     = %08X' % full)
    if outbin:
        open(outbin, 'wb').write(img)
        print('wrote', outbin, len(img), 'bytes')
