"""Compare DNR leak (A) and step (B) tables: FT-991A stock, FT-991A custom, FTDX10 IFDSP.

Usage: python3 -I dnr_compare.py <ft991a_stock_l2.bin> <ft991a_custom_l2.bin> <ftdx10_l2.bin>
All three are flat L2 images based at 0x11800000.
Time constants assume fs = 12 kHz (inferred from 1/12000 constants; unverified).
"""

import struct
import sys

FS = 12000.0


def tab(img, addr, n=17):
    o = addr - 0x11800000
    return struct.unpack_from(f"<{n}f", img, o)


def main():
    s, c, x = (open(p, "rb").read() for p in sys.argv[1:4])
    a_s, b_s = tab(s, 0x1181E8A8), tab(s, 0x1181E8F0)
    a_c, b_c = tab(c, 0x1181E8A8), tab(c, 0x1181E8F0)
    a_x, b_x = tab(x, 0x11832538), tab(x, 0x11832580)
    print("lvl | A: 991A-stock 991A-custom FTDX10 | tau_ms(FTDX10) | B: stock custom FTDX10 | custom==FTDX10?")
    for i in range(17):
        tau = 1000.0 / (1.0 - a_x[i]) / FS
        same = (abs(a_c[i] - a_x[i]) < 1e-7) and (abs(b_c[i] - b_x[i]) < 1e-7)
        print(f"{i:3d} | {a_s[i]:.5f} {a_c[i]:.5f} {a_x[i]:.5f} | {tau:7.1f} | "
              f"{b_s[i]:.2f} {b_c[i]:.2f} {b_x[i]:.2f} | {'yes' if same else 'NO'}")


if __name__ == "__main__":
    main()
