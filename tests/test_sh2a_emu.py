"""Unit tests of the SH-2A interpreter's 32-bit ``@(disp12,Rn)`` moves and ``divu``/``divs``
(``tests/sh2a_emu.py``).

The disp12 encodings are the SH-2A manual's ``0011nnnnmmmm0001 kkkkdddddddddddd`` (k = 0-2 stores,
4-6 sign-extending loads, 8-9 zero-extending loads, the 12-bit disp scaled by the size);
the words below are what GNU as 2.43.1 (``-big``, SH-2A) emits for the comment beside each.
``divu``/``divs`` R0,Rn are ``0100nnnn10000100`` and ``0100nnnn10010100``: Rn = Rn / R0.
"""

import pytest

from sh2a_emu import LOAD, RETURN, Cpu, ModelError

DATA = 0x0C3E0000


def run(*halfwords: int, setup: dict[int, int] | None = None) -> Cpu:
    code = b"".join(h.to_bytes(2, "big") for h in (*halfwords, 0x006B))  # ... rts/n
    cpu = Cpu(code)
    cpu.r[5], cpu.r[4] = DATA, 0xA5A5A5A5
    for address, byte in (setup or {}).items():
        cpu.write(address, byte, 1)
    cpu.call(LOAD)
    assert cpu.pc == RETURN
    return cpu


@pytest.mark.parametrize(
    ("words", "address", "size"),
    [
        ((0x3451, 0x0007), DATA + 7, 1),  # mov.b r5,@(7,r4)
        ((0x3451, 0x1007), DATA + 14, 2),  # mov.w r5,@(14,r4)
        ((0x3451, 0x2064), DATA + 400, 4),  # mov.l r5,@(400,r4)
    ],
)
def test_stores_scale_the_displacement(words: tuple[int, int], address: int, size: int) -> None:
    code = b"".join(h.to_bytes(2, "big") for h in (*words, 0x006B))
    cpu = Cpu(code)
    cpu.r[4], cpu.r[5] = DATA, 0x11223344
    cpu.call(LOAD)
    want = (0x11223344 & ((1 << 8 * size) - 1)).to_bytes(size, "big")
    assert bytes(cpu.ram[address + k] for k in range(size)) == want
    assert len(cpu.ram) == size


@pytest.mark.parametrize(
    ("second", "offset", "size", "value"),
    [
        (0x4FFF, 4095, 1, 0xFFFFFF80),  # mov.b @(4095,r5),r4: sign-extended
        (0x5FFF, 8190, 2, 0xFFFF8001),  # mov.w @(8190,r5),r4
        (0x6064, 400, 4, 0x80010203),  # mov.l @(400,r5),r4
        (0x8003, 3, 1, 0x00000080),  # movu.b @(3,r5),r4: zero-extended
        (0x9003, 6, 2, 0x00008001),  # movu.w @(6,r5),r4
    ],
)
def test_loads_extend_as_the_manual_says(second: int, offset: int, size: int, value: int) -> None:
    raw = (0x80010203 if size == 4 else 0x8001 if size == 2 else 0x80).to_bytes(size, "big")
    cpu = run(0x3451, second, setup={DATA + offset + k: b for k, b in enumerate(raw)})
    assert cpu.r[4] == value


def test_unknown_kind_and_delay_slot_are_refused() -> None:
    with pytest.raises(ModelError, match="outside the model"):
        run(0x3451, 0x3000)
    code = b"".join(h.to_bytes(2, "big") for h in (0x000B, 0x3451, 0x4000))  # rts; 32-bit
    with pytest.raises(ModelError, match="delay slot"):
        Cpu(code).call(LOAD)


@pytest.mark.parametrize(
    ("op", "dividend", "divisor", "quotient"),
    [
        (0x4584, 30100, 7, 4300),  # divu r0,r5
        (0x4584, 0xFFFFFFFF, 2, 0x7FFFFFFF),  # unsigned
        (0x4594, (-7) & 0xFFFFFFFF, 2, (-3) & 0xFFFFFFFF),  # divs r0,r5: toward zero
        (0x4594, 7, (-2) & 0xFFFFFFFF, (-3) & 0xFFFFFFFF),
    ],
)
def test_divides_take_r0_as_the_divisor(
    op: int, dividend: int, divisor: int, quotient: int
) -> None:
    code = b"".join(h.to_bytes(2, "big") for h in (op, 0x006B))
    cpu = Cpu(code)
    cpu.r[0], cpu.r[5] = divisor, dividend
    cpu.call(LOAD)
    assert cpu.r[5] == quotient
    assert cpu.r[0] == divisor


