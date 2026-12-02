"""Golden test for items 155-157 (``patches/menu-waterfall/``).

Built on stock MAIN V02.07 together with ``menu-ext``. The H8SX interpreter
(``tests/h8sx_emu.py``) runs the real bytes, the stock helpers the cases call included:

- items 155 WF REF LEVEL and 156 WF RANGE for all 256 values of their byte: the dial
  stops at 0 and 255, 0 is the default, the value text is the number as the stock numeric
  items show it, ``EX`` read answers three digits, and ``EX`` set takes three digits 000-255
  and refuses 256-999 and anything that is not three digits;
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
PIN = ("acc94b47992355e8a3844ccea28a8a311b7f983ecc3435fa810c4efcc6b9b8f9", 719_950)

BYTES = {154: 0xFFB469, 155: 0xFFB46A, 156: 0xFFB46B}  # index -> setting byte
REF, RANGE, TRACE = 154, 155, 156  # indices of items 155, 156 and 157
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE, EX_SEND = 0x19936, 0x1E37A, 0x1C95C, 0x1C958, 0x2040C
PARAM = 0xFF8FF9
CALLER = 0xABCDE0
STACK = 0xFFC000
TEXT = 0xFF2800  # the value-text buffer the caller passes in er3
TRACE_TEXT = [b"RAW             ", b"AVERAGE         ", b"PEAK HOLD       "]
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
    ram |= {BYTES[index]: value, TEXT: 0x20}
    ram |= {PARAM + i: char for i, char in enumerate(param)}
    cpu = Cpu(image, site, ram=ram, er=[index, 0, 0, TEXT, 0, 0, 0, STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER, VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE, EX_SEND})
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


@pytest.mark.parametrize("index", [REF, RANGE])
def test_number_items(image: bytes, index: int) -> None:
    byte = BYTES[index]
    for value in range(256):
        assert run(image, INC, index, value).read8(byte) == min(value + 1, 255)
        assert run(image, DEC, index, value).read8(byte) == max(value - 1, 0)
        assert run(image, SET_DEFAULT, index, value).read8(byte) == 0
        assert run(image, IS_DEFAULT, index, value).c == (value == 0)
        shown = run(image, FORMAT, index, value)
        assert shown.pc == CALLER
        digits = str(value).encode()
        assert bytes(shown.read8(TEXT + i) for i in range(len(digits))) == digits
        read = run(image, EX_READ, index, value)
        assert read.pc == EX_SEND
        assert bytes(read.read8(PARAM + i) for i in range(4)) == b"%03d;" % value
        assert read.r8(8) == 9  # answer length, as the stock three-digit items


@pytest.mark.parametrize("index", [REF, RANGE])
def test_number_ex_set(image: bytes, index: int) -> None:
    byte = BYTES[index]
    for number in range(1000):
        cpu = run(image, EX_SET, index, 0x77, b"%03d" % number)
        if number < 256:
            assert (cpu.pc, cpu.read8(byte)) == (EX_OK, number)
        else:
            assert (cpu.pc, cpu.read8(byte)) == (EX_REFUSE, 0x77)
    for param in (b"1", b"12", b"1 3", b"/00", b"0:0", b"00A", b";00"):
        cpu = run(image, EX_SET, index, 0x77, param.ljust(3, b";"))
        assert (cpu.pc, cpu.read8(byte)) == (EX_REFUSE, 0x77), param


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
