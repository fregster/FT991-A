"""Dump float32 LE values from an image. Usage: python3 -I dump_f32.py FILE BASE_HEX ADDR_HEX COUNT [cols]"""
import sys, struct
d = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16); a = int(sys.argv[3], 16); n = int(sys.argv[4])
cols = int(sys.argv[5]) if len(sys.argv) > 5 else 8
v = struct.unpack_from('<%df' % n, d, a - base)
for i in range(0, n, cols):
    print(f'{a+4*i:08X}: ' + ' '.join(f'{x:+.7g}' for x in v[i:i+cols]))