def test_a_zero_divisor_is_refused() -> None:
    cpu = Cpu(b"\x45\x84\x00\x6b")
    with pytest.raises(ModelError, match="division by zero"):
        cpu.call(LOAD)


# The start-up forms (``Cpu._system``). Each word is what GNU as 2.43.1 (``-big -isa=sh2a``)
# emits for the comment beside it.


def test_system_registers_round_trip() -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (
        0x422E, 0x420E, 0x431E,  # ldc r2,vbr; ldc r2,sr; ldc r3,gbr
        0x0602, 0x0412, 0x0522,  # stc sr,r6; stc gbr,r4; stc vbr,r5
        0x4F13, 0x431E, 0x4F17,  # stc.l gbr,@-r15; ldc r3,gbr; ldc.l @r15+,gbr
        0x006B,
    )))  # fmt: skip
    cpu.r[2], cpu.r[3] = 0x11, 0x22
    cpu.call(LOAD)
    assert (cpu.vbr, cpu.sr, cpu.gbr) == (0x11, 0x11, 0x22)
    assert (cpu.r[6], cpu.r[4], cpu.r[5]) == (0x11, 0x22, 0x11)
    assert cpu.r[15] == 0x0C3F0000


@pytest.mark.parametrize(
    ("op", "address", "size"),
    [(0xC003, DATA + 3, 1), (0xC103, DATA + 6, 2), (0xC203, DATA + 12, 4)],
)  # mov.b r0,@(3,gbr); mov.w r0,@(6,gbr); mov.l r0,@(12,gbr)
def test_gbr_moves_scale_the_displacement(op: int, address: int, size: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, op + 0x400, 0x006B)))  # and back
    cpu.gbr, cpu.r[0] = DATA, 0x80818283
    cpu.call(LOAD)
    assert cpu.read(address, size) == 0x80818283 & ((1 << 8 * size) - 1)
    assert cpu.r[0] == (0x80818283 if size == 4 else 0xFFFF8283 if size == 2 else 0xFFFFFF83)


@pytest.mark.parametrize(
    ("op", "byte", "t"),
    [(0xCC05, 0xF0, 1), (0xCD05, 0x0F & 5, 0), (0xCE05, 0xF0 ^ 5, 0), (0xCF05, 0xF5, 0)],
)  # tst.b / and.b / xor.b / or.b #5,@(r0,gbr), on the byte 0xF0 (0x0F for and.b)
def test_gbr_byte_logic(op: int, byte: int, t: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, 0x006B)))
    cpu.gbr, cpu.r[0] = DATA, 1
    cpu.write(DATA + 1, 0x0F if op == 0xCD05 else 0xF0, 1)
    cpu.call(LOAD)
    assert cpu.read(DATA + 1, 1) == (0xF0 if op == 0xCC05 else byte)
    assert cpu.t == t


@pytest.mark.parametrize(
    ("second", "t", "byte", "t_after"),
    [
        (0x0007, 0, 0xFF & ~8, 0),  # bclr.b #3,@(7,r5)
        (0x1007, 0, 0xFF, 0),  # bset.b #3,@(7,r5) (on 0xF7 below)
        (0x2007, 1, 0xFF, 1),  # bst.b #3,@(7,r5): T into the bit
        (0x2007, 0, 0xF7, 0),
        (0x3007, 0, 0xF7, 0),  # bld.b #3,@(7,r5): the bit into T
    ],
)
def test_bit_operations_on_memory(second: int, t: int, byte: int, t_after: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (0x3539, second, 0x006B)))
    cpu.r[5], cpu.t = DATA, t
    cpu.write(DATA + 7, 0xFF if second == 0x0007 else 0xF7, 1)
    cpu.call(LOAD)
    assert cpu.read(DATA + 7, 1) == byte
    assert cpu.t == t_after


def test_unknown_bit_operation_and_slot_use_are_refused() -> None:
    with pytest.raises(ModelError, match="outside the model"):
        Cpu(b"\x35\x39\x40\x07\x00\x6b").call(LOAD)  # band.b: not modelled
    code = b"".join(h.to_bytes(2, "big") for h in (0x000B, 0x0101, 0x0080))  # rts; movi20s
    with pytest.raises(ModelError, match="delay slot"):
        Cpu(code).call(LOAD)


@pytest.mark.parametrize(
    ("op", "t", "value"),
    [
        (0x8653, 0, 0xF7),  # bclr #3,r5
        (0x865B, 0, 0xFF),  # bset #3,r5
        (0x8753, 1, 0xFF),  # bst #3,r5
        (0x8753, 0, 0xF7),
    ],
)
def test_bit_operations_on_registers(op: int, t: int, value: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, 0x006B)))
    cpu.r[5], cpu.t = 0xF7 if op == 0x865B else 0xFF, t
    cpu.call(LOAD)
    assert cpu.r[5] == value


