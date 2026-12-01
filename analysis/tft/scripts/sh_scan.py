"""Linear-sweep SH-2A disassembly of the TFT image + literal/peripheral reference census.
Writes <outdir>/tft_full.dis and <outdir>/tft_literal_refs.json (git-ignored dumps).
Usage: python -I sh_scan.py <image.bin> <outdir> [start_hex] [end_hex]"""
import sys, collections, json, re, capstone as cs
img = open(sys.argv[1], 'rb').read(); out = sys.argv[2]
BASE = 0x0C000000
start = int(sys.argv[3], 16) - BASE if len(sys.argv) > 3 else 0
end = int(sys.argv[4], 16) - BASE if len(sys.argv) > 4 else len(img)
md = cs.Cs(cs.CS_ARCH_SH, cs.CS_MODE_BIG_ENDIAN | cs.CS_MODE_SH2A)
lit = collections.Counter(); refs = collections.defaultdict(list)
def word(a, n): return int.from_bytes(img[a - BASE:a - BASE + n], 'big') if 0 <= a - BASE <= len(img) - n else None
with open(f"{out}/tft_full.dis", "w") as f:
    off = start
    while off < end:
        w = int.from_bytes(img[off:off + 2], 'big')
        if (w & 0xF00F) == 0x3001:   # SH-2A 32-bit bit-op/movu/mov.x disp12 forms: capstone 5.0.x segfaults on some
            f.write(f"{BASE+off:08x}: {img[off:off+4].hex():<10} sh2a.32bit (0011nnnnmmmm0001 form)\n"); off += 4; continue
        ins = next(md.disasm(img[off:off + 4], BASE + off, count=1), None)
        if ins is None:
            f.write(f"{BASE+off:08x}: {img[off:off+2].hex():<10} .word\n"); off += 2; continue
        val = None
        m = re.match(r'^(0x[0-9a-f]+),', ins.op_str)
        if ins.mnemonic == 'mov.l' and m: val = word(int(m.group(1), 16), 4)
        elif ins.mnemonic == 'mov.w' and m:
            v = word(int(m.group(1), 16), 2); val = None if v is None else (v | 0xFFFF0000 if v & 0x8000 else v)
        elif ins.mnemonic == 'mova' and m: val = int(m.group(1), 16)
        elif ins.mnemonic == 'movi20':
            v = int(ins.op_str.split(',')[0].lstrip('#'), 0); val = v | 0xFFF00000 if v & 0x80000 else v
        elif ins.mnemonic == 'movi20s':
            v = int(ins.op_str.split(',')[0].lstrip('#'), 0); val = (v | 0xF0000000) if v & 0x8000000 else v
        f.write(f"{ins.address:08x}: {ins.bytes.hex():<10} {ins.mnemonic} {ins.op_str}" + (f" ; =0x{val:08x}" if val is not None else "") + "\n")
        if val is not None:
            lit[val & 0xFFFFF000] += 1; refs[val].append(ins.address)
        off += ins.size
json.dump({f"{k:08x}": v for k, v in refs.items()}, open(f"{out}/tft_literal_refs.json", "w"))
for page, n in sorted(lit.items()):
    if page >= 0xFFF00000 or 0x18000000 <= page < 0x20000000:
        print(f"{page:08x} {n}")
