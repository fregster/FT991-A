"""Resolve ARM-mode `add/sub rX, pc, #imm` (ADR) in an llvm-objdump listing; print those hitting [lo,hi).
Usage: python3 -I pcrel_refs.py LISTING LO_HEX HI_HEX"""
import sys, re
lo, hi = int(sys.argv[2], 16), int(sys.argv[3], 16)
pat = re.compile(r'^([0-9a-f]+):\s+[0-9a-f]{8}\s+(add|sub)\w*\s+(r\d+|lr|r12), pc, #(-?\d+)')
for line in open(sys.argv[1]):
    m = pat.match(line)
    if not m: continue
    a = int(m.group(1), 16); imm = int(m.group(4))
    t = a + 8 + (imm if m.group(2) == 'add' else -imm)
    if lo <= t < hi: print(hex(a), m.group(3), '->', hex(t))
