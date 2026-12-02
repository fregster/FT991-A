"""Bit-level census of the TFT's reads of the 81-byte common block (WS8, issue #99).

Static only. Reads an objdump -m sh2a listing of the TFT image (tft_sh2a.dis), starts at
every call of 0x0C019D02 whose r4 is 0x20 (the call returns the block snapshot), and runs
a forward data-flow over the control-flow graph that tracks:
  - pointers into the block (register or stack slot = block + offset),
  - values loaded from the block, bit by bit (which block bit sits in which register bit),
  - constants (for jsr targets, masks and shift counts).
Values and pointers passed in r4-r7 (or on the stack) to a known callee are followed into
it. A value bit counts as READ when it reaches a test, compare, arithmetic, an unknown
callee, a store outside the stack, or anything the model does not understand (the default
is conservative: "every bit still present is read").

Usage: python -I block_census.py <tft_sh2a.dis> [extra.dis ...] [--trace]
(extra listings, made with objdump --start-address at entry points that the linear sweep
misaligned, override the main listing)
Prints: per block offset, the bits read and by which instruction; then the events that need
a manual look (pointer escapes, unknown-offset reads, unknown calls, indirect jumps).
Loops that index the block with a variable (text and BCD digit loops) show up as
"unknown offset" events; their ranges are bounded by hand (status_block.md section 4)."""
import collections
import re
import sys

GETBLK, BLKID, NBYTES = 0x0C019D02, 0x20, 81
LINE = re.compile(r'^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)\s*\t(\S+)\s*([^!]*?)\s*(?:!\s*([0-9a-f]+))?\s*$')

ins = {}
LISTINGS = [x for x in sys.argv[1:] if not x.startswith('--')]
for ln in (l for f in LISTINGS for l in open(f)):
    m = LINE.match(ln)
    if m:
        a = int(m.group(1), 16)
        ins[a] = (len(m.group(2).split()), m.group(3), [o.strip() for o in re.split(r',(?![^(]*\))', m.group(4))] if m.group(4) else [], m.group(5))
TRACE = '--trace' in sys.argv

def sx(v, bits): return v - (1 << bits) if v & (1 << (bits - 1)) else v

uses = collections.defaultdict(set)          # (k, bit) -> {(addr, why)}
events = []                                   # (addr, text)
summ, busy = {}, set()

def use_val(v, addr, why, mask=0xFFFFFFFF):
    for pos in range(32):
        if mask >> pos & 1:
            for kb in v[1][pos]:
                uses[kb].add((addr, why))

def is_reg(o): return re.fullmatch(r'r\d+', o) is not None
def reg(o): return int(o[1:])
def imm(o): return int(o[1:], 0)

