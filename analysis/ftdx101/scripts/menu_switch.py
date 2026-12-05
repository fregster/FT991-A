"""Dump an FTDX101-style MAIN menu switch: item name, case target, RAM operands and immediates.

The FTDX101 MAIN keeps menu item names as 21-byte records (first record "AGC FAST DELAY")
and per-item switches of the form `jsr <dispatcher>; .word <max index>; .long case[...]`.
For each case the script follows up to N instructions (and one unconditional bra/jsr-free
branch) and prints RAM addresses and #immediates seen, which usually give storage and range.

Usage: python3 -I menu_switch.py <MAIN.img> <main_h8sx.dis> <table_addr_hex> [ninsn]
"""

import re
import struct
import sys

LINE = re.compile(r"^\s*([0-9a-f]+):\t[0-9a-f ]+\t(.*)$")


def main():
    img = open(sys.argv[1], "rb").read()
    tab = int(sys.argv[3], 16)
    nins = int(sys.argv[4]) if len(sys.argv) > 4 else 14
    ins = {}
    order = []
    for ln in open(sys.argv[2]):
        m = LINE.match(ln.rstrip("\n"))
        if m:
            a = int(m.group(1), 16)
            ins[a] = m.group(2).strip()
            order.append(a)
    pos = {a: k for k, a in enumerate(order)}
    i = img.find(b"AGC FAST DELAY       ")

    def isname(rec):
        return all(0x20 <= c < 0x7F for c in rec) and rec[0] != 0x20 and rec.endswith(b"  ")

    while isname(img[i - 21:i]):
        i -= 21
    names = []
    while True:
        rec = img[i:i + 21]
        if not all(0x20 <= c < 0x7F for c in rec) or rec[0] == 0x20:
            break
        names.append(rec.decode().rstrip())
        i += 21
    count = struct.unpack(">H", img[tab - 2:tab])[0] + 1
    for k in range(count):
        tgt = struct.unpack(">I", img[tab + 4 * k:tab + 4 * k + 4])[0]
        name = names[k] if k < len(names) else "?"
        ops = []
        a = tgt
        steps = 0
        while a in pos and steps < nins:
            t = ins[a]
            ops += re.findall(r"#0x([0-9a-f]+)|@0x(ff[0-9a-f]{4})", t)
            if t.startswith("rts"):
                break
            m = re.match(r"bra\s+\S+ \(0x([0-9a-f]+)\)", t)
            if m:
                a = int(m.group(1), 16)
            else:
                nxt = pos[a] + 1
                a = order[nxt] if nxt < len(order) else -1
            steps += 1
        flat = [("#" + x) if x else ("@" + y) for x, y in ops]
        print(f"{k:3d} {name:22s} case=0x{tgt:05X} {' '.join(flat[:12])}")


if __name__ == "__main__":
    main()
