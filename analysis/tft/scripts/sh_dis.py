"""Disassemble a window of the TFT image as SuperH SH-2A big-endian (static only).
Usage: python -I sh_dis.py <image.bin> <vaddr_hex> [count] [base_hex=0x0C000000]"""
import sys, capstone as cs
img = open(sys.argv[1], 'rb').read()
va = int(sys.argv[2], 16); n = int(sys.argv[3]) if len(sys.argv) > 3 else 40
base = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0x0C000000
md = cs.Cs(cs.CS_ARCH_SH, cs.CS_MODE_BIG_ENDIAN | cs.CS_MODE_SH2A)
off = va - base; done = 0
while done < n and off < len(img):
    insns = list(md.disasm(img[off:off+0x400], base + off, count=n - done))
    if not insns:
        print(f"{base+off:08x}: .word 0x{img[off:off+2].hex()}"); off += 2; done += 1; continue
    for i in insns:
        extra = ''
        if i.mnemonic.startswith('mov.l') and '@(' in i.op_str and 'pc' in i.op_str:
            # PC-relative literal: disp*4 + (pc & ~3) + 4
            try:
                d = int(i.op_str.split('@(')[1].split(',')[0], 0)
                a = ((i.address & ~3) + 4 + d) - base
                extra = f"   ; =0x{int.from_bytes(img[a:a+4],'big'):08x}"
            except Exception: pass
        elif i.mnemonic.startswith('mov.w') and '@(' in i.op_str and 'pc' in i.op_str:
            try:
                d = int(i.op_str.split('@(')[1].split(',')[0], 0)
                a = (i.address + 4 + d) - base
                extra = f"   ; =0x{int.from_bytes(img[a:a+2],'big'):04x}"
            except Exception: pass
        print(f"{i.address:08x}: {i.bytes.hex():<12} {i.mnemonic} {i.op_str}{extra}")
        done += 1
    off = insns[-1].address + insns[-1].size - base
