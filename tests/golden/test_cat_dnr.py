"""Golden test for the vendor CAT commands YN and YL (``patches/cat-dnr/``, WS7 D7.3).

The sets build on stock MAIN V02.07 into pinned images (``combined_pins.toml``, section
``cat-dnr``). The H8SX interpreter (``tests/h8sx_emu.py``) runs both real dispatchers from
the start of the code scan, with a command in the work buffer, until the command answers,
is refused or returns. The EEPROM save 0x8420 is replaced by a recorder. Checked on both
ports:

- ``YN;`` answers the menu-162 setting for all 256 values of 0xFFB46D, mapped to the YN
  numbering (0 AUTO, 1 LMS, 2 Wiener, 3 NLMS);
- ``YN0;``-``YN3;`` leave RAM, the EEPROM saves and the return exactly as the stock-path
  ``EX162`` set of the mapped menu value does; every other ``YN`` form answers ``?;`` and
  changes nothing;
- without menu 162 in the image (no ``menu-dsp``), every ``YN`` form answers ``?;``;
- ``YL;`` answers the digits ``RL0;`` answers, for every level and both VFO records;
- every two-character ``YL`` set leaves RAM, the answer and the return exactly as the
  matching ``RL0`` set does; every other length answers ``?;``;
- ``RL`` and ``EX`` themselves, and every byte outside the two slots and 0x40800-0x408FF,
  are unchanged.
"""

from collections.abc import Callable, Iterable
from pathlib import Path

import combined_pins
import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = combined_pins.REPO_ROOT
PINS = combined_pins.section("cat-dnr")
PATCHES = REPO_ROOT / "patches"
MENU_EXT = PATCHES / "menu-ext" / "menu-ext.toml"
MENU_DSP = PATCHES / "menu-dsp" / "menu-dsp.toml"
CAT_EXT = PATCHES / "cat-ext" / "cat-ext.toml"
CAT_DNR = PATCHES / "cat-dnr" / "cat-dnr.toml"
FULL = (MENU_EXT, MENU_DSP, CAT_EXT, CAT_DNR)
NO_MENU = (CAT_EXT, CAT_DNR)
BASELINE = (MENU_EXT, MENU_DSP, CAT_EXT)

SCAN = {1: 0x203A6, 2: 0x25466}  # `mov.l #0x20626,er1` before each scan
LENGTH = {1: 0xFF9030, 2: 0xFF3063}
BUFFER, BUFFER_END = 0xFF8FF4, 0xFF8FF4 + 0x3B
REJECT, ANSWER = 0x203FA, 0x2040C
SAVE = 0x8420  # writes the menu block to EEPROM
BUSY, PORT_BIT = 0xFF202E, 0xFF202D
CFG = 0xFFB46D  # menu 160-162 setting byte; bits 3-4 = menu 162
VFO_SELECT = 0xFFB313  # bit 7 picks the VFO record 0x9746 loads
LEVEL_IN = {0: 0xFF20D0, 1: 0xFF2130}  # the RL nibble in each record (+6)
MATCH_INDEX = {1: 0xFF3778, 2: 0xFF2DA6}  # written by the stock scan only, never read
#: Bytes that differ between two commands by construction: the length and the match index.
PER_COMMAND = {*LENGTH.values(), *MATCH_INDEX.values()}
CALLER, STACK = 0xABCDE0, 0xFFC000
CODE_REGION = range(0x40800, 0x40900)
SLOT_REGION = range(0x407C0, 0x407D0)
YN_OF_MENU = [0, 2, 1, 3]  # menu 162 value (0 AUTO, 1 WIENER, 2 LMS, 3 NLMS) -> YN
MENU_OF_YN = [0, 2, 1, 3]


def _build(raw: bytes, paths: Iterable[Path]) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    result = apply_patch_sets(raw, sets)
    assert apply_patch_sets(raw, sets) == result  # reproducible
    pin = PINS.get(tuple(paths))
    if pin is not None:
        assert known_files.sha256(result.image) == pin
    return MainFirmware.from_bytes(result.image).image()


