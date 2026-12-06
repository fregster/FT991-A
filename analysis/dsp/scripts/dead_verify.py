"""Second pass over the dead stock .text that reach.py lists (RECLAIM.md section 7).

Question: can the unreached spans of RECLAIM.md 2.1 be raised from [inferred] to
[verified] for loaded-space reuse? reach.py follows direct branches, MVKL/MVKH pairs that
form an instruction start, addkpc and data words that point at an instruction start. It
does not model:

 1. code addresses computed by arithmetic (a code-range base plus an offset);
 2. register branches whose target it could not classify;
 3. pointers in data that land inside a span but not on an instruction start, or that
    sit outside .const/.cinit (blobs, switch tables, EDMA templates);
 4. a live flow that runs into a span because reach.py's delay-slot count stopped early;
 5. the resident loader (0x11800000-0x11801FFF, not in the .dat).

This script closes each one with an exhaustive static check over the whole image:

 A. Code-range value sources. The only ways code can hold an address in .text are an
    MVKL/MVKH(MVKLH) pair, an addkpc, a copy of b3 (written by callp/addkpc), an mvc from
    a PC-type control register (irp, nrp, pce1), or a load of a data word. Every MVKH whose
    high half is a code page (0x1180/0x1181, or the alias 0x0080/0x0081) is listed with
    its paired low half and every use of the register until it is overwritten or the flow
    ends: branch target, return address, stored, loaded through, or used in arithmetic.
    Any arithmetic use is a potential computed code address and is printed.
 B. Arithmetic on b3 or on a register copied from b3, and mvc reads of irp/nrp/pce1.
 C. Every register branch (not callp, not b3) in the listing, classified by the
    instruction that writes its register (back-scan inside the function, following
    register moves). Unclassified ones are printed with their context.
 D. Per span: (i) data values at every byte offset of every non-code record, global and
    alias; (ii) formed addresses (any pairing distance, any MVKH without visible low half);
    (iii) direct branch/call/addkpc targets inside the span from outside it; (iv) the last
    reached packet before the span, which must end a flow (fall-in check).
 E. The resident loader: branches, formed addresses and data words that point into
    0x11800000-0x11801FFF.

Reads AH067_V0112.dat as data and runs the GNU tic6x objdump. Nothing from the firmware
is executed. Imports reach.py from the same folder.

Usage: python3 -I dead_verify.py AH067_V0112.dat /path/to/tic6x-elf-objdump
Lab-notebook code.
"""

import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reach  # noqa: E402

L2, ALIAS = reach.L2, reach.ALIAS
CODE_LO, CODE_HI = reach.CODE_LO, reach.CODE_HI
LOADER_LO, LOADER_HI = 0x11800000, 0x11802000

# RECLAIM.md 2.1 groups (start of each unreached span).
GROUPS = {
    "EDMA3 API": [0x11804CC4, 0x11804DA4, 0x11804F54, 0x118051D8, 0x118052A4, 0x11805610],
    "app copies": [
        0x11805DE0, 0x11806788, 0x1180DE78, 0x1180C84C, 0x11804634, 0x118078AC,
        0x11808220, 0x118088F0, 0x118122A8, 0x1180A6D8, 0x11802200, 0x11806E44,
        0x1180EEB4, 0x1180B1C0, 0x1180C048, 0x1180D758, 0x11806AEC,
    ],
    "McASP API": [0x11809648, 0x118097B8, 0x11809984, 0x11809BC8],
    "RTS pieces": [0x11815058, 0x118150BC, 0x118151DC, 0x11817014, 0x11814420],
    "UART0 API": [0x1180F194, 0x1180F3C0],
    "other 40-104 B": [0x118037B4, 0x1181118C, 0x118117DC, 0x11811FF0, 0x11815B7C,
                       0x11815DAC, 0x11815ECC],
}

RX_REG = re.compile(r"\b([ab]\d+)\b")
RX_PAIR = re.compile(r"\b([ab])(\d+):([ab])(\d+)\b")
BRANCH_OPS = ("b ", "bnop", "callp", "bdec", "bpos")
ARITH = re.compile(r"^(add|addk|adda[bhwd]|addu|sub|subu|suba[bhw]|subab|addsub|shl|or|xor|and)\b")


