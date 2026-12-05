"""A small SH-2A interpreter for differential tests of TFT display code (test support only).

It steps big-endian SH-2A code from a TFT image (loaded at 0x0C000000) with a dictionary
as RAM outside the image, so a test can run a stock routine and our replacement on the same
inputs and compare every byte they write. This is the "differential emulation" gate of
``docs/PROGRAM.md`` phase 3d, like ``tests/h8sx_emu.py`` and ``tests/c674x_emu.py``: our
own interpreter, stepping a few routines; the stock bytes come only from the user's local
image. It has no host side effects: memory is the only I/O.

Only the instruction forms the modelled routines use are implemented. Any other halfword
raises :class:`ModelError`, so a gap cannot pass silently. Calls to addresses in
:attr:`Cpu.stubs` run a Python function instead (it sees the CPU and sets r0), which keeps
a test to the routine under study. A PC-relative load (``mov.w``/``mov.l @(disp,PC)``,
``mova``) in a delay slot raises :class:`ModelError` too: the real CPU does not compute it
from the slot's address (``analysis/tft/layout_state2.md`` §23). Not modelled: exceptions,
interrupts, the S bit, caches, FPU instructions other than ``sts``/``lds`` of FPSCR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

LOAD = 0x0C000000
MASK = 0xFFFFFFFF
#: PR value a test starts with; returning to it ends :meth:`Cpu.call`.
RETURN = 0xDEAD0000


class ModelError(RuntimeError):
    """The interpreter met an instruction outside its model."""


def _s8(value: int) -> int:
    return value - 0x100 if value & 0x80 else value


def _s16(value: int) -> int:
    return value - 0x10000 if value & 0x8000 else value


def _s32(value: int) -> int:
    return value - 0x100000000 if value & 0x80000000 else value


@dataclass
class Cpu:
    """One run: the image (read-only), RAM, registers and the T bit."""

    image: bytes
    ram: dict[int, int] = field(default_factory=dict)
    r: list[int] = field(default_factory=lambda: [0] * 15 + [0x0C3F0000])
    pc: int = 0
    pr: int = RETURN
    t: int = 0
    mach: int = 0
    macl: int = 0
    fpscr: int = 0x00040001
    fr: list[int] = field(default_factory=lambda: [0] * 16)  # FR0-FR15, IEEE single bits
    fpul: int = 0
    sr: int = 0
    gbr: int = 0
    vbr: int = 0
    stubs: dict[int, Callable[[Cpu], None]] = field(default_factory=dict)
    steps: int = 0

    # ----------------------------------------------------------------- memory
    def read8(self, address: int) -> int:
        if address in self.ram:
            return self.ram[address]
        offset = address - LOAD
        if 0 <= offset < len(self.image):
            return self.image[offset]
        return 0

    def read(self, address: int, size: int) -> int:
        if address % size:
            msg = f"misaligned {size}-byte read at 0x{address:08X}"
            raise ModelError(msg)
        return int.from_bytes(bytes(self.read8(address + i) for i in range(size)), "big")

    def write(self, address: int, value: int, size: int) -> None:
        if address % size:
            msg = f"misaligned {size}-byte write at 0x{address:08X}"
            raise ModelError(msg)
        for i, byte in enumerate((value & ((1 << 8 * size) - 1)).to_bytes(size, "big")):
            self.ram[address + i] = byte

    def push(self, value: int) -> None:
        self.r[15] = (self.r[15] - 4) & MASK
        self.write(self.r[15], value, 4)

    def pop(self) -> int:
        value = self.read(self.r[15], 4)
        self.r[15] = (self.r[15] + 4) & MASK
        return value

    # ------------------------------------------------------------------- runs
    def call(self, entry: int, limit: int = 1_000_000) -> None:
        """Run from ``entry`` until the routine returns to :data:`RETURN`."""
        self.pc, self.pr = entry, RETURN
        while self.pc != RETURN:
            self.step()
            if self.steps > limit:
                msg = f"more than {limit} steps"
                raise ModelError(msg)

    def step(self) -> None:
        """Execute one instruction (with its delay slot, for delayed branches)."""
        self.steps += 1
        pc = self.pc
        if pc in self.stubs:
            self.stubs[pc](self)
            self.pc = self.pr
            return
        op = self.read(pc, 2)
        target = self._execute(op, pc)
        if target is None:
            return
        destination, delayed = target
        if delayed:
            slot = self.read(pc + 2, 2)
            if self._execute(slot, pc + 2, in_slot=True) is not None:
                msg = f"branch in a delay slot at 0x{pc + 2:08X}"
                raise ModelError(msg)
        self.pc = destination

    # ------------------------------------------------------------- execution
    def _execute(  # noqa: C901, PLR0911, PLR0912, PLR0915 - one decoder table
        self, op: int, pc: int, *, in_slot: bool = False
    ) -> tuple[int, bool] | None:
        """Run ``op`` at ``pc``. Return ``(target, delayed)`` for a branch taken."""
        r = self.r
        top, n, m, low = op >> 12, (op >> 8) & 15, (op >> 4) & 15, op & 15
        nxt = pc + 2
        if not in_slot:
            self.pc = nxt
        elif top in (9, 0xD) or op & 0xFF00 == 0xC700:
            # The real CPU does not run a PC-relative load in a delay slot as the slot's
            # own address would give (layout_state2.md §23): refuse it, never model it.
            msg = f"PC-relative load in a delay slot at 0x{pc:08X}"
            raise ModelError(msg)
        if op == 0x0009:  # nop
            return None
        if op == 0x000B:  # rts
            return self.pr, True
        if op == 0x006B:  # rts/n
            return self.pr, False
        if top == 0:
            if low == 0:  # movi20 #imm20,Rn (4 bytes)
                low16 = self.read(pc + 2, 2)
                value = (m << 16) | low16
                r[n] = (value - 0x100000 if value & 0x80000 else value) & MASK
                self.pc = pc + 4
                return None
            sub = op & 0xFF
            if sub == 0x23:  # braf Rm
                return (pc + 4 + r[n]) & MASK, True
            if op == 0x0008:  # clrt
                self.t = 0
                return None
            if op == 0x0018:  # sett
                self.t = 1
                return None
            if sub == 0x29:  # movt Rn
                r[n] = self.t
                return None
            if sub == 0x7B:  # rtv/n Rm: r0 = Rm, return
                r[0] = r[n]
                return self.pr, False
            if low == 7:  # mul.l Rm,Rn
                self.macl = (r[n] * r[m]) & MASK
                return None
            if sub == 0x6A:  # sts fpscr,Rn
                r[n] = self.fpscr
                return None
            if sub == 0x2A:  # sts pr,Rn
                r[n] = self.pr
                return None
            if sub == 0x0A:  # sts mach,Rn
                r[n] = self.mach
                return None
            if sub == 0x1A:  # sts macl,Rn
                r[n] = self.macl
                return None
            if low in (4, 5, 6):  # mov.x Rm,@(r0,Rn)
                size = 1 << (low - 4)
                self.write((r[0] + r[n]) & MASK, r[m], size)
                return None
            if low in (0xC, 0xD, 0xE):  # mov.x @(r0,Rm),Rn
                size = 1 << (low - 0xC)
                r[n] = self._extend(self.read((r[0] + r[m]) & MASK, size), size)
                return None
        if top == 1:  # mov.l Rm,@(disp,Rn)
            self.write((r[n] + 4 * low) & MASK, r[m], 4)
            return None
        if top == 2:
            if low in (0, 1, 2):  # mov.x Rm,@Rn
                self.write(r[n], r[m], 1 << low)
                return None
            if low in (4, 5, 6):  # mov.x Rm,@-Rn
                size = 1 << (low - 4)
                r[n] = (r[n] - size) & MASK
                self.write(r[n], r[m], size)
                return None
            if low == 8:  # tst Rm,Rn
                self.t = int(r[n] & r[m] == 0)
                return None
            if low == 9:  # and Rm,Rn
                r[n] &= r[m]
                return None
            if low == 0xA:  # xor Rm,Rn
                r[n] ^= r[m]
                return None
            if low == 0xB:  # or Rm,Rn
                r[n] |= r[m]
                return None
            if low == 0xC:  # cmp/str Rm,Rn: T = 1 when any byte of the two is equal
                both = r[n] ^ r[m]
                self.t = int(any((both >> s) & 0xFF == 0 for s in (0, 8, 16, 24)))
                return None
            if low == 0xD:  # xtrct Rm,Rn
                r[n] = ((r[m] << 16) | (r[n] >> 16)) & MASK
                return None
            if low == 0xE:  # mulu.w Rm,Rn
                self.macl = ((r[n] & 0xFFFF) * (r[m] & 0xFFFF)) & MASK
                return None
            if low == 0xF:  # muls.w Rm,Rn
                self.macl = (_s16(r[n] & 0xFFFF) * _s16(r[m] & 0xFFFF)) & MASK
                return None
        if top == 3:
            if low == 1:  # the 32-bit @(disp12,Rn) moves
                if in_slot:
                    msg = f"32-bit instruction in a delay slot at 0x{pc:08X}"
                    raise ModelError(msg)
                self._disp12(n, m, self.read(pc + 2, 2), pc)
                self.pc = pc + 4
                return None
            a, b = _s32(r[n]), _s32(r[m])
            if low == 0:  # cmp/eq
                self.t = int(r[n] == r[m])
                return None
            if low == 2:  # cmp/hs
                self.t = int(r[n] >= r[m])
                return None
            if low == 3:  # cmp/ge
                self.t = int(a >= b)
                return None
            if low == 6:  # cmp/hi
                self.t = int(r[n] > r[m])
                return None
            if low == 7:  # cmp/gt
                self.t = int(a > b)
                return None
            if low == 8:  # sub
                r[n] = (r[n] - r[m]) & MASK
                return None
            if low == 0xC:  # add
                r[n] = (r[n] + r[m]) & MASK
                return None
            if low == 0xD:  # dmuls.l
                product = (a * b) & 0xFFFFFFFFFFFFFFFF
                self.mach, self.macl = product >> 32, product & MASK
                return None
        if top == 4:
            sub = op & 0xFF
            if sub == 0xF0:  # movmu.l Rn,@-r15: PR, then r14 down to Rn
                self.push(self.pr)
                for k in range(14, n - 1, -1):
                    self.push(r[k])
                return None
            if sub == 0xF4:  # movmu.l @r15+,Rn: Rn up to r14, then PR
                for k in range(n, 15):
                    r[k] = self.pop()
                self.pr = self.pop()
                return None
            if sub == 0x12 and n == 15:  # sts.l macl,@-r15
                self.push(self.macl)
                return None
            if sub == 0x02 and n == 15:  # sts.l mach,@-r15
                self.push(self.mach)
                return None
            if sub == 0x22 and n == 15:  # sts.l pr,@-r15
                self.push(self.pr)
                return None
            if sub == 0x16 and n == 15:  # lds.l @r15+,macl
                self.macl = self.pop()
                return None
            if sub == 0x06 and n == 15:  # lds.l @r15+,mach
                self.mach = self.pop()
                return None
            if sub == 0x26 and n == 15:  # lds.l @r15+,pr
                self.pr = self.pop()
                return None
            if sub == 0x6A:  # lds Rm,fpscr
                self.fpscr = r[n] & 0x003FFFFF
                return None
            if sub == 0x4B:  # jsr/n @Rm
                self.pr = nxt
                return r[n], False
            if sub == 0x0B:  # jsr @Rm
                self.pr = pc + 4
                return r[n], True
            if sub == 0x2B:  # jmp @Rm
                return r[n], True
            if sub == 0x11:  # cmp/pz
                self.t = int(_s32(r[n]) >= 0)
                return None
            if sub == 0x15:  # cmp/pl
                self.t = int(_s32(r[n]) > 0)
                return None
            if sub == 0x10:  # dt
                r[n] = (r[n] - 1) & MASK
                self.t = int(r[n] == 0)
                return None
            if sub == 0x00:  # shll
                self.t, r[n] = r[n] >> 31, (r[n] << 1) & MASK
                return None
            if sub == 0x01:  # shlr
                self.t, r[n] = r[n] & 1, r[n] >> 1
                return None
            if sub == 0x08:  # shll2
                r[n] = (r[n] << 2) & MASK
                return None
            if sub == 0x09:  # shlr2
                r[n] >>= 2
                return None
            if sub == 0x04:  # rotl
                self.t = r[n] >> 31
                r[n] = ((r[n] << 1) | self.t) & MASK
                return None
            shifts = {0x18: 8, 0x28: 16, 0x19: -8, 0x29: -16}
            if sub in shifts:  # shll8/16, shlr8/16
                k = shifts[sub]
                r[n] = (r[n] << k) & MASK if k > 0 else r[n] >> -k
                return None
            if sub == 0x20:  # shal
                self.t, r[n] = r[n] >> 31, (r[n] << 1) & MASK
                return None
            if sub == 0x21:  # shar
                self.t, r[n] = r[n] & 1, (_s32(r[n]) >> 1) & MASK
                return None
            if sub == 0x05:  # rotr
                self.t = r[n] & 1
                r[n] = (r[n] >> 1) | (self.t << 31)
                return None
            if sub == 0x24:  # rotcl
                carry = r[n] >> 31
                r[n] = ((r[n] << 1) | self.t) & MASK
                self.t = carry
                return None
            if sub == 0x25:  # rotcr
                carry = r[n] & 1
                r[n] = (r[n] >> 1) | (self.t << 31)
                self.t = carry
                return None
            if sub in (0x8B, 0x9B, 0xAB):  # mov.x r0,@Rn+
                size = {0x8B: 1, 0x9B: 2, 0xAB: 4}[sub]
                self.write(r[n], r[0], size)
                r[n] = (r[n] + size) & MASK
                return None
            if sub in (0xCB, 0xDB, 0xEB):  # mov.x @-Rm,r0
                size = {0xCB: 1, 0xDB: 2, 0xEB: 4}[sub]
                r[n] = (r[n] - size) & MASK
                r[0] = self._extend(self.read(r[n], size), size)
                return None
            if sub == 0x80:  # mulr r0,Rn
                r[n] = (r[0] * r[n]) & MASK
                return None
            if sub in {0x84, 0x94}:  # divu / divs r0,Rn (SH-2A): Rn = Rn / r0, toward 0
                if r[0] == 0:
                    msg = f"division by zero at 0x{pc:08X}"
                    raise ModelError(msg)
                if sub == 0x84:
                    r[n] = r[n] // r[0]
                else:
                    a_, b_ = _s32(r[n]), _s32(r[0])
                    q = abs(a_) // abs(b_)
                    r[n] = (-q if (a_ < 0) != (b_ < 0) else q) & MASK
                return None
            if low in (0xC, 0xD):  # shad / shld Rm,Rn
                shift = _s32(r[m])
                if shift >= 0:
                    r[n] = (r[n] << (shift & 31)) & MASK
                elif low == 0xC:
                    r[n] = (_s32(r[n]) >> ((-shift) & 31 or 32)) & MASK
                else:
                    r[n] = r[n] >> ((-shift) & 31 or 32)
                return None
        if top == 5:  # mov.l @(disp,Rm),Rn
            r[n] = self.read((r[m] + 4 * low) & MASK, 4)
            return None
        if top == 6:
            if low in (0, 1, 2):  # mov.x @Rm,Rn
                r[n] = self._extend(self.read(r[m], 1 << low), 1 << low)
                return None
            if low == 3:  # mov
                r[n] = r[m]
                return None
            if low == 7:  # not
                r[n] = ~r[m] & MASK
                return None
            if low == 8:  # swap.b
                r[n] = (r[m] & 0xFFFF0000) | ((r[m] & 0xFF) << 8) | ((r[m] >> 8) & 0xFF)
                return None
            if low == 9:  # swap.w
                r[n] = ((r[m] << 16) | (r[m] >> 16)) & MASK
                return None
            if low == 0xB:  # neg
                r[n] = (-r[m]) & MASK
                return None
            if low in (4, 5, 6):  # mov.x @Rm+,Rn
                size = 1 << (low - 4)
                value = self._extend(self.read(r[m], size), size)
                if n != m:
                    r[m] = (r[m] + size) & MASK
                r[n] = value
                return None
            if low == 0xC:  # extu.b
                r[n] = r[m] & 0xFF
                return None
            if low == 0xD:  # extu.w
                r[n] = r[m] & 0xFFFF
                return None
            if low == 0xE:  # exts.b
                r[n] = _s8(r[m] & 0xFF) & MASK
                return None
            if low == 0xF:  # exts.w
                r[n] = _s16(r[m] & 0xFFFF) & MASK
                return None
        if top == 7:  # add #imm,Rn
            r[n] = (r[n] + _s8(op & 0xFF)) & MASK
            return None
        if top == 8:
            if n == 0:  # mov.b r0,@(disp,Rm)
                self.write((r[m] + low) & MASK, r[0], 1)
                return None
            if n == 1:  # mov.w r0,@(disp,Rm)
                self.write((r[m] + 2 * low) & MASK, r[0], 2)
                return None
            if n == 4:  # mov.b @(disp,Rm),r0
                r[0] = self._extend(self.read((r[m] + low) & MASK, 1), 1)
                return None
            if n == 5:  # mov.w @(disp,Rm),r0
                r[0] = self._extend(self.read((r[m] + 2 * low) & MASK, 2), 2)
                return None
            if n == 7 and low & 8:  # bld #imm3,Rm
                self.t = (r[m] >> (low & 7)) & 1
                return None
            if n == 8:  # cmp/eq #imm,r0
                self.t = int(r[0] == _s8(op & 0xFF) & MASK)
                return None
            if n in (9, 0xB, 0xD, 0xF):  # bt, bf, bt/s, bf/s
                taken = self.t == (1 if n in (9, 0xD) else 0)
                delayed = n in (0xD, 0xF)
                if taken:
                    return pc + 4 + 2 * _s8(op & 0xFF), delayed
                if delayed:  # not taken: the slot still runs
                    return pc + 4, True
                return None
        if top == 9:  # mov.w @(disp,PC),Rn
            r[n] = _s16(self.read(pc + 4 + 2 * (op & 0xFF), 2)) & MASK
            return None
        if top in (0xA, 0xB):  # bra, bsr
            displacement = (op & 0xFFF) - ((op & 0x800) << 1)
            if top == 0xB:
                self.pr = pc + 4
            return pc + 4 + 2 * displacement, True
        if top == 0xC:
            if n == 7:  # mova @(disp,PC),r0
                r[0] = (pc & ~3) + 4 + 4 * (op & 0xFF)
                return None
            if n == 8:  # tst #imm,r0
                self.t = int(r[0] & (op & 0xFF) == 0)
                return None
            if n == 9:  # and #imm,r0
                r[0] &= op & 0xFF
                return None
            if n == 0xA:  # xor #imm,r0
                r[0] ^= op & 0xFF
                return None
            if n == 0xB:  # or #imm,r0
                r[0] |= op & 0xFF
                return None
        if top == 0xD:  # mov.l @(disp,PC),Rn
            r[n] = self.read((pc & ~3) + 4 + 4 * (op & 0xFF), 4)
            return None
        if top == 0xE:  # mov #imm,Rn
            r[n] = _s8(op & 0xFF) & MASK
            return None
        if self._system(op, pc, in_slot=in_slot) or self._fpu(op):
            return None
        msg = f"0x{op:04X} at 0x{pc:08X} is outside the model"
        raise ModelError(msg)

    def _fpu(self, op: int) -> bool:  # noqa: C901, PLR0911, PLR0912, PLR0915 - one decoder table
        """The single-precision FPU forms stock drawing code uses (the alpha blend of the
        scaled glyph routine 0x0C049B98): FPSCR.PR = SZ = 0 only. Results are rounded as
        FPSCR.RM says (0 nearest, 1 towards zero), and with FPSCR.DN set a denormal reads
        and is written as zero, as the SH-2A manual describes. Return whether ``op`` was one."""
        r, fr = self.r, self.fr
        top, n, m, low = op >> 12, (op >> 8) & 15, (op >> 4) & 15, op & 15
        sub = op & 0xFF
        if top == 4 and sub == 0x5A:  # lds Rm,fpul
            self.fpul = r[n]
            return True
        if top == 0 and sub == 0x5A:  # sts fpul,Rn
            r[n] = self.fpul
            return True
        if top == 4 and sub == 0x52:  # sts.l fpul,@-Rn
            r[n] = (r[n] - 4) & MASK
            self.write(r[n], self.fpul, 4)
            return True
        if top == 4 and sub == 0x56:  # lds.l @Rm+,fpul
            self.fpul = self.read(r[n], 4)
            r[n] = (r[n] + 4) & MASK
            return True
        if top != 0xF:
            return False
        if self.fpscr & 0x00180000:
            msg = f"FPSCR 0x{self.fpscr:08X}: only single precision, 32-bit fmov, is modelled"
            raise ModelError(msg)
        if low == 0xC:  # fmov FRm,FRn
            fr[n] = fr[m]
        elif low == 8:  # fmov.s @Rm,FRn
            fr[n] = self.read(r[m], 4)
        elif low == 9:  # fmov.s @Rm+,FRn
            fr[n] = self.read(r[m], 4)
            r[m] = (r[m] + 4) & MASK
        elif low == 0xA:  # fmov.s FRm,@Rn
            self.write(r[n], fr[m], 4)
        elif low == 0xB:  # fmov.s FRm,@-Rn
            r[n] = (r[n] - 4) & MASK
            self.write(r[n], fr[m], 4)
        elif low in {0, 1, 2, 3}:  # fadd, fsub, fmul, fdiv FRm,FRn
            a, b = self._f(fr[n]), self._f(fr[m])
            if low == 3 and b == 0:
                msg = "fdiv by zero"
                raise ModelError(msg)
            fr[n] = self._round((a + b, a - b, a * b, a / b if b else a)[low])
        elif low == 0xE:  # fmac FR0,FRm,FRn: FR0 x FRm + FRn, rounded once
            fr[n] = self._round(self._f(fr[0]) * self._f(fr[m]) + self._f(fr[n]))
        elif low == 4:  # fcmp/eq FRm,FRn
            self.t = int(self._f(fr[n]) == self._f(fr[m]))
        elif low == 5:  # fcmp/gt FRm,FRn
            self.t = int(self._f(fr[n]) > self._f(fr[m]))
        elif sub == 0x2D:  # float fpul,FRn
            fr[n] = self._round(Fraction(_s32(self.fpul)))
        elif sub == 0x3D:  # ftrc FRm,fpul: towards zero, saturated
            value = int(self._f(fr[n]))
            self.fpul = max(-0x80000000, min(0x7FFFFFFF, value)) & MASK
        elif sub == 0x4D:  # fneg FRn
            fr[n] ^= 0x80000000
        elif sub == 0x5D:  # fabs FRn
            fr[n] &= 0x7FFFFFFF
        elif sub in {0x8D, 0x9D}:  # fldi0 / fldi1 FRn
            fr[n] = 0 if sub == 0x8D else 0x3F800000
        elif sub == 0x1D:  # flds FRm,fpul
            self.fpul = fr[n]
        elif sub == 0x0D:  # fsts fpul,FRn
            fr[n] = self.fpul
        else:
            return False
        return True

    @staticmethod
    def _f(bits: int) -> Fraction:
        """The exact value of an IEEE single (a denormal is zero; NaN and infinity refused)."""
        exponent, mantissa = (bits >> 23) & 0xFF, bits & 0x7FFFFF
        if exponent == 0xFF:
            msg = f"FPU operand 0x{bits:08X} is not finite"
            raise ModelError(msg)
        if exponent == 0:
            return Fraction(0)
        value = Fraction(0x800000 | mantissa) * Fraction(2) ** (exponent - 150)
        return -value if bits >> 31 else value

    def _round(self, value: Fraction) -> int:
        """``value`` as an IEEE single, rounded as FPSCR.RM says (a denormal result is 0)."""
        sign = 0x80000000 if value < 0 else 0
        size = abs(value)
        if size == 0:
            return 0
        exponent = size.numerator.bit_length() - size.denominator.bit_length()
        if Fraction(2) ** exponent > size:
            exponent -= 1
        if exponent < -126:
            return sign
        scaled = size / Fraction(2) ** (exponent - 23)
        whole = int(scaled)
        rest = scaled - whole
        if self.fpscr & 3 == 0 and (
            rest > Fraction(1, 2) or (rest == Fraction(1, 2) and whole & 1)
        ):
            whole += 1
        if whole == 0x1000000:
            whole, exponent = 0x800000, exponent + 1
        if exponent > 127:
            return sign | (0x7F7FFFFF if self.fpscr & 3 else 0x7F800000)
        return sign | (exponent + 127) << 23 | (whole & 0x7FFFFF)

    def _system(self, op: int, pc: int, *, in_slot: bool) -> bool:  # noqa: C901, PLR0911, PLR0912, PLR0915
        """The forms stock start-up code uses (reset to the drawing context, §21 of
        ``layout_state2.md``): system registers, GBR-relative moves, bit operations,
        ``movi20s`` and the carry arithmetic. Return whether ``op`` was one of them."""
        r = self.r
        top, n, m, low = op >> 12, (op >> 8) & 15, (op >> 4) & 15, op & 15
        sub = op & 0xFF
        if (top, low) in {(0, 1), (3, 9)}:  # movi20s; the @(disp12,Rn) bit operations
            if in_slot:
                msg = f"32-bit instruction in a delay slot at 0x{pc:08X}"
                raise ModelError(msg)
            second = self.read(pc + 2, 2)
            self.pc = pc + 4
            if top == 0:  # movi20s #imm20,Rn: the sign-extended imm20, shifted left 8
                value = (m << 16) | second
                r[n] = ((value - 0x100000 if value & 0x80000 else value) << 8) & MASK
                return True
            return self._bit_disp12(n, m & 7, second, pc)
        system = {0x02: "sr", 0x12: "gbr", 0x22: "vbr"}
        if top == 0 and sub in system:  # stc sr/gbr/vbr,Rn
            r[n] = getattr(self, system[sub])
            return True
        if top == 4 and sub - 0x0C in system:  # ldc Rm,sr/gbr/vbr
            setattr(self, system[sub - 0x0C], r[n])
            return True
        if top == 4 and sub == 0x13:  # stc.l gbr,@-Rn
            r[n] = (r[n] - 4) & MASK
            self.write(r[n], self.gbr, 4)
            return True
        if top == 4 and sub == 0x17:  # ldc.l @Rm+,gbr
            self.gbr = self.read(r[n], 4)
            r[n] = (r[n] + 4) & MASK
            return True
        if top == 3 and low in {0xA, 0xE}:  # subc / addc Rm,Rn: T is the borrow / carry
            total = r[n] - r[m] - self.t if low == 0xA else r[n] + r[m] + self.t
            self.t = int(not 0 <= total <= MASK)
            r[n] = total & MASK
            return True
        if top == 6 and low == 0xA:  # negc Rm,Rn
            total = -r[m] - self.t
            self.t = int(total < 0)
            r[n] = total & MASK
            return True
        if top == 8 and (n == 6 or (n == 7 and not low & 8)):  # bclr/bset/bst #imm3,Rn
            bit = 1 << (low & 7)
            if n == 7:
                r[m] = (r[m] & ~bit) | (bit if self.t else 0)
            else:
                r[m] = r[m] | bit if low & 8 else r[m] & ~bit
            return True
        if top == 0xC and n in {0, 1, 2, 4, 5, 6}:  # mov.x r0,@(disp,gbr) and back
            size = 1 << (n & 3)
            address = (self.gbr + size * (op & 0xFF)) & MASK
            if n < 4:
                self.write(address, r[0], size)
            else:
                r[0] = self._extend(self.read(address, size), size)
            return True
        if top == 0xC and n >= 0xC:  # tst.b / and.b / xor.b / or.b #imm,@(r0,gbr)
            address, imm = (self.gbr + r[0]) & MASK, op & 0xFF
            byte = self.read(address, 1)
            if n == 0xC:
                self.t = int(byte & imm == 0)
            else:
                self.write(address, {0xD: byte & imm, 0xE: byte ^ imm, 0xF: byte | imm}[n], 1)
            return True
        return False

    def _bit_disp12(self, n: int, imm: int, second: int, pc: int) -> bool:
        """SH-2A ``0011nnnn0iii1001 kkkkdddddddddddd``: k = 0 ``bclr.b``, 1 ``bset.b``,
        2 ``bst.b``, 3 ``bld.b`` of bit iii of the byte at Rn + disp (unscaled)."""
        kind, address = second >> 12, (self.r[n] + (second & 0xFFF)) & MASK
        byte, bit = self.read(address, 1), 1 << imm
        if kind == 3:
            self.t = int(bool(byte & bit))
        elif kind in {0, 1, 2}:
            on = kind == 1 or (kind == 2 and self.t)
            self.write(address, byte | bit if on else byte & ~bit, 1)
        else:
            first = 0x3009 | n << 8 | imm << 4
            msg = f"0x{first:04X} {second:04X} at 0x{pc:08X} is outside the model"
            raise ModelError(msg)
        return True

    def _disp12(self, n: int, m: int, second: int, pc: int) -> None:
        """SH-2A ``0011nnnnmmmm0001 kkkkdddddddddddd``: k = 0-2 ``mov.b/w/l Rm,@(disp,Rn)``,
        4-6 ``mov.b/w/l @(disp,Rm),Rn`` (sign-extended), 8-9 ``movu.b/w @(disp,Rm),Rn``
        (zero-extended); the 12-bit disp is unsigned and scaled by the size."""
        kind, disp = second >> 12, second & 0xFFF
        r = self.r
        if kind in {0, 1, 2}:
            size = 1 << kind
            self.write((r[n] + disp * size) & MASK, r[m], size)
        elif kind in {4, 5, 6}:
            size = 1 << (kind - 4)
            r[n] = self._extend(self.read((r[m] + disp * size) & MASK, size), size)
        elif kind in {8, 9}:
            size = 1 << (kind - 8)
            r[n] = self.read((r[m] + disp * size) & MASK, size)
        else:
            msg = (
                f"0x{0x3001 | n << 8 | m << 4:04X} {second:04X} at 0x{pc:08X} is outside the model"
            )
            raise ModelError(msg)

    @staticmethod
    def _extend(value: int, size: int) -> int:
        bits = 8 * size
        return (value - (1 << bits) if value >> (bits - 1) else value) & MASK
