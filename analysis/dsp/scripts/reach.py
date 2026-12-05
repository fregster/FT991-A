"""Reachability over the FT-991A DSP V01.12 code: which .text bytes can never run?

Question (reclaim survey, NOTES 7.5): which parts of the vectors and .text
(0x11802000-0x118172DF) cannot be reached from any root, so that their bytes could be
reused by a patch?

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump (binutils 2.43.1) over the
code. Nothing from the firmware is executed.

Roots:
 - the container's entry point (c_int00) and all 16 interrupt vectors (0x11802000 + 32k);
 - every aligned 32-bit word in the data records (.cinit payloads, .const, switch tables,
   EDMA templates, both blobs) that lands on an instruction start in .text, as the global
   address or its local alias 0x008xxxxx ("data roots"; a function-pointer table, the
   command dispatch, switch tables).

Edges, walked from the roots over the objdump listing (execute packets from `||`):
 - direct branches and calls (b, bnop, callp, bdec, bpos with a 0x target); a conditional
   branch also falls through; an unconditional branch ends the flow after its 5 delay
   slots (the branch's own `nop n` counts); `callp` returns to the next packet, except
   `callp 0x11817240` (the register-restore tail, which returns to the caller's caller);
 - `addkpc` targets (return addresses) and MVKL/MVKH pairs that form an instruction start
   ("code constants"): the target is reached when the forming instruction is;
 - a register branch (`b .S2 b3` and friends) ends the flow; unless its register was formed
   by a visible MVKL/MVKH pair it is listed as unresolved. Its targets can only be
   addresses that appear somewhere as a constant (all of which are roots or edges above),
   or addresses computed by arithmetic, which this tool does not model.

Output: every unreached byte range in the code, each with its size, kind (zero/nop pad,
code, data island) and evidence: references into it from unreached code, from data words
or from code constants. A second walk without data roots shows what is reached only
through data words ("indirect only": not dead, but worth reading).

`--patched SET` removes the stock calls a patch set redirects and adds the stock entry
points our code calls, to list stock code that the set makes dead:
 - stageb: dnr-v2b / dnr-v2b-noborrow / dnr-v2b-canary (DNF calls 0x1180928C,
   0x11804118, 0x11814FE8 and the DNR call 0x11809294 retargeted; 0x11814FC0 -> wrapper
   that calls 0x1180EF84; dnr_v2b calls dnr_process 0x1180DA0C);
 - nlms: stageb plus dnr_process's lms() call 0x1180DC90 -> lms_entry, which continues at
   the stock lms() 0x1180D900 (so lms() stays live).

Usage: python3 -I reach.py AH067_V0112.dat /path/to/tic6x-elf-objdump [--patched SET]
       [--min N] (list ranges of at least N bytes, default 4)
Lab-notebook code.
"""

import argparse
import re
import struct
import subprocess
import sys
import tempfile
from collections import defaultdict

L2 = 0x11800000
CODE_LO, CODE_HI = 0x11802000, 0x118172E0
ALIAS = 0x11000000
RESTORE_TAIL = 0x11817240  # lddw ... b3 / bnop b3: returns to the caller's caller

# Stock calls a patch set retargets to our code, and stock entries our code calls.
PATCHED = {
    "stageb": (
        {0x1180928C, 0x11804118, 0x11814FE8, 0x11809294, 0x11814FC0},
        {0x1180DA0C, 0x1180EF84},
    ),
    "nlms": (
        {0x1180928C, 0x11804118, 0x11814FE8, 0x11809294, 0x11814FC0, 0x1180DC90},
        {0x1180DA0C, 0x1180EF84, 0x1180D900},
    ),
}

RX_LINE = re.compile(r"^([0-9a-f]{8}):\s+([0-9a-f]{4,8})\s+(.*)$")
RX_BR = re.compile(r"^(callp|bnop|b|bdec|bpos)\s+\.\S+\s+([^,\s]+)(?:,(\S+))?$")
RX_MVK = re.compile(r"^mvk(l?)\s+\.\S+\s+(-?\d+),([ab]\d+)$")
RX_MVKH = re.compile(r"^mvkl?h\s+\.\S+\s+(-?\d+),([ab]\d+)$")
RX_ADDKPC = re.compile(r"^addkpc\s+\.\S+\s+0x([0-9a-f]+),([ab]\d+),(\d+)$")
RX_NOP = re.compile(r"^nop(?:\s+(\d+))?$")


