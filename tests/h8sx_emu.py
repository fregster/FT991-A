"""A small H8SX interpreter for golden tests: the instruction forms WS7's menu patches touch.

It runs real bytes from a decoded MAIN image (flash) with a dictionary as RAM, so a test
can compare stock and patched code paths for every input value. N, Z and C are tracked
(V is not, and nothing modelled reads it). Any byte pattern outside the model
raises :class:`ModelError`, so a gap cannot pass silently. Test support only.

Registers: ``er[n]`` are the eight 32-bit registers. Byte registers use the H8 numbering
in instruction fields: 0-7 are r0h-r7h, 8-15 are r0l-r7l. Word registers 0-7 are r0-r7,
8-15 are e0-e7.
"""

from __future__ import annotations

from dataclasses import dataclass, field

H, N, Z, C = 0x20, 0x08, 0x04, 0x01
FLASH_END = 0x80000
#: 8-bit branches: opcode -> mnemonic (bra, bcc, bcs, bne, beq, bmi).
_BRANCHES = {0x40: "bra", 0x44: "bcc", 0x45: "bcs", 0x46: "bne", 0x47: "beq", 0x4B: "bmi"}
#: 16-bit branches (58 c0 d16): condition nibble -> the same mnemonics.
_BRANCHES16 = {0x0: "bra", 0x4: "bcc", 0x5: "bcs", 0x6: "bne", 0x7: "beq", 0xB: "bmi"}


class ModelError(RuntimeError):
    """The interpreter met an instruction outside its model."""


