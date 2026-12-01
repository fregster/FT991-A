"""Find RGB565 (big-endian) colour-ramp tables in the TFT image: runs of >= MIN 16-bit words
whose decoded R,G,B channels are each monotonic (or near-constant) and whose total luminance
changes steadily. Prints offset, length, first/last colours.
Usage: python -I find_palettes.py <image.bin> [start_hex end_hex] [min_len]"""
import sys
img = open(sys.argv[1], 'rb').read()
s = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0
e = int(sys.argv[3], 16) if len(sys.argv) > 3 else len(img)
MIN = int(sys.argv[4]) if len(sys.argv) > 4 else 16
def rgb(w): return ((w >> 11) & 31) * 255 // 31, ((w >> 5) & 63) * 255 // 63, (w & 31) * 255 // 31
for align in (0,):
    i = s
    while i < e - 2 * MIN:
        j = i; prev = None; dirs = [0, 0, 0]; ok = True; n = 0; distinct = set()
        while j < e - 1:
            w = int.from_bytes(img[j:j+2], 'big'); c = rgb(w)
            if prev is not None:
                for k in range(3):
                    d = c[k] - prev[k]
                    if abs(d) > 40: ok = False; break
                    sd = (d > 0) - (d < 0)
                    if sd and dirs[k] and sd != dirs[k]: ok = False; break
                    if sd: dirs[k] = sd
                if not ok: break
            distinct.add(w); prev = c; n += 1; j += 2
        if n >= MIN and len(distinct) >= MIN * 3 // 4:
            a = int.from_bytes(img[i:i+2], 'big'); b = int.from_bytes(img[j-2:j], 'big')
            print(f"file 0x{i:06x} len {n:4d}  {a:04x}{rgb(a)} -> {b:04x}{rgb(b)}")
            i = j
        else:
            i += 2