def load(path):
    """Return (flat 256 KB image, [(addr, length)], entry point)."""
    with open(path, "rb") as fh:
        d = fh.read()
    img, recs, off = bytearray(0x40000), [], 12
    entry = struct.unpack_from("<I", d, 8)[0]
    while True:
        n = struct.unpack_from("<I", d, off)[0]
        if n == 0:
            break
        a = struct.unpack_from("<I", d, off + 4)[0]
        img[a - L2 : a - L2 + n] = d[off + 8 : off + 8 + n]
        recs.append((a, n))
        off += 8 + n
    return img, recs, entry


class Ins:
    __slots__ = ("addr", "cond", "par", "raw", "size", "text")

    def __init__(self, addr, size, raw, text, par, cond):
        self.addr, self.size, self.raw, self.text, self.par, self.cond = (
            addr,
            size,
            raw,
            text,
            par,
            cond,
        )


def disassemble(img, objdump):
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(img)
        f.flush()
        lst = subprocess.run(
            [
                objdump,
                "-z",
                "-b",
                "binary",
                "-m",
                "tic6x",
                "-EL",
                "--adjust-vma=0x11800000",
                f"--start-address=0x{CODE_LO:x}",
                f"--stop-address=0x{CODE_HI:x}",
                "-D",
                f.name,
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    out = []
    for line in lst.splitlines():
        m = RX_LINE.match(line)
        if not m:
            continue
        addr, raw, text = int(m[1], 16), m[2], m[3].strip()
        if text.startswith("<fetch packet header"):
            continue
        text = re.sub(r"\s*\|\|\s*nop 5$", "", text)  # PROT packet decoration
        par = text.startswith("||")
        text = re.sub(r"^\|\|\s*", "", text)
        cm = re.match(r"^\[(!?[ab]\d+)\]\s*", text)
        cond = cm[1] if cm else None
        text = text[cm.end() :] if cm else text
        out.append(Ins(addr, len(raw) // 2, raw, text, par, cond))
    return out


def packets(ins):
    """Group instructions into execute packets (a list of index lists)."""
    eps, cur = [], []
    for i, x in enumerate(ins):
        if cur and not x.par:
            eps.append(cur)
            cur = []
        cur.append(i)
    if cur:
        eps.append(cur)
    return eps


def code_constants(ins, starts):
    """MVKL/MVKH pairs per register in listing order -> {mvkh index: formed value}."""
    low, formed = {}, {}
    for i, x in enumerate(ins):
        m = RX_MVK.match(x.text)
        if m:
            low[m[3]] = int(m[2]) & 0xFFFF
            continue
        m = RX_MVKH.match(x.text)
        if m and m[2] in low:
            formed[i] = ((int(m[1]) & 0xFFFFFFFF) & 0xFFFF0000) | low[m[2]]
    return formed


def as_code(v, starts):
    for a in (v, v + ALIAS):
        if a in starts:
            return a
    return None


def data_roots(img, recs, starts):
    roots = defaultdict(list)  # target -> [where the word is]
    for a, n in recs:
        if a < CODE_HI:  # vectors and .text are code
            continue
        for o in range(0, n - 3, 4):
            v = struct.unpack_from("<I", img, a - L2 + o)[0]
            t = as_code(v, starts)
            if t is not None:
                roots[t].append(a + o)
    return roots


def walk(ins, eps, roots, formed, starts, skip_calls):
    """Return (reached instruction indexes, unresolved register branches, edges)."""
    idx_of = {x.addr: i for i, x in enumerate(ins)}
    ep_of = {}
    for k, ep in enumerate(eps):
        for i in ep:
            ep_of[i] = k
    reached, unresolved = set(), []
    edges = defaultdict(set)  # target -> {source instruction address}
    work = [idx_of[r] for r in roots if r in idx_of]
    seen_ep = set()
    while work:
        k = ep_of[work.pop()]
        delay = None  # cycles left after an unconditional branch
        while k < len(eps) and (k, delay) not in seen_ep:
            seen_ep.add((k, delay))
            ep = eps[k]
            stop, cost = False, 1
            for i in ep:
                x = ins[i]
                reached.add(i)
                if i in formed:
                    t = as_code(formed[i], starts)
                    if t is not None:
                        edges[t].add(x.addr)
                        work.append(idx_of[t])
                m = RX_ADDKPC.match(x.text)
                if m:
                    t = as_code(int(m[1], 16), starts)
                    if t is not None:
                        edges[t].add(x.addr)
                        work.append(idx_of[t])
                m = RX_NOP.match(x.text)
                if m and len(ep) == 1:
                    cost = int(m[1] or 1)
                m = RX_BR.match(x.text)
                if not m:
                    continue
                op, tgt = m[1], m[2]
                nops = m[3] if op == "bnop" else None
                if x.addr in skip_calls:  # retargeted by the patch set: our code
                    continue
                if tgt.startswith("0x"):
                    t = int(tgt, 16)
                    if t in idx_of:
                        edges[t].add(x.addr)
                        work.append(idx_of[t])
                else:
                    if op != "callp" and tgt != "b3":
                        unresolved.append((x.addr, f"{op} {tgt}"))
                if op == "callp":
                    if tgt.startswith("0x") and int(tgt, 16) == RESTORE_TAIL:
                        stop, cost = True, 6  # callp's own delay slots are NOPs
                    continue
                if op in ("bdec", "bpos") or x.cond:
                    continue
                stop = True
                if op == "bnop":
                    cost = 1 + int(nops or 0)
            if delay is not None:
                delay -= cost
                if delay <= 0:
                    break
            if stop and delay is None:
                delay = 5 - (cost - 1)
                if delay <= 0:
                    break
            k += 1
    return reached, unresolved, edges


def ranges(ins, reached):
    """Contiguous runs of unreached instructions -> [(lo, hi, [indexes])]."""
    out, cur = [], []
    for i, x in enumerate(ins):
        if i in reached:
            if cur:
                out.append(cur)
                cur = []
            continue
        end = ins[cur[-1]].addr + ins[cur[-1]].size if cur else None
        if cur and end != x.addr and not (end % 32 == 28 and x.addr == end + 4):
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return [(ins[c[0]].addr, ins[c[-1]].addr + ins[c[-1]].size, c) for c in out]


def kind(ins, idxs, img):
    lo, hi = ins[idxs[0]].addr, ins[idxs[-1]].addr + ins[idxs[-1]].size
    body = img[lo - L2 : hi - L2]
    if not any(body):
        return "zero pad"
    texts = [ins[i].text for i in idxs]
    if all(RX_NOP.match(t) for t in texts):
        return "nop pad"
    undef = sum("undefined" in t for t in texts)
    if undef * 4 >= len(texts):
        return "data island"
    return "code"


DP = 0x11835E08
RX_DP = re.compile(r"^(?:ld|st)(b|bu|h|hu|w|dw|ndw)\s+\.\S+\s+\*\+b14([\[(])(\d+)[\])]")
RX_ADDA = re.compile(r"^adda(b|h|w|d)\s+\.\S+\s+b14,(\d+),")
SCALE = {"b": 1, "bu": 1, "h": 2, "hu": 2, "w": 4, "dw": 8, "ndw": 8, "d": 8}


def cinit_report(img, ins, formed, reached):
    """Each .cinit record: does reached code form an address in its destination?"""
    dp_addrs = defaultdict(list)
    for i, x in enumerate(ins):
        m = RX_DP.match(x.text)
        if m:
            off = int(m[3]) * (SCALE[m[1]] if m[2] == "[" else 1)
            dp_addrs[DP + off].append(i)
        m = RX_ADDA.match(x.text)
        if m:
            dp_addrs[DP + int(m[2]) * SCALE[m[1]]].append(i)
    refs = defaultdict(list)  # address -> [instruction index]
    for i, v in formed.items():
        refs[v if v >= L2 else v + ALIAS].append(i)
    for a, lst in dp_addrs.items():
        refs[a].extend(lst)
    # pointers stored as data: .cinit payloads and .const words (counted as live: a
    # pointer table is itself referenced or not, which its own row shows)
    p, end = 0x118172E0, 0x1181A8EC
    while p < end:
        n = struct.unpack_from("<I", img, p - L2)[0]
        if n == 0:
            break
        for o in range(0, n - 3, 4):
            v = struct.unpack_from("<I", img, p - L2 + 8 + o)[0]
            if 0x11822000 <= v < 0x11838000:
                refs[v].append(-1)
        p += (8 + n + 7) & ~7
    for o in range(0x1181CF70, 0x1181EB24, 4):
        v = struct.unpack_from("<I", img, o - L2)[0]
        if 0x11822000 <= v < 0x11838000:
            refs[v].append(-1)
    reached = set(reached) | {-1}
    keys = sorted(refs)
    p, end = 0x118172E0, 0x1181A8EC
    print(
        "\n.cinit records: destination, bytes, addresses formed inside by reached / "
        "unreached code, nearest reached base below"
    )
    unref = 0
    while p < end:
        n = struct.unpack_from("<I", img, p - L2)[0]
        if n == 0:
            break
        dst = struct.unpack_from("<I", img, p - L2 + 4)[0]
        inside = [i for k in keys if dst <= k < dst + n for i in refs[k]]
        live = [i for i in inside if i in reached]
        below = [k for k in keys if k < dst and any(i in reached for i in refs[k])]
        nb = below[-1] if below else 0
        tag = "" if live else "   <- no reached code forms an address inside"
        if not live:
            unref += n
        print(
            f"   0x{dst:08X} {n:5d}  reached {len(live):3d}  unreached {len(inside) - len(live):3d}"
            f"  base below 0x{nb:08X} (-{dst - nb}){tag}"
        )
        p += (8 + n + 7) & ~7
    print(f"   records with no address formed inside by reached code: {unref} B of destination")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dat")
    ap.add_argument("objdump")
    ap.add_argument("--patched", choices=sorted(PATCHED))
    ap.add_argument("--min", type=int, default=4)
    ap.add_argument("--detail", action="store_true")
    ap.add_argument("--cinit", action="store_true")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()

    img, recs, entry = load(args.dat)
    ins = disassemble(img, args.objdump)
    eps = packets(ins)
    starts = {x.addr for x in ins}
    formed = code_constants(ins, starts)
    droots = data_roots(img, recs, starts)
    skip, extra = PATCHED.get(args.patched, (set(), set()))

    base_roots = {entry} | {CODE_LO + 32 * k for k in range(16)} | extra
    # Tables of code pointers in .const (switch tables) are live only when code that forms
    # the table's base runs. Words with no forming site (.cinit payloads, copied to RAM by
    # c_int00) count as unconditional roots.
    fvals = {v + d for v in formed.values() for d in (0, ALIAS)}
    tables = []  # [(base, [word locations])]
    for w in sorted({w for lst in droots.values() for w in lst}):
        if tables and w - tables[-1][1][-1] <= 4 and w not in fvals:
            tables[-1][1].append(w)
        else:
            tables.append((w, [w]))
    formers = defaultdict(set)  # table base -> {instruction index forming it}
    for i, v in formed.items():
        for base, _ in tables:
            if v in (base, base - ALIAS):
                formers[base].add(i)
    cinit_lo, cinit_hi = 0x118172E0, 0x1181A8EC
    uncond = {
        t
        for t, lst in droots.items()
        if any(
            cinit_lo <= w < cinit_hi or not formers[b] for w in lst for b, ws in tables if w in ws
        )
    }
    live = set(uncond)
    while True:
        full, unresolved, _edges = walk(ins, eps, base_roots | live, formed, starts, skip)
        more = {
            t
            for t, lst in droots.items()
            for w in lst
            for b, ws in tables
            if w in ws and formers[b] & full
        } - live
        if not more:
            break
        live |= more
    print(
        "code-pointer tables in data: "
        + "; ".join(
            f"0x{b:08X} ({len(ws)} words, formed at "
            f"{', '.join(f'0x{ins[i].addr:08X}' for i in sorted(formers[b])) or 'nowhere: root'}"
            f"{', live' if formers[b] & full or not formers[b] else ', DEAD'})"
            for b, ws in tables
        )
    )
    nodata, _, _ = walk(ins, eps, base_roots, formed, starts, skip)
    droots = {t: droots[t] for t in live}
    code_bytes = sum(x.size for x in ins)
    idx_of = {x.addr: i for i, x in enumerate(ins)}

    # every code constant and addkpc in the listing, reached or not (for evidence)
    allrefs = defaultdict(list)
    for i, v in formed.items():
        t = as_code(v, starts)
        if t is not None:
            allrefs[t].append(("mvk", ins[i].addr))
    for x in ins:
        mm = re.search(r"0x([0-9a-f]{8})", x.text)
        if mm and (x.text.startswith(("addkpc", "b ", "bnop", "callp", "bdec", "bpos"))):
            allrefs[int(mm[1], 16)].append((x.text.split()[0], x.addr))
    # mvk-formed data references into .text (data islands such as RTS constant tables)
    data_refs = defaultdict(list)
    for i, v in formed.items():
        for a in (v, v + ALIAS):
            if CODE_LO <= a < CODE_HI and a not in starts:
                data_refs[a].append(ins[i].addr)

    print(
        f"set: {args.patched or 'stock'}; {len(ins)} instructions, {code_bytes} code bytes "
        f"0x{CODE_LO:08X}-0x{CODE_HI - 1:08X}"
    )
    print(
        f"roots: entry 0x{entry:08X}, 16 vectors, {len(extra)} stock entries called by "
        f"our code, {len(droots)} data-word targets; {len(formed)} MVKL/MVKH pairs"
    )
    rb = sum(ins[i].size for i in full)
    print(
        f"reached: {rb} B; reached without data roots: "
        f"{sum(ins[i].size for i in nodata)} B; unreached: {code_bytes - rb} B"
    )
    print(f"unresolved register branches (not b3) in reached code: {len(unresolved)}")
    for a, t in sorted(set(unresolved)):
        print(f"   0x{a:08X} {t}")

    print("\ndata-word targets (address <- word locations):")
    for t in sorted(droots):
        tag = "" if idx_of[t] in nodata else "   [reached only through data]"
        locs = ", ".join(f"0x{w:08X}" for w in droots[t][:4])
        print(f"   0x{t:08X} <- {locs}{' ...' if len(droots[t]) > 4 else ''}{tag}")

    print(f"\nunreached ranges >= {args.min} B:")
    print("   lo         hi(excl)   bytes  kind         refs into the range")
    tot = defaultdict(int)
    for lo, hi, idxs in ranges(ins, full):
        k = kind(ins, idxs, img)
        tot[k] += hi - lo
        if hi - lo < args.min:
            continue
        refs = sorted({(w, s) for t, lst in allrefs.items() if lo <= t < hi for w, s in lst})
        drefs = sorted({s for t, lst in data_refs.items() if lo <= t < hi for s in lst})
        ev = []
        if refs:
            ev.append(
                "code refs "
                + ", ".join(f"{w}@0x{s:08X}" for w, s in refs[:5])
                + (" ..." if len(refs) > 5 else "")
            )
        if drefs:
            ev.append("formed data address @" + ", ".join(f"0x{s:08X}" for s in drefs[:4]))
        if not ev:
            ev.append("no direct refs, no data words, no code constants")
        pad = sum(ins[i].size for i in idxs if not int(ins[i].raw, 16))
        calls = sorted(
            {
                int(mm[1], 16)
                for i in idxs
                for mm in [re.match(r"callp\s+\.\S+\s+0x([0-9a-f]+)", ins[i].text)]
                if mm
            }
        )
        consts = sorted({formed[i] for i in idxs if i in formed})
        print(f"   0x{lo:08X} 0x{hi:08X} {hi - lo:6d}  {k:12s} {'; '.join(ev)}")
        if args.detail:
            print(
                f"      zero words {pad} B; calls {', '.join(f'0x{c:08X}' for c in calls) or '-'};"
                f" constants {', '.join(f'0x{c:08X}' for c in consts[:8]) or '-'}"
            )
    print("\ntotals by kind: " + ", ".join(f"{k} {v} B" for k, v in sorted(tot.items())))

    # Reusable for new code: whole 32-byte fetch packets inside an unreached span (a
    # packet shared with live code keeps its header and live instructions).
    allr = ranges(ins, full)
    whole = [((lo + 31) & ~31, hi & ~31) for lo, hi, _ in allr]
    whole = [(a, b) for a, b in whole if b > a]
    print(
        f"whole fetch packets inside unreached spans: {sum(b - a for a, b in whole)} B in "
        f"{len(whole)} runs (span total {sum(hi - lo for lo, hi, _ in allr)} B)"
    )
    print("largest runs of whole packets:")
    for a, b in sorted(whole, key=lambda r: r[0] - r[1])[: args.top]:
        print(f"   0x{a:08X}-0x{b - 1:08X} {b - a:5d} B")

    if args.cinit:
        cinit_report(img, ins, formed, full)
    only = full - nodata
    print("\nreached only through data-word roots (indirect; not dead):")
    for lo, hi, idxs in ranges(ins, set(range(len(ins))) - only):
        if hi - lo >= args.min:
            print(f"   0x{lo:08X}-0x{hi - 1:08X} {hi - lo} B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