@pytest.mark.parametrize(
    ("words", "value"),
    [((0x0101, 0x0080), 0x8000), ((0x01F1, 0xFFFF), (-256) & 0xFFFFFFFF)],
)  # movi20s #32768,r1; movi20s #-256,r1
def test_movi20s_shifts_the_signed_immediate(words: tuple[int, int], value: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (*words, 0x006B)))
    cpu.call(LOAD)
    assert cpu.r[1] == value


@pytest.mark.parametrize(
    ("op", "given", "want"),
    [
        (0x345A, (5, 3, 1), (1, 0)),  # subc r5,r4: (r4, r5, T) -> (r4, T)
        (0x345A, (0, 0, 1), (0xFFFFFFFF, 1)),  # borrow
        (0x345E, (0xFFFFFFFF, 0, 1), (0, 1)),  # addc r5,r4: carry
        (0x345E, (1, 2, 1), (4, 0)),
        (0x645A, (9, 0, 0), (0, 0)),  # negc r5,r4: 0 - 0 - 0
        (0x645A, (9, 1, 0), (0xFFFFFFFF, 1)),
    ],
)
def test_carry_arithmetic(op: int, given: tuple[int, int, int], want: tuple[int, int]) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, 0x006B)))
    cpu.r[4], cpu.r[5], cpu.t = given
    cpu.call(LOAD)
    assert (cpu.r[4], cpu.t) == want


# --------------------------------------------------------------------------- FPU subset


def _run_fpu(*halfwords: int, fpscr: int = 0x00040001, regs: dict[int, int] | None = None) -> Cpu:
    code = b"".join(h.to_bytes(2, "big") for h in (*halfwords, 0x006B))  # ... rts/n
    cpu = Cpu(code)
    cpu.fpscr = fpscr
    for n, value in (regs or {}).items():
        cpu.r[n] = value
    cpu.call(LOAD)
    return cpu


TWO_THIRDS = (0x445A, 0xF12D, 0x455A, 0xF22D, 0xF123)  # float r4 -> fr1, r5 -> fr2; fdiv


@pytest.mark.parametrize(("fpscr", "bits"), [(0x00040001, 0x3F2AAAAA), (0x00040000, 0x3F2AAAAB)])
def test_fdiv_rounds_as_fpscr_rm_says(fpscr: int, bits: int) -> None:
    """2 / 3: towards zero (RM = 1, stock's) or to nearest (RM = 0)."""
    cpu = _run_fpu(*TWO_THIRDS, fpscr=fpscr, regs={4: 2, 5: 3})
    assert cpu.fr[1] == bits
    assert cpu.fr[2] == 0x40400000  # 3.0


def test_fpu_values() -> None:
    data = 0x0C3E0000
    code = (
        0x445A,
        0xF02D,  # lds r4,fpul; float fpul,fr0 (2)
        0x455A,
        0xF12D,  # lds r5,fpul; float fpul,fr1 (3)
        0xF468,
        0xF24C,  # fmov.s @r6,fr4 (-0.5); fmov fr4,fr2
        0xF21E,  # fmac fr0,fr1,fr2: 2 x 3 - 0.5 = 5.5
        0xF23D,
        0x005A,  # ftrc fr2,fpul; sts fpul,r0: 5
        0xF72B,
        0xF379,  # fmov.s fr2,@-r7; fmov.s @r7+,fr3
        0xF73A,  # fmov.s fr3,@r7
        0x4752,
        0x4756,  # sts.l fpul,@-r7; lds.l @r7+,fpul
        0xF31D,
        0xF50D,  # flds fr3,fpul; fsts fpul,fr5
        0xF54D,
        0xF65D,  # fneg fr5; fabs fr6
        0xF78D,
        0xF89D,  # fldi0 fr7; fldi1 fr8
        0x015A,  # sts fpul,r1
    )
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (*code, 0x006B)))
    cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7] = 2, 3, data, data + 0x100
    cpu.write(data, 0xBF000000, 4)
    cpu.fr[6] = 0xC0000000
    cpu.call(LOAD)
    assert cpu.fr[2] == cpu.fr[3] == 0x40B00000  # 5.5
    assert cpu.r[0] == 5
    assert (cpu.read(data + 0xFC, 4), cpu.read(data + 0x100, 4)) == (5, 0x40B00000)
    assert cpu.r[7] == data + 0x100
    assert cpu.r[1] == 0x40B00000
    assert cpu.fr[5] == 0xC0B00000  # -5.5
    assert cpu.fr[6] == 0x40000000
    assert (cpu.fr[7], cpu.fr[8]) == (0, 0x3F800000)