def dest_regs(text):
    """Registers an instruction writes (last operand), empty for stores and branches."""
    if text.startswith(("st", "b ", "bnop", "callp", "bdec", "bpos", "nop", "<", ".word")):
        return set()
    ops = text.split(None, 2)
    if len(ops) < 3:
        return set()
    last = ops[2].split(",")[-1]
    m = RX_PAIR.fullmatch(last)
    if m:
        return {m[1] + m[2], m[3] + m[4]}
    return {last} if RX_REG.fullmatch(last) else set()


def src_text(text):
    """Operand text without the destination (for 'is this register read?')."""
    if text.startswith(("st", "b ", "bnop", "bdec", "bpos")):
        return text
    ops = text.split(None, 2)
    if len(ops) < 3:
        return ""
    return ",".join(ops[2].split(",")[:-1])


def reads(text, reg):
    s = src_text(text)
    if re.search(rf"\b{reg}\b", s):
        return True
    for m in RX_PAIR.finditer(s):
        if reg in (m[1] + m[2], m[3] + m[4]):
            return True
    return False


def pair_mvk(ins):
    """Every MVKH/MVKLH -> (low half or None, value or None), pairing with the nearest
    MVK/MVKL to the same register before it inside a 256-instruction window."""
    out = {}
    for i, x in enumerate(ins):
        m = reach.RX_MVKH.match(x.text)
        if not m:
            continue
        hi = (int(m[1]) & 0xFFFFFFFF) & 0xFFFF0000
        reg = m[2]
        low = None
        for j in range(i - 1, max(-1, i - 256), -1):
            y = ins[j]
            mm = reach.RX_MVK.match(y.text)
            if mm and mm[3] == reg:
                low = int(mm[2]) & 0xFFFF
                break
            if reg in dest_regs(y.text) and not reach.RX_MVKH.match(y.text):
                break
        out[i] = (hi, low, (hi | low) if low is not None else None, reg)
    return out


def in_code(v):
    return any(CODE_LO <= a < CODE_HI for a in (v, v + ALIAS))


def uses(ins, i, reg, limit=48):
    """Uses of reg after instruction i until it is overwritten, the flow ends, or limit."""
    out = []
    for j in range(i + 1, min(len(ins), i + 1 + limit)):
        y = ins[j]
        if reads(y.text, reg):
            out.append(j)
        if reg in dest_regs(y.text) and not y.par:
            break
        if y.text.startswith(("b .S2 b3", "bnop .S2 b3")):
            break
    return out


def use_kind(text, reg):
    if re.match(rf"^(b|bnop)\s+\.\S+\s+{reg}\b", text):
        return "branch target"
    if text.startswith("st") and re.match(rf"^st\w*\s+\.\S+\s+{reg},", text):
        return "stored"
    if text.startswith(("ld", "st")):
        return "address of a load/store"
    if re.match(rf"^(mv|or)\s+\.\S+\s+(0,)?{reg},b3$", text):
        return "return address"
    if text.startswith(("mv ", "or ")):
        return "copied"
    if ARITH.match(text):
        return "ARITHMETIC"
    return "other: " + text.split()[0]


