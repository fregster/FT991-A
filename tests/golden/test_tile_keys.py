"""Golden test for WS8's MAIN tile-keys patch set (``patches/tile-keys/``).

The set builds on stock MAIN V02-07 into the pinned file, alone and together with the other
WS8 MAIN sets (``tx-status-bit``, ``scope-frame``). Its evidence resolves to verified
sections. Of the six 192-entry key tables, only the press slots of keys 53-57 and the
short-release slots of keys 55-56 change; every long, held, multi and release slot of keys
53-57 stays ``rts``. The tune entry 0xAA64 and quick split 0xB990 are referenced only where
stock references them. The H8SX interpreter (``tests/h8sx_emu.py``) runs the real press
dispatch through the gate stubs. The pins are the ones in ``patches/tile-keys/README.md``.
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
PATCHES = REPO_ROOT / "patches"
SET = PATCHES / "tile-keys" / "tile-keys.toml"
WS8_MAIN = (
    PATCHES / "tx-status-bit" / "tx-status-bit.toml",
    PATCHES / "scope-frame" / "scope-frame.toml",
)
PIN = "e3d896849ec820a07db3ff8af256ae5b22d637b07baefbae829b85b13576ebc8"
SIZE = 716_684
PIN_WS8 = "41d6d5548f5ebb0a813a4210aef9cec2f8ab6aeb9f68bb2bc5441bb7996df051"
SIZE_WS8 = 716_840

#: dispatcher (mov.b @0xFF2432,r0l; jsr 0x2C38E; .word 0xBF) -> table base
TABLES = {
    "press": (0x1571E, 0x1572A),
    "short": (0x15A2A, 0x15A36),
    "long": (0x15D36, 0x15D42),
    "held": (0x16042, 0x1604E),
    "multi": (0x1634E, 0x1635A),
    "release": (0x1665A, 0x16666),
}
KEYS = 192
RTS = 0x15442
TUNE, QUICK_SPLIT = 0xAA64, 0xB990
STUB, ATT, IPO, VOX, REFUSED = 0x3E240, 0x3E240, 0x3E24E, 0x3E25C, 0x3E26A
#: (table, key) -> new handler; every other slot of every table keeps its stock value
CHANGED = {
    ("press", 53): ATT,
    ("press", 54): IPO,
    ("press", 55): 0xA856,
    ("press", 56): 0xB8DC,
    ("press", 57): VOX,
    ("short", 55): 0xA938,
    ("short", 56): 0xB954,
}
HANDLER = {ATT: 0xEC64, IPO: 0xECF4, VOX: 0xFBC8}
#: btst #7,@0xFF2048:32; bne 0x3E26A; jmp @handler:24 (x3), then bset #0,@0xFF2009:32; rts
CODE = bytes.fromhex(
    "6a3000ff2048737046205a00ec64"
    "6a3000ff2048737046125a00ecf4"
    "6a3000ff2048737046045a00fbc8"
    "6a3800ff200970005470"
)
STACK, CALLER = 0xFFBF00, 0x27924  # the main loop, after jsr 0x152BA
GATE, CONSUMED = 0xFF2048, 0xFF2009


def table(image: bytes, name: str) -> list[int]:
    base = TABLES[name][1]
    assert image[base - 2 : base] == b"\x00\xbf"
    return [int.from_bytes(image[base + 4 * k : base + 4 * k + 4], "big") for k in range(KEYS)]


def references(image: bytes, target: int) -> set[tuple[str, int]]:
    """Every 32-bit image of ``target``, and every jsr/jmp @target:24, in the flash image."""
    found = set()
    word, short = target.to_bytes(4, "big"), target.to_bytes(3, "big")
    for at in range(len(image) - 3):
        if image[at : at + 4] == word:
            found.add(("abs32", at))
        if image[at] in {0x5A, 0x5E} and image[at + 1 : at + 4] == short:
            found.add(("call24", at))
    return found


@pytest.fixture(scope="module")
def images(firmware_file: Loader) -> tuple[bytes, bytes]:
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == (PIN, SIZE)
    stock = MainFirmware.from_bytes(raw)
    built = MainFirmware.from_bytes(result.image)  # header CHECK SUM verified here
    old, new = stock.records, built.records
    shape = [(r.kind, r.address, len(r.data)) for r in old[:-1]]
    assert [(r.kind, r.address, len(r.data)) for r in new[: len(old) - 1]] == shape
    assert [(r.address, len(r.data)) for r in new[len(old) - 1 : -1]] == [
        (0x3E240, 16),
        (0x3E250, 16),
        (0x3E260, 16),
        (0x3E270, 4),
    ]
    assert new[-1] == old[-1]
    return stock.image(), built.image()


def test_only_one_set_in_the_directory() -> None:
    assert [p.name for p in SET.parent.glob("*.toml")] == [SET.name]


def test_only_the_declared_bytes_change(images: tuple[bytes, bytes]) -> None:
    before, after = images
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    assert patch_set.sections[0].data == CODE  # the asm itself is re-checked by test_assembler
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= set(range(STUB, STUB + len(CODE)))
    differs = {a for a, (s, b) in enumerate(zip(before, after, strict=True)) if s != b}
    assert differs <= declared
    assert after[STUB : STUB + len(CODE)] == CODE
    assert after[STUB + len(CODE) : STUB + 0x40] == b"\xff" * (0x40 - len(CODE))


def test_only_the_intended_table_entries_change(images: tuple[bytes, bytes]) -> None:
    before, after = images
    for name in TABLES:
        old, new = table(before, name), table(after, name)
        for key in range(KEYS):
            want = CHANGED.get((name, key), old[key])
            assert new[key] == want, (name, key)
    for name, key in CHANGED:
        assert table(before, name)[key] == RTS  # the slots used were empty


@pytest.mark.parametrize("name", ["long", "held", "multi", "release"])
def test_holds_on_the_tiles_stay_rts(images: tuple[bytes, bytes], name: str) -> None:
    _, after = images
    assert table(after, name)[53:58] == [RTS] * 5
    assert after[RTS : RTS + 2] == b"\x54\x70"  # rts


def test_tap_only_actions_have_no_short_release(images: tuple[bytes, bytes]) -> None:
    _, after = images
    assert [table(after, "short")[k] for k in (53, 54, 57)] == [RTS] * 3


@pytest.mark.parametrize("target", [TUNE, QUICK_SPLIT])
def test_tune_and_quick_split_keep_their_stock_references(
    images: tuple[bytes, bytes], target: int
) -> None:
    before, after = images
    stock = references(before, target)
    assert references(after, target) == stock
    # the panel long slots (keys 9 and 26) and the CAT jsr (AC2, quick split)
    assert stock == (
        {("abs32", 0x15D66), ("call24", 0x209C8)}
        if target == TUNE
        else {
            ("abs32", 0x15DAA),
            ("call24", 0x237D4),
        }
    )
    for name in TABLES:
        assert target not in table(after, name)[48:], name  # no touch key reaches it


def run_press(image: bytes, key: int, ram: dict[int, int]) -> Cpu:
    """Run the press dispatcher for ``key`` until it reaches a handler (or returns)."""
    cpu = Cpu(image, TABLES["press"][0], ram={0xFF2432: key, **ram}, er=[0] * 7 + [STACK])
    cpu.push(CALLER)
    cpu.run_until({CALLER, *HANDLER.values(), 0xA856, 0xB8DC})
    return cpu


@pytest.mark.parametrize("stub", [ATT, IPO, VOX])
def test_stub_jumps_to_the_handler_with_the_dispatch_stack(
    images: tuple[bytes, bytes], stub: int
) -> None:
    _, after = images
    key = next(k for (n, k), v in CHANGED.items() if n == "press" and v == stub)
    cpu = run_press(after, key, {GATE: 0x7F, CONSUMED: 0})
    assert cpu.pc == HANDLER[stub]
    assert cpu.er[7] == STACK - 4  # entered by jmp: the caller's return address on top
    assert cpu.read(cpu.er[7], 4) == CALLER
    assert cpu.ram[CONSUMED] == 0


@pytest.mark.parametrize("stub", [ATT, IPO, VOX])
def test_stub_refuses_like_the_f_menu_when_0xff2048_bit_7_is_set(
    images: tuple[bytes, bytes], stub: int
) -> None:
    before, after = images
    key = next(k for (n, k), v in CHANGED.items() if n == "press" and v == stub)
    cpu = run_press(after, key, {GATE: 0x80, CONSUMED: 0})
    assert (cpu.pc, cpu.er[7], cpu.ram[CONSUMED]) == (CALLER, STACK, 0x01)
    # the F-menu path refuses the same way (0xE544 -> 0xE56A): bset #0,@0xFF2009; rts
    assert before[0xE544:0xE54E] == after[STUB : STUB + 8] + b"\x46\x1c"
    assert before[0xE56A:0xE574] == after[REFUSED : REFUSED + 10]


@pytest.mark.parametrize(("key", "handler"), [(55, 0xA856), (56, 0xB8DC)])
def test_tuner_and_split_presses_are_the_panel_handlers(
    images: tuple[bytes, bytes], key: int, handler: int
) -> None:
    before, after = images
    cpu = run_press(after, key, {})
    assert (cpu.pc, cpu.er[7]) == (handler, STACK - 4)
    panel = 9 if key == 55 else 26
    for name in TABLES:
        if name in {"press", "short"}:
            assert table(after, name)[key] == table(before, name)[panel], name


def test_stock_press_of_keys_53_to_57_is_rts(images: tuple[bytes, bytes]) -> None:
    before, _ = images
    for key in range(53, 58):
        assert run_press(before, key, {}).pc == CALLER


def test_combines_with_the_other_ws8_main_sets(firmware_file: Loader) -> None:
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in (SET, *WS8_MAIN)]
    result = apply_patch_sets(raw, sets)  # refuses overlapping entries or sections
    assert (known_files.sha256(result.image), len(result.image)) == (PIN_WS8, SIZE_WS8)
    assert apply_patch_sets(raw, list(reversed(sets))) == result  # order-independent
    spans = sorted(
        (s.address, s.address + len(s.data)) for patch_set in sets for s in patch_set.sections
    )
    assert spans == [(0x3E200, 0x3E220), (0x3E220, 0x3E232), (STUB, STUB + len(CODE))]
    alone = MainFirmware.from_bytes(apply_patch_sets(raw, sets[:1]).image).image()
    together = MainFirmware.from_bytes(result.image).image()
    assert together[0x15000:0x17000] == alone[0x15000:0x17000]
    assert together[STUB : STUB + 0x40] == alone[STUB : STUB + 0x40]
