"""Differential emulation of the scope painters: ours (S2b piece b2a) against stock.

Both stock painters (SPECTRUM 0x0C015A12, WATER FALL 0x0C015C54) and the image built with
``scope-layout-s2.toml`` run in our SH-2A interpreter (``tests/sh2a_emu.py``) on the same
inputs: every level byte, the column index cases (not positive, even, odd), the column
variable at the start, middle and wrap, and every sprite selection (no frame, styles 0-15).
They must write exactly the same bytes and return with the same callee-saved registers,
MACH, MACL, FPSCR and stack pointer in state 1, in any state byte the engine counts as
state 1, and transmitting in states 3 and 5. Piece c1's scope-mode gate, state 2's 20-row
block over a derived sprite, S3a's split, row map and fill mode, and S3b's blocks of states
3-5 are checked against the host model ``paint_column``. This is the differential-emulation gate of
``docs/PROGRAM.md`` phase 3d, as ``tests/h8sx_emu.py`` and ``tests/c674x_emu.py``. The stock
bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol

import pytest

from ft991a import tft_images as t
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import RETURN, Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_layouts", REPO_ROOT / "tools" / "display" / "layouts.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lm = _load()


class PainterLike(Protocol):
    """The fields of ``layouts.Painter`` the runs use."""

    name: str
    entry: int
    rows: int
    buffer: int
    column: int
    level: int
    default: int
    sprites: tuple[int, ...]


S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
FRAME_LOOKUP = 0x0C019D02
LEVELS = 0x0C3E0000
FRAME = 0x0C3E1000
STACK = 0x0C3F0000


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)]
    return stock, apply_patch_sets(stock, sets).image


def setup(  # noqa: PLR0913, PLR0917 - one test case
    image: bytes,
    painter: PainterLike,
    level: int,
    index: int,
    column: int,
    style: int | None,
    *,
    state: int = 0,
    mode_byte: int = 0x0A,
    tx: bool = False,
) -> Cpu:
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.TX_BYTE, 0x02 if tx else 0, 1)
    cpu.write(FRAME, mode_byte, 1)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, index & 0xFFFFFFFF, STACK
    for k in range(8, 15):
        cpu.r[k] = 0x11110000 * (k - 7) & 0xFFFFFFFF
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.write((LEVELS + index) & 0xFFFFFFFF, level, 1)
    cpu.write(painter.column, column, 4)
    cpu.write(painter.level, 0x55, 4)
    if style is not None:
        cpu.write(FRAME + 15, style << 4 | 0x0A, 1)

    def lookup(c: Cpu) -> None:
        assert c.r[4] & 0xFF == 0x21
        c.r[0] = 0 if style is None else FRAME

    cpu.stubs[FRAME_LOOKUP] = lookup
    return cpu


def written(cpu: Cpu) -> dict[int, int]:
    """Every byte the run holds outside the stack and the two bytes the test sets itself."""
    return {
        a: v
        for a, v in cpu.ram.items()
        if not STACK - 0x100 <= a < STACK and a not in {lm.STATE_BYTE, FRAME, lm.TX_BYTE}
    }


def run(  # noqa: PLR0913, PLR0917 - one test case
    image: bytes,
    painter: PainterLike,
    level: int,
    index: int,
    column: int,
    style: int | None,
    *,
    state: int = 0,
    mode_byte: int = 0x0A,
    tx: bool = False,
) -> tuple[dict[int, int], tuple[int, ...]]:
    cpu = setup(
        image, painter, level, index, column, style, state=state, mode_byte=mode_byte, tx=tx
    )
    cpu.call(painter.entry)
    assert cpu.pc == RETURN
    return written(cpu), (*cpu.r[8:16], cpu.mach, cpu.macl, cpu.fpscr)


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_our_painter_writes_what_stock_writes_for_every_level(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    stock, ours = images
    for level in range(256):
        args = (painter, level, 3, 10, 2)
        assert run(ours, *args) == run(stock, *args), level


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_our_painter_matches_stock_on_columns_and_sprites(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    stock, ours = images
    cases = [
        (level, index, column, style)
        for level in (0, 4, 5, 128, 255)
        for index in (-1, 0, 1, 2, 7)
        for column in (0, 150, 297, 298, 299, 400)
        for style in (None, 0, 1, 6)
    ]
    cases += [(200, 5, 20, style) for style in range(16)]
    for case in cases:
        assert run(ours, painter, *case) == run(stock, painter, *case), case


def test_painter_constants_are_the_stock_literals(images: tuple[bytes, bytes]) -> None:
    """The parameter blocks hold what the stock painters load (layout_state2.md §8)."""
    stock, _ = images

    def word(address: int) -> int:
        return int.from_bytes(stock[address - lm.BASE : address - lm.BASE + 4], "big")

    spectrum, waterfall = lm.PAINTERS
    assert [word(0x0C015AC4 + 4 * k) for k in range(6)] == list(spectrum.sprites)
    assert word(0x0C015ADC) == word(0x0C015D38) == spectrum.default
    assert word(0x0C015D48) == spectrum.buffer
    assert (word(0x0C015D3C), word(0x0C015D44)) == (spectrum.column, spectrum.level)
    assert [word(0x0C015D54 + 4 * k) for k in range(6)] == list(waterfall.sprites)
    assert word(0x0C015D6C) == waterfall.default
    assert word(0x0C015FC8) == waterfall.buffer
    assert (word(0x0C015D70), word(0x0C015D74)) == (waterfall.column, waterfall.level)


@pytest.mark.parametrize(("state", "tx"), [(5, False), (255, False), (2, True), (4, True)])
@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_state_1_bytes_and_transmit_still_paint_as_stock(
    images: tuple[bytes, bytes], painter: PainterLike, state: int, *, tx: bool
) -> None:
    """A state byte of 5 or more is state 1; so are states 3 and 5 while transmitting."""
    stock, ours = images
    for case in ((0, 0, 0, None), (128, 1, 150, 3), (255, 7, 298, 6)):
        for mode_byte in (0x0A, 0x4A):
            got = run(ours, painter, *case, state=state, mode_byte=mode_byte, tx=tx)
            assert got == run(stock, painter, *case, mode_byte=mode_byte), case


def patched(image: bytes, address: int, data: bytes) -> bytes:
    offset = address - lm.BASE
    return image[:offset] + data + image[offset + len(data) :]


def block_address(painter: PainterLike) -> int:
    """The painter's state-1 block (its state-2 block follows)."""
    return int(lm.BLOCKS_C2 + lm.BLOCKS_SIZE * lm.PAINTERS.index(painter))


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_a_gated_block_paints_only_in_its_scope_mode(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    """Mode 1 paints only with record byte 0 bit 6 set (WATER FALL), mode 2 only with it
    clear (SPECTRUM), and neither without a record; when it paints, it paints as stock.
    When it does not, it writes nothing at all and restores the same registers."""
    stock, ours = images
    for mode, shown in ((lm.WATERFALL_ONLY, 0x40), (lm.SPECTRUM_ONLY, 0x00)):
        gated = patched(ours, block_address(painter), bytes((mode,)))
        for case in ((200, 1, 20, 2), (9, 0, 298, 0), (255, 7, 0, 5), (100, -1, 400, 6)):
            for byte in (shown, shown | 0x8A, shown | 0x01):
                want = run(stock, painter, *case, mode_byte=byte)
                assert run(gated, painter, *case, mode_byte=byte) == want, (mode, case, byte)
            for byte, style in ((shown ^ 0x40, case[3]), (shown ^ 0xC5, case[3]), (shown, None)):
                before = written(setup(gated, painter, *case[:3], style, mode_byte=byte))
                got, regs = run(gated, painter, *case[:3], style, mode_byte=byte)
                assert got == before, (mode, case, byte)
                assert regs == run(stock, painter, *case[:3], style, mode_byte=byte)[1]


def word(cpu: Cpu, address: int) -> int:
    return int.from_bytes(bytes(cpu.read8(address + k) for k in range(4)), "big")


def test_state_2_waterfall_block_paints_from_the_derived_sprite(
    images: tuple[bytes, bytes], firmware_file: Loader
) -> None:
    """State 2's WATER FALL block (N = 20 into C, stride 29, the derived 20 x 29 sprites and
    the column map) paints row r of column X with derived sprite pixel (r, map[L]), the key
    0xF81F as 0, where L = clamp(floor(20 v / 255) - 1, 0, 19): the host model."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    _, ours = images
    _, waterfall = lm.PAINTERS
    s2 = PatchSet.from_bytes(S2.read_bytes())
    derived = {i.source: i for i in s2.images if i.name.startswith("wf-sprite-")}
    data = []
    for index in waterfall.images:
        cell = int.from_bytes(ours[derived[index].address - lm.BASE :][:4], "big")
        data.append(t.read_image(ours, cell).header.data)
    block = lm.params_block(
        lm.WATERFALL_ONLY,
        20,
        29,
        (lm.BUFFER_C, waterfall.column, waterfall.level, *data),
        lm.COLUMN_MAP,
    )
    two = block_address(waterfall) + lm.PARAMS_SIZE
    assert ours[two - lm.BASE :][: lm.PARAMS_SIZE] == block
    columns = lm.column_map(20, 29)
    assert ours[lm.COLUMN_MAP - lm.BASE :][:20] == columns
    rows = lm.sprite_rows(29, 20)
    for style, sprite in ((0, 833), (1, 841), (6, 846), (9, 833)):
        source = t.stock_image(stock, sprite).pixmap()
        for value in (0, 12, 13, 100, 254, 255):
            cpu = setup(ours, waterfall, value, 2, 40, style, state=1, mode_byte=0x4A)
            cpu.call(waterfall.entry)
            assert cpu.pc == RETURN
            level = min(max(20 * value // 255 - 1, 0), 19)
            assert word(cpu, waterfall.level) == level
            assert word(cpu, waterfall.column) == 41
            for r in range(20):
                pixel = source.rows[rows[r]][columns[level]]
                address = lm.BUFFER_C + r * lm.ROW_BYTES + 2 * 40
                got = cpu.read8(address) << 8 | cpu.read8(address + 1)
                assert got == (0 if pixel == 0xF81F else pixel), (style, value, r)
            assert not any(
                lm.BUFFER_C + 20 * lm.ROW_BYTES <= a < lm.BUFFER_C + 59 * lm.ROW_BYTES
                for a in cpu.ram
            )


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_state_2_paints_each_buffer_only_in_its_mode(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    """State 2: the SPECTRUM painter paints exactly as stock in SPECTRUM mode, and neither
    painter writes anything in the other mode, so C serves both spectra (§12.2, §13.1)."""
    stock, ours = images
    spectrum = painter is lm.PAINTERS[0]
    shown, hidden = (0x0A, 0x4A) if spectrum else (0x4A, 0x0A)
    for case in ((200, 1, 20, 2), (9, 0, 298, 0), (255, 7, 0, 5), (100, -1, 400, 6)):
        if spectrum:
            want = run(stock, painter, *case, mode_byte=shown)
            assert run(ours, painter, *case, state=1, mode_byte=shown) == want, case
        before = written(setup(ours, painter, *case, state=1, mode_byte=hidden))
        got, _ = run(ours, painter, *case, state=1, mode_byte=hidden)
        assert got == before, case
        # without a frame record a gated block paints nothing (c1)
        before = written(setup(ours, painter, *case[:3], None, state=1, mode_byte=shown))
        assert run(ours, painter, *case[:3], None, state=1, mode_byte=shown)[0] == before


def test_painter_sprites_are_image_table_images(images: tuple[bytes, bytes]) -> None:
    """Each painter's default and six sprites are the data of the images it names
    (layout_state2.md §13); the WATER FALL ones are raw 29 x 29, the SPECTRUM ones type 12."""
    stock, _ = images
    for painter, kind, size in ((lm.PAINTERS[0], 12, 59), (lm.PAINTERS[1], 3, 29)):
        headers = [t.stock_image(stock, index).header for index in painter.images]
        assert [h.data for h in headers] == [painter.default, *painter.sprites]
        assert {(h.type, h.width, h.height) for h in headers} == {(kind, size, size)}


# --------------------------------------------------------------------- S3a: split and fill

SECOND = 0x0C3E4000  # a test-only second part
ROW_MAP = 0x0C3E5000  # a test-only row map
TABLE = 0x0C3E6000  # a test-only row table
COLMAP = 0x0C3E7000  # a test-only column map


def split_block(painter: PainterLike, image: bytes, **fields: int) -> bytes:
    """``image`` with ``painter``'s state-1 block rewritten (its stock words kept)."""
    at = block_address(painter) - lm.BASE
    stock = image[at : at + lm.PARAMS_SIZE]
    words = [int.from_bytes(stock[k : k + 4], "big") for k in range(4, 44, 4)]
    rows, stride = fields.pop("rows", stock[1]), int.from_bytes(stock[2:4], "big")
    colmap = fields.pop("column_map", 0)
    block = lm.params_block(lm.ALWAYS, rows, stride, words, colmap, **fields)
    return patched(image, block_address(painter), block)


def run_column(
    image: bytes, painter: PainterLike, value: int, style: int, setup_extra: dict[int, bytes]
) -> Cpu:
    cpu = setup(image, painter, value, 2, 40, style)
    for address, data in setup_extra.items():
        for k, byte in enumerate(data):
            cpu.write(address + k, byte, 1)
    cpu.call(painter.entry)
    assert cpu.pc == RETURN
    return cpu


def read_part(cpu: Cpu, base: int, row: int) -> int:
    address = base + row * lm.ROW_BYTES + 2 * 40
    return cpu.read8(address) << 8 | cpu.read8(address + 1)


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_split_and_row_map_paint_the_host_model(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    """A test-only block of N rows split at k over the stock sprite through a row map:
    row r goes to the buffer below k and to the second part from k, with sprite row
    ``row_map[r]`` at the level's column (the key as 0), as ``paint_column`` says."""
    stock, ours = images
    source = painter.rows

    def pixel(row: int, column: int) -> int:  # the stock sprite of style 1, raw RGB565
        at = painter.sprites[0] - lm.BASE + 2 * (row * source + column)
        return int.from_bytes(stock[at : at + 2], "big")

    for rows, split in ((source + 30, 12), (source - 5, 7), (source, 0)):
        row_map = lm.sprite_rows(source, rows)
        columns = lm.column_map(rows, source)
        fields = {"rows": rows, "split": split, "second": SECOND if split else 0}
        if rows != source:
            fields |= {"source_rows": source, "row_map": ROW_MAP, "column_map": COLMAP}
        image = split_block(painter, ours, **fields)
        for value in (0, 100, 255):
            extra = {ROW_MAP: bytes(row_map), COLMAP: columns}
            cpu = run_column(image, painter, value, 1, extra)
            level = min(max(rows * value // 255 - 1, 0), rows - 1)
            assert cpu.read(painter.level, 4) == level
            column = columns[level] if rows != source else level
            want = lm.paint_column(
                rows,
                level,
                lambda s, c=column: pixel(s, c),
                split=split,
                row_map=row_map if rows != source else None,
            )
            got = [(p, r, read_part(cpu, SECOND if p else painter.buffer, r)) for p, r, _ in want]
            assert got == want, (rows, split, value)
            assert cpu.read(painter.column, 4) == 41


def test_fill_mode_paints_the_row_table(images: tuple[bytes, bytes]) -> None:
    """Fill 1: height h = N - 1 - r takes table[h] up to the level, 0 above, split or not."""
    _, ours = images
    spectrum, _ = lm.PAINTERS
    table = [0x1000 + 3 * h for h in range(70)]
    raw = b"".join(v.to_bytes(2, "big") for v in table)
    for rows, split in ((70, 0), (70, 25)):
        image = split_block(
            spectrum,
            ours,
            rows=rows,
            split=split,
            second=SECOND if split else 0,
            fill=lm.FILL_TABLE,
        )
        at = block_address(spectrum) + 16  # the default-sprite word holds the table
        image = patched(image, at, TABLE.to_bytes(4, "big"))
        for value in (0, 60, 255):
            cpu = run_column(image, spectrum, value, 4, {TABLE: raw})
            level = min(max(rows * value // 255 - 1, 0), rows - 1)
            want = lm.paint_column(rows, level, lambda _: 0, split=split, fill=1, table=table)
            got = [(p, r, read_part(cpu, SECOND if p else spectrum.buffer, r)) for p, r, _ in want]
            assert got == want, (rows, split, value)


def test_the_stock_comparisons_run_the_moved_painter(images: tuple[bytes, bytes]) -> None:
    """S3a: both stock painter entries in the built image jump to the painter in the freed
    tail, and the old pad copy is gone, so every stock comparison above runs the moved code."""
    _, ours = images
    for painter in lm.PAINTERS:
        start = painter.entry + painter.entry % 4
        stub = ours[start - lm.BASE : start - lm.BASE + 16]
        assert stub[:8] == bytes.fromhex("d101d002402b0009")
        assert int.from_bytes(stub[12:16], "big") == lm.PAINT == 0x0C0B3000
    assert ours[0x0C001D90 - lm.BASE : 0x0C001EB0 - lm.BASE] == bytes(0x120)


# ------------------------------------------------------------- S3b: states 3-5's blocks


def stock_pixel(stock: bytes, painter: PainterLike, style: int) -> Callable[[int, int], int]:
    """Pixel (row, column) of the stock sprite of menu-117 style ``style`` (raw RGB565)."""
    sprite = painter.sprites[style - 1] if 1 <= style <= len(painter.sprites) else painter.default
    source = painter.rows

    def pixel(row: int, column: int) -> int:
        at = sprite - lm.BASE + 2 * (row * source + column)
        return int.from_bytes(stock[at : at + 2], "big")

    return pixel


@pytest.mark.parametrize(("state", "mode_byte"), [(2, 0x0A), (3, 0x0A), (4, 0x0A), (4, 0x4A)])
def test_full_screen_spectrum_paints_104_rows_across_the_split(
    images: tuple[bytes, bytes], state: int, mode_byte: int
) -> None:
    """States 3-5, SPECTRUM painter: 104 rows, logical rows 0-44 in A + B rows 1-45 and
    45-103 in C rows 0-58, sprite row ``sprite_rows(59, 104)[r]`` at column
    ``column_map(104, 59)[L]`` of the stock sprite (the key as 0): ``paint_column``."""
    stock, ours = images
    spectrum = lm.PAINTERS[0]
    rows, columns = lm.sprite_rows(59, 104), lm.column_map(104, 59)
    for style in (1, 4, 0):
        pixel = stock_pixel(stock, spectrum, style)
        for value in (0, 1, 77, 200, 255):
            cpu = setup(ours, spectrum, value, 2, 40, style, state=state, mode_byte=mode_byte)
            cpu.call(spectrum.entry)
            assert cpu.pc == RETURN
            level = min(max(104 * value // 255 - 1, 0), 103)
            assert cpu.read(spectrum.level, 4) == level
            want = lm.paint_column(
                104, level, lambda r, c=columns[level], f=pixel: f(r, c), split=45, row_map=rows
            )
            top = lm.BUFFER_A + lm.ROW_BYTES
            got = [(p, r, read_part(cpu, lm.BUFFER_C if p else top, r)) for p, r, _ in want]
            assert got == want, (state, style, value)
            assert cpu.read(spectrum.column, 4) == 41
            assert not any(lm.BUFFER_A <= a < lm.BUFFER_A + lm.ROW_BYTES for a in cpu.ram)


@pytest.mark.parametrize(("state", "rows"), [(2, 51), (3, 29)])
def test_full_screen_waterfall_spectrum_paints_into_c(
    images: tuple[bytes, bytes], state: int, rows: int
) -> None:
    """States 3 and 4, WATER FALL painter in WATER FALL mode: ``spec_h`` rows into C from
    the stock 29-row sprites (state 3 through its row and column maps); nothing in B."""
    stock, ours = images
    waterfall = lm.PAINTERS[1]
    maps = rows != waterfall.rows
    row_map = lm.sprite_rows(29, rows) if maps else None
    columns = lm.column_map(rows, 29) if maps else bytes(range(29))
    for style in (1, 6, 0):
        pixel = stock_pixel(stock, waterfall, style)
        for value in (0, 13, 128, 255):
            cpu = setup(ours, waterfall, value, 2, 40, style, state=state, mode_byte=0x4A)
            cpu.call(waterfall.entry)
            assert cpu.pc == RETURN
            level = min(max(rows * value // 255 - 1, 0), rows - 1)
            want = lm.paint_column(
                rows, level, lambda r, c=columns[level], f=pixel: f(r, c), row_map=row_map
            )
            got = [(p, r, read_part(cpu, lm.BUFFER_C, r)) for p, r, _ in want]
            assert got == want, (state, style, value)
            assert not any(lm.BUFFER_B <= a < lm.BUFFER_B + 29 * lm.ROW_BYTES for a in cpu.ram)


@pytest.mark.parametrize(
    ("state", "spectrum_byte", "waterfall_byte"),
    [(2, 0x4A, 0x0A), (3, 0x4A, 0x0A), (4, None, 0x0A), (4, None, 0x4A)],
)
def test_full_screen_blocks_paint_nothing_in_the_other_mode(
    images: tuple[bytes, bytes], state: int, spectrum_byte: int | None, waterfall_byte: int
) -> None:
    """States 3 and 4: neither painter writes in the mode it does not show (so the waterfall
    in A + B and the spectrum's top part never meet); state 5 never runs the WATER FALL
    painter's block."""
    _, ours = images
    for painter, mode_byte in zip(lm.PAINTERS, (spectrum_byte, waterfall_byte), strict=True):
        if mode_byte is None:
            continue
        for case in ((200, 1, 20, 2), (9, 0, 298, 0), (255, 7, 0, 5)):
            before = written(setup(ours, painter, *case, state=state, mode_byte=mode_byte))
            got, _ = run(ours, painter, *case, state=state, mode_byte=mode_byte)
            assert got == before, (painter.name, case)
