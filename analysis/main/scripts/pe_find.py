#!/usr/bin/env python3
"""Locate strings in YFSW024.exe and find code xrefs (push imm32 / mov imm32)."""
import sys, struct
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32

EXE = sys.argv[1]
pe = pefile.PE(EXE)
base = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()

def va_of_fileoff(off):
    for s in pe.sections:
        start = s.PointerToRawData
        end = start + s.SizeOfRawData
        if start <= off < end:
            return base + s.VirtualAddress + (off - start)
    return None

targets = [b'AH067_V????.SFL', b'[CHECK SUM]    %8.8x', b'CHECKSUM', b'[CHECK SUM]', b'%8.8x']
strvas = {}
for t in targets:
    idx = 0
    locs = []
    while True:
        i = data.find(t, idx)
        if i < 0: break
        locs.append((i, va_of_fileoff(i)))
        idx = i + 1
    strvas[t] = locs
    print(t, '->', [(hex(a),hex(b) if b else None) for a,b in locs])

# Build xref scan: look for 4-byte little-endian occurrences of each VA in the whole image
print('\n=== xrefs (immediate VA bytes found in file) ===')
for t,locs in strvas.items():
    for foff,va in locs:
        if va is None: continue
        needle = struct.pack('<I', va)
        idx=0; refs=[]
        while True:
            i=data.find(needle, idx)
            if i<0: break
            refs.append((i, va_of_fileoff(i)))
            idx=i+1
        print(t, 'va', hex(va), 'referenced at file offsets:', [(hex(a), hex(b) if b else None) for a,b in refs])
