"""Find domain start + seed giving an ARM vector table (static).
plain[i] = stored[i] ^ ((prev + i - KEY) & 255)."""
import sys, struct
d = open(sys.argv[1], 'rb').read(); KEY = int(sys.argv[2], 16)
for start in range(0x20, 0x80, 4):
    for p0 in range(256):
        prev = p0; out = bytearray()
        for i in range(start, start + 64):
            v = d[i] ^ ((prev + i - KEY) & 255); out.append(v); prev = v
        w = struct.unpack_from('<8I', out)
        # ARM 'ldr pc,[pc,#x]' = e59ff0xx or 'b' = eaxxxxxx
        n = sum(1 for x in w if (x & 0xFFFFF000) == 0xE59FF000 or (x >> 24) == 0xEA)
        if n >= 6:
            print(hex(start), hex(p0), [hex(x) for x in w])
