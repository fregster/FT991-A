"""List MAIN->DSP parameter sends in an H8SX objdump listing.

For each `jsr @<enqueue>` the script reports: call site, enqueue target (link name),
the parameter ID (last `mov.b #imm,r0l` within the preceding window), the start of the
enclosing routine (last rts+2 before the site) and RAM bytes/words read in that routine.

Usage: python3 -I dsp_senders.py <main_h8sx.dis> <hexaddr>=<name> [...]
"""

import re
import sys

LINE = re.compile(r"^\s*([0-9a-f]+):\t[0-9a-f ]+\t(.*)$")


def main():
    targets = {int(a.split("=")[0], 16): a.split("=")[1] for a in sys.argv[2:]}
    ins = []
    for ln in open(sys.argv[1]):
        m = LINE.match(ln.rstrip("\n"))
        if m:
            ins.append((int(m.group(1), 16), m.group(2).strip()))
    starts = [0]
    for ad, t in ins:
        if t.startswith("rts"):
            starts.append(ad + 2)
    rows = []
    for i, (ad, t) in enumerate(ins):
        m = re.match(r"jsr\s+@0x([0-9a-f]+)", t)
        if not m or int(m.group(1), 16) not in targets:
            continue
        name = targets[int(m.group(1), 16)]
        pid = "?"
        for j in range(i - 1, max(i - 14, 0), -1):
            t2 = ins[j][1]
            mm = re.match(r"mov\.b\s+#0x([0-9a-f]+),r0l$", t2)
            if mm:
                pid = "0x%02X" % int(mm.group(1), 16)
                break
            if re.search(r",r0l$|,er0$|,r0$", t2) or t2.startswith(("jsr", "rts", "bra")):
                pid = "reg"
                break
        fstart = max(s for s in starts if s <= ad)
        srcs = sorted({x for a2, t2 in ins if fstart <= a2 <= ad
                       for x in re.findall(r"@0x(ff[0-9a-f]{4})", t2)})
        rows.append((pid, ad, name, fstart, srcs))
    for pid, ad, name, fs, srcs in sorted(rows):
        print(f"{pid:>4} site=0x{ad:05X} -> {name:5} fn=0x{fs:05X} ram={','.join(srcs[:10])}")


if __name__ == "__main__":
    main()
