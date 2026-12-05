"""Golden test for the main-loop stage table (``patches/main-loop-ext/``, WS7).

Built on stock MAIN V02.07 into a pinned image (``combined_pins.toml``, section
``main-loop-ext``). The H8SX interpreter (``tests/h8sx_emu.py``) runs the loop's last
stage call at 0x2793C on the stock and patched images, with the stock stage 0x511C
replaced by a recorder:

- with every slot empty, 0x511C is entered once with the stock registers and the return
  to 0x27940 has the same er1-er7, the same RAM and the same stack as stock;
- with test stages in chosen slots, they run after 0x511C in slot order, and er4-er6
  survive stages that clobber er0-er3;
- only 0x2793C and the dispatcher's own range change.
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
PINS = combined_pins.section("main-loop-ext")
MLX = REPO_ROOT / "patches" / "main-loop-ext" / "main-loop-ext.toml"

SITE, AFTER, LAST_STAGE = 0x2793C, 0x27940, 0x511C
SLOTS = 0x418C0
CODE = range(0x41800, 0x418C0)
STACK = 0xFFC000
REGS = [0x10101010, 0x21212121, 0x32323232, 0x43434343, 0x54545454, 0x65656565, 0x76767676]
#: A free flash area for test stages (outside every registered row).
TEST_STAGES = 0x50000


def _build(raw: bytes, paths: Iterable[Path]) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    result = apply_patch_sets(raw, sets)
    assert apply_patch_sets(raw, sets) == result  # reproducible
    assert known_files.sha256(result.image) == PINS[tuple(paths)]
    return MainFirmware.from_bytes(result.image).image()


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> bytes:
    return MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07")).image()


@pytest.fixture(scope="module")
def image(firmware_file: Loader) -> bytes:
    return _build(firmware_file("AH067_V0207.SFL", "V02.07"), (MLX,))


def test_every_pin_is_built(firmware_file: Loader) -> None:
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    for paths, sha in PINS.items():
        sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
        assert known_files.sha256(apply_patch_sets(raw, sets).image) == sha


def test_only_the_site_and_the_dispatcher_change(stock: bytes, image: bytes) -> None:
    changed = {a for a in range(len(stock)) if stock[a] != image[a]}
    assert changed <= set(range(SITE, SITE + 4)) | set(CODE)
    assert image[SITE : SITE + 4] == bytes.fromhex("5e041800")
    assert image[SLOTS : SLOTS + 64] == b"\xff" * 64


def _run(image: bytes, stages: dict[int, int]) -> tuple[Cpu, list[tuple[str, list[int]]]]:
    """Run from 0x2793C; ``stages`` maps a test-stage address to the value it puts in er0-er3."""
    cpu = Cpu(image, SITE, ram={0xFFB000: 0x5A}, er=[*REGS, STACK])
    cpu.push(0xABCDE0)  # the loop never returns; this only marks the stack depth
    calls: list[tuple[str, list[int]]] = []
    for _ in range(2000):
        if cpu.pc == AFTER:
            return cpu, calls
        if cpu.pc == LAST_STAGE:
            calls.append(("0x511C", list(cpu.er[:7])))
            cpu.pc = cpu.pop()
            continue
        if cpu.pc in stages:
            calls.append((hex(cpu.pc), list(cpu.er[:7])))
            cpu.er[:4] = [stages[cpu.pc]] * 4  # a stage may clobber er0-er3
            cpu.pc = cpu.pop()
            continue
        cpu.step()
    raise AssertionError(hex(cpu.pc))


def test_empty_table_behaves_as_stock(stock: bytes, image: bytes) -> None:
    before, stock_calls = _run(stock, {})
    after, calls = _run(image, {})
    assert stock_calls == [("0x511C", REGS)]
    assert calls == stock_calls  # 0x511C once, with the stock registers
    assert after.er[1:] == before.er[1:]  # er0 and the flags are dead at the loop's bra
    assert after.er[7] == before.er[7]
    outside_frames = STACK - 64  # the stack bytes the dispatcher and 0x511C can write
    assert {a: v for a, v in after.ram.items() if not outside_frames <= a < STACK - 4} == {
        a: v for a, v in before.ram.items() if not outside_frames <= a < STACK - 4
    }


def _with_slots(image: bytes, slots: dict[int, int]) -> bytes:
    data = bytearray(image)
    for slot, target in slots.items():
        data[SLOTS + 4 * slot : SLOTS + 4 * slot + 4] = target.to_bytes(4, "big")
    return bytes(data)


@pytest.mark.parametrize(
    "slots",
    [
        {0: TEST_STAGES},
        {15: TEST_STAGES},
        {0: TEST_STAGES, 1: TEST_STAGES + 0x10, 2: TEST_STAGES + 0x20},
        {3: TEST_STAGES + 0x20, 9: TEST_STAGES, 14: TEST_STAGES + 0x10},
    ],
)
def test_filled_slots_run_in_order_after_the_stock_stage(
    image: bytes, slots: dict[int, int]
) -> None:
    stages = {target: 0xC0DE0000 + i for i, target in enumerate(slots.values())}
    cpu, calls = _run(_with_slots(image, slots), stages)
    expected = ["0x511C", *(hex(slots[s]) for s in sorted(slots))]
    assert [name for name, _ in calls] == expected
    assert calls[0][1] == REGS
    assert cpu.er[4:7] == REGS[4:7]
    assert cpu.er[7] == STACK - 4
