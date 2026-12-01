"""Find colour-ramp tables with 3- or 4-byte entries (RGB888 / xRGB8888 / RGBx) in the TFT image.
A ramp = >= MIN consecutive entries whose 3 colour bytes are each monotonic with small steps and
at least MIN*3/4 distinct values.  Usage: python -I find_ramps.py <image.bin> start_hex end_hex [min]"""
import sys
img = open(sys.argv[1], 'rb').read(); s = int(sys.argv[2], 16); e = int(sys.argv[3], 16)
MIN = int(sys.argv[4]) if len(sys.argv) > 4 else 16
for stride, chans in ((4, (1, 2, 3)), (4, (0, 1, 2)), (3, (0, 1, 2))):
    for phase in range(stride):
        i = s + phase
        while i < e - stride * MIN:
            j = i; prev = None; dirs = [0, 0, 0]; n = 0; seen = set()
            while j + stride <= e:
                c = tuple(img[j + k] for k in chans)
                if prev is not None:
                    bad = False
                    for k in range(3):
                        d = c[k] - prev[k]
                        if abs(d) > 24: bad = True; break
                        sd = (d > 0) - (d < 0)
                        if sd and dirs[k] and sd != dirs[k]: bad = True; break
                        if sd: dirs[k] = sd
                    if bad: break
                seen.add(c); prev = c; n += 1; j += stride
            if n >= MIN and len(seen) >= MIN * 3 // 4:
                print(f"stride {stride} ch{chans} file 0x{i:06x} n={n} {img[i:i+stride].hex()} -> {img[j-stride:j].hex()}")
                i = j
            else:
                i += stride
