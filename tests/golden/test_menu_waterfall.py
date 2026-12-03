"""Golden test for items 155-157 (``patches/menu-waterfall/``).

Built on stock MAIN V02.07 together with ``menu-ext``. The H8SX interpreter
(``tests/h8sx_emu.py``) runs the real bytes, the stock helpers the cases call included:

- items 155 WF REF LEVEL and 156 WF RANGE for all 256 values of their byte, with WS8's step
  encoding (#167): the step is ``min(byte >> 4, 9)``, a step is stored as ``16 * step``, the
  dial stops at steps 0 and 9, 0 is the default, the texts are ``0``-``9`` and ``FULL``,
  ``1/2``-``1/10``, and ``EX`` reads and sets one digit;
- item 157 WF TRACE for all 256 values of its byte: 0 RAW, 1 AVERAGE, 2 PEAK HOLD, and the
  values that are never written (3-255) read as RAW;
- each case touches only its own byte.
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
    REPO_ROOT / "patches" / "menu-waterfall" / "menu-waterfall.toml",
]
PIN = ("59f74d1a41232aa12840f92ad7dc9c522477d61b3b4a95f1978b7ba662a98f52", 721_054)

BYTES = {154: 0xFFB469, 155: 0xFFB46A, 156: 0xFFB46B}  # index -> setting byte
REF, RANGE, TRACE = 154, 155, 156  # indices of items 155, 156 and 157
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE = 0x19936, 0x1E37A, 0x1C95C, 0x1C958
PARAM = 0xFF8FF9
CALLER = 0xABCDE0
STACK = 0xFFC000
TRACE_TEXT = [b"RAW             ", b"AVERAGE         ", b"PEAK HOLD       "]
STEP_TEXT = {
    154: [str(v).encode().ljust(16) for v in range(10)],
    155: [b"FULL".ljust(16)] + [b"1/%d" % (v + 1) for v in range(1, 10)],
}
STEP_TEXT[155] = [t.ljust(16) for t in STEP_TEXT[155]]
LAST = 9
FILL = 0x5A  # the other two setting bytes, to see that a case leaves them alone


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


def run(image: bytes, site: int, index: int, value: int, param: bytes = b"") -> Cpu:
    ram = dict.fromkeys(BYTES.values(), FILL)
    ram |= {BYTES[index]: value}
    ram |= {PARAM + i: char for i, char in enumerate(param)}
    cpu = Cpu(image, site, ram=ram, er=[index, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER, VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE})
    for index_, address in BYTES.items():
        if index_ != index:
            assert cpu.read8(address) == FILL, (site, index, value)
    return cpu


def test_defaults_and_names(image: bytes) -> None:
    for index, name in (
        (REF, b"155 SCOPE       WF REF LEVEL"),
        (RANGE, b"156 SCOPE       WF RANGE"),
        (TRACE, b"157 SCOPE       WF TRACE"),
    ):
        assert image[0x743C + (BYTES[index] - 0xFFB3A6)] == 0  # ROM default
        assert run(image, IS_DEFAULT, index, 0).c
        cpu = Cpu(image, 0x2E300, er=[index, index * 0x28, 0, 0, 0, 0, 0, STACK])
        cpu.run_until({0x2E306})
        assert bytes(cpu.read8(cpu.er[1] + i) for i in range(40)) == name.ljust(40)


def step(value: int) -> int:
    return min(value >> 4, LAST)


@pytest.mark.parametrize("index", [REF, RANGE])
def test_step_items(image: bytes, index: int) -> None:
    byte = BYTES[index]
    for value in range(256):
        shown = step(value)
        up = run(image, INC, index, value).read8(byte)
        down = run(image, DEC, index, value).read8(byte)
        assert up == (value if shown == LAST else (shown + 1) << 4), value
        assert down == (value if shown == 0 else (shown - 1) << 4), value
        assert run(image, SET_DEFAULT, index, value).read8(byte) == 0
        assert run(image, IS_DEFAULT, index, value).c == (shown == 0)
        text = run(image, FORMAT, index, value)
        assert text.pc == VALUE_COPY
        assert bytes(text.read8(text.er[1] + i) for i in range(16)) == STEP_TEXT[index][shown]
        read = run(image, EX_READ, index, value)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, shown)
        for digit in range(0x2F, 0x3B):
            cpu = run(image, EX_SET, index, value, bytes([digit]))
            if 0x30 <= digit <= 0x39:
                assert (cpu.pc, cpu.read8(byte)) == (EX_OK, (digit - 0x30) << 4)
            else:
                assert (cpu.pc, cpu.read8(byte)) == (EX_REFUSE, value)


def trace(value: int) -> int:
    return value if value <= 2 else 0


def test_trace_item(image: bytes) -> None:
    byte = BYTES[TRACE]
    for value in range(256):
        shown = trace(value)
        up = run(image, INC, TRACE, value).read8(byte)
        down = run(image, DEC, TRACE, value).read8(byte)
        assert up == (value if shown == 2 else shown + 1), value
        assert down == (value if shown == 0 else shown - 1), value
        assert run(image, SET_DEFAULT, TRACE, value).read8(byte) == 0
        assert run(image, IS_DEFAULT, TRACE, value).c == (shown == 0)
        text = run(image, FORMAT, TRACE, value)
        assert text.pc == VALUE_COPY
        assert bytes(text.read8(text.er[1] + i) for i in range(16)) == TRACE_TEXT[shown]
        read = run(image, EX_READ, TRACE, value)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, shown)
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, TRACE, value, bytes([digit]))
            if digit <= 0x32:
                assert (cpu.pc, cpu.read8(byte)) == (EX_OK, digit - 0x30)
            else:
                assert (cpu.pc, cpu.read8(byte)) == (EX_REFUSE, value)