def mem(o):
    """parse a memory operand: returns (kind, base, disp) kind in @, @+, @-, @d, @r0, gbr"""
    if o.startswith('@-'): return ('@-', reg(o[2:]), 0)
    if o.endswith('+'): return ('@+', reg(o[1:-1]), 0)
    m = re.fullmatch(r'@\((-?\d+),(r\d+|gbr)\)', o)
    if m: return ('gbr', None, int(m.group(1))) if m.group(2) == 'gbr' else ('@d', reg(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r'@\(r0,(r\d+|gbr)\)', o)
    if m: return ('gbr', None, 0) if m.group(1) == 'gbr' else ('@r0', reg(m.group(1)), 0)
    if re.fullmatch(r'@r\d+', o): return ('@', reg(o[1:]), 0)
    return None

def V_load(off, size, signed):
    pos = [frozenset()] * 32
    if off is None: return None
    for i in range(size):
        k = off + i
        if 0 <= k < NBYTES:
            for b in range(8):
                pos[8 * (size - 1 - i) + b] = frozenset({(k, b)})
    if signed:
        top = pos[8 * size - 1]
        for p in range(8 * size, 32): pos[p] = top
    return ('V', tuple(pos))

def shift(v, n, arith=False):
    pos = list(v[1])
    if n >= 0: pos = [frozenset()] * n + pos[:32 - n]
    else:
        n = -n; top = pos[31]
        pos = pos[n:] + ([top] * n if arith else [frozenset()] * n)
    return ('V', tuple(pos))

def keep(v, mask): return ('V', tuple(p if mask >> i & 1 else frozenset() for i, p in enumerate(v[1])))
def empty(v): return not any(v[1])

def merge_tag(a, b):
    if a == b: return a
    if a is None or b is None:
        x = a or b
        return x if x[0] in ('P', 'V') else None
    if a[0] == 'P' and b[0] == 'P': return ('P', None)
    if a[0] == 'V' and b[0] == 'V': return ('V', tuple(x | y for x, y in zip(a[1], b[1])))
    for x in (a, b):
        if x[0] in ('P', 'V'): return x
    return None

def merge(s, t):
    r = {}
    for k in set(s) | set(t):
        v = merge_tag(s.get(k), t.get(k))
        if v is not None: r[k] = v
    return r

def key(st): return tuple(sorted(st.items(), key=repr))

def analyse(entry, init, origin):
    """forward data-flow from entry with state init; returns merged r0 tag at returns."""
    sk = (entry, key(init))
    if sk in summ: return summ[sk]
    if sk in busy: return None
    busy.add(sk)
    states = {entry: dict(init)}
    work = [entry]; ret = None; seen = 0
    while work:
        a = work.pop(); st = dict(states[a]); seen += 1
        if seen > 200000: events.append((entry, 'iteration limit')); break
        if a not in ins: events.append((a, f'no instruction (from {origin:#x})')); continue
        succ, ret_here = step(a, st, origin)
        if ret_here is not None or ins[a][1] in ('rts', 'rts/n', 'rtv/n'):
            ret = merge_tag(ret, ret_here) if ret is not None else ret_here
        for n, ns in succ:
            if n in states:
                m = merge(states[n], ns)
                if key(m) == key(states[n]): continue
                states[n] = m
            else: states[n] = ns
            work.append(n)
    busy.discard(sk); summ[sk] = ret
    return ret

DELAY = {'bra', 'bf.s', 'bt.s', 'bf/s', 'bt/s', 'jsr', 'jmp', 'rts', 'bsr', 'bsrf', 'braf'}

def exec1(a, st, origin):
    """execute one non-branch instruction on st in place."""
    n, mn, ops, lit = ins[a]
    R = lambda o: st.get(o) if is_reg(o) else None
    def setr(o, v):
        if v is None: st.pop(o, None)
        else: st[o] = v
    def read_all(*os):
        for o in os:
            v = R(o)
            if v and v[0] == 'V': use_val(v, a, mn)
    def addr_of(mo):
        if mo is None:
            events.append((a, f'unparsed operand {mn} {ops}')); return None
        kind, b, d = mo
        if kind == 'gbr': return None
        bv = st.get(f'r{b}')
        if kind == '@r0':
            r0 = st.get('r0'); bv2 = bv
            if bv2 and bv2[0] == 'P' and r0 and r0[0] == 'C': return ('P', None if bv2[1] is None else bv2[1] + r0[1])
            if r0 and r0[0] == 'P' and bv and bv[0] == 'C': return ('P', None if r0[1] is None else r0[1] + bv[1])
            if (bv and bv[0] == 'P') or (r0 and r0[0] == 'P'): return ('P', None)
            if r0 and r0[0] == 'V': use_val(r0, a, 'index')
            if bv and bv[0] == 'V': use_val(bv, a, 'index')
            return None
        if bv is None: return None
        if bv[0] == 'P': return ('P', None if bv[1] is None else bv[1] + d)
        if bv[0] == 'S': return ('S', bv[1] + d)
        if bv[0] == 'V': use_val(bv, a, 'address')
        return None
    if mn in ('mov', 'movi20', 'movi20s', 'mova', 'mov.l', 'mov.w', 'mov.b', 'movu.b', 'movu.w'):
        src, dst = ops[0], ops[-1]
        if lit is not None and mn in ('mov.l', 'mov.w'):
            v = int(lit, 16); setr(dst, ('C', sx(v, 16) & 0xFFFFFFFF if mn == 'mov.w' else v)); return
        if mn == 'mova': setr(dst, ('C', int(src, 16))); return
        if src.startswith('#'): setr(dst, ('C', imm(src) & 0xFFFFFFFF)); return
        if mn == 'mov': setr(dst, st.get(src)); return
        size = {'l': 4, 'w': 2, 'b': 1}[mn[-1]]
        ms, md = mem(src), mem(dst)
        if ms:   # load
            t = addr_of(ms)
            v = None
            if t and t[0] == 'P':
                if t[1] is None: events.append((a, f'read {size}B via block pointer at unknown offset (origin {origin:#x})')); v = ('P', None) if size == 4 else None
                else:
                    v = V_load(t[1], size, not mn.startswith('movu'))
                    if TRACE: print(f'  {a:#x} {mn} {",".join(ops)} -> block+{t[1]}')
            elif t and t[0] == 'S': v = st.get(('s', t[1]))
            if ms[0] == '@+':
                bv = st.get(f'r{ms[1]}')
                if bv and bv[0] in ('P', 'S', 'C') and bv[1] is not None: st[f'r{ms[1]}'] = (bv[0], bv[1] + size)
            setr(dst, v); return
        if md:   # store
            v = st.get(src)
            if md[0] == '@-':
                bv = st.get(f'r{md[1]}')
                if bv and bv[0] in ('P', 'S') and bv[1] is not None: st[f'r{md[1]}'] = (bv[0], bv[1] - size)
                md = ('@d', md[1], 0)
            t = addr_of(md)
            if t and t[0] == 'S':
                if size == 4: setr(('s', t[1]), v)
                else:
                    st.pop(('s', t[1]), None)
                    if v and v[0] == 'V': use_val(v, a, f'store.{size} to stack')
                return
            if t and t[0] == 'P': events.append((a, f'store into block +{t[1]}')); return
            if v and v[0] == 'V':
                use_val(v, a, 'store to memory'); events.append((a, f'block value stored to memory ({",".join(ops)})'))
            if v and v[0] == 'P': events.append((a, f'block pointer stored to memory ({",".join(ops)}) origin {origin:#x}'))
            return
        events.append((a, f'unparsed {mn} {ops}')); return
    if mn in ('movmu.l', 'movml.l'):
        if ops[1] == '@-r15':
            r = reg(ops[0]); cnt = (15 - r + 1) if mn == 'movmu.l' else r + 2
            sp = st.get('r15')
            if sp and sp[0] == 'S': st['r15'] = ('S', sp[1] - 4 * cnt)
        else:
            r = reg(ops[1]); cnt = (15 - r + 1) if mn == 'movmu.l' else r + 2
            sp = st.get('r15')
            if sp and sp[0] == 'S': st['r15'] = ('S', sp[1] + 4 * cnt)
            for rr in (range(r, 15) if mn == 'movmu.l' else range(0, r + 1)): st.pop(f'r{rr}', None)
        return
    if mn in ('sts.l', 'stc.l'):
        sp = st.get('r15')
        if ops[1] == '@-r15' and sp and sp[0] == 'S': st['r15'] = ('S', sp[1] - 4)
        return
    if mn in ('lds.l', 'ldc.l'):
        sp = st.get('r15')
        if ops[0] == '@r15+' and sp and sp[0] == 'S': st['r15'] = ('S', sp[1] + 4)
        return
    if mn in ('sts', 'stc', 'movt', 'movrt', 'clrmac', 'sett', 'clrt', 'nop', 'lds', 'ldc', 'nott'):
        if mn in ('sts', 'stc', 'movt', 'movrt') and ops and is_reg(ops[-1]): st.pop(ops[-1], None)
        return
    if mn == 'add':
        s, d = ops; dv = st.get(d)
        sv = ('C', imm(s)) if s.startswith('#') else st.get(s)
        if dv and dv[0] in ('S', 'P', 'C') and sv and sv[0] == 'C':
            setr(d, (dv[0], None if dv[1] is None else (dv[1] + sx(sv[1] & 0xFFFFFFFF, 32) if dv[0] != 'C' else (dv[1] + sv[1]) & 0xFFFFFFFF))); return
        if dv and dv[0] == 'C' and sv and sv[0] == 'P': setr(d, ('P', None if sv[1] is None else sv[1] + sx(dv[1], 32))); return
        if (dv and dv[0] == 'P') or (sv and sv[0] == 'P'):
            for x in (dv, sv):
                if x and x[0] == 'V': use_val(x, a, 'pointer index')
            setr(d, ('P', None)); return
        read_all(s, d); st.pop(d, None); return
    if mn == 'sub':
        s, d = ops; dv, sv = st.get(d), st.get(s)
        if dv and dv[0] == 'P' and sv and sv[0] == 'C': setr(d, ('P', None if dv[1] is None else dv[1] - sx(sv[1], 32))); return
        read_all(s, d); st.pop(d, None); return
    if mn in ('extu.b', 'extu.w', 'exts.b', 'exts.w'):
        s, d = ops; v = st.get(s)
        if v and v[0] == 'V':
            w = 8 if mn[-1] == 'b' else 16; pos = list(v[1])
            fill = pos[w - 1] if mn.startswith('exts') else frozenset()
            setr(d, ('V', tuple(pos[:w] + [fill] * (32 - w))))
        elif v and v[0] == 'C':
            w = 8 if mn[-1] == 'b' else 16; c = v[1] & ((1 << w) - 1)
            setr(d, ('C', (sx(c, w) & 0xFFFFFFFF) if mn.startswith('exts') else c))
        else: setr(d, None if not (v and v[0] == 'P') else v)
        return
    if mn in ('and', 'or', 'xor', 'tst'):
        s, d = ops
        sv = ('C', imm(s)) if s.startswith('#') else st.get(s)
        dv = st.get(d)
        if mn == 'tst':
            for x, y in ((sv, dv), (dv, sv)):
                if x and x[0] == 'V':
                    use_val(x, a, 'tst', y[1] if y and y[0] == 'C' else 0xFFFFFFFF)
            return
        if mn == 'and':
            if dv and dv[0] == 'V' and sv and sv[0] == 'C': setr(d, keep(dv, sv[1])); return
            if sv and sv[0] == 'V' and dv and dv[0] == 'C': setr(d, keep(sv, dv[1])); return
            if dv and dv[0] == 'C' and sv and sv[0] == 'C': setr(d, ('C', dv[1] & sv[1])); return
            if dv and dv[0] == 'V' and sv and sv[0] == 'V':
                setr(d, ('V', tuple(x | y for x, y in zip(dv[1], sv[1])))); return
            if dv and dv[0] == 'V' and s != d: setr(d, dv); return    # and with unknown: bits may survive
            if sv and sv[0] == 'V': setr(d, sv); return
            st.pop(d, None); return
        # or / xor
        if dv and dv[0] == 'V' and sv and sv[0] == 'C':
            setr(d, keep(dv, ~sv[1]) if mn == 'or' else dv); return
        if sv and sv[0] == 'V' and dv and dv[0] == 'C':
            setr(d, keep(sv, ~dv[1]) if mn == 'or' else sv); return
        if dv and dv[0] == 'C' and sv and sv[0] == 'C': setr(d, ('C', dv[1] | sv[1] if mn == 'or' else dv[1] ^ sv[1])); return
        vs = [x for x in (dv, sv) if x and x[0] == 'V']
        if vs:
            pos = [frozenset()] * 32
            for x in vs: pos = [p | q for p, q in zip(pos, x[1])]
            setr(d, ('V', tuple(pos))); return
        st.pop(d, None); return
    if mn in ('not', 'swap.b', 'swap.w'):
        s, d = ops; v = st.get(s)
        if v and v[0] == 'V':
            pos = list(v[1])
            if mn == 'swap.b': pos = pos[8:16] + pos[0:8] + pos[16:]
            if mn == 'swap.w': pos = pos[16:] + pos[:16]
            setr(d, ('V', tuple(pos)))
        else: st.pop(d, None)
        return
    SH = {'shll': 1, 'shll2': 2, 'shll8': 8, 'shll16': 16, 'shal': 1, 'shlr': -1, 'shlr2': -2, 'shlr8': -8, 'shlr16': -16, 'shar': -1}
    if mn in SH:
        d = ops[0]; v = st.get(d)
        if v and v[0] == 'V':
            if mn in ('shlr', 'shar', 'shll', 'shal'): use_val(v, a, mn + '(T)', 1 if mn in ('shlr', 'shar') else 1 << 31)
            setr(d, shift(v, SH[mn], mn == 'shar'))
        elif v and v[0] == 'C':
            c = v[1]; k = SH[mn]
            setr(d, ('C', (c << k) & 0xFFFFFFFF if k > 0 else (sx(c, 32) >> -k) & 0xFFFFFFFF if mn == 'shar' else c >> -k))
        else: st.pop(d, None)
        return
    if mn in ('shld', 'shad'):
        s, d = ops; v, c = st.get(d), st.get(s)
        if v and v[0] == 'V' and c and c[0] == 'C':
            k = sx(c[1] & 0xFFFFFFFF, 32)
            k = 0 if k <= -32 else k
            setr(d, shift(v, max(min(k, 31), -31), mn == 'shad')); return
        if v and v[0] == 'C' and c and c[0] == 'C':
            k = sx(c[1], 32); x = v[1]
            setr(d, ('C', (x << k) & 0xFFFFFFFF if k >= 0 else (sx(x, 32) >> -k) & 0xFFFFFFFF if mn == 'shad' else x >> -k)); return
        read_all(s, d); st.pop(d, None); return
    if mn in ('bld', 'bst', 'bset', 'bclr', 'bldnot', 'band', 'bor', 'bxor'):
        b = imm(ops[0]); d = ops[1]; v = st.get(d)
        if v and v[0] == 'V':
            if mn in ('bld', 'bldnot', 'band', 'bor', 'bxor'): use_val(v, a, mn, 1 << b)
            else: setr(d, keep(v, ~(1 << b)))
        elif v and v[0] == 'C' and mn in ('bset', 'bclr'):
            setr(d, ('C', v[1] | 1 << b if mn == 'bset' else v[1] & ~(1 << b)))
        elif mn in ('bst', 'bset', 'bclr'): st.pop(d, None)
        return
    if mn.endswith('.b') and mn[:-2] in ('bld', 'bst', 'bset', 'bclr', 'band', 'bor', 'bxor', 'bandnot', 'bornot', 'bldnot'):
        b = imm(ops[0]); t = addr_of(mem(ops[1]))
        if t and t[0] == 'P':
            if mn in ('bst.b', 'bset.b', 'bclr.b'): events.append((a, f'bit write into block +{t[1]}'))
            elif t[1] is None: events.append((a, f'{mn} via block pointer at unknown offset'))
            elif 0 <= t[1] < NBYTES: uses[(t[1], b)].add((a, mn))
        return
    if mn in ('cmp/eq', 'cmp/ge', 'cmp/gt', 'cmp/hi', 'cmp/hs', 'cmp/pl', 'cmp/pz', 'cmp/str', 'dt'):
        for o in ops:
            if is_reg(o):
                v = st.get(o)
                if v and v[0] == 'V': use_val(v, a, mn)
        if mn == 'dt': st.pop(ops[0], None)
        return
    if mn.startswith('f') or mn in ('pref',):
        for o in ops:
            if is_reg(o): read_all(o)
        return
    # default: conservative
    for o in ops:
        if is_reg(o):
            v = st.get(o)
            if v and v[0] == 'V': use_val(v, a, mn)
        m = mem(o) if o.startswith('@') else None
        if m:
            t = addr_of(m)
            if t and t[0] == 'P': events.append((a, f'{mn} {ops} touches block +{t[1]}'))
    if ops and is_reg(ops[-1]): st.pop(ops[-1], None)
    if mn not in ('mul.l', 'mulr', 'muls.w', 'mulu.w', 'dmuls.l', 'dmulu.l', 'mac.l', 'mac.w', 'div0s', 'div0u', 'div1',
                  'neg', 'negc', 'addc', 'addv', 'subc', 'subv', 'rotl', 'rotr', 'rotcl', 'rotcr', 'xtrct', 'divs', 'divu',
                  'clipu.b', 'clipu.w', 'clips.b', 'clips.w', 'trapa', 'sleep', 'resbank', 'rte', 'tas.b', 'and.b', 'or.b', 'xor.b', 'tst.b'):
        events.append((a, f'default-handled {mn} {ops}'))

def call(a, st, target, origin):
    if target is None:
        for r in ('r4', 'r5', 'r6', 'r7'):
            v = st.get(r)
            if v and v[0] == 'V': use_val(v, a, 'arg to unknown call'); events.append((a, 'block value passed to unknown call'))
            if v and v[0] == 'P': events.append((a, 'block pointer passed to unknown call'))
    ret = None
    if target == GETBLK:
        r4 = st.get('r4')
        if not (r4 and r4[0] == 'C'): events.append((a, 'call of 0x0C019D02 with unknown id'))
        ret = ('P', 0) if r4 and r4[0] == 'C' and r4[1] & 0xFF == BLKID else None
    elif target is not None:
        init = {}
        for r in ('r4', 'r5', 'r6', 'r7'):
            v = st.get(r)
            if v and v[0] in ('P', 'V'): init[r] = v
        sp = st.get('r15')
        if sp and sp[0] == 'S':
            for k, v in st.items():
                if isinstance(k, tuple) and k[1] >= sp[1] and v and v[0] in ('P', 'V') and k[1] - sp[1] < 64:
                    init[('s', k[1] - sp[1])] = v
        if init:
            init['r15'] = ('S', 0)
            callees[target].add(a)
            ret = analyse(target, init, a)
    for r in ('r0', 'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7'): st.pop(r, None)
    if ret is not None: st['r0'] = ret

callees = collections.defaultdict(set)
starts_id = {}

def step(a, st, origin):
    n, mn, ops, lit = ins[a]
    nxt = a + n
    if mn in DELAY:
        slot = nxt
        if mn in ('jsr', 'bsr', 'bsrf'):
            tv = None
            if mn == 'jsr':
                t = st.get(ops[0][1:]); tv = t[1] if t and t[0] == 'C' else None
            elif mn == 'bsr': tv = int(ops[0], 16)
            else:
                t = st.get(ops[0]); tv = (a + 4 + t[1]) & 0xFFFFFFFF if t and t[0] == 'C' else None
            if slot in ins: exec1(slot, st, origin)
            call(a, st, tv, origin)
            return [(slot + ins[slot][0] if slot in ins else slot + 2, st)], None
        if slot in ins and ins[slot][1] not in DELAY: exec1(slot, st, origin)
        after = slot + (ins[slot][0] if slot in ins else 2)
        if mn == 'bra': return [(int(ops[0], 16), st)], None
        if mn in ('bf.s', 'bt.s', 'bf/s', 'bt/s'): return [(int(ops[0], 16), st), (after, dict(st))], None
        if mn == 'rts': return [], st.get('r0')
        if mn == 'braf':
            t = st.get(ops[0])
            if t and t[0] == 'T':
                tbl = t[1]; out = []; lim = 256; i = 0
                while i < lim:
                    e = sx(int.from_bytes(bytes.fromhex(''.join(_raw(tbl + 2 * i))), 'big'), 16)
                    tgt = a + 4 + e
                    if tgt > tbl: lim = min(lim, (tgt - tbl) // 2)
                    out.append((tgt, dict(st))); i += 1
                return out, None
            events.append((a, f'braf {ops} unresolved (origin {origin:#x})')); return [], None
        if mn == 'jmp':
            t = st.get(ops[0][1:])
            if t and t[0] == 'C':
                call(a, st, t[1], origin); return [], st.get('r0')
            events.append((a, f'jmp unresolved (origin {origin:#x})')); return [], None
    if mn in ('jsr/n',):
        t = st.get(ops[0][1:]); call(a, st, t[1] if t and t[0] == 'C' else None, origin)
        return [(nxt, st)], None
    if mn in ('rts/n', 'rtv/n', 'rte'):
        if mn == 'rtv/n': return [], st.get(ops[0])
        return [], st.get('r0')
    if mn in ('bf', 'bt'): return [(int(ops[0], 16), st), (nxt, dict(st))], None
    if mn == 'mov.w' and ops and ops[0].startswith('@(r0,'):   # switch table: mova tbl,r0; mov.w @(r0,Rk),r0; braf r0
        r0 = st.get('r0'); rb = st.get(ops[0][5:-1])
        if r0 and r0[0] == 'C' and not (rb and rb[0] == 'P'):
            if rb and rb[0] == 'V': use_val(rb, a, 'switch index')
            st[ops[1]] = ('T', r0[1]); return [(nxt, st)], None
    exec1(a, st, origin)
    return [(nxt, st)], None

RAW = {}
def _raw(addr):
    base = addr & ~1
    if base in RAW: return RAW[base]
    return ['00', '00']

def build_raw():
    for ln in (l for f in LISTINGS for l in open(f)):
        m = LINE.match(ln)
        if not m:
            m2 = re.match(r'^\s*([0-9a-f]+):\t((?:[0-9a-f]{2} )+)', ln)
            if not m2: continue
            m = m2
        a = int(m.group(1), 16); bs = m.group(2).split()
        for i in range(0, len(bs), 2): RAW[a + i] = bs[i:i + 2]

build_raw()

# start points: every jsr/jsr/n whose target register was just loaded with 0x0C019D02
starts = []
for a, (n, mn, ops, lit) in ins.items():
    if lit == f'{GETBLK:x}' and mn == 'mov.l':
        starts.append(a)
print(f'{len(starts)} literal loads of 0x0C019D02')
addrs = sorted(ins)
idx = {a: i for i, a in enumerate(addrs)}
for s in sorted(starts):
    init = {'r15': ('S', 0)}
    for j in range(idx[s] - 1, max(idx[s] - 8, 0), -1):
        n_, mn_, ops_, _ = ins[addrs[j]]
        if mn_ == 'mov' and ops_[-1] == 'r4' and ops_[0].startswith('#'):
            init['r4'] = ('C', imm(ops_[0]) & 0xFF); break
    if 'r4' not in init: events.append((s, 'start: r4 not found by backward scan'))
    starts_id[s] = init.get('r4')
    analyse(s, init, s)

print('\n== bits read, by block offset (frame byte = offset + 1) ==')
for k in range(NBYTES):
    row = []
    for b in range(7, -1, -1):
        row.append(str(b) if uses.get((k, b)) else '.')
    sites = sorted({x for b in range(8) for x in uses.get((k, b), ())})
    print(f'off {k:2d} fb {k+1:2d}  read bits [{"".join(row)}]  {len(sites)} sites  ' +
          ' '.join(f'{x[0]:x}:{x[1]}' for x in sites[:12]))
print('starts:', ' '.join(f'{a:x}={v[1]:#x}' if v else f'{a:x}=?' for a, v in sorted(starts_id.items())))
print('\n== events ==')
for a, t in sorted(set(events)):
    if t.startswith('default-handled') and '--all' not in sys.argv: continue
    print(f'{a:#x} {t}')
print('\n== callees receiving block pointer/value ==')
for t, s in sorted(callees.items()): print(f'{t:#x} from {sorted(hex(x) for x in s)[:6]}')
