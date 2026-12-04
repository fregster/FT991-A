"""Classic is unchanged by PR 3b's seven-state engine: a differential emulation.

Each test below runs the engine (S1 + S2 + waterfall, on the hash-pinned stock image, in our
interpreter ``tests/sh2a_emu.py``) over a grid of Classic inputs, with menu 159 = CLASSIC
(bit 3 of 0x0C31CFC9 clear), and hashes every observed result. The pinned digests are the
same grid run on the engine before PR 3b: ``patches/scope-layout/scope-layout.toml`` and
``scope-layout-s2.toml`` at commit f4584c7 (the merge of #222 into this branch). To
reproduce one, build those two files at f4584c7 with the waterfall and pass the image to
``digest(GRIDS[name](stock, image))``; the digests must not change. The grid covers state
bytes 0-4 (states 1-5), receiving and transmitting, frames 0x20 and 0x21:

- scope blits (every call, its arguments, stack words and descriptor) and meter blits;
- bar-zone clear rows;
- tap results (state byte, r2, the hit outputs), a held finger and other codes included;
- the start state from menu 158 (#222) for every Classic byte 0x52, before and after;
- the scope path for every mode byte;
- the marker routine 0x0C01518A (span labels, off-span arrows, the RX and TX frequency
  lines and the R/T markers, around the scope routine it calls), for every span, both
  modes, and RX/TX on, left of and right of the span;
- the whole hit test 0x0C01D9F0 with the tap-area routine (registers, changed RAM, state
  byte) over a grid of touch points (``hits``). PR 3c adds the New layout's tiles to that
  routine, so this grid is pinned on the engine just before PR 3c (20eeb12), not f4584c7.

S1 alone (no S2) is held to the same tap digest: the S1-alone tap grid before PR 3b
(``scope-layout.toml`` at f4584c7) gives the very digest pinned for ``taps``.

What PR 3b changes on purpose is outside this: a Classic state byte of 5 or more now taps
back to 0. Before, it read past the cycle table into the bytes after it: S1 alone turned
0x7F into 0xD1 and left 0xFF as it was, and with S2 22 such bytes went to junk states.
Everything under NEW is new too.
"""

import hashlib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import test_scope_path as path_tests
import test_scope_start_state as start_tests
import test_scope_state2 as blit_tests
import test_scope_touch as touch_tests

from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = (
    REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml",
    REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml",
    REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml",
)
lm = blit_tests.lm
STATES = range(5)
FRAMES = (0x20, 0x21)
#: SHA-256 of each grid's results on the engine before PR 3b (f4584c7).
PINNED = {
    "blits": "a24fbb4cbd3dd8b2765c14d4ee847be1269ebd1b68a2a3e4d6367840c3575ab5",
    "rect": "b3a71c311e6a3f6b42ef17d333f1011ed6b52dbc2ee26dc90dc1f185a270548e",
    "taps": "55d732dc3b84e8a2d82fc4739b377ca5565535d8caf806977de6bc5ba41ff881",
    "start": "c48643d3dfc5d62d3ea2d39dec8186909935fb3af974608eff19e6af1f86c380",
    "path": "99b517304c40bd0639cf0e8491ac13ba6ce228ee78d41ec501a2a64be053ad53",
    "markers": "db97bb8e89c8f41c8f0018e77d77c34cfac4c8b64a9ec1e30880849e9958248b",
    # PR 3c's grid, pinned on the engine before PR 3c (20eeb12): the hit test as Classic sees it
    "hits": "e884f64bfcb18c26b63ea28256b1866ccde32889cc4c1bede65d2d414cfa8aed",
}


@pytest.fixture(name="s1_alone", scope="module")
def _s1_alone(firmware_file: Loader) -> bytes:
    """S1 with no S2."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    return apply_patch_sets(stock, [PatchSet.from_bytes(SETS[0].read_bytes())]).image


@pytest.fixture(name="builds", scope="module")
def _builds(firmware_file: Loader) -> tuple[bytes, bytes]:
    """Stock and the engine (with the waterfall)."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in SETS]
    return stock, apply_patch_sets(stock, sets).image


def _blits(stock: bytes, image: bytes) -> Iterator[object]:
    for byte0 in (0x00, 0x0A, 0x40, 0x4A, 0xFF):
        for state in STATES:
            for frame in FRAMES:
                for tx in (False, True):
                    args = (state, byte0, frame)
                    yield blit_tests.scope_calls((stock, image), image, *args, tx=tx)
                    yield blit_tests.meter_calls((stock, image), image, *args, tx=tx)


def _rect(_: bytes, image: bytes) -> Iterator[object]:
    for state in STATES:
        for frame in FRAMES:
            for ret in (lm.RECT_RETURN, 0x0C0151B2):
                cpu = blit_tests.rect_run(image, state, ret, frame)
                yield cpu.r[6], cpu.read(cpu.r[15], 4), cpu.pc


def _taps(_: bytes, image: bytes) -> Iterator[object]:
    tap = path_tests._tap  # noqa: SLF001 - the shared tap runner
    for state in STATES:
        for kwargs in ({}, {"pressed": 1}, {"code": 0x12}, {"code": 0x00}):
            yield tap(image, state, **kwargs)