@dataclass
class Cpu:
    """One run: flash image, RAM, registers and CCR."""

    image: bytes
    pc: int
    ram: dict[int, int] = field(default_factory=dict)
    er: list[int] = field(default_factory=lambda: [0] * 7 + [0xFFC000])
    ccr: int = 0

    # ----------------------------------------------------------------- memory
    def read8(self, address: int) -> int:
        if address < FLASH_END:
            return self.image[address]
        return self.ram.get(address, 0)

    def read(self, address: int, size: int) -> int:
        return int.from_bytes(bytes(self.read8(address + i) for i in range(size)), "big")

    def write(self, address: int, value: int, size: int) -> None:
        for i, byte in enumerate(value.to_bytes(size, "big")):
            self.ram[address + i] = byte

    def push(self, value: int) -> None:
        self.er[7] -= 4
        self.write(self.er[7], value, 4)

    def pop(self) -> int:
        value = self.read(self.er[7], 4)
        self.er[7] += 4
        return value

    # -------------------------------------------------------------- registers
    def r8(self, n: int) -> int:
        return (self.er[n & 7] >> (0 if n & 8 else 8)) & 0xFF

    def set_r8(self, n: int, value: int) -> None:
        shift = 0 if n & 8 else 8
        self.er[n & 7] = (self.er[n & 7] & ~(0xFF << shift)) | ((value & 0xFF) << shift)

    def r16(self, n: int) -> int:
        return (self.er[n & 7] >> (16 if n & 8 else 0)) & 0xFFFF

    def set_r16(self, n: int, value: int) -> None:
        shift = 16 if n & 8 else 0
        self.er[n & 7] = (self.er[n & 7] & ~(0xFFFF << shift)) | ((value & 0xFFFF) << shift)

    # ------------------------------------------------------------------ flags
    @property
    def z(self) -> bool:
        return bool(self.ccr & Z)

    @property
    def c(self) -> bool:
        return bool(self.ccr & C)

    @property
    def n(self) -> bool:
        return bool(self.ccr & N)

    def _flags(self, *, zero: bool, carry: bool | None = None, neg: bool = False) -> None:
        self.ccr = (self.ccr | Z) if zero else (self.ccr & ~Z)
        self.ccr = (self.ccr | N) if neg else (self.ccr & ~N)
        if carry is not None:
            self.ccr = (self.ccr | C) if carry else (self.ccr & ~C)

    def _sub(self, a: int, b: int, bits: int, borrow: int = 0) -> int:
        """``a - b - borrow`` with Z and C set; returns the truncated result."""
        mask = (1 << bits) - 1
        result = (a - b - borrow) & mask
        self._flags(zero=result == 0, carry=a < b + borrow, neg=bool(result >> (bits - 1)))
        return result

    def _add(self, a: int, b: int, bits: int, carry: int = 0) -> int:
        """``a + b + carry`` with Z, N, C and (for bytes) H set; returns the result."""
        mask = (1 << bits) - 1
        result = (a + b + carry) & mask
        self._flags(zero=result == 0, carry=a + b + carry > mask, neg=bool(result >> (bits - 1)))
        half = (a & 0xF) + (b & 0xF) + carry > 0xF
        self.ccr = (self.ccr | H) if half else (self.ccr & ~H)
        return result

    def _daa(self, n: int) -> None:
        """Decimal adjust after an add, from C and H as the add left them."""
        value = self.r8(n)
        adjust = 0x06 if self.ccr & H or value & 0xF > 9 else 0
        carry = self.c or value > 0x99
        adjust |= 0x60 if carry else 0
        result = (value + adjust) & 0xFF
        self.set_r8(n, result)
        self._flags(zero=result == 0, carry=carry, neg=bool(result & 0x80))

    def _divxu(self, rs: int, rd: int) -> None:
        """divxu.b: 16-bit rd by 8-bit rs; N = divisor bit 7, Z = divisor zero."""
        divisor = self.r8(rs)
        if not divisor:
            msg = f"0x{self.pc:X}: divxu.b by zero"
            raise ModelError(msg)
        quotient, remainder = divmod(self.r16(rd), divisor)
        if quotient > 0xFF:
            msg = f"0x{self.pc:X}: divxu.b quotient {quotient} overflows a byte"
            raise ModelError(msg)
        self.set_r16(rd, remainder << 8 | quotient)
        self._flags(zero=False, neg=bool(divisor & 0x80))

    def _taken(self, mnemonic: str) -> bool:
        return {
            "bra": True,
            "bcc": not self.c,
            "bcs": self.c,
            "bne": not self.z,
            "beq": self.z,
            "bmi": self.n,
        }[mnemonic]

    def _unknown(self) -> None:
        msg = f"0x{self.pc:X}: {bytes(self.read8(self.pc + i) for i in range(8)).hex()}"
        raise ModelError(msg + " is not modelled")

    # ------------------------------------------------------------- execution
    def step(self) -> None:  # noqa: C901, PLR0912, PLR0915 - one branch per opcode
        """Execute one instruction."""
        pc = self.pc
        op, b1 = self.read8(pc), self.read8(pc + 1)
        hi, lo = b1 >> 4, b1 & 0x0F
        size = 2
        if op in _BRANCHES:
            disp = b1 - 0x100 if b1 & 0x80 else b1
            if self._taken(_BRANCHES[op]):
                self.pc = pc + 2 + disp
                return
        elif op == 0x58 and not lo and hi in _BRANCHES16:  # 16-bit branch
            disp = self.read(pc + 2, 2)
            disp -= 0x10000 if disp & 0x8000 else 0
            if self._taken(_BRANCHES16[hi]):
                self.pc = pc + 4 + disp
                return
            size = 4
        elif op == 0x0E:  # addx rs,rd (Z only cleared, as the H8 does)
            zero = self.z
            self.set_r8(lo, self._add(self.r8(lo), self.r8(hi), 8, int(self.c)))
            self.ccr = self.ccr if zero and not self.r8(lo) else self.ccr & ~Z
        elif op == 0x0F and hi == 0:  # daa rd
            self._daa(lo)
        elif op == 0x0D:  # mov.w rs,rd
            self.set_r16(lo, self.r16(hi))
            self._flags(zero=self.r16(lo) == 0, neg=bool(self.r16(lo) & 0x8000))
        elif op == 0x6D and hi in {0x7, 0xF} and lo < 8:  # mov.w @er7+,rd / mov.w rs,@-er7
            if hi == 0xF:
                self.er[7] -= 2
                self.write(self.er[7], self.r16(lo), 2)
            else:
                self.set_r16(lo, self.read(self.er[7], 2))
                self.er[7] += 2
            value = self.r16(lo)
            self._flags(zero=value == 0, neg=bool(value & 0x8000))
        elif op in {0x10, 0x11} and hi == 4:  # shll.b / shlr.b #2,rd
            value = self.r8(lo) << 2 & 0xFF if op == 0x10 else self.r8(lo) >> 2
            self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif op == 0x11 and hi in {1, 3}:  # shlr.w rd / shlr.l erd
            value = self.r16(lo) if hi == 1 else self.er[lo & 7]
            result = value >> 1
            if hi == 1:
                self.set_r16(lo, result)
            else:
                self.er[lo & 7] = result
            self._flags(zero=result == 0, carry=bool(value & 1))
        elif op == 0x6C and not hi & 8:  # mov.b @ers+,rd
            value = self.read8(self.er[hi & 7] & 0xFFFFFF)
            self.er[hi & 7] = (self.er[hi & 7] + 1) & 0xFFFFFFFF
            self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif op == 0x01 and b1 == 0x73 and self.read8(pc + 2) == 0x6C and self.read8(pc + 3) & 0x80:
            b3 = self.read8(pc + 3)  # mov.b rs,@erd+
            value = self.r8(b3 & 0x0F)
            self.write(self.er[b3 >> 4 & 7] & 0xFFFFFF, value, 1)
            self.er[b3 >> 4 & 7] = (self.er[b3 >> 4 & 7] + 1) & 0xFFFFFFFF
            self._flags(zero=value == 0, neg=bool(value & 0x80))
            size = 4
        elif op == 0x00 and b1 == 0x00:  # nop
            pass
        elif op == 0x04:  # orc #imm,ccr
            self.ccr |= b1
        elif op == 0x06:  # andc #imm,ccr
            self.ccr &= b1
        elif op == 0x08:  # add.b rs,rd
            self.set_r8(lo, self._add(self.r8(lo), self.r8(hi), 8))
        elif op == 0x09:  # add.w rs,rd
            self.set_r16(lo, self._add(self.r16(lo), self.r16(hi), 16))
        elif op == 0x50:  # mulxu.b rs,rd: rd = low byte of rd times rs (flags unchanged)
            self.set_r16(lo, (self.r16(lo) & 0xFF) * self.r8(hi))
        elif op == 0x51:  # divxu.b rs,rd: quotient to the low byte, remainder to the high
            self._divxu(hi, lo)
        elif op == 0x7A and hi == 2:  # cmp.l #imm,erd
            self._sub(self.er[lo & 7], self.read(pc + 2, 4), 32)
            size = 6
        elif op == 0x0A and hi & 8:  # add.l ers,erd
            self.er[lo & 7] = self._add(self.er[lo & 7], self.er[hi & 7], 32)
        elif op == 0x0B and hi == 7:  # inc.l #1,erd
            self.er[lo & 7] = (self.er[lo & 7] + 1) & 0xFFFFFFFF
            self._flags(zero=self.er[lo & 7] == 0)
        elif op == 0x14:  # or.b rs,rd
            value = self.r8(lo) | self.r8(hi)
            self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif op == 0x0B and hi == 0xF:  # inc.l #2,erd
            self.er[lo & 7] = (self.er[lo & 7] + 2) & 0xFFFFFFFF
            self._flags(zero=self.er[lo & 7] == 0)
        elif op in {0x10, 0x11} and hi == 0:  # shll.b / shlr.b rd
            value = self.r8(lo) << 1 & 0xFF if op == 0x10 else self.r8(lo) >> 1
            self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif op == 0x68:  # mov.b @ers,rd / mov.b rs,@erd
            address = self.er[hi & 7] & 0xFFFFFF
            value = self.r8(lo) if hi & 8 else self.read8(address)
            if hi & 8:
                self.write(address, value, 1)
            else:
                self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif op == 0x10 and hi == 5:  # shll.w #2,rd
            self.set_r16(lo, self.r16(lo) << 2)
            self._flags(zero=self.r16(lo) == 0)
        elif op == 0x19:  # sub.w rs,rd
            self.set_r16(lo, self._sub(self.r16(lo), self.r16(hi), 16))
        elif op == 0x69 and not hi & 8:  # mov.w @ers,rd
            value = self.read(self.er[hi & 7] & 0xFFFFFF, 2)
            self.set_r16(lo, value)
            self._flags(zero=value == 0)
        elif op == 0x79 and hi == 0:  # mov.w #imm,rd
            self.set_r16(lo, self.read(pc + 2, 2))
            self._flags(zero=self.r16(lo) == 0)
            size = 4
        elif op == 0x0A and hi == 0:  # inc.b rd
            value = (self.r8(lo) + 1) & 0xFF
            self.set_r8(lo, value)
            self._flags(zero=value == 0)
        elif op == 0x0B and hi == 5:  # inc.w #1,rd
            value = (self.r16(lo) + 1) & 0xFFFF
            self.set_r16(lo, value)
            self._flags(zero=value == 0)
        elif op == 0x0B and hi == 9:  # adds #4,erd
            self.er[lo & 7] = (self.er[lo & 7] + 4) & 0xFFFFFFFF
        elif op == 0x0C:  # mov.b rs,rd
            value = self.r8(hi)
            self.set_r8(lo, value)
            self._flags(zero=value == 0)
        elif op == 0x10 and hi == 7:  # shll.l #2,erd
            self.er[lo & 7] = (self.er[lo & 7] << 2) & 0xFFFFFFFF
            self._flags(zero=self.er[lo & 7] == 0)
        elif op == 0x17 and hi in {5, 7}:  # extu.w rd / extu.l erd
            if hi == 5:
                self.set_r16(lo, self.r16(lo) & 0xFF)
            else:
                self.er[lo & 7] &= 0xFFFF
            self._flags(zero=self.er[lo & 7] == 0)
        elif op == 0x18:  # sub.b rs,rd
            self.set_r8(lo, self._sub(self.r8(lo), self.r8(hi), 8))
        elif op == 0x1A and hi == 0:  # dec.b rd
            value = (self.r8(lo) - 1) & 0xFF
            self.set_r8(lo, value)
            self._flags(zero=value == 0)
        elif op == 0x1B and hi == 5:  # dec.w #1,rd
            value = (self.r16(lo) - 1) & 0xFFFF
            self.set_r16(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x8000))
        elif op == 0x1B and hi == 9:  # subs #4,erd
            self.er[lo & 7] = (self.er[lo & 7] - 4) & 0xFFFFFFFF
        elif op == 0x1C:  # cmp.b rs,rd
            self._sub(self.r8(lo), self.r8(hi), 8)
        elif op == 0x1D:  # cmp.w rs,rd
            self._sub(self.r16(lo), self.r16(hi), 16)
        elif op == 0x54 and b1 == 0x70:  # rts
            self.pc = self.pop()
            return
        elif op == 0x59 and lo == 0:  # jmp @ern
            self.pc = self.er[hi & 7] & 0xFFFFFF
            return
        elif op == 0x5D and lo == 0:  # jsr @ern
            self.push(pc + 2)
            self.pc = self.er[hi & 7] & 0xFFFFFF
            return
        elif op in {0x5A, 0x5E}:  # jmp / jsr @aa:24
            target = self.read(pc + 1, 3)
            if op == 0x5E:
                self.push(pc + 4)
            self.pc = target
            return
        elif op == 0x79 and hi == 2:  # cmp.w #imm,rd
            self._sub(self.r16(lo), self.read(pc + 2, 2), 16)
            size = 4
        elif op == 0x7A and hi in {0, 1}:  # mov.l / add.l #imm,erd
            imm = self.read(pc + 2, 4)
            if hi == 0:
                self.er[lo & 7] = imm
                self._flags(zero=imm == 0)
            else:
                self.er[lo & 7] = self._add(self.er[lo & 7], imm, 32)
            size = 6
        elif op == 0x7C and self.read(pc + 2, 2) == 0x7370 and lo == 0:  # btst #7,@ern
            self._flags(zero=not self.read8(self.er[hi & 7] & 0xFFFFFF) & 0x80)
            size = 4
        elif op == 0x78 and lo == 0 and self.read(pc + 2, 2) in {0x6A28, 0x6A29}:
            value = self.read8((self.er[hi & 7] + self.read(pc + 4, 4)) & 0xFFFFFF)
            self.set_r8(self.read8(pc + 3) & 0x0F, value)  # mov.b @(d32,ern),r0l / r1l
            self._flags(zero=value == 0)
            size = 8
        elif op == 0x6A and (b1 >> 4 in {0x2, 0xA} or b1 in {0x30, 0x38}):
            size = self._absolute(pc, b1)
        elif (
            op == 0x7D
            and not lo
            and self.read8(pc + 2) in {0x70, 0x72}
            and not self.read8(pc + 3) & 0x8F
        ):
            address = self.er[hi & 7] & 0xFFFFFF  # bset / bclr #n,@erd
            mask = 1 << (self.read8(pc + 3) >> 4)
            value = self.read8(address)
            self.write(address, value & ~mask if self.read8(pc + 2) == 0x72 else value | mask, 1)
            size = 4
        elif op == 0x01 and b1 == 0x00:  # mov.l push / pop / @(d16,ers)
            size = self._mov_l(pc)
        elif op == 0x67 and not hi & 8:  # bst #n,rd
            bit = 1 << hi
            self.set_r8(lo, self.r8(lo) | bit if self.c else self.r8(lo) & ~bit)
        elif op == 0x6E:  # mov.b @(d16,ers),rd / mov.b rs,@(d16,erd)
            disp = self.read(pc + 2, 2)
            disp -= 0x10000 if disp & 0x8000 else 0
            address = (self.er[hi & 7] + disp) & 0xFFFFFF
            value = self.r8(lo) if hi & 8 else self.read8(address)
            if hi & 8:
                self.write(address, value, 1)
            else:
                self.set_r8(lo, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
            size = 4
        elif (op >> 4) == 0xC:  # or.b #imm,rd
            value = self.r8(op & 0x0F) | b1
            self.set_r8(op & 0x0F, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif (op >> 4) == 0x8:  # add.b #imm,rd
            self.set_r8(op & 0x0F, self._add(self.r8(op & 0x0F), b1, 8))
        elif (op >> 4) == 0xA:  # cmp.b #imm,rd
            self._sub(self.r8(op & 0x0F), b1, 8)
        elif (op >> 4) == 0xB:  # subx #imm,rd
            self.set_r8(op & 0x0F, self._sub(self.r8(op & 0x0F), b1, 8, int(self.c)))
        elif op == 0x70 and not hi & 8:  # bset #n,rd
            self.set_r8(lo, self.r8(lo) | 1 << hi)
        elif op == 0x73 and not hi & 8:  # btst #n,rd (Z only)
            self.ccr = (self.ccr & ~Z) if self.r8(lo) >> hi & 1 else (self.ccr | Z)
        elif (op >> 4) == 0xE:  # and.b #imm,rd
            value = self.r8(op & 0x0F) & b1
            self.set_r8(op & 0x0F, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
        elif (op >> 4) == 0xF:  # mov.b #imm,rd
            self.set_r8(op & 0x0F, b1)
            self._flags(zero=b1 == 0)
        else:
            self._unknown()
        self.pc = pc + size

    def _absolute(self, pc: int, b1: int) -> int:
        """The @aa:32 forms: mov.b load and store, btst, bset, bclr #n and cmp.b #imm (6A xx)."""
        address = self.read(pc + 2, 4) & 0xFFFFFF
        b6, b7 = self.read8(pc + 6), self.read8(pc + 7)
        if b1 >> 4 == 0x2:  # mov.b @aa:32,rd
            value = self.read8(address)
            self.set_r8(b1 & 0x0F, value)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
            return 6
        if b1 >> 4 == 0xA:  # mov.b rs,@aa:32
            value = self.r8(b1 & 0x0F)
            self.write(address, value, 1)
            self._flags(zero=value == 0, neg=bool(value & 0x80))
            return 6
        if b1 == 0x30 and b6 in {0x73, 0x74, 0x77} and not b7 & 0x8F:  # btst / bor / bld @aa:32
            value = self.read8(address) >> (b7 >> 4) & 1
            if b6 == 0x73:  # btst: Z only
                self._flags(zero=not value)
            else:  # bld: C = bit; bor: C |= bit
                carry = bool(value) or (b6 == 0x74 and self.c)
                self.ccr = (self.ccr | C) if carry else (self.ccr & ~C)
            return 8
        if b1 == 0x38 and b6 == 0xA0:  # cmp.b #imm,@aa:32
            self._sub(self.read8(address), b7, 8)
            return 8
        if b1 == 0x38 and b6 in {0x70, 0x72} and not b7 & 0x8F:  # bset / bclr #n,@aa:32
            bit = 1 << (b7 >> 4)
            value = self.read8(address)
            self.write(address, value | bit if b6 == 0x70 else value & ~bit & 0xFF, 1)
            return 8
        self._unknown()
        return 0

    def _mov_l(self, pc: int) -> int:
        b2, b3 = self.read8(pc + 2), self.read8(pc + 3)
        if b2 == 0x6D and b3 & 0xF0 == 0xF0:  # mov.l ers,@-er7
            self.push(self.er[b3 & 7])
            return 4
        if b2 == 0x6D and b3 & 0x80 == 0:  # mov.l @ers+,erd (pop when s is er7)
            source = b3 >> 4 & 7
            value = self.read(self.er[source] & 0xFFFFFF, 4)
            self.er[source] = (self.er[source] + 4) & 0xFFFFFFFF
            self.er[b3 & 7] = value
            self._flags(zero=value == 0, neg=bool(value >> 31))
            return 4
        if b2 == 0x69 and b3 & 0x80 == 0:  # mov.l @ers,erd
            self.er[b3 & 7] = self.read(self.er[b3 >> 4 & 7] & 0xFFFFFF, 4)
            self._flags(zero=self.er[b3 & 7] == 0)
            return 4
        if b2 == 0x6F and b3 & 0x80 == 0:  # mov.l @(d16,ers),erd
            address = (self.er[b3 >> 4 & 7] + self.read(pc + 4, 2)) & 0xFFFFFF
            self.er[b3 & 7] = self.read(address, 4)
            self._flags(zero=self.er[b3 & 7] == 0)
            return 6
        self._unknown()
        return 0

    def run_until(self, stops: set[int], limit: int = 2000) -> int:
        """Step until the PC reaches one of ``stops``; return it."""
        for _ in range(limit):
            if self.pc in stops:
                return self.pc
            self.step()
        msg = f"no stop reached from 0x{self.pc:X} within {limit} steps"
        raise ModelError(msg)
