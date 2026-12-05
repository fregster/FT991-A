"""The New layout's whole top of screen, composed by the real stock main-screen routine (PR 3d,
``scope_layouts.md`` §7.11 and §7.13).

Our interpreter (``tests/sh2a_emu.py``) boots the hash-pinned stock TFT image with the
tft-final patch sets applied (``release/products.toml``) from reset to the display set-up,
as ``tests/golden/test_stock_fill_ctx.py`` does, writes a frame 0x20 and a frame-0x21 record,
and runs the stock main-screen routine 0x0C008A04 with nothing stubbed but the scope blit
routine 0x0C01584C (spectrum and waterfall, from y 89 down: outside what is compared). So
the stock header, top bar, sub display, soft-key, meter and scope-frame routines all run,
with our digits, status, meter and frame hooks where they are hooked (the C4FM header's
scaled glyph blend runs on the interpreter's FPU subset):

- with menu 159 = NEW, y 0-86 is exactly the model's ``render``: nothing stock shows
  through (the header gradient and labels, the clock, the bar line), every badge and box
  interior has its own colour whatever interior colour a stock routine left in the context;
- with Classic, the screen is stock's, pixel for pixel, scope included.

The MENU page (frame 0x40, §7.14) is composed the same way by the stock MENU routine
0x0C008B58, with nothing stubbed: with NEW, y 0-205 is the model's (the New top and the
three menu lines in place of the scope); with Classic it is stock's, pixel for pixel.

The stock bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
import test_stock_fill_ctx as fill_tests

from ft991a import fonts
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
MAIN_SCREEN = 0x0C008A04  # draws frame 0x20's page: header, top bar, sub display, meter, scope
MENU_SCREEN = 0x0C008B58  # draws frame 0x40's page: the same top, the meter strip, the menu
#: frame 0x40's received bytes and its record: the lookup 0x0C019D02 copies 170 bytes
MENU_RECEIVED, MENU_RECORD = 0x0C31D13C, 0x0C31D812
SCOPE = 0x0C01584C  # the stock scope routine (spectrum and waterfall blits)
COMMON, COMMON_COPY = 0x0C31CF78, 0x0C31D661  # frame 0x20 bytes 1-81, and stock's copy
RECORD_21, FRAME_ID = 0x0C31CFC9, 0x0C37D30C
FRAME_BUFFER, SCREEN_W, SCREEN_H = 0x3C080000, 320, 240
STACK = 0x0C3F0000
BEFORE = 0x12341234  # what the screen held: every compared pixel must be drawn over


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_new_layout_screen", REPO_ROOT / "tools" / "display" / "new_layout.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load()


def _tft_final(stock: bytes) -> bytes:
    with (REPO_ROOT / "release" / "products.toml").open("rb") as handle:
        products = tomllib.load(handle)["product"]
    paths = next(p for p in products if p["name"] == "tft-final")["patch_sets"]
    sets = [PatchSet.from_bytes((REPO_ROOT / p).read_bytes(), source=p) for p in paths]
    loaded = dict(
        fonts.load(REPO_ROOT, ["saira-italic", "saira-medium", "saira-semicondensed-italic"])
    )
    return apply_patch_sets(stock, sets, loaded).image


def _boot(image: bytes) -> dict[int, int]:
    cpu = Cpu(image)
    for address in fill_tests.PERIPHERAL_SETUP:
        cpu.stubs[address] = lambda _c: None
    cpu.r[15], cpu.pc = fill_tests.RESET_SP, fill_tests.RESET
    while cpu.pc != fill_tests.DISPLAY_READY:
        cpu.step()
        assert cpu.steps < 3_000_000
    return dict(cpu.ram)


Booted = dict[str, tuple[bytes, dict[int, int]]]


@pytest.fixture(name="booted", scope="module")
def _booted(firmware_file: Loader) -> Booted:
    """Stock and tft-final, each booted to the display set-up."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    final = _tft_final(stock)
    return {"stock": (stock, _boot(stock)), "final": (final, _boot(final))}


def _record(*, new: bool) -> bytes:
    """A frame-0x21 record: the style byte, span 100 kHz, RX, TX and centre frequencies."""
    record = bytes([0x08 if new else 0]) + (100).to_bytes(2, "big")
    for hz in (13_980_000, 14_010_000, 14_000_000):
        record += hz.to_bytes(4, "big")
    return record + bytes(19 - len(record))


