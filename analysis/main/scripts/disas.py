#!/usr/bin/env python3
"""Disassemble a VA range of YFSW024.exe (32-bit)."""
import sys
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32

EXE = sys.argv[1]
va_start = int(sys.argv[2], 0)
length = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x100

pe = pefile.PE(EXE)
base = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()

def fileoff_of_va(va):
    rva = va - base
    for s in pe.sections:
        if s.VirtualAddress <= rva < s.VirtualAddress + max(s.Misc_VirtualSize, s.SizeOfRawData):
            return s.PointerToRawData + (rva - s.VirtualAddress)
    return None

foff = fileoff_of_va(va_start)
code = data[foff:foff+length]
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = False
for insn in md.disasm(code, va_start):
    print("0x%06x: %-24s %s %s" % (insn.address, insn.bytes.hex(), insn.mnemonic, insn.op_str))
