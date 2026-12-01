"""Wrap a raw binary in a minimal ELF32 (one executable PROGBITS section) for llvm-objdump.
Usage: python3 -I mkelf.py IN.bin OUT.elf LOADADDR_HEX [machine: arm|rx|c6x]"""
import sys, struct
data = open(sys.argv[1], 'rb').read()
addr = int(sys.argv[3], 16)
mach = {'arm': 40, 'rx': 173, 'c6x': 140, 'xtensa': 94}[sys.argv[4] if len(sys.argv) > 4 else 'arm']
shstr = b'\0.text\0.shstrtab\0'
ehsz, shsz = 52, 40
data_off = ehsz
shstr_off = data_off + len(data)
sh_off = (shstr_off + len(shstr) + 3) & ~3
eh = struct.pack('<16sHHIIIIIHHHHHH', b'\x7fELF\x01\x01\x01' + b'\0' * 9, 2, mach, 1, addr, 0, sh_off,
                 0x05000000 if mach == 40 else 0, ehsz, 0, 0, shsz, 3, 2)
sh0 = b'\0' * shsz
sh1 = struct.pack('<10I', 1, 1, 6, addr, data_off, len(data), 0, 0, 4, 0)
sh2 = struct.pack('<10I', 7, 3, 0, 0, shstr_off, len(shstr), 0, 0, 1, 0)
out = eh + data + shstr
out += b'\0' * (sh_off - len(out)) + sh0 + sh1 + sh2
open(sys.argv[2], 'wb').write(out)
