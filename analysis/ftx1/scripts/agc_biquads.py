"""Find plausible biquad sections (b0,b1,b2,a1,a2 float32 LE; denominator 1 + a1 z^-1 + a2 z^-2) in a range
of the FTX-1 HiFi4 image and report pole frequency / type at a few candidate sample rates. Exploratory.
Usage: python3 -I agc_biquads.py IMAGE BASE_HEX START_HEX END_HEX"""
import sys, struct, cmath, math
d = open(sys.argv[1], 'rb').read(); base = int(sys.argv[2], 16)
s, e = int(sys.argv[3], 16), int(sys.argv[4], 16)
w = struct.unpack_from('<%df' % ((e - s) // 4), d, s - base)
def resp(b, a, f, fs):
    z = cmath.exp(-1j * 2 * math.pi * f / fs)
    return abs((b[0] + b[1] * z + b[2] * z * z) / (1 + a[0] * z + a[1] * z * z))
i = 0
while i < len(w) - 4:
    b0, b1, b2, a1, a2 = w[i:i + 5]
    ok = all(math.isfinite(x) for x in (b0, b1, b2, a1, a2)) and 0 < a2 < 1 and abs(a1) < 2 and a1 * a1 < 4 * a2 + 4 \
        and abs(b0) > 1e-7 and (abs(b0 - b2) < 1e-6 * max(1, abs(b0)) or abs(b0 + b2) < 1e-6 * max(1, abs(b0)))
    if ok:
        r = math.sqrt(a2); th = math.acos(max(-1, min(1, -a1 / (2 * r))))
        kind = 'sym' if abs(b0 - b2) < 1e-6 * max(1, abs(b0)) else 'antisym(BP)'
        dc = resp((b0, b1, b2), (a1, a2), 0.1, 1)
        nyq = resp((b0, b1, b2), (a1, a2), 0.5, 1)
        # zero location for symmetric numerator
        zf = None
        if kind == 'sym' and b0 != 0 and abs(b1 / (2 * b0)) <= 1: zf = math.acos(-b1 / (2 * b0)) / (2 * math.pi)
        bw = (1 - r) / math.pi  # approx -3 dB bandwidth (fraction of fs)
        print(f'{s+4*i:08X} b=({b0:+.6g},{b1:+.6g},{b2:+.6g}) a=({a1:+.6g},{a2:+.6g}) {kind:11s} pole f/fs={th/(2*math.pi):.5f} '
              f'zero f/fs={zf if zf is None else round(zf,5)} bw/fs~{bw:.5f} |H(0)|={dc:.3g} |H(nyq)|={nyq:.3g} '
              f'@12k pole={th/(2*math.pi)*12000:.0f}Hz @24k={th/(2*math.pi)*24000:.0f}Hz')
        i += 5
    else:
        i += 1
