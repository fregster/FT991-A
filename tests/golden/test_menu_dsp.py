"""Golden test for items 160-162 and the DSP senders (``patches/menu-dsp/``).

Built on stock MAIN V02.07 together with ``menu-ext``. The H8SX interpreter
(``tests/h8sx_emu.py``) runs the real bytes:

- every case of the three items for all 256 values of the setting byte 0xFFB46D;
- the apply-routine hook at 0x27C2C against stock, with the queue routine 0x5786 replaced
  by a recorder: the stock DNR-level message is unchanged, IDs 0x7C, 0x7D, 0x7B and 0x7A go out
  only when their value differs from the shadow, nothing extra is sent while transmitting,
  and the registers after the hook equal stock's.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = [
    REPO_ROOT / "patches" / "menu-ext" / "menu-ext.toml",
    REPO_ROOT / "patches" / "menu-dsp" / "menu-dsp.toml",
]
PIN = ("0aca866e007ebb891ba93a802a85c6c7683d0b1185f5009bb291df3539f85f77", 721_076)

CFG = 0xFFB46D
RESPONSE, DNF, ALGORITHM = 159, 160, 161  # indices of items 160, 161 and 162
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE = 0x19936, 0x1E37A, 0x1C95C, 0x1C958
PARAM = 0xFF8FF9
APPLY_CALL, ENQUEUE = 0x27C2C, 0x5786
TX_STATE, DNR, MODE = 0xFF200B, 0xFF2070, 0xFF206A
SHADOW_DNR = 0xFF2C34
SHADOWS = {0x7C: 0xFF2D98, 0x7D: 0xFF2D99, 0x7A: 0xFF2D9A, 0x7B: 0xFF2D9B}
CALLER = 0xABCDE0
STACK = 0xFFC000
DNF_TEXT = [b"SLOW            ", b"NORMAL          ", b"FAST            "]
ALGO_TEXT = [b"AUTO            ", b"WIENER          ", b"LMS             ", b"NLMS            "]
POS_OF_WIRE = [1, 0, 2, 1]  # wire 0 NORMAL, 1 SLOW, 2 FAST; 3 (never written) reads NORMAL
WIRE_OF_POS = [1, 0, 2]
CLASS = [1, 1, 2, 2, 1, 1, 3, 3, 3, 3, 3, 1, 0, 0, 0, 0]  # low nibble of the mode byte


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> bytes:
    return MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07")).image()


@pytest.fixture(scope="module")
def image(firmware_file: Loader) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in SETS]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, sets)
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, sets) == result  # reproducible
    return MainFirmware.from_bytes(result.image).image()


def run(image: bytes, site: int, index: int, cfg: int, param: int = 0) -> Cpu:
    cpu = Cpu(image, site, ram={CFG: cfg, PARAM: param}, er=[index, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER, VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE})
    return cpu


def text(cpu: Cpu) -> bytes:
    assert cpu.pc == VALUE_COPY
    return bytes(cpu.read8(cpu.er[1] + i) for i in range(16))


def position(cfg: int) -> int:
    return POS_OF_WIRE[cfg >> 1 & 3]


def test_defaults_and_names(image: bytes) -> None:
    assert image[0x743C + (CFG - 0xFFB3A6)] == 0  # ROM default: NORMAL, NORMAL
    assert run(image, IS_DEFAULT, RESPONSE, 0).c
    assert run(image, IS_DEFAULT, DNF, 0).c
    assert run(image, IS_DEFAULT, ALGORITHM, 0).c
    for index, name in (
        (RESPONSE, b"160 RX DSP      DNR RESPONSE"),
        (DNF, b"161 RX DSP      DNF SPEED"),
        (ALGORITHM, b"162 RX DSP      DNR ALGORITHM"),
    ):
        cpu = Cpu(image, 0x2E300, er=[index, index * 0x28, 0, 0, 0, 0, 0, STACK])
        cpu.run_until({0x2E306})
        assert bytes(cpu.read8(cpu.er[1] + i) for i in range(40)) == name.ljust(40)


def test_response_item(image: bytes) -> None:
    for cfg in range(256):
        assert run(image, INC, RESPONSE, cfg).read8(CFG) == cfg | 1
        assert run(image, DEC, RESPONSE, cfg).read8(CFG) == cfg & ~1
        assert run(image, SET_DEFAULT, RESPONSE, cfg).read8(CFG) == cfg & ~1
        assert run(image, IS_DEFAULT, RESPONSE, cfg).c == (not cfg & 1)
        shown = b"FAST" if cfg & 1 else b"NORMAL"
        assert text(run(image, FORMAT, RESPONSE, cfg)) == shown.ljust(16)
        read = run(image, EX_READ, RESPONSE, cfg)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, cfg & 1)
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, RESPONSE, cfg, digit)
            if digit in {0x30, 0x31}:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_OK, (cfg & ~1) | (digit - 0x30))
            else:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_REFUSE, cfg)


def with_position(cfg: int, pos: int) -> int:
    return (cfg & ~6) | WIRE_OF_POS[pos] << 1


def test_dnf_item(image: bytes) -> None:
    for cfg in range(256):
        pos = position(cfg)
        up = run(image, INC, DNF, cfg).read8(CFG)
        down = run(image, DEC, DNF, cfg).read8(CFG)
        assert up == (cfg if pos == 2 else with_position(cfg, pos + 1)), cfg
        assert down == (cfg if pos == 0 else with_position(cfg, pos - 1)), cfg
        assert run(image, SET_DEFAULT, DNF, cfg).read8(CFG) == cfg & ~6
        assert run(image, IS_DEFAULT, DNF, cfg).c == (pos == 1)
        assert text(run(image, FORMAT, DNF, cfg)) == DNF_TEXT[pos]
        read = run(image, EX_READ, DNF, cfg)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, pos)
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, DNF, cfg, digit)
            if digit <= 0x32:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_OK, with_position(cfg, digit - 0x30))
            else:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_REFUSE, cfg)


def algorithm(cfg: int) -> int:
    return cfg >> 3 & 3  # 0 AUTO, 1 WIENER, 2 LMS, 3 NLMS


def with_algorithm(cfg: int, value: int) -> int:
    return (cfg & ~0x18) | value << 3


def test_algorithm_item(image: bytes) -> None:
    for cfg in range(256):
        value = algorithm(cfg)
        up = run(image, INC, ALGORITHM, cfg).read8(CFG)
        down = run(image, DEC, ALGORITHM, cfg).read8(CFG)
        assert up == (cfg if value == 3 else with_algorithm(cfg, value + 1)), cfg
        assert down == (cfg if value == 0 else with_algorithm(cfg, value - 1)), cfg
        assert run(image, SET_DEFAULT, ALGORITHM, cfg).read8(CFG) == cfg & ~0x18
        assert run(image, IS_DEFAULT, ALGORITHM, cfg).c == (value == 0)
        assert text(run(image, FORMAT, ALGORITHM, cfg)) == ALGO_TEXT[value]
        read = run(image, EX_READ, ALGORITHM, cfg)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, value)
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, ALGORITHM, cfg, digit)
            if digit <= 0x33:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_OK, with_algorithm(cfg, digit - 0x30))
            else:
                assert (cpu.pc, cpu.read8(CFG)) == (EX_REFUSE, cfg)


def apply(image: bytes, ram: dict[int, int]) -> tuple[Cpu, list[tuple[int, int]]]:
    """Run the hooked call at 0x27C2C, recording every message instead of queueing it."""
    regs = [0x01010101 * k for k in range(1, 8)]
    cpu = Cpu(image, APPLY_CALL, ram=dict(ram), er=[*regs[:7], STACK])
    sent: list[tuple[int, int]] = []
    for _ in range(2000):
        if cpu.pc == APPLY_CALL + 4:
            return cpu, sent
        if cpu.pc == ENQUEUE:
            sent.append((cpu.r8(8), cpu.er[1] & 0xFFFF))
            cpu.pc = cpu.pop()
            continue
        cpu.step()
    raise AssertionError


def test_senders(stock: bytes, image: bytes) -> None:
    cases = [(cfg, 0x01) for cfg in range(256)]
    cases += [(cfg, mode) for cfg in (0x00, 0x01, 0x02, 0x04, 0x0F, 0x18) for mode in range(256)]
    for (cfg, mode), tx in ((case, tx) for case in cases for tx in (0x00, 0x40)):
        ram = {CFG: cfg, MODE: mode, TX_STATE: tx, DNR: 0x13, SHADOW_DNR: 0}
        before, stock_sent = apply(stock, ram)
        after, sent = apply(image, ram)
        assert after.er == before.er
        assert sent[: len(stock_sent)] == stock_sent
        wanted = [
            (0x7C, cfg & 1),
            (0x7D, WIRE_OF_POS[position(cfg)]),
            (0x7B, algorithm(cfg)),
            (0x7A, CLASS[mode & 0x0F]),
        ]
        expected = [] if tx else [(i, v) for i, v in wanted if v]  # shadows start at 0
        assert sent[len(stock_sent) :] == expected, (cfg, mode, tx)
        for ident, value in expected:
            assert after.read8(SHADOWS[ident]) == value


def test_senders_send_on_change_only(image: bytes) -> None:
    ram = {CFG: 0x05, MODE: 0x08, DNR: 0, SHADOW_DNR: 0}
    ram |= {SHADOWS[0x7C]: 1, SHADOWS[0x7D]: 2, SHADOWS[0x7A]: 3}  # already sent (0x7B: 0)
    assert apply(image, ram)[1] == []
    ram[CFG] = 0x00  # back to NORMAL / NORMAL: the zeros are sent
    _, sent = apply(image, ram)
    assert sent == [(0x7C, 0), (0x7D, 0)]
