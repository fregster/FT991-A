"""A tiny H8SX interpreter for golden tests: just the instruction forms WS7 patches touch.

It executes real bytes from a decoded MAIN image so a test can compare stock and patched
code paths for every input value. Only the Z flag and the registers the modelled code
uses are tracked. Any byte pattern it does not know raises, so a model gap cannot pass
silently. This is test support, not a general emulator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Z = 0x04  # CCR zero flag
_DISP8 = {0x40: "bra", 0x46: "bne", 0x47: "beq"}


class ModelError(RuntimeError):
    """The interpreter met an instruction outside its model."""


@dataclass
class Cpu:
    """Registers, memory and CCR for one run. ``r8`` maps 8-bit register numbers to values."""

    image: bytes
    pc: int
    memory: dict[int, int] = field(default_factory=dict)
    r8: dict[int, int] = field(default_factory=dict)
    er: dict[int, int] = field(default_factory=dict)
    ccr: int = 0
    stack: list[int] = field(default_factory=list)

    def _word(self, at: int, size: int) -> int:
        return int.from_bytes(self.image[at : at + size], "big")

    def _set_z(self, *, zero: bool) -> None:
        self.ccr = (self.ccr | Z) if zero else (self.ccr & ~Z)

    def _unknown(self) -> None:
        msg = f"0x{self.pc:X}: {self.image[self.pc : self.pc + 8].hex()} is not modelled"
        raise ModelError(msg)

    def step(self) -> None:  # noqa: C901, PLR0912 - one branch per modelled opcode
        """Execute one instruction."""
        pc, op = self.pc, self.image[self.pc]
        nxt = self.image[pc + 1]
        if op in _DISP8:
            taken = op == 0x40 or bool(self.ccr & Z) == (op == 0x47)
            disp = nxt - 0x100 if nxt & 0x80 else nxt
            self.pc = pc + 2 + disp if taken else pc + 2
        elif op & 0xF0 == 0xA0:  # cmp.b #imm,rn
            self._set_z(zero=self.r8.get(op & 0x0F, 0) == nxt)
            self.pc += 2
        elif op == 0xF8:  # mov.b #imm,r0l
            self.r8[8] = nxt
            self._set_z(zero=nxt == 0)
            self.pc += 2
        elif op == 0x6A and nxt in {0x30, 0x38, 0xA8}:
            address, tail, imm = self._word(pc + 2, 4), self.image[pc + 6], self.image[pc + 7]
            if nxt == 0x30 and tail == 0x73 and imm & 0x0F == 0:
                self._set_z(zero=not (self.memory.get(address, 0) >> (imm >> 4)) & 1)
                self.pc += 8
            elif nxt == 0x38 and tail == 0xA0:
                self._set_z(zero=self.memory.get(address, 0) == imm)
                self.pc += 8
            elif nxt == 0xA8:
                self.memory[address] = self.r8.get(8, 0)
                self.pc += 6
            else:
                self._unknown()
        elif op in {0x04, 0x06}:  # orc / andc #imm,ccr
            self.ccr = self.ccr | nxt if op == 0x04 else self.ccr & nxt
            self.pc += 2
        elif op == 0x5E:  # jsr @aa:24
            self.stack.append(pc + 4)
            self.pc = self._word(pc + 1, 3)
        elif op == 0x5A:  # jmp @aa:24
            self.pc = self._word(pc + 1, 3)
        elif op == 0x54 and nxt == 0x70:  # rts
            self.pc = self.stack.pop()
        elif op == 0 and nxt == 0:  # nop
            self.pc += 2
        elif op == 0x7A and nxt & 0xF8 == 0:  # mov.l #imm,ern
            self.er[nxt] = self._word(pc + 2, 4)
            self.pc += 6
        else:
            self._unknown()

    def run_until(self, stops: set[int], limit: int = 100) -> int:
        """Step until the PC reaches one of ``stops``; return it."""
        for _ in range(limit):
            if self.pc in stops:
                return self.pc
            self.step()
        msg = f"no stop reached from 0x{self.pc:X} within {limit} steps"
        raise ModelError(msg)
