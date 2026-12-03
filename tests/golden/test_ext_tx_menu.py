"""Golden test for extended-TX menu item 154 (``patches/ext-tx/ext-tx-menu.toml``, WS7 D7.5).

Built on stock MAIN V02.07 together with ``menu-ext`` and ``ext-tx-core`` into a pinned
image. The H8SX interpreter (``tests/h8sx_emu.py``) runs the real bytes from the menu
switch entry to the item's cases for every starting value of the flag byte, and checks
the safety properties of ``SAFETY.md``:

- the flag becomes ON (exactly 0xA5) only by ``-`` from the armed state ``SURE? TURN -``,
  and the armed state is reached only by ``+`` from OFF, so no single step turns it on;
- every step from ON turns it off; default, set-default and every reset value are OFF;
- CAT ``EX154`` set is refused for any value, and ``EX154`` read reports 1 only for ON;
- the armed state never persists: leaving edit mode, closing the menu and the start-up
  load turn 0x01 into OFF and otherwise behave exactly as stock;
- the indicator bit is set exactly while the flag is ON, without disturbing menu 115's bit;
- frame byte 37 bit 5 (WS8's header label) is written both ways, 1 exactly while the flag is
  ON, and the status-block builder is otherwise stock.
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
    REPO_ROOT / "patches" / "ext-tx" / "ext-tx-core.toml",
    REPO_ROOT / "patches" / "ext-tx" / "ext-tx-menu.toml",
]
PIN = ("ff45a255568b202c86d9c138d1bd324780e32fb455be56b929fb1b4d20f72836", 719_530)

FLAG, ON, ARMED, OFF = 0xFFB468, 0xA5, 0x01, 0x00
MENU_115 = 0xFFB445  # bit 7: the stock flag behind frame 0x21 byte 0x52 bit 6
CURSOR = 0xFFB316
INDEX = 153  # item 154
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT = 0x19936, 0x1E37A  # stock tails the cases jump to
FRAME_52 = 0x2F8C2
BYTE_37 = 0x2D1CA  # status-block builder 0x2CBAA, end of frame byte 37
BUILDER_STATE = 0xFF203A  # the stock bclr #1 after byte 37 clears bit 1
CALLER = 0xABCDE0
STACK = 0xFFC000
BUFFER = 0xFF2800
MENU_STATE = 0xFF201D  # bit 6 menu open, bit 5 edit mode, bit 4 changed (menu.md §1)
EDIT_EXIT, MENU_CLOSE, BLOCK_LOAD, EEPROM_READ = 0xA76E, 0xA6E0, 0x8434, 0x94B4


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


def run(image: bytes, site: int, flag: int, stops: set[int] | None = None) -> Cpu:
    """Enter a menu switch for item 154 with the flag byte at ``flag``; run to a stop."""
    cpu = Cpu(image, site, ram={FLAG: flag}, er=[INDEX, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER} | (stops or set()))
    return cpu


def step(image: bytes, site: int, flag: int) -> int:
    return run(image, site, flag).read8(FLAG)


def test_item_154_is_the_last_item(image: bytes) -> None:
    cpu = Cpu(image, 0x16976, ram={CURSOR: INDEX}, er=[INDEX, 0, 0, 0, 0, 0, 0, STACK])
    cpu.run_until({0x1697E})
    assert cpu.r8(8) == 0  # 154 wraps to 001
    cpu = Cpu(image, 0x1699E, er=[0, 0, 0, 0, 0, 0, 0, STACK])
    cpu.run_until({0x169A6})
    assert cpu.r8(8) == INDEX  # 001 wraps to 154
    name = Cpu(image, 0x2E300, er=[INDEX, INDEX * 0x28, 0, 0, 0, 0, 0, STACK])
    name.run_until({0x2E306})
    record = bytes(name.read8(name.er[1] + i) for i in range(40))
    assert record == b"154 TX GNRL     EXT TX                  "


def test_confirmation_sequence(image: bytes) -> None:
    assert step(image, INC, OFF) == ARMED
    assert step(image, DEC, ARMED) == ON
    assert step(image, INC, ARMED) == OFF
    assert step(image, INC, ON) == OFF
    assert step(image, DEC, ON) == OFF
    assert step(image, DEC, OFF) == OFF


@pytest.mark.parametrize("site", [INC, DEC])
def test_no_single_step_turns_it_on_except_from_armed(image: bytes, site: int) -> None:
    for flag in range(256):
        after = step(image, site, flag)
        assert after in {OFF, ARMED, ON}, flag
        if after == ON:
            assert (site, flag) == (DEC, ARMED)
        if after == ARMED:
            assert site == INC
            assert flag not in {ARMED, ON}


def test_defaults_are_off(image: bytes) -> None:
    for flag in range(256):
        assert step(image, SET_DEFAULT, flag) == OFF
        assert run(image, IS_DEFAULT, flag).c == (flag not in {ON, ARMED}), flag
    reset_images = (0x74FE,)  # the menu-reset and full-reset ROM default byte for 0xFFB468
    assert all(image[a] == OFF for a in reset_images)


def test_value_text(image: bytes) -> None:
    texts = {OFF: b"OFF             ", ARMED: b"SURE? TURN -    ", ON: b"ON              "}
    for flag in range(256):
        cpu = run(image, FORMAT, flag, {VALUE_COPY})
        assert cpu.pc == VALUE_COPY
        text = bytes(cpu.read8(cpu.er[1] + i) for i in range(16))
        assert text == texts.get(flag, texts[OFF]), flag


def test_cat_can_read_but_never_set(image: bytes) -> None:
    for flag in range(256):
        cpu = run(image, EX_SET, flag)
        assert not cpu.c  # refused: the caller answers ?;
        assert cpu.read8(FLAG) == flag
        cpu = run(image, EX_READ, flag, {EX_DIGIT})
        assert cpu.pc == EX_DIGIT
        assert cpu.r8(8) == (1 if flag == ON else 0)
    digits = Cpu(image, 0x1C94A, er=[INDEX, 0, 0, 0, 0, 0, 0, STACK])
    digits.run_until({0x1C952})
    assert digits.r8(9) == 1
    for number, accepted in ((154, True), (155, False)):  # r0 = item number; bcc -> ?;
        ex_range = Cpu(image, 0x21896, er=[number, 0, 0, 0, 0, 0, 0, STACK])
        ex_range.run_until({0x2189A})
        assert ex_range.c == accepted, number


def test_indicator_bit(image: bytes) -> None:
    for flag in range(256):
        for menu_115 in (0x00, 0x80):
            cpu = Cpu(
                image,
                FRAME_52,
                ram={FLAG: flag, MENU_115: menu_115},
                er=[0x1111, 0x2222, BUFFER, 0, 0, 0, 0, STACK],
            )
            cpu.push(CALLER)
            cpu.run_until({FRAME_52 + 14})
            expected = (0x40 if menu_115 else 0) | (0x01 if flag == ON else 0)
            assert cpu.read8(BUFFER) == expected, (flag, menu_115)
            assert cpu.er[:7] == [0x1111, 0x2222, BUFFER, 0, 0, 0, 0]
            assert cpu.er[7] == STACK - 4


def run_byte_37(image: bytes, flag: int, byte: int, state: int) -> Cpu:
    regs = [0x10101010 * k for k in range(7)]
    regs[2] = BUFFER
    cpu = Cpu(
        image, BYTE_37, ram={FLAG: flag, BUFFER: byte, BUILDER_STATE: state}, er=[*regs, STACK]
    )
    cpu.run_until({BYTE_37 + 10})
    return cpu


def test_header_indicator_bit(stock: bytes, image: bytes) -> None:
    cases = [(f, b, s) for f in range(256) for b in (0x00, 0xFF, 0xA5, 0x5A) for s in (0x00, 0xFF)]
    cases += [(f, b, 0x02) for f in (OFF, ARMED, ON) for b in range(256)]
    for flag, byte, state in cases:
        before = run_byte_37(stock, flag, byte, state)
        after = run_byte_37(image, flag, byte, state)
        want = (byte & ~0x20) | (0x20 if flag == ON else 0)
        assert after.read8(BUFFER) == want, (flag, byte, state)
        assert before.read8(BUFFER) == byte
        assert after.read8(BUILDER_STATE) == before.read8(BUILDER_STATE) == state & ~0x02
        assert after.er[1:] == before.er[1:]  # er2 advanced past byte 37, stack balanced
        assert after.er[0] & ~0xFF == before.er[0] & ~0xFF  # only r0l changes (dead)


def disarmed(flag: int) -> int:
    return OFF if flag == ARMED else flag


def run_hook(image: bytes, site: int, flag: int, state: int) -> Cpu:
    regs = [0x10101010 * k for k in range(7)]
    cpu = Cpu(image, site, ram={FLAG: flag, MENU_STATE: state}, er=[*regs, STACK])
    cpu.run_until({site + 8})
    return cpu


@pytest.mark.parametrize("site", [EDIT_EXIT, MENU_CLOSE])
def test_leaving_edit_or_menu_disarms_and_is_otherwise_stock(
    stock: bytes, image: bytes, site: int
) -> None:
    cases = [(f, s) for f in range(256) for s in (0x00, 0x10, 0x30, 0x40, 0x70, 0xFF)]
    cases += [(f, s) for f in (OFF, ARMED, ON, 0x02, 0xFF) for s in range(256)]
    for flag, state in cases:
        before = run_hook(stock, site, flag, state)
        after = run_hook(image, site, flag, state)
        assert after.read8(MENU_STATE) == before.read8(MENU_STATE), (flag, state)
        if site == EDIT_EXIT:  # the stock beq at 0xA776 reads Z; after 0xA6E0 comes a jsr
            assert after.z == before.z, (flag, state)  # to 0x8544, which sets the flags
        assert after.er == before.er
        assert after.read8(FLAG) == disarmed(flag), (flag, state)


def test_start_up_load_disarms(stock: bytes, image: bytes) -> None:
    for flag in range(256):
        runs = []
        for firmware in (stock, image):
            cpu = Cpu(firmware, BLOCK_LOAD, er=[0, 0, 0, 0, 0, 0, 0, STACK])
            cpu.push(CALLER)
            cpu.run_until({EEPROM_READ})
            arguments = cpu.er[:7]
            cpu.write(FLAG, flag, 1)  # what the EEPROM read delivered
            cpu.pc = cpu.pop()  # return from the read
            cpu.run_until({CALLER})
            runs.append((arguments, cpu.read8(FLAG)))
        assert runs[1][0] == runs[0][0]  # same read of the same block
        assert runs[0][1] == flag
        assert runs[1][1] == disarmed(flag)


def test_armed_then_leaving_edit_cannot_turn_it_on(image: bytes) -> None:
    armed = step(image, INC, OFF)
    assert armed == ARMED
    for site in (EDIT_EXIT, MENU_CLOSE):
        left = run_hook(image, site, armed, 0x70).read8(FLAG)
        assert left == OFF
        assert step(image, DEC, left) == OFF  # a later - alone does nothing
