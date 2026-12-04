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