def _main_screen(
    built: tuple[bytes, dict[int, int]],
    frame: bytes,
    *,
    new: bool,
    scope: bool,
    menu: bytes = b"",
) -> tuple[Cpu, list[list[int]]]:
    """Run the main-screen routine, or with ``menu`` the MENU routine on that record."""
    image, ram = built
    cpu = Cpu(image, ram=dict(ram))
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
        cpu.write(COMMON_COPY + i, byte, 1)
    for k, byte in enumerate(_record(new=new)):
        cpu.write(RECORD_21 + k, byte, 1)
    cpu.write(FRAME_ID, 0x40 if menu else 0x20, 1)
    for k, byte in enumerate(menu):  # the lookup copies the received bytes to the record
        cpu.write(MENU_RECEIVED + k, byte, 1)
        cpu.write(MENU_RECORD + k, byte, 1)
    for address in range(FRAME_BUFFER, FRAME_BUFFER + 2 * SCREEN_W * SCREEN_H, 4):
        cpu.write(address, BEFORE, 4)
    if not scope:
        cpu.stubs[SCOPE] = lambda _c: None
    cpu.r[15] = STACK
    cpu.call(MENU_SCREEN if menu else MAIN_SCREEN, limit=50_000_000)
    assert cpu.r[15] == STACK
    pixels = [
        [cpu.read(FRAME_BUFFER + 2 * (SCREEN_W * y + x), 2) for x in range(SCREEN_W)]
        for y in range(SCREEN_H)
    ]
    return cpu, pixels


C4FM = nl.make_frame(base=nl.RX, fields={
    2: 0x20, 8: nl.SUB_C4FM, 20: b"JA1ABC-12 ", 30: b" 12.3", 35: 0x01, 37: 0x41,
    44: b"R:JR1YXP-AB",
})  # fmt: skip
FRAMES = {
    "rx-split": nl.RX,
    "tx-clar": nl.TX,
    "memory": nl.MEMORY,
    "memory-no-tag": nl.make_frame(base=nl.MEMORY, fields={44: b" " * 12}),
    "split-memory": nl.make_frame(base=nl.MEMORY, fields={8: nl.SUB_SPLIT}),
    "c4fm": C4FM,
    "c4fm-emergency": nl.make_frame(base=C4FM, fields={35: 0x89, 3: 0x06}),
}


@pytest.mark.parametrize("name", list(FRAMES))
def test_the_new_top_of_screen_is_the_model(booted: Booted, name: str) -> None:
    """§7.11 / §7.13 [verified by this test]: y 0-86 of the composed NEW screen is the
    model's, pixel for pixel; nothing the stock routines draw there shows through."""
    frame = FRAMES[name]
    cpu, pixels = _main_screen(booted["final"], frame, new=True, scope=False)
    v = cpu.read8(nl.METER_V)
    table = tuple(cpu.read(nl.METER_T + 4 * k, 4) for k in range(256))
    model = nl.render(nl.Screen(frame, meter=v, table=table)).pixels
    bad = [
        (x, y)
        for y in range(nl.SUB_BAND[3] + 1)
        for x in range(SCREEN_W)
        if pixels[y][x] != model[y][x]
    ]
    assert bad == [], (name, len(bad), bad[:8])


@pytest.mark.parametrize("name", ["rx-split", "tx-clar", "c4fm"])
def test_classic_is_stock_pixel_for_pixel(booted: Booted, name: str) -> None:
    """With menu 159 = Classic, tft-final draws the whole main screen, scope included, as
    stock does: none of our hooks draws."""
    frame = FRAMES[name]
    _, stock = _main_screen(booted["stock"], frame, new=False, scope=True)
    _, final = _main_screen(booted["final"], frame, new=False, scope=True)
    assert final == stock


MENU_LINES = [
    ("001", "AGC FAST DELAY", "300msec"),
    ("002", "AGC MID DELAY", "700msec"),
    ("003", "AGC SLOW DELAY", "3000msec"),
]
MENUS = {
    "first": nl.make_menu(MENU_LINES),
    "middle-default": nl.make_menu(MENU_LINES, cursor=1, defaults=0b101),
    "last-edit": nl.make_menu(MENU_LINES, cursor=2, edit=True, defaults=0b010),
}
MENU_BOTTOM = 205  # the soft keys below are the stock page routine's (scope_layouts §7.14)


