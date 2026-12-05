"""The stock drawing context and what the stock fill writes in it (``layout_state2.md`` §21).

Our interpreter (``tests/sh2a_emu.py``) runs the hash-pinned stock TFT image from reset:
``_INITSCT``, then start-up up to the first full-screen blit of the display set-up routine
(0x0C007604), which creates the drawing context. Only the pin and clock set-up
(0x0C01BE90, 0x0C01BFE4: peripheral writes) is skipped. With the context and its target
as stock builds them, the REAL SET_CLIP, SET_COLOUR and fill 0x0C025B1C then run, with no
stubs, and every byte they write is checked:

- the context is 684 bytes: 0x0C0557C2 allocates and clears exactly that much;
- the fill writes only its stack, the frame buffer, and the context's u16 at + 50, which
  the outline step 0x0C053644 clears (0x0C0537EA). So the fill does write the context,
  and the status-line hook restores all 684 bytes (``new_layout.CTX_BYTES``).

The stock bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from sh2a_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
RESET, RESET_SP = 0x0C000800, 0xFFF80400
PERIPHERAL_SETUP = (0x0C01BE90, 0x0C01BFE4)  # pins, module clocks
#: In 0x0C007604, just after its full-screen blit: the context exists and is set up.
DISPLAY_READY = 0x0C0076E2
MEMSET = 0x0C01E22C
CTX_CLEAR_RETURN = 0x0C055804  # the context allocator's memset call returns here
OUTLINE_CLEAR = 0x0C0537EA  # mov.w r1,@(50,r12) in 0x0C053644, r12 = the context
STACK = 0x0C3F0000
RECT = 0x0C3E0000
FRAME_BUFFER_BYTES = 320 * 240 * 2


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_new_layout_fill", REPO_ROOT / "tools" / "display" / "new_layout.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load()


class _Traced(Cpu):
    """Records every write: (address, size, pc after the fetch)."""

    log: list[tuple[int, int, int]]

    def write(self, address: int, value: int, size: int) -> None:
        self.log.append((address, size, self.pc))
        super().write(address, value, size)


Booted = tuple[_Traced, list[tuple[int, int]]]


@pytest.fixture(name="booted", scope="module")
def _booted(firmware_file: Loader) -> Booted:
    """Stock from reset to DISPLAY_READY, with the memset calls the context allocator made."""
    cpu = _Traced(firmware_file("TFT_AH067M_V02-00.bin", "V02.00"))
    cpu.log = []
    for address in PERIPHERAL_SETUP:
        cpu.stubs[address] = lambda _c: None
    cpu.r[15], cpu.pc = RESET_SP, RESET
    clears = []
    while cpu.pc != DISPLAY_READY:
        if cpu.pc == MEMSET and cpu.pr == CTX_CLEAR_RETURN:
            clears.append((cpu.r[4], cpu.r[6]))
        cpu.step()
        assert cpu.steps < 3_000_000
    cpu.log = []
    return cpu, clears


def _call(cpu: _Traced, entry: int, *args: int) -> list[tuple[int, int, int]]:
    cpu.log = []
    cpu.r[15] = STACK
    for n, value in enumerate(args):
        cpu.r[4 + n] = value
    cpu.call(entry, limit=2_000_000)
    return cpu.log


def _rect(cpu: Cpu, x0: int, y0: int, x1: int, y1: int) -> int:
    for k, v in enumerate((x0, y0, x1, y1)):
        cpu.write(RECT + 2 * k, v & 0xFFFF, 2)
    return RECT


def test_the_context_is_684_bytes(booted: Booted) -> None:
    cpu, clears = booted
    ctx = cpu.read(nl.CTX_CELL, 4)
    assert clears == [(ctx, nl.CTX_BYTES)]
    assert ctx % 4 == 0


@pytest.mark.parametrize(
    ("clip", "rect", "colour"),
    [
        (nl.SUB_BAND, nl.SUB_BAND, nl.BLACK),  # the hook's first fill
        (nl.SUB_BAND, (10, 70, 40, 80), nl.BAR_YELLOW),
        (nl.SUB_BAND, (300, 80, 330, 90), nl.WHITE),  # clipped at the edges
        (nl.SUB_BAND, (5, 10, 9, 20), nl.WHITE),  # wholly outside the clip
    ],
)
def test_the_stock_fill_writes_only_the_frame_buffer_and_ctx_50(
    booted: Booted,
    clip: tuple[int, int, int, int],
    rect: tuple[int, int, int, int],
    colour: int,
) -> None:
    base, _ = booted
    cpu = _Traced(base.image, ram=dict(base.ram))
    cpu.log = []
    ctx = cpu.read(nl.CTX_CELL, 4)
    target = cpu.read(ctx + 72, 4)
    frame_buffer = cpu.read(target + 8, 4)
    _call(cpu, nl.SET_CLIP, ctx, _rect(cpu, *clip))
    _call(cpu, nl.SET_COLOUR, ctx, colour)
    cpu.write(ctx + 50, 0x1234, 2)  # so the clear shows
    before = [cpu.read8(ctx + k) for k in range(nl.CTX_BYTES)]
    writes = _call(cpu, nl.FILL_RECT, ctx, _rect(cpu, *rect))
    others = [
        (a, size, pc)
        for a, size, pc in writes
        if not STACK - 0x1000 <= a < STACK
        and not frame_buffer <= a < frame_buffer + FRAME_BUFFER_BYTES
    ]
    assert others == [(ctx + 50, 2, OUTLINE_CLEAR + 2)]  # pc: past the first half
    after = [cpu.read8(ctx + k) for k in range(nl.CTX_BYTES)]
    assert [k for k in range(nl.CTX_BYTES) if before[k] != after[k]] == [50, 51]
    assert cpu.read(ctx + 50, 2) == 0


@pytest.mark.parametrize(
    ("rect", "pen", "inside"),
    [
        ((10, 60, 40, 80), nl.WHITE, nl.BLACK),
        ((10, 60, 40, 80), nl.BLACK, nl.WHITE),
        ((100, 70, 102, 72), nl.BAR_YELLOW, nl.TAG_BLUE),  # one interior pixel
        ((200, 60, 201, 61), nl.WHITE, nl.BAR_YELLOW),  # 2x2: all edge
    ],
)
def test_the_stock_fill_paints_its_edge_in_the_pen_and_its_inside_in_ctx_60(
    booted: Booted, rect: tuple[int, int, int, int], pen: int, inside: int
) -> None:
    """PR 3d: the stock fill's 1 px edge is the SET_COLOUR pen; everything inside it is the
    colour SET_FILL (0x0C055950) stored at ctx + 60 (RGB565), which it also keeps as given at
    ctx + 648. At boot ctx + 60 is 0 (black), so a fill with only SET_COLOUR looked right
    until a stock routine left another interior colour (layout_state2.md §21)."""
    base, _ = booted
    cpu = _Traced(base.image, ram=dict(base.ram))
    cpu.log = []
    ctx = cpu.read(nl.CTX_CELL, 4)
    assert cpu.read(ctx + nl.FILL_WORD, 4) & 0xFFFF == 0  # black at boot
    frame_buffer = cpu.read(cpu.read(ctx + 72, 4) + 8, 4)
    _call(cpu, nl.SET_CLIP, ctx, _rect(cpu, 0, 0, 319, 239))
    _call(cpu, nl.SET_COLOUR, ctx, pen)
    writes = _call(cpu, nl.SET_FILL, ctx, inside)
    assert {a for a, _, _ in writes if not STACK - 0x1000 <= a < STACK} <= {
        ctx + nl.FILL_WORD + k for k in range(4)
    } | {ctx + nl.FILL_GIVEN + k for k in range(4)}
    assert cpu.read(ctx + nl.FILL_WORD, 4) & 0xFFFF == nl.tft_images.rgb565(inside)
    assert cpu.read(ctx + nl.FILL_GIVEN, 4) == inside
    _call(cpu, nl.FILL_RECT, ctx, _rect(cpu, *rect))
    x0, y0, x1, y1 = rect
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            edge = x in (x0, x1) or y in (y0, y1)
            word = cpu.read(frame_buffer + 2 * (320 * y + x), 2)
            assert word == nl.tft_images.rgb565(pen if edge else inside), (x, y)