def fall_in(ins, eps, ep_of, i_lo, entries):
    """Does the flow before instruction i_lo end before it?

    Independent of reach.py's walk: going back from the packet before the span, find an
    unconditional transfer whose five delay slots are used up by the packets between it
    and the span (a lone `nop n` costs n cycles, `bnop t,n` n, `callp` all five), and
    check that no branch target, addkpc, data root or formed start lies after it.
    """
    k = ep_of[i_lo - 1]
    cyc = 0
    for _ in range(24):
        ep = eps[k]
        for i in ep:
            x = ins[i]
            m = reach.RX_BR.match(x.text)
            if not m or x.cond or m[1] in ("bdec", "bpos"):
                continue
            own = 5 if m[1] == "callp" else int(m[3] or 0) if m[1] == "bnop" else 0
            if m[1] == "callp" and not (m[2].startswith("0x") and int(m[2], 16) == reach.RESTORE_TAIL):
                continue  # a call returns to the next packet
            if own + cyc >= 5:
                after = ins[ep[-1]].addr + ins[ep[-1]].size
                lo = ins[i_lo].addr
                into = sorted(e for e in entries if after <= e < lo)
                if into:
                    return f"ENTRY at 0x{into[0]:08X} after the transfer at 0x{x.addr:08X}"
                return f"ends at 0x{x.addr:08X} {x.text} (+{cyc} cycles after it)"
        m = reach.RX_NOP.match(ins[ep[0]].text)
        cyc += int(m[1] or 1) if (m and len(ep) == 1) else 1
        k -= 1
    return "NO FLOW END FOUND"


