#!/usr/bin/env python3
"""Dump the DNR leakage (bank A @0x1181E8A8) and step-size (bank B @0x1181E8F0)
tables, indexed exactly as the DSP code does (index = DNR level, 0 = OFF,
clamped to 0..15; index 16 exists in the table but is unreachable).
Also derives: leakage time constant 1/(1-A) in samples and the effective
LMS step mu*beta, where mu = 4.0 (.cinit @0x11835F9C) and beta = 0.2*B
(steady state) or B (first 24000 samples after DNR on, levels >= 8 only).

Usage: dnr_tables.py <stock_l2_flat.bin> <custom_l2_flat.bin>
"""
import struct, sys
BASE = 0x11800000
A0, B0 = 0x1181E8A8, 0x1181E8F0

def tab(img, a):
    return [struct.unpack_from('<f', img, a - BASE + 4 * i)[0] for i in range(17)]

s = open(sys.argv[1], 'rb').read(); c = open(sys.argv[2], 'rb').read()
sa, sb, ca, cb = tab(s, A0), tab(s, B0), tab(c, A0), tab(c, B0)
print('lvl  A_addr    A_stock    A_custom   tau_stock tau_custom | B_addr    B_stock  B_custom  mu*beta_stock mu*beta_custom  boost')
for i in range(17):
    note = ' (OFF: LMS runs, output bypassed)' if i == 0 else (' (unreachable: level clamped to 15)' if i == 16 else '')
    ts, tc = 1 / (1 - sa[i]), 1 / (1 - ca[i])
    ch = '*' if (sa[i] != ca[i] or sb[i] != cb[i]) else ' '
    print(f'{i:2d}{ch} {A0+4*i:08X}  {sa[i]:.6f}  {ca[i]:.6f}  {ts:8.0f}  {tc:8.0f}   | {B0+4*i:08X}  {sb[i]:.4f}   {cb[i]:.4f}   {4*0.2*sb[i]:8.4f}      {4*0.2*cb[i]:8.4f}     {"yes" if 8 <= i <= 15 else "no"}{note}')
