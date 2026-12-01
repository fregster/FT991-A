"""Search images for FFT twiddle constants sin(2*pi/N), cos(2*pi/N) as float32/float64/Q15/Q31 (LE and BE).
Usage: python3 -I find_twiddles.py FILE [FILE...]"""
import sys, struct, math
for f in sys.argv[1:]:
    d = open(f, 'rb').read()
    for k in range(6, 15):
        N = 1 << k
        s = math.sin(2 * math.pi / N)
        hits = []
        for nm, b in (('f32le', struct.pack('<f', s)), ('f32be', struct.pack('>f', s)),
                      ('f64le', struct.pack('<d', s)),
                      ('q15le', struct.pack('<h', round(s * 32767))), ('q31le', struct.pack('<i', round(s * 2147483647))),
                      ('q31le_b', struct.pack('<i', round(s * 2147483648 - 1))), ('q15be', struct.pack('>h', round(s * 32767)))):
            if nm.startswith('q15'):
                continue  # too short to be meaningful alone
            c = d.count(b)
            if c: hits.append(f'{nm}x{c}@{d.find(b):#x}')
        if hits: print(f'{f.split("/")[-1]} N={N}: ' + ' '.join(hits))