def main():
    dat, objdump = sys.argv[1], sys.argv[2]
    img, recs, entry = reach.load(dat)
    ins = reach.disassemble(img, objdump)
    eps = reach.packets(ins)
    starts = {x.addr for x in ins}
    idx = {x.addr: i for i, x in enumerate(ins)}
    formed = reach.code_constants(ins, starts)
    droots = reach.data_roots(img, recs, starts)
    roots = {entry} | {CODE_LO + 32 * k for k in range(16)} | set(droots)
    full, _unres, _ = reach.walk(ins, eps, roots, formed, starts, set())
    spans = reach.ranges(ins, full)
    span_of = {lo: (lo, hi) for lo, hi, _ in spans}
    dead = set(range(len(ins))) - full
    print(f"reached {sum(ins[i].size for i in full)} B; {len(spans)} unreached spans")

    # A. code-range value sources
    pairs = pair_mvk(ins)
    print("\nA. MVKH with a code-page high half (value, reached?, uses of the register):")
    arith_hits = []
    lone = 0
    for i, (hi, low, v, reg) in sorted(pairs.items()):
        if hi not in (0x11800000, 0x11810000, 0x00800000, 0x00810000):
            continue
        if v is None:
            lone += 1
            print(f"   0x{ins[i].addr:08X} {ins[i].text}: NO VISIBLE LOW HALF")
            continue
        if not in_code(v):
            continue
        us = uses(ins, i, reg)
        kinds = [use_kind(ins[j].text, reg) for j in us]
        start = "start" if (v in starts or v + ALIAS in starts) else "not an instruction start"
        r = "reached" if i in full else "unreached"
        print(f"   0x{ins[i].addr:08X} -> 0x{v:08X} ({start}, {r}): " + "; ".join(
            f"{k} @0x{ins[j].addr:08X}" for k, j in zip(kinds, us)) or "no use seen")
        for k, j in zip(kinds, us):
            if k in ("ARITHMETIC", "copied") or k.startswith("other"):
                arith_hits.append((ins[i].addr, v, ins[j].addr, ins[j].text))
    print(f"   lone MVKH with a code-page high half: {lone}")
    print(f"   uses needing a read (arithmetic, copies, other): {len(arith_hits)}")
    for a, v, u, t in arith_hits:
        print(f"      0x{a:08X} 0x{v:08X} used at 0x{u:08X}: {t}")

    adk = [(x.addr, x.text) for x in ins if x.text.startswith("addkpc")]
    bad_adk = [(a, t) for a, t in adk if not t.endswith(("b3,0", "b3,1", "b3,2", "b3,3", "b3,4", "b3,5"))]
    print(f"\n   addkpc: {len(adk)} in the listing; writing a register other than b3: {len(bad_adk)}")
    for a, t in bad_adk:
        print(f"      0x{a:08X} {t}")

    # B. returns through b3: what wrote b3 last before each `b b3` in reached code?
    print("\nB. returns through b3 in reached code, by the nearest earlier writer of b3:")
    rcls, odd = Counter(), []
    fstarts = {int(m[1], 16) for x in ins
               for m in [re.match(r"^callp\s+\.\S+\s+0x([0-9a-f]+)", x.text)] if m} | roots
    for i in sorted(full):
        if not re.match(r"^(b|bnop)\s+\.S2\s+b3\b", ins[i].text):
            continue
        how = "no writer in window"
        for j in range(i - 1, max(-1, i - 400), -1):
            y = ins[j].text
            if ins[j + 1].addr in fstarts:
                how = "none since the function entry (b3 from the caller)"
                break
            if y.startswith(("callp", "addkpc")):
                how = y.split()[0]
                odd.append((ins[i].addr, ins[j].addr, y))
                break
            if "b3" in dest_regs(y):
                if y.startswith("ld") and re.search(r"\*\+?\+?b15|\*b15", y):
                    how = "loaded from the stack (b15)"
                elif m2 := re.match(r"^(?:mv|or)\s+\.\S+\s+(?:0,)?([ab]\d+),b3$", y):
                    how = "copied back from a register that holds a b3 copy"
                    for k in range(j - 1, max(-1, j - 400), -1):
                        z = ins[k].text
                        if m2[1] in dest_regs(z):
                            if not (re.match(rf"^(mv|or)\s+\.\S+\s+(0,)?b3,{m2[1]}$", z)
                                    or (z.startswith("ld") and "b15" in z)):
                                how = "copied back from a register: CHECK"
                                odd.append((ins[i].addr, ins[k].addr, z))
                            break
                else:
                    how = "OTHER"
                    odd.append((ins[i].addr, ins[j].addr, y))
                break
        rcls[how] += 1
    print("   " + ", ".join(f"{k} {v}" for k, v in sorted(rcls.items())))
    for a, w, y in odd:
        print(f"   return 0x{a:08X}: b3 written at 0x{w:08X} {y}")
    pc = [(x.addr, x.text) for x in ins
          if re.match(r"^mvc\s+\.\S+\s+(\S+,(irp|nrp|istp)|(irp|nrp|pce1),\S+)$", x.text)]
    print(f"   mvc reading irp/nrp/pce1 or writing irp/nrp/istp: {len(pc)}")
    for a, t in pc:
        print(f"      0x{a:08X} {t}{'' if idx[a] in full else ' (unreached)'}")

    # C. register branches in reached code
    print("\nC. register branches (not callp, not b3) in reached code, by source of the target:")
    cls = Counter()
    left = []
    for i in sorted(full):
        x = ins[i]
        m = re.match(r"^(?:b|bnop)\s+\.\S+\s+([ab]\d+|irp|nrp)\b", x.text)
        if not m or m[1] == "b3":
            continue
        reg, how, j = m[1], None, i - 1
        if reg in ("irp", "nrp"):
            how = reg
        while how is None and j >= 0 and i - j < 400:
            y = ins[j]
            if reg in dest_regs(y.text):
                mm = re.match(r"^(?:mv|or)\s+\.\S+\s+(?:0,)?([ab]\d+),[ab]\d+$", y.text)
                if reach.RX_MVKH.match(y.text):
                    how = "formed by MVKL/MVKH"
                elif mm and mm[1] == "b3":
                    how = "copy of b3"
                elif mm:
                    reg = mm[1]
                elif y.text.startswith("ld"):
                    how = "loaded from memory"
                else:
                    how = "UNCLASSIFIED: " + y.text
                    left.append((x.addr, x.text, y.addr, y.text))
            j -= 1
        cls[(how or "UNCLASSIFIED: no writer").split(":")[0]] += 1
    print("   " + ", ".join(f"{k} {v}" for k, v in sorted(cls.items())) + f"; total {sum(cls.values())}")
    for a, t, wa, wt in left:
        print(f"   0x{a:08X} {t}: register written at 0x{wa:08X} {wt}")

    # D. per span
    data = [(a, n) for a, n in recs if a >= CODE_HI]
    words = defaultdict(list)
    for a, n in data:
        for o in range(n - 3):
            v = struct.unpack_from("<I", img, a - L2 + o)[0]
            words[v].append(a + o)
    tgt = defaultdict(list)
    for x in ins:
        mm = re.search(r"0x([0-9a-f]{8})", x.text)
        if mm and x.text.startswith((*BRANCH_OPS, "addkpc")):
            tgt[int(mm[1], 16)].append(idx[x.addr])
    allforms = defaultdict(list)
    for i, (_hi, _low, v, _r) in pairs.items():
        if v is not None:
            allforms[v if v >= L2 else v + ALIAS].append(i)
    dead_lo = set()
    ep_of = {i: k for k, e in enumerate(eps) for i in e}
    # every address control can arrive at other than by falling through
    entries = set(tgt) | {roots_v for roots_v in roots} | {
        v for v in allforms if v in starts}
    print("\nD. per span: data words, formed addresses, outside branch targets, fall-in")
    total = whole = nclean = 0
    runs = []
    for g, los in GROUPS.items():
        print(f"   {g}:")
        for lo0 in los:
            lo, hi = span_of[lo0]
            dw = sorted(w for v, ws in words.items() for w in ws if lo <= v < hi or lo <= v + ALIAS < hi)
            fm = sorted({ins[i].addr for v, lst in allforms.items() if lo <= v < hi for i in lst})
            bt = sorted({ins[i].addr for t, lst in tgt.items() if lo <= t < hi for i in lst
                         if not lo <= ins[i].addr < hi})
            bt_live = [a for a in bt if idx[a] in full]
            fin = fall_in(ins, eps, ep_of, idx[lo], entries)
            w0, w1 = (lo + 31) & ~31, hi & ~31
            total += hi - lo
            whole += max(0, w1 - w0)
            if w1 > w0:
                runs.append((w0, w1))
            ok = not dw and not fm and not bt_live and fin.startswith("ends")
            print(f"      0x{lo:08X}-0x{hi - 1:08X} {hi - lo:5d} B (whole packets {max(0, w1 - w0)}):"
                  f" data words {len(dw)}, formed {len(fm)}, branches from outside {len(bt)}"
                  f" ({len(bt_live)} reached) -> {'clean' if ok else 'CHECK'}")
            if bt:
                print("         outside branch sources: " + ", ".join(f"0x{a:08X}" for a in bt))
            print(f"         fall-in: {fin}")
            nclean += ok
            dead_lo.add(lo)
    print(f"   groups total {total} B span, {whole} B whole packets; clean spans {nclean}")
    # aligned data words anywhere in .text that are not one of reach.py's data roots
    stray = sorted((v, w) for v, ws in words.items() for w in ws
                   if w % 4 == 0 and in_code(v) and (v not in droots and v + ALIAS not in droots))
    print(f"   aligned data words pointing into .text other than reach.py's roots: {len(stray)}")
    for v, w in stray[:20]:
        print(f"      0x{w:08X}: 0x{v:08X}")
    runs.sort()
    merged = []
    for a, b in runs:
        if merged and merged[-1][1] == a:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    print("   contiguous whole-packet runs >= 256 B:")
    for a, b in sorted(merged, key=lambda r: r[0] - r[1]):
        if b - a >= 256:
            print(f"      0x{a:08X}-0x{b - 1:08X} {b - a:5d} B")

    # E. resident loader
    lw = sorted(w for v, ws in words.items() for w in ws
                if LOADER_LO <= v < LOADER_HI or LOADER_LO <= v + ALIAS < LOADER_HI)
    lf = sorted({ins[i].addr for v, lst in allforms.items() if LOADER_LO <= v < LOADER_HI for i in lst})
    lb = sorted({ins[i].addr for t, lst in tgt.items() if LOADER_LO <= t < LOADER_HI for i in lst})
    print(f"\nE. loader 0x{LOADER_LO:08X}-0x{LOADER_HI - 1:08X}: data words {len(lw)}, "
          f"formed addresses {len(lf)}, branch targets {len(lb)}")
    for a in lb + lf:
        print(f"   0x{a:08X} {ins[idx[a]].text}")
    print(f"   container entry 0x{entry:08X}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
