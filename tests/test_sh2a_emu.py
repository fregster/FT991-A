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
