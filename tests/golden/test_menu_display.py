"""Golden test for menu items 158 SCOPE LAYOUT and 159 DISPLAY STYLE (``patches/menu-display/``).

Built on stock MAIN V02.07 together with ``menu-ext``. The H8SX interpreter
(``tests/h8sx_emu.py``) runs the real bytes from each menu switch for every value of the
setting byte 0xFFB46C, and the frame-0x52 hook against stock:

- the default (0x00) is layout 1 ORIGINAL and CLASSIC, and frame byte 0x52 then equals
  stock exactly, so a stock TFT and a fresh install look stock;
- each item changes only its own bits, clamps at its ends and round-trips over CAT ``EX``;
- layout - 1 (0-4) is stored in bits 0-1 and 3 (issue #159), so values 1-4 keep the #86
  encoding and value 5 SPECTRUM ONLY is bits 0-1 = 0 with bit 3 set;
- byte 0x52 carries bits 1-2 = bits 0-1 of layout - 1, bit 3 = style and bit 4 = bit 2
  of layout - 1 (so a TFT that ignores bit 4 shows 5 as 1), and every other bit, every
  register and the call to 0x2C2FE are as stock.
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
    REPO_ROOT / "patches" / "menu-display" / "menu-display.toml",
]
PIN = ("23da1bd9d9fed9dc28568039b1899468444630baa4d1bbcf5384212bf734f8cc", 719_996)

CFG = 0xFFB46C
LAYOUT, STYLE = 157, 158  # indices of items 158 and 159
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE = 0x19936, 0x1E37A, 0x1C95C, 0x1C958
PARAM = 0xFF8FF9  # first parameter digit after "EXnnn"
HOOK, SCOPE_BYTES = 0x2F8D0, 0x2C2FE
CALLER = 0xABCDE0
STACK = 0xFFC000
BUFFER = 0xFF2800
LAYOUTS = [
    b"ORIGINAL        ",
    b"COMPACT         ",
    b"FULL SCREEN     ",
    b"FULL COMPACT    ",
    b"SPECTRUM ONLY   ",
]
LAYOUT_BITS = 0x0B  # bits 0-1 and 3 of the setting byte
LAST = 4  # layout - 1 of value 5
STYLES = [b"CLASSIC         ", b"NEW             "]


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
    ram = {CFG: cfg, PARAM: param}
    cpu = Cpu(image, site, ram=ram, er=[index, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER, VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE})
    return cpu


def layout(cfg: int) -> int:
    value = cfg & 3 | (cfg >> 1 & 4)
    return value if value <= LAST else 0  # bit 3 with bits 0-1 set is never written


def with_layout(cfg: int, value: int) -> int:
    return (cfg & ~LAYOUT_BITS) | value & 3 | (value & 4) << 1


def style(cfg: int) -> int:
    return cfg >> 2 & 1


def test_default_is_stock(image: bytes) -> None:
    assert image[0x743C + (CFG - 0xFFB3A6)] == 0  # ROM default of the setting byte
    assert run(image, IS_DEFAULT, LAYOUT, 0).c
    assert run(image, IS_DEFAULT, STYLE, 0).c
    assert run(image, SET_DEFAULT, LAYOUT, 0xFF).read8(CFG) == 0xF4
    assert run(image, SET_DEFAULT, STYLE, 0xFF).read8(CFG) == 0xFB


def test_names(image: bytes) -> None:
    for index, name in (
        (LAYOUT, b"158 SCOPE       SCOPE LAYOUT"),
        (STYLE, b"159 DISPLAY     DISPLAY STYLE"),
    ):
        cpu = Cpu(image, 0x2E300, er=[index, index * 0x28, 0, 0, 0, 0, 0, STACK])
        cpu.run_until({0x2E306})
        assert bytes(cpu.read8(cpu.er[1] + i) for i in range(40)) == name.ljust(40)


def test_layout_item(image: bytes) -> None:
    for cfg in range(256):
        value = layout(cfg)
        up = run(image, INC, LAYOUT, cfg).read8(CFG)
        down = run(image, DEC, LAYOUT, cfg).read8(CFG)
        assert up == (cfg if value == LAST else with_layout(cfg, value + 1)), cfg
        assert down == (cfg if value == 0 else with_layout(cfg, value - 1)), cfg
        assert run(image, IS_DEFAULT, LAYOUT, cfg).c == (layout(cfg) == 0)
        text = run(image, FORMAT, LAYOUT, cfg)
        assert text.pc == VALUE_COPY
        assert bytes(text.read8(text.er[1] + i) for i in range(16)) == LAYOUTS[layout(cfg)]
        read = run(image, EX_READ, LAYOUT, cfg)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, layout(cfg) + 1)
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, LAYOUT, cfg, digit)
            if 0x31 <= digit <= 0x35:
                assert cpu.pc == EX_OK
                assert cpu.read8(CFG) == with_layout(cfg, digit - 0x31)
            else:
                assert cpu.pc == EX_REFUSE
                assert cpu.read8(CFG) == cfg


def test_style_item(image: bytes) -> None:
    for cfg in range(256):
        assert run(image, INC, STYLE, cfg).read8(CFG) == cfg | 4
        assert run(image, DEC, STYLE, cfg).read8(CFG) == cfg & ~4
        assert run(image, IS_DEFAULT, STYLE, cfg).c == (style(cfg) == 0)
        text = run(image, FORMAT, STYLE, cfg)
        assert bytes(text.read8(text.er[1] + i) for i in range(16)) == STYLES[style(cfg)]
        read = run(image, EX_READ, STYLE, cfg)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, style(cfg))
        for digit in range(0x30, 0x3A):
            cpu = run(image, EX_SET, STYLE, cfg, digit)
            if digit in {0x30, 0x31}:
                assert cpu.pc == EX_OK
                assert cpu.read8(CFG) == (cfg & ~4) | (digit - 0x30) << 2
            else:
                assert cpu.pc == EX_REFUSE
                assert cpu.read8(CFG) == cfg


def frame(image: bytes, cfg: int, before: int) -> Cpu:
    regs = [0x1111, 0x2222, BUFFER, 0x3333, 0x4444, 0x5555, 0x6666]
    cpu = Cpu(image, HOOK, ram={CFG: cfg, BUFFER: before}, er=[*regs, STACK])
    cpu.push(CALLER)
    cpu.run_until({SCOPE_BYTES})
    return cpu


def test_frame_byte_52(stock: bytes, image: bytes) -> None:
    for cfg in range(256):
        for before in (0x00, 0x01, 0x40, 0x41):  # bit 0 ext TX, bit 6 menu 115
            old, new = frame(stock, cfg, before), frame(image, cfg, before)
            assert new.er == old.er  # same arguments to 0x2C2FE, same stack depth
            assert old.read8(BUFFER) == before
            value = layout(cfg)
            sent = (value & 3) << 1 | style(cfg) << 3 | (value >> 2) << 4
            assert new.read8(BUFFER) == before | sent, (cfg, before)
            assert old.read(old.er[7], 4) == HOOK + 6
            assert new.read(new.er[7], 4) == HOOK + 4  # returns to the nop before 0x2F8D6
            assert image[HOOK + 4 : HOOK + 6] == b"\x00\x00"
    assert frame(image, 0, 0x40).read8(BUFFER) == frame(stock, 0, 0x40).read8(BUFFER)
    assert frame(image, 0x08, 0x40).read8(BUFFER) & 0x06 == 0  # value 5 reads as 1 without bit 4
    assert frame(image, 0x08, 0x40).read8(BUFFER) == 0x50