@pytest.mark.parametrize("name", list(MENUS))
def test_the_new_menu_page_is_the_model(booted: Booted, name: str) -> None:
    """§7.14 [verified by this test]: y 0-205 of the composed NEW MENU page is the model's,
    pixel for pixel: the New top, and the three menu lines in place of the scope."""
    frame = FRAMES["rx-split"]
    cpu, pixels = _main_screen(booted["final"], frame, new=True, scope=True, menu=MENUS[name])
    v = cpu.read8(nl.METER_V)
    table = tuple(cpu.read(nl.METER_T + 4 * k, 4) for k in range(256))
    model = nl.render(nl.Screen(frame, meter=v, table=table, menu=MENUS[name])).pixels
    bad = [
        (x, y)
        for y in range(MENU_BOTTOM + 1)
        for x in range(SCREEN_W)
        if pixels[y][x] != model[y][x]
    ]
    assert bad == [], (name, len(bad), bad[:8])


@pytest.mark.parametrize("name", ["first", "last-edit"])
def test_the_classic_menu_page_is_stock_pixel_for_pixel(booted: Booted, name: str) -> None:
    """With menu 159 = Classic, tft-final draws the MENU page as stock does."""
    frame = FRAMES["rx-split"]
    _, stock = _main_screen(booted["stock"], frame, new=False, scope=True, menu=MENUS[name])
    _, final = _main_screen(booted["final"], frame, new=False, scope=True, menu=MENUS[name])
    assert final == stock


CLOCK_ROUTINE = 0x0C009294  # frame 0x75: set the clock, then redraw the stock header
#: The display state 0x0C00873C tests before every page draw: 2 = drawing (set by 0x0C008734)
DISPLAY_STATE, DRAWING = 0x0C374874, 2


def _clock_frame(
    built: tuple[bytes, dict[int, int]], *, new: bool, previous: int
) -> tuple[Cpu, list[list[int]]]:
    """Run the stock frame-0x75 routine as the dispatcher does, over an untouched screen."""
    image, ram = built
    cpu = Cpu(image, ram=dict(ram))
    for i, byte in enumerate(FRAMES["rx-split"][1:]):
        cpu.write(COMMON + i, byte, 1)
        cpu.write(COMMON_COPY + i, byte, 1)
    for k, byte in enumerate(_record(new=new)):
        cpu.write(RECORD_21 + k, byte, 1)
    cpu.write(FRAME_ID, 0x75, 1)  # the receive path sets it before the dispatch
    cpu.write(nl.PREV_FRAME_ADDRESS, previous, 1)
    cpu.write(DISPLAY_STATE, DRAWING, 4)
    for address in range(FRAME_BUFFER, FRAME_BUFFER + 2 * SCREEN_W * SCREEN_H, 4):
        cpu.write(address, BEFORE, 4)
    cpu.r[15] = STACK
    cpu.call(CLOCK_ROUTINE, limit=50_000_000)
    assert cpu.r[15] == STACK
    pixels = [
        [cpu.read(FRAME_BUFFER + 2 * (SCREEN_W * y + x), 2) for x in range(SCREEN_W)]
        for y in range(SCREEN_H)
    ]
    return cpu, pixels


def _drawn(pixels: list[list[int]]) -> int:
    return sum(1 for row in pixels for p in row if p != BEFORE & 0xFFFF)


@pytest.mark.parametrize("previous", [0x20, 0x21, 0x40])
def test_the_clock_frame_leaves_the_new_top_alone(booted: Booted, previous: int) -> None:
    """§7.15 [verified by this test]: stock redraws its header on every frame 0x75 (the
    clock); with NEW on a New-drawn page tft-final draws nothing, where stock paints the
    Classic header over the New top until the next frame 0x20."""
    _, stock = _clock_frame(booted["stock"], new=True, previous=previous)
    assert _drawn(stock) > 1000  # the stock header: the Classic flash
    _, final = _clock_frame(booted["final"], new=True, previous=previous)
    assert _drawn(final) == 0


@pytest.mark.parametrize(("new", "previous"), [(False, 0x20), (False, 0x40), (True, 0x30)])
def test_the_clock_frame_is_stock_in_classic_and_on_classic_pages(
    booted: Booted, *, new: bool, previous: int
) -> None:
    """With Classic, or on a page that stays Classic (the F menu, 0x30), tft-final redraws
    the header on frame 0x75 as stock does, pixel for pixel."""
    _, stock = _clock_frame(booted["stock"], new=new, previous=previous)
    _, final = _clock_frame(booted["final"], new=new, previous=previous)
    assert _drawn(stock) > 1000
    assert final == stock