def _start(_: bytes, image: bytes) -> Iterator[object]:
    classic = [b for b in (*start_tests.CLASSIC.values(), *start_tests.OLDS) if not b & 0x08]
    for frame in start_tests.FRAMES:
        for byte52 in classic:
            for prior in classic:
                for state in STATES:
                    yield start_tests.receive(image, frame, byte52, old=prior, state=state)


#: The marker routine 0x0C01518A: span labels, off-span arrows, the RX/TX frequency lines
#: and the R/T markers, around the scope routine it calls.
MARKERS_ROUTINE = 0x0C01518A
CENTRE = 14_000_000


def marker_calls(  # noqa: PLR0913 - the routine's inputs
    stock: bytes,
    image: bytes,
    state: int,
    record: bytes,
    frame: int,
    *,
    tx: bool,
) -> list[object]:
    """Every blit and rectangle call the marker routine makes for ``record`` (frame 0x21's)."""
    cpu = blit_tests._cpu(image, stock, state, frame, tx=tx)  # noqa: SLF001 - shared set-up
    for k, value in enumerate(record):
        cpu.write(blit_tests.RECORD + k, value, 1)
    cpu.write(lm.SCOPE_RECORD, record[0], 1)
    calls = blit_tests._record_calls(cpu)  # noqa: SLF001 - shared blit stub
    cpu.r[4] = blit_tests.RECORD
    cpu.call(MARKERS_ROUTINE, limit=3_000_000)
    assert cpu.r[15] == blit_tests.STACK
    return list(calls)


def marker_records() -> Iterator[bytes]:
    """Records over the spans, both modes, and RX/TX on, left of and right of the span."""
    for byte0 in (0x00, 0x40):
        for span in (50, 100, 200, 500, 1000, 7):
            for rx, tx in ((0, 0), (-10_000, 20_000), (-600_000, 600_000), (600_000, -600_000)):
                record = bytearray(19)
                record[0] = byte0
                record[1:3] = span.to_bytes(2, "big")
                record[3:7] = (CENTRE + rx).to_bytes(4, "big")
                record[7:11] = (CENTRE + tx).to_bytes(4, "big")
                record[11:15] = CENTRE.to_bytes(4, "big")
                yield bytes(record)


def _markers(stock: bytes, image: bytes) -> Iterator[object]:
    for record in marker_records():
        for state in STATES:
            for frame in FRAMES:
                for tx in (False, True):
                    yield marker_calls(stock, image, state, record, frame, tx=tx)


#: The hit test 0x0C01D9F0 through the tap-area routine (PR 3c adds the New tiles to it):
#: every x of :data:`HIT_XS` on every eighth row and the edge rows of the tiles, the scope
#: and the soft keys, for each Classic state, receiving and transmitting, on both scope
#: frames and another page, with frame bytes 36 / 37 that would pick either tile-4 code
#: under NEW; touch-down, and a held finger on frame 0x21. Pinned on the engine before
#: PR 3c (20eeb12).
HIT_XS = (0, 2, 79, 80, 160, 239, 317, 319)
HIT_YS = sorted({*range(0, 240, 8), 51, 52, 79, 80, 88, 89, 137, 197, 203, 204, 208, 209})
HIT_TILES = ((0x00, 0x00), (0x02, 0x03))


def _hits(_: bytes, image: bytes) -> Iterator[object]:
    cases = [
        (state, tx, frame, screen, False, tiles)
        for state in STATES
        for tx in (False, True)
        for frame, screen in ((0x20, 0), (0x21, 0), (0x30, 2))
        for tiles in HIT_TILES
    ]
    cases += [(state, False, 0x21, 0, True, HIT_TILES[1]) for state in STATES]
    for state, tx, frame, screen, held, tiles in cases:
        for y in HIT_YS:
            for x in HIT_XS:
                yield touch_tests.hit(
                    image, x, y, state=state, tx=tx, frame=frame, screen=screen, held=held,
                    tiles=tiles,
                )  # fmt: skip


def _path(_: bytes, image: bytes) -> Iterator[object]:
    run = path_tests._path  # noqa: SLF001 - the shared path runner
    for state in STATES:
        for byte0 in range(256):
            yield run(image, state, byte0)


GRIDS: dict[str, Callable[[bytes, bytes], Iterator[object]]] = {
    "blits": _blits,
    "rect": _rect,
    "taps": _taps,
    "start": _start,
    "path": _path,
    "markers": _markers,
    "hits": _hits,
}


def digest(results: Iterator[object]) -> str:
    """SHA-256 of the results' reprs, one per line (ints, tuples, lists and dicts only)."""
    h = hashlib.sha256()
    for result in results:
        h.update(repr(result).encode() + b"\n")
    return h.hexdigest()


@pytest.mark.parametrize("grid", sorted(GRIDS))
def test_classic_behaves_as_before_pr_3b(builds: tuple[bytes, bytes], grid: str) -> None:
    stock, image = builds
    assert digest(GRIDS[grid](stock, image)) == PINNED[grid]


def test_s1_alone_routes_taps_to_the_classic_cycle_as_before(s1_alone: bytes) -> None:
    """With no S2 the tap-rule word is 0, so S1's own step runs: the taps as before PR 3b."""
    cell = lm.TAP_CELL - lm.BASE
    assert s1_alone[cell : cell + 4] == bytes(4)
    assert digest(_taps(b"", s1_alone)) == PINNED["taps"]
    tap = path_tests._tap  # noqa: SLF001 - the shared tap runner
    assert {tap(s1_alone, state)[0] for state in range(5, 256)} == {0}