@pytest.fixture(scope="module")
def raw(firmware_file: Loader) -> bytes:
    return firmware_file("AH067_V0207.SFL", "V02.07")


@pytest.fixture(scope="module")
def stock(raw: bytes) -> bytes:
    return MainFirmware.from_bytes(raw).image()


@pytest.fixture(scope="module")
def image(raw: bytes) -> bytes:
    return _build(raw, FULL)


@pytest.fixture(scope="module")
def no_menu(raw: bytes) -> bytes:
    return _build(raw, NO_MENU)


def test_every_pin_is_built(raw: bytes) -> None:
    for paths, sha in PINS.items():
        sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
        assert known_files.sha256(apply_patch_sets(raw, sets).image) == sha
    assert FULL in PINS
    assert NO_MENU in PINS


def test_only_the_slots_and_the_code_change(raw: bytes, image: bytes) -> None:
    before = _build(raw, BASELINE)
    changed = {a for a in range(len(before)) if before[a] != image[a]}
    assert changed <= set(CODE_REGION) | set(SLOT_REGION)
    assert image[0x407C0:0x407D0] == b"YN\0\0\0\x04\x08\x00YL\0\0\0\x04\x08\x90"
    assert image[0x407D0:0x40800] == b"\xff" * 0x30  # slots 2-7 stay free


class Outcome:
    """How a command ended: answer text, ``?;``, or a silent return; and the RAM after it."""

    def __init__(self, cpu: Cpu, saves: int) -> None:
        self.pc = cpu.pc
        self.saves = saves
        self.answer = b""
        if cpu.pc == ANSWER:
            self.answer = bytes(cpu.read8(BUFFER + i) for i in range(cpu.r8(8)))
        self.ram = {
            a: v
            for a, v in cpu.ram.items()
            if not BUFFER <= a < BUFFER_END and a < STACK - 64 and a not in PER_COMMAND
        }

    @property
    def refused(self) -> bool:
        return self.pc == REJECT


def dispatch(image: bytes, port: int, command: bytes, ram: dict[int, int] | None = None) -> Outcome:
    """Run ``command`` (code and parameters, no ``;``) from the dispatcher's scan."""
    memory = dict(ram or {})
    memory |= {BUFFER + i: b for i, b in enumerate(command + b";")}
    memory |= {LENGTH[port]: len(command) - 2, BUSY: 0x01}
    cpu = Cpu(image, SCAN[port], ram=memory, er=[0, 0, 0, 0, 0x4444, 0x5555, 0x6666, STACK])
    cpu.push(CALLER)
    saves = 0
    for _ in range(20_000):
        if cpu.pc in {CALLER, REJECT, ANSWER}:
            return Outcome(cpu, saves)
        if cpu.pc == SAVE:
            saves += 1
            cpu.pc = cpu.pop()
            continue
        cpu.step()
    raise AssertionError(command)


PORTS = pytest.mark.parametrize("port", [1, 2])


@PORTS
def test_yn_read_answers_menu_162(image: bytes, port: int) -> None:
    for cfg in range(256):
        out = dispatch(image, port, b"YN", {CFG: cfg})
        digit = YN_OF_MENU[cfg >> 3 & 3]
        assert out.answer == f"YN{digit};".encode(), cfg
        stock_ex = dispatch(image, port, b"EX162", {CFG: cfg})
        menu = stock_ex.answer[5] - 0x30
        assert YN_OF_MENU[menu] == digit  # the same setting EX162 reads