@pytest.mark.parametrize(
    ("op", "a", "b", "fr1", "t"),
    [
        (0xF120, 0x40400000, 0x3F800000, 0x40800000, 0),  # fadd: 3 + 1 = 4
        (0xF121, 0x40400000, 0x40400000, 0x00000000, 0),  # fsub: 3 - 3 = +0
        (0xF122, 0x40400000, 0xC0000000, 0xC0C00000, 0),  # fmul: 3 x -2 = -6
        (0xF124, 0x40400000, 0x40400000, 0x40400000, 1),  # fcmp/eq
        (0xF125, 0x40400000, 0x3F800000, 0x40400000, 1),  # fcmp/gt: 3 > 1
        (0xF125, 0x00400000, 0x80000001, 0x00400000, 0),  # denormals read as zero
        (0xF122, 0x00800000, 0x3F000000, 0x00000000, 0),  # a denormal result is zero
        (0xF122, 0x7F000000, 0x40000000, 0x7F7FFFFF, 0),  # overflow towards zero: max
    ],
)
def test_fpu_arithmetic(op: int, a: int, b: int, fr1: int, t: int) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, 0x006B)))
    cpu.fr[1], cpu.fr[2] = a, b
    cpu.call(LOAD)
    assert (cpu.fr[1], cpu.t) == (fr1, t)


def test_fpu_rounding_edges() -> None:
    """To nearest: a tie goes to even, a carry renormalises, overflow is infinity; ftrc
    saturates."""
    cases = [
        (0xF122, 0x3F800001, 0x3F800001, 0x3F800002, 0x00040000),  # (1 + u)^2: 1 + 2u
        (0xF120, 0x4B7FFFFF, 0x3F000000, 0x4B800000, 0x00040000),  # tie, odd: up and carry
        (0xF120, 0x4B800000, 0x3F800000, 0x4B800000, 0x00040000),  # 2^24 + 1: tie, even
        (0xF122, 0x7F000000, 0x40000000, 0x7F800000, 0x00040000),  # overflow: infinity
    ]
    for op, a, b, want, fpscr in cases:
        cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (op, 0x006B)))
        cpu.fr[1], cpu.fr[2], cpu.fpscr = a, b, fpscr
        cpu.call(LOAD)
        assert cpu.fr[1] == want, hex(a)
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (0xF13D, 0x006B)))
    cpu.fr[1] = 0x4F800000  # 2^32
    cpu.call(LOAD)
    assert cpu.fpul == 0x7FFFFFFF


@pytest.mark.parametrize(
    ("ops", "fr", "fpscr", "match"),
    [
        ((0xF120,), 0x7F800000, 0x00040001, "not finite"),
        ((0xF123,), 0, 0x00040001, "fdiv by zero"),
        ((0xF120,), 0, 0x000C0001, "single precision"),  # PR = 1
        ((0xF12F,), 0, 0x00040001, "outside the model"),
    ],
)
def test_fpu_refusals(ops: tuple[int, ...], fr: int, fpscr: int, match: str) -> None:
    cpu = Cpu(b"".join(h.to_bytes(2, "big") for h in (*ops, 0x006B)))
    cpu.fr[2], cpu.fpscr = fr, fpscr
    with pytest.raises(ModelError, match=match):
        cpu.call(LOAD)


@pytest.mark.parametrize(
    ("branch", "slot"),
    [
        (0xA000, 0xD101),  # bra .+4; mov.l @(4,pc),r1
        (0xB000, 0x9101),  # bsr .+4; mov.w @(2,pc),r1
        (0x000B, 0xC701),  # rts; mova @(4,pc),r0
        (0x8D00, 0xD101),  # bt/s .+4 (taken or not, the slot runs); mov.l @(4,pc),r1
    ],
)
def test_a_pc_relative_load_in_a_delay_slot_is_refused(branch: int, slot: int) -> None:
    """``layout_state2.md`` §23: the real CPU does not compute it from the slot's address,
    so the interpreter must not run it as if it did."""
    for t in (0, 1):
        code = b"".join(h.to_bytes(2, "big") for h in (branch, slot, 0x006B, 0x0009, 0, 0))
        cpu = Cpu(code)
        cpu.t = t
        with pytest.raises(ModelError, match="PC-relative load in a delay slot at 0x0C000002"):
            cpu.call(LOAD)


def test_a_pc_relative_load_outside_a_slot_still_runs() -> None:
    cpu = run(0xD101, 0x0009, 0x0009, 0x006B, 0x1234, 0x5678)  # mov.l @(4,pc),r1
    assert cpu.r[1] == 0x12345678
