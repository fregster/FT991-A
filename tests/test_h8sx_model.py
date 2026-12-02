"""Unit tests for the golden tests' H8SX model, on hand-assembled bytes (no firmware)."""

import pytest

from h8sx_model import Cpu, ModelError, Z

# The ext-tx helper A from patches/ext-tx/ext-tx-core.toml, loaded at 0x100, and a caller at
# 0x0: jsr @0x100; beq +8 (to 0x0E, region); mov.l #0x1234,er2; (0x0C) stop: wide.
HELPER = bytes.fromhex("6a3000ff2005737046106a3800ffb468a0a5460406fb547004045470")
CALLER = bytes.fromhex("5e0001004708" + "7a0200001234")


def image() -> bytes:
    data = bytearray(0x200)
    data[: len(CALLER)] = CALLER
    data[0x100 : 0x100 + len(HELPER)] = HELPER
    return bytes(data)


@pytest.mark.parametrize(
    ("config", "flag", "wide"),
    [(0x00, 0x00, False), (0x80, 0x00, True), (0x7F, 0xA5, True), (0x00, 0xA4, False)],
)
def test_helper_and_branches(config: int, flag: int, wide: bool) -> None:  # noqa: FBT001
    cpu = Cpu(image(), 0, memory={0xFF2005: config, 0xFFB468: flag})
    stop = cpu.run_until({0x0C, 0x0E})
    assert stop == (0x0C if wide else 0x0E)
    assert cpu.er.get(2) == (0x1234 if wide else None)
    assert not cpu.stack


def test_byte_ops_bra_nop_and_jmp() -> None:
    # mov.b #0x31,r0l; cmp.b #0x31,r0l; bne +2; nop; mov.b r0l,@0xFF8FF6; bra +0; jmp @0x40
    code = bytes.fromhex("f831a8314602" + "0000" + "6aa800ff8ff6" + "4000" + "5a000040")
    cpu = Cpu(code + bytes(0x40), 0)
    assert cpu.run_until({0x40}) == 0x40
    assert cpu.memory == {0xFF8FF6: 0x31}
    assert cpu.ccr & Z
    cpu = Cpu(bytes.fromhex("f800"), 0, ccr=0)
    cpu.step()
    assert cpu.ccr & Z


@pytest.mark.parametrize(
    "code",
    ["ffff", "6a3000ff20057371", "6a3800ff2005b000", "6a1000ff20057370", "7a0800000000"],
)
def test_unknown_forms_raise(code: str) -> None:
    with pytest.raises(ModelError):
        Cpu(bytes.fromhex(code) + bytes(8), 0).step()


def test_run_until_gives_up() -> None:
    with pytest.raises(ModelError, match="no stop reached"):
        Cpu(bytes.fromhex("40fe"), 0).run_until({0x10}, limit=5)
