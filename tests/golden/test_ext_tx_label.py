"""Golden test for WS8's extended-TX label (``patches/ext-tx-label/``, issue #53).

The set builds on stock TFT V02-00 into a pinned image, alone and together with
``tft-waterfall``, scope-layout S1, S1 + S2 and the New-layout art (no overlap, order
independent), and changes only its declared bytes.

Differential emulation (``tests/sh2a_emu.py``, the phase 3d gate): the stock header routine
0x0C009562 and the patched one run on the same common records with every callee stubbed.
With frame byte 37 bit 5 clear, the two make the same calls with the same arguments and
return the same callee-saved registers and stack: the screen is stock. With the bit set, the
only difference is a call of the stock text routine with ``EXT TX`` in place of the clock.
Evidence: ``analysis/tft/ext_tx_label.md``.
"""

import random
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import fonts, tft_images
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
BASE = 0x0C000000

LABEL = REPO_ROOT / "patches" / "ext-tx-label" / "ext-tx-label.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
NEW_LAYOUT = REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml"
S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"

#: patch-set files built together -> output SHA-256 (also in the README)
PINS = {
    (LABEL,): "1ce7b965bd796b6b51027ce510a9bebbb8804ea6ca8ae7c210c2c15cb2ed4310",
    (LABEL, WATERFALL): "9515ad5d937db43c5ef270ae3aef960dac849b7a791b9de5993a31bbaf85ecad",
    (LABEL, S1, WATERFALL): "1a8e691f291b7eaebfb68d44bba79aced1512be7632baab4560ca09aebc2fe40",
    (LABEL, NEW_LAYOUT): "13dde97f8563712ccc389cc217cc3dd0157333b3f8dd41210d9d79997bfec12c",
    (LABEL, S1, S2, WATERFALL): "2a6af9b7e7726df52bdb3509447ece40007344df181d90386974852838b4246c",
}
#: bytes the set may change: (address, length)
DECLARED = ((0x0C009C1C, 4), (0x0C001EB0, 48), (0x0C001FE4, 18))

HEADER = 0x0C009562
CLOCK = 0x0C014192
TEXT = 0x0C018F08
IMAGE_LOOKUP = 0x0C037354
CALLEES = (
    0x0C018EDA,  # backlight
    0x0C03740C,  # clear
    0x0C0287BC,
    IMAGE_LOOKUP,
    0x0C025A00,  # blit
    TEXT,
    CLOCK,
    0x0C013C04,  # MULTI label and bar
    0x0C0136AC,  # frequency digits
    0x0C013B86,  # DG-ID text instead of the digits
)
RECORD = 0x0C3E0000
STACK = 0x0C3F0000
EXT_TX_OFFSET, EXT_TX_BIT = 36, 0x20  # frame byte 37 bit 5
LABEL_CALL = (TEXT, 3, b"EXT TX", 6, 0x00FF00FF, (264, 1, 1))

Call = tuple[object, ...]


def _build(stock: bytes, paths: tuple[Path, ...]) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
    loaded = dict(
        fonts.load(REPO_ROOT, ["saira-italic", "saira-medium", "saira-semicondensed-italic"])
    )
    return apply_patch_sets(stock, sets, loaded).image


@pytest.fixture(name="stock", scope="module")
def _stock(firmware_file: Loader) -> bytes:
    return firmware_file("TFT_AH067M_V02-00.bin", "V02.00")


@pytest.fixture(name="patched", scope="module")
def _patched(stock: bytes) -> bytes:
    return _build(stock, (LABEL,))


@pytest.mark.parametrize("paths", list(PINS), ids=lambda p: "+".join(x.stem for x in p))
def test_pins_and_order(stock: bytes, paths: tuple[Path, ...]) -> None:
    import hashlib  # noqa: PLC0415 - only this test needs it

    image = _build(stock, paths)
    assert hashlib.sha256(image).hexdigest() == PINS[paths]
    assert _build(stock, tuple(reversed(paths))) == image


def test_only_declared_bytes_change(stock: bytes, patched: bytes) -> None:
    assert len(patched) == len(stock)
    changed = {i for i, (a, b) in enumerate(zip(stock, patched, strict=True)) if a != b}
    allowed = {a - BASE + k for a, n in DECLARED for k in range(n)}
    assert changed
    assert changed <= allowed


def test_label_corner_is_black_in_every_header_colour(stock: bytes) -> None:
    for index in range(11, 18):  # menu 006: images 12-17 and 11
        rows = tft_images.stock_image(stock, index).pixmap().rows
        assert all(rows[y][x] == 0 for y in range(10) for x in range(258, 320)), index


def _run(image: bytes, record: bytes) -> tuple[list[Call], list[int]]:
    cpu = Cpu(image)
    calls: list[Call] = []

    def stub(address: int) -> Callable[[Cpu], None]:
        def run(c: Cpu) -> None:
            stack = tuple(c.read(c.r[15] + 4 * i, 4) for i in range(3))
            if address == TEXT:
                text = bytes(c.read8(c.r[5] + i) for i in range(c.r[6]))
                calls.append((TEXT, c.r[4], text, c.r[6], c.r[7], stack))
            else:
                calls.append((address, *c.r[4:8], stack))
            c.r[0] = 0x0C3D0000 if address == IMAGE_LOOKUP else 0
            for k in range(1, 8):  # callers may not rely on scratch registers
                c.r[k] = 0xBAD0 + k

        return run

    cpu.stubs = {a: stub(a) for a in CALLEES}
    for i, byte in enumerate(record):
        cpu.ram[RECORD + i] = byte
    cpu.r[4], cpu.r[15] = RECORD, STACK
    for k in range(8, 15):
        cpu.r[k] = 0x5A5A0000 + k
    cpu.call(HEADER)
    return calls, cpu.r[8:16]


def _records() -> list[bytes]:
    rng = random.Random(53)  # noqa: S311 - test inputs, not cryptography
    records = [bytes(81), bytes([0xFF]) * 81]
    records += [bytes(rng.randrange(256) for _ in range(81)) for _ in range(60)]
    return records


def test_bit_clear_draws_exactly_as_stock(stock: bytes, patched: bytes) -> None:
    for record in _records():
        clear = bytearray(record)
        clear[EXT_TX_OFFSET] &= ~EXT_TX_BIT
        assert _run(patched, bytes(clear)) == _run(stock, bytes(clear))


def test_bit_set_draws_the_label_instead_of_the_clock(stock: bytes, patched: bytes) -> None:
    for record in _records():
        on = bytearray(record)
        on[EXT_TX_OFFSET] |= EXT_TX_BIT
        stock_calls, stock_regs = _run(stock, bytes(on))
        calls, regs = _run(patched, bytes(on))
        assert regs == stock_regs
        clock = [i for i, c in enumerate(stock_calls) if c[0] == CLOCK]
        assert len(clock) == 1
        expected = list(stock_calls)
        expected[clock[0]] = LABEL_CALL
        assert calls == expected