@PORTS
def test_yn_set_is_the_ex162_set(image: bytes, port: int) -> None:
    for cfg in (0x00, 0x07, 0x08, 0x10, 0x18, 0xE7, 0xFF):
        for p1 in range(256):
            out = dispatch(image, port, b"YN" + bytes([p1]), {CFG: cfg})
            if p1 in b"0123":
                menu = MENU_OF_YN[p1 - 0x30]
                ref = dispatch(image, port, b"EX162" + bytes([0x30 + menu]), {CFG: cfg})
                assert (out.pc, out.saves, out.ram) == (ref.pc, ref.saves, ref.ram), (cfg, p1)
                assert out.pc == CALLER
                assert out.saves == 1
                assert out.ram[CFG] == (cfg & ~0x18) | menu << 3
            else:
                assert out.refused, (cfg, p1)
                assert out.saves == 0
                assert out.ram.get(CFG) == cfg


@PORTS
def test_yn_other_lengths_are_refused(image: bytes, port: int) -> None:
    for command in (b"YN00", b"YN000", b"YN1;0", b"YN0123456789"):
        out = dispatch(image, port, command, {CFG: 0x08})
        assert out.refused, command
        assert (out.saves, out.ram.get(CFG)) == (0, 0x08)


@PORTS
def test_yn_needs_menu_162(no_menu: bytes, port: int) -> None:
    for command in (b"YN", b"YN0", b"YN1", b"YN2", b"YN3"):
        out = dispatch(no_menu, port, command, {CFG: 0x08})
        assert out.refused, command
        assert (out.saves, out.ram.get(CFG)) == (0, 0x08)


def _vfo_ram(select: int, level: int) -> dict[int, int]:
    other = 1 - select
    return {
        VFO_SELECT: 0x80 * select,
        LEVEL_IN[select]: 0xA0 | level,
        LEVEL_IN[other]: 0x50 | (15 - level),
    }


@PORTS
@pytest.mark.parametrize("fixture", ["image", "no_menu"])
def test_yl_read_answers_the_rl_level(
    request: pytest.FixtureRequest, fixture: str, port: int
) -> None:
    patched: bytes = request.getfixturevalue(fixture)
    for select in (0, 1):
        for level in range(16):
            ram = _vfo_ram(select, level)
            ours = dispatch(patched, port, b"YL", ram)
            stock_rl = dispatch(patched, port, b"RL0", ram)
            assert stock_rl.answer == b"RL0%02d;" % level
            assert ours.answer == b"YL%02d;" % level, (select, level)
            assert ours.ram == stock_rl.ram


@PORTS
def test_yl_set_is_the_rl0_set(stock: bytes, image: bytes, port: int) -> None:
    chars = b"0123456789:/A "
    for select in (0, 1):
        ram = _vfo_ram(select, 7)
        for a in chars:
            for b in chars:
                p = bytes([a, b])
                out = dispatch(image, port, b"YL" + p, ram)
                ref = dispatch(stock, port, b"RL0" + p, ram)
                assert (out.pc, out.ram) == (ref.pc, ref.ram), (select, p)
                level = int(p) if p.isdigit() else 0
                assert (out.pc == CALLER) == (1 <= level <= 15), p


@PORTS
def test_yl_other_lengths_are_refused(image: bytes, port: int) -> None:
    ram = _vfo_ram(0, 7)
    for command in (b"YL0", b"YL007", b"YL0007", b"YL1;"):
        out = dispatch(image, port, command, ram)
        assert out.refused, command
        assert out.ram.get(LEVEL_IN[0]) == 0xA7


@PORTS
def test_stock_rl_and_ex_unchanged(stock: bytes, image: bytes, port: int) -> None:
    for select in (0, 1):
        ram = _vfo_ram(select, 9)
        for command in (b"RL0", b"RL005", b"RL015", b"RL016", b"RL1"):
            ours, ref = dispatch(image, port, command, ram), dispatch(stock, port, command, ram)
            assert (ours.pc, ours.answer, ours.ram) == (ref.pc, ref.answer, ref.ram), command
    for command in (b"EX001", b"EX116", b"EX11605", b"EX11609"):
        ours, ref = dispatch(image, port, command), dispatch(stock, port, command)
        assert (ours.pc, ours.answer, ours.saves) == (ref.pc, ref.answer, ref.saves), command
