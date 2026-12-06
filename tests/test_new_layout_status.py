"""The New layout's status-line hook (``analysis/tft/scope_layouts.md`` §7.5, PR 3a).

Host checks of the mask font and the bar tables (always run), and an emulation of our SH-2A
hook in ``tests/sh2a_emu.py`` (skipped without the pinned SH toolchain). The stock calls are
stubs: the frame-record lookup, the stock sub display (recorded, not run), and the three
drawing calls. The fill stub paints its rect, inside the current clip, in the current
colour, so the run gives a screen to compare pixel for pixel with the model's ``render``.
"""

import importlib.util
import itertools
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from ft991a import tft_images
from sh2a_emu import LOAD, Cpu

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load("new_layout_status", REPO_ROOT / "tools" / "display" / "new_layout.py")
asm = _load("ft991a_assemble_status", REPO_ROOT / "tools" / "toolchain" / "assemble.py")
ART = nl.load_art()
STRIP = ART.strips["nl-text-9"]
needs_sh2a = pytest.mark.skipif(not asm.available("sh2a"), reason="sh binutils not built")

CTX, COMMON, RECORD_AT = 0x0C3F1000, 0x0C3F3000, 0x0C3F3400
SAVED = range(8, 15)
STOCK_CTX = 0x13570000
JUNK = 0x5A5A5A5A
#: The band the hook clears and owns: the tiles (y 55-74) and the status line below them.
BAND_ROWS = range(nl.SUB_BAND[1], nl.SUB_BAND[3] + 1)


# --------------------------------------------------------------------------- host checks


def test_glyph_rects_are_the_strip_ink() -> None:
    for char in STRIP.chars:
        canvas = nl.Canvas()
        canvas.text(STRIP, char, (40, 40), nl.WHITE, "t")
        ink = {(x, y) for y, row in enumerate(canvas.roles) for x, r in enumerate(row) if r == "t"}
        drawn = [
            (x, y)
            for x0, y0, x1, y1 in nl.glyph_rects(STRIP, char)
            for y in range(40 + y0, 41 + y1)
            for x in range(40 + x0, 41 + x1)
        ]
        assert len(drawn) == len(set(drawn)), char  # the rects never overlap
        assert set(drawn) == ink, char


def test_mask_font_layout() -> None:
    table = nl.mask_font(STRIP)
    for i in range(nl.FONT_GLYPHS):
        char = chr(nl.FONT_FIRST + i)
        assert table[i] == STRIP.advances[char]
        at = nl.FONT_OFFSETS + 2 * i
        offset = int.from_bytes(table[at : at + 2], "big")
        rects = nl.glyph_rects(STRIP, char)
        assert table[offset] == len(rects)
        body = table[offset + 1 : offset + 1 + 4 * len(rects)]
        assert [b - 256 if b > 127 else b for b in body] == [v for r in rects for v in r]
    assert len(table) <= nl.FONT9_MAX


def test_mask_font_refuses_other_strips() -> None:
    with pytest.raises(ValueError, match="printable-ASCII"):
        nl.mask_font(ART.strips["nl-digits-b"])
    wide = nl.replace(STRIP, left=-200)
    with pytest.raises(ValueError, match="does not fit"):
        nl.mask_font(wide)


@pytest.mark.parametrize(("vhf", "am"), list(itertools.product((False, True), repeat=2)))
@pytest.mark.parametrize("value", [0, 1, 26, 49, 50, 51, 80, 89, 90, 99, 100, 101, 255])
def test_bar_tables_give_the_model_colours(*, vhf: bool, am: bool, value: int) -> None:
    tables = nl.bar_tables()
    lit_tables = tables[5 * nl.BAR_ENTRY :]
    for function in (nl.RF_PWR, 0, 2, 0x12):
        frame = nl.make_frame({
            6: function, 7: value, 9: (nl.AM if am else 1) << 4,
            10: nl.bcd(145_000_000 if vhf else 7_000_000),
        })  # fmt: skip
        index = 2 * vhf + am if function == nl.RF_PWR else nl.OTHER_FUNCTION
        red, yellow, ticks, t0, t1, t2, table, _ = tables[8 * index : 8 * index + 8]
        lit = lit_tables[256 * table + value]
        colours = tuple(
            nl.BAR_OFF if k >= lit else nl.BAR_RED if k >= red
            else nl.BAR_YELLOW if k >= yellow else nl.BAR_ON
            for k in range(nl.BAR_SEGMENTS)
        )  # fmt: skip
        assert colours == nl.bar_segments(frame)
        assert (t0, t1, t2)[:ticks] == nl.bar_ticks(frame)


def test_bar_params_refuse_a_zone_the_hook_cannot_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nl, "red_zone", lambda _mode, _hz: frozenset({3, 9}))
    with pytest.raises(ValueError, match="cannot draw"):
        nl.bar_tables()


def test_status_labels_follow_the_model_boxes() -> None:
    labels = nl.status_labels(ART)
    text, x, baseline = labels["hi-swr"]
    box = nl.BOXES["hi-swr"]
    assert text == "HI-SWR"
    assert x == (box[0] + box[2] + 1 - STRIP.width(text)) // 2
    assert baseline == box[1] + nl.BADGE_BASELINE_OFFSET
    text, x, baseline = labels["ext-tx"]  # beside the meter since 2026-12-05, not the clock
    assert (text, x + STRIP.width(text), baseline) == (
        "EXT TX",
        nl.EXT_TX_RIGHT,
        nl.METER_INNER_BASELINE,
    )


def test_status_source_names_the_stock_calls() -> None:
    source = nl.status_asm(ART)
    for word in (nl.STOCK_SUB, nl.RECORD, nl.CTX_CELL, nl.SET_CLIP, nl.SET_COLOUR,
                 nl.FILL_RECT, nl.FPSCR_MASK, nl.FRAME_ID_ADDRESS, nl.FONT9_AT):  # fmt: skip
        assert f"0x{word:08X}" in source
    assert "mov.l a_" not in source  # every pool word is read through r13


NEW_LAYOUT_TOML = REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml"


def test_write_sections_reproduces_the_committed_file() -> None:
    text = NEW_LAYOUT_TOML.read_text(encoding="utf-8")
    raw = tomllib.loads(text)
    committed = {s["address"]: bytes.fromhex(s["data"]["bytes"]) for s in raw["section"]}
    (version,) = {s["data"]["assembler"] for s in raw["section"]}
    sections = nl.status_sections(ART)
    assert nl.write_sections(text, sections, lambda _src, at: committed[at], version) == text


def test_write_sections_refuses_a_missing_or_retyped_section() -> None:
    text = NEW_LAYOUT_TOML.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="no single section"):
        nl.write_sections(text, {0x0C0D8A04: ("", "bytes")}, lambda _s, _a: b"", "v")
    with pytest.raises(ValueError, match="not of kind"):
        nl.write_sections(text, {nl.STATUS_AT: ("", "bytes")}, lambda _s, _a: b"", "v")


def test_toml_string_round_trips() -> None:
    text = 'a\tb "c" \\d\n'
    assert tomllib.loads(f"x = {nl.toml_string(text)}")["x"] == text


# --------------------------------------------------------------------------- emulation


def _image() -> bytes:
    code = asm.assemble("sh2a", nl.status_asm(ART), nl.STATUS_AT)
    assert len(code) <= nl.STATUS_CODE_MAX
    font = nl.mask_font(STRIP)
    fonts = {
        nl.FONT11_AT: nl.mask_font(ART.strips["nl-text-11"]),
        nl.FONT_TAG_AT: nl.mask_font(ART.strips["nl-tag"]),
    }
    fonts[nl.FONTB_AT] = nl.mask_font(ART.strips["nl-digits-b"], partial=True)
    top = asm.assemble("sh2a", nl.top_asm(), nl.TOP_AT)
    assert len(top) <= nl.TOP_MAX
    tables = nl.status_tables()
    assert len(tables) <= nl.STATUS_TABLES_MAX
    image = bytearray(nl.STATUS_TABLES_AT + len(tables) - LOAD)
    image[nl.TOP_AT - LOAD : nl.TOP_AT - LOAD + len(top)] = top
    menu = asm.assemble("sh2a", nl.menu_asm(), nl.MENU_AT)
    assert len(menu) <= nl.MENU_MAX
    image[nl.MENU_AT - LOAD : nl.MENU_AT - LOAD + len(menu)] = menu
    image[nl.FONT9_AT - LOAD : nl.FONT9_AT - LOAD + len(font)] = font
    for at, data in fonts.items():
        assert len(data) <= nl.FONT_MAX
        image[at - LOAD : at - LOAD + len(data)] = data
    image[nl.STATUS_AT - LOAD : nl.STATUS_AT - LOAD + len(code)] = code
    image[nl.STATUS_TABLES_AT - LOAD :] = tables
    return bytes(image)


IMAGE: list[bytes] = []


def _cached_image() -> bytes:
    if not IMAGE:
        IMAGE.append(_image())
    return IMAGE[0]


class _Screen:
    """The stock calls, with a fill that paints inside the clip as the stock fill does: the
    rect's 1 px edge in the pen colour (SET_COLOUR) and its interior in the fill colour
    (SET_FILL) [verified, tests/golden/test_stock_fill_ctx.py]."""

    def __init__(self, record: int | None) -> None:
        self.record = record
        self.calls: list[tuple[object, ...]] = []
        self.pixels: dict[tuple[int, int], int] = {}
        self.colour = -1
        self.fill_colour = -1
        self.clip: tuple[int, ...] | None = None

    @staticmethod
    def _done(c: Cpu) -> None:
        for n in range(8):
            c.r[n] = JUNK
        c.fpscr |= 0x00180000

    @staticmethod
    def _rect(c: Cpu) -> tuple[int, ...]:
        raw = [c.read(c.r[5] + 2 * i, 2) for i in range(4)]
        return tuple(v - 0x10000 if v & 0x8000 else v for v in raw)

    def lookup(self, c: Cpu) -> None:
        self.calls.append(("record", c.r[4]))
        self._done(c)
        c.r[0] = 0 if self.record is None else RECORD_AT

    def stock(self, c: Cpu) -> None:
        self.calls.append(("stock", c.r[4]))
        self._done(c)

    def set_clip(self, c: Cpu) -> None:
        """Record the clip, and store it in the ctx as SET_CLIP does (ctx + 24)."""
        assert c.r[4] == CTX
        self.clip = self._rect(c) if c.r[5] else None
        self.calls.append(("clip", self.clip))
        for i, v in enumerate(self.clip or (0, 0, 319, 239)):
            c.write(CTX + 24 + 2 * i, v & 0xFFFF, 2)
        self._done(c)

    def set_colour(self, c: Cpu) -> None:
        """Keep the colour, and store it in the ctx as SET_COLOUR does (ctx + 36, + 640)."""
        assert c.r[4] == CTX
        self.colour = c.r[5]
        c.write(CTX + 36, c.r[5] ^ 0x01000000, 4)  # stands in for the converted word
        c.write(CTX + 640, c.r[5], 4)
        self._done(c)

    def set_fill(self, c: Cpu) -> None:
        """Keep the interior colour, stored as 0x0C055950 does (ctx + 60, + 648)."""
        assert c.r[4] == CTX
        self.fill_colour = c.r[5]
        c.write(CTX + nl.FILL_WORD, c.r[5] ^ 0x02000000, 4)
        c.write(CTX + nl.FILL_GIVEN, c.r[5], 4)
        self._done(c)

    def fill(self, c: Cpu) -> None:
        assert c.r[4] == CTX
        assert self.clip is not None  # never draws without our clip
        assert 0 <= self.colour <= 0xFFFFFF
        assert 0 <= self.fill_colour <= 0xFFFFFF  # never an interior stock left behind
        x0, y0, x1, y1 = self._rect(c)
        cx0, cy0, cx1, cy1 = self.clip
        pen, inside = tft_images.rgb565(self.colour), tft_images.rgb565(self.fill_colour)
        for y in range(max(y0, cy0), min(y1, cy1) + 1):
            for x in range(max(x0, cx0), min(x1, cx1) + 1):
                edge = x in (x0, x1) or y in (y0, y1)
                self.pixels[x, y] = pen if edge else inside
        self.calls.append(("fill", (x0, y0, x1, y1)))
        for k in range(0, nl.CTX_BYTES, 2):  # the real fill writes ctx + 50 (and a wide pen
            c.write(CTX + k, k ^ 0x5A5A ^ len(self.calls), 2)  # its scratch): scribble it all
        self._done(c)


def _run(frame: bytes, frame_id: int = 0x20, record: int | None = 0x08) -> tuple[Cpu, _Screen]:
    cpu = Cpu(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):  # the whole context as the stock sub display left it
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, frame_id, 1)
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
    if record is not None:
        cpu.write(RECORD_AT, record, 1)
    screen = _Screen(record)
    cpu.stubs = {
        nl.RECORD: screen.lookup,
        nl.STOCK_SUB: screen.stock,
        nl.SET_CLIP: screen.set_clip,
        nl.SET_COLOUR: screen.set_colour,
        nl.SET_FILL: screen.set_fill,
        nl.FILL_RECT: screen.fill,
    }
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.STATUS_AT)
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    if screen.pixels:  # a tail call to stock returns with stock's FPSCR
        assert not cpu.fpscr & 0x00180000
    for k in range(0, nl.CTX_BYTES, 4):  # every ctx byte exactly as the stock routine left it
        assert cpu.read(CTX + k, 4) == STOCK_CTX + k
    assert not [a for a in cpu.ram if CTX + nl.CTX_BYTES <= a < CTX + 0x1000]  # none past it
    if screen.pixels:  # the save area holds that copy
        assert cpu.read(nl.CTX_SAVE_AT + nl.CTX_BYTES - 4, 4) == STOCK_CTX + nl.CTX_BYTES - 4
    return cpu, screen


#: What the status hook draws: y 0-86, but for the VFO-A box (the digits hook's, drawn
#: earlier in the pass) and the arc art (the meter hook's opaque blits, later in the pass),
#: which it leaves alone.
TOP_ROWS = range(nl.SUB_BAND[3] + 1)


def _inside(box: tuple[int, int, int, int], x: int, y: int) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _assert_drawn_as_the_model(screen: _Screen, frame: bytes, name: str) -> None:
    """Every pixel of y 0-86 as ``render``; the VFO-A box and the arc art untouched."""
    canvas = nl.render(nl.Screen(frame), ART)
    for y in TOP_ROWS:
        for x in range(nl.SCREEN_W):
            if _inside(nl.VFO_A_BOX, x, y) or _inside(nl.BOXES["arc-art"], x, y):
                assert (x, y) not in screen.pixels, (name, x, y)
            else:
                assert screen.pixels[x, y] == canvas.pixels[y][x], (name, x, y)
    assert all(y in TOP_ROWS for _, y in screen.pixels), name


class _ReadOnlySave(Cpu):
    """A CPU whose save area ignores writes, as an image that is not writable would."""

    def write(self, address: int, value: int, size: int) -> None:
        if not nl.CTX_SAVE_AT <= address < nl.CTX_SAVE_AT + nl.CTX_BYTES:
            super().write(address, value, size)


@needs_sh2a
def test_hook_draws_nothing_when_the_save_area_does_not_keep_a_word() -> None:
    """If the loaded image were not writable (inferred that it is), the hook returns after
    the stock call, before any clip, colour or fill, with the context untouched."""
    cpu = _ReadOnlySave(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, 0x20, 1)
    cpu.write(RECORD_AT, 0x08, 1)
    screen = _Screen(0x08)
    cpu.stubs = {nl.RECORD: screen.lookup, nl.STOCK_SUB: screen.stock}
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.STATUS_AT)
    assert [c[0] for c in screen.calls] == ["record", "stock"]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    assert all(cpu.read(CTX + k, 4) == STOCK_CTX + k for k in range(0, nl.CTX_BYTES, 4))


def _frames() -> list[tuple[str, bytes]]:
    base = nl.RX
    memory = nl.MEMORY
    out = [(name, s.frame) for name, s in nl.SAMPLES.items()]
    out += [
        (
            f"agc{code}-{nb}{dnr}",
            nl.make_frame(base=base, fields={35: code, 38: nb << 5 | dnr << 4}),
        )
        for code, nb, dnr in itertools.product(range(8), (0, 1), (0, 1))
    ]
    out += [
        (
            f"tone{tone}-{rec:x}",
            nl.make_frame(base=base, fields={36: 1, 37: tone << 3, 38: rec | 8}),
        )
        for tone, rec in itertools.product(range(4), (0, 0x40, 0x80, 0xC0))
    ]
    out += [(f"accent{n}", nl.make_frame(base=base, fields={3: n})) for n in range(16)]
    out += [
        (
            f"bar{function}-{value}-{hz}-{mode}",
            nl.make_frame(
                base=base, fields={6: function, 7: value, 9: mode << 4 | 1, 10: nl.bcd(hz)}
            ),
        )
        for function, value, hz, mode in itertools.product(
            (1, 0, 9), (0, 33, 90, 100, 255), (7_074_000, 50_313_000, 145_500_000), (1, 4)
        )
    ]
    # transmit on 144 MHz with the #172 nibbles in the 1 GHz and 1 Hz places
    out.append(
        ("tx-masked-vhf", nl.make_frame(base=base, fields={2: 2, 10: b"\xb0\x07\x00\x00\x0d"}))
    )
    vfo_b = ("00140740 05", "00070740 00", "04300000 00", "000a1234 56", "0aa45aaa aa",
             "00001357 00")  # fmt: skip
    out += [
        (f"memory-{raw}", nl.make_frame(base=memory, fields={15: bytes.fromhex(raw)}))
        for raw in vfo_b
    ]
    out += [
        (f"clock-{h:02x}{m:02x}", nl.make_frame(base=base, fields={39: h, 40: m}))
        for h, m in ((0x00, 0x00), (0x23, 0x59), (0xAB, 0xF1), (0x09, 0x5C))
    ]
    out += [
        (f"cues-{c:x}-{d:x}", nl.make_frame(base=base, fields={36: c, 37: d}))
        for c in (0x80, 0x81, 0x03)
        for d in (0x01, 0x21, 0x18, 0x00)
    ]
    return out


FRAMES = _frames()


@needs_sh2a
@pytest.mark.parametrize("frame_id", nl.NEW_FRAMES)
@pytest.mark.parametrize(("name", "frame"), FRAMES, ids=[n for n, _ in FRAMES])
def test_hook_draws_the_model_status_line(name: str, frame: bytes, frame_id: int) -> None:
    _, screen = _run(frame, frame_id)
    band = nl.SUB_BAND
    assert screen.calls[:4] == [("record", nl.FRAME_21), ("stock", COMMON),
                                ("clip", band), ("fill", band)]  # fmt: skip
    assert ("clip", None) not in screen.calls
    _assert_drawn_as_the_model(screen, frame, name)


@needs_sh2a
def test_first_fill_covers_every_stock_pixel_of_the_band() -> None:
    """After the stock call, the clip and the first fill are the whole band, in black."""
    _, screen = _run(nl.RX)
    x0, y0, x1, y1 = nl.SUB_BAND
    assert (x0, x1) == (0, nl.SCREEN_W - 1)
    assert y0 <= 59  # the first stock sub-display / icon-band row (§1)
    assert y0 == 54  # and no higher: y 53 is the arc box's bottom edge
    assert y1 >= 86  # the last one
    assert screen.calls[1:4] == [("stock", COMMON), ("clip", nl.SUB_BAND), ("fill", nl.SUB_BAND)]


@needs_sh2a
@pytest.mark.parametrize(("frame_id", "record"), [
    (0x20, None), (0x20, 0x00), (0x21, 0xF7), (0x40, 0x00), (0x41, 0x08), (0x30, 0x08),
    (0x00, 0x08), (0x22, 0x08), (0xA0, 0x08),
])  # fmt: skip
def test_hook_leaves_other_pages_and_classic_to_stock(frame_id: int, record: int | None) -> None:
    _, screen = _run(nl.RX, frame_id, record)
    tail = [("stock", COMMON)]
    if frame_id in nl.NEW_FRAMES:
        assert screen.calls == [("record", nl.FRAME_21), *tail]
    else:  # rule P0: not even the record lookup
        assert screen.calls == tail
    assert not screen.pixels


def test_patch_set_places_the_model_status_hook() -> None:
    with (REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    sections = {s["address"]: s["data"] for s in raw["section"]}
    kinds = {s["address"]: s.get("kind") for s in raw["section"]}
    for address, (source, kind) in nl.status_sections(ART).items():
        assert sections[address]["asm"] == source, hex(address)
        assert kinds[address] == kind, hex(address)
    assert sections[nl.STATUS_AT]["asm"] == nl.status_asm(ART)
    assert sections[nl.FONT9_AT]["asm"] == nl.font_words(STRIP)
    assert sections[nl.CTX_SAVE_AT]["asm"] == nl.ctx_save_asm()
    assert bytes.fromhex(sections[nl.STATUS_TABLES_AT]["bytes"]) == nl.status_tables()
    assert bytes.fromhex(sections[nl.CTX_SAVE_AT]["bytes"]) == bytes(nl.CTX_BYTES)
    assert nl.CTX_SAVE_AT + nl.CTX_BYTES <= nl.FONT9_AT
    assert len(bytes.fromhex(sections[nl.STATUS_AT]["bytes"])) <= nl.STATUS_CODE_MAX
    assert len(bytes.fromhex(sections[nl.FONT9_AT]["bytes"])) <= nl.FONT9_MAX
    assert nl.FONT9_AT + nl.FONT9_MAX == nl.STATUS_AT
    assert nl.STATUS_AT + nl.STATUS_CODE_MAX == nl.STATUS_TABLES_AT
    assert len(nl.status_tables()) <= nl.STATUS_TABLES_MAX
    assert nl.STATUS_TABLES_AT + nl.STATUS_TABLES_MAX == nl.DIGITS_AT
    glyph_end = max(d["address"] for d in raw["generated"] if d["name"].startswith("nl-a-"))
    assert glyph_end < nl.FONT9_AT
    (patch,) = [p for p in raw["patch"] if p["address"] == nl.SUB_LITERAL]
    assert patch["expected"] == f"{nl.STOCK_SUB:08x}"
    assert patch["replacement"] == {"u32_be": nl.STATUS_AT}


# --------------------------------------------------------------------------- PR 3c


def _tile_frames() -> list[tuple[str, bytes]]:
    base = nl.RX
    out = [
        (f"tiles-{c:02x}", nl.make_frame(base=base, fields={36: c, 37: 0}))
        for c in (
            att << 4 | pre << 2 | tun << 5 for att in (0, 1) for pre in range(4) for tun in range(4)
        )
    ]
    out += [
        (f"tile4-{vox}-{shift}", nl.make_frame(base=base, fields={36: vox, 37: shift}))
        for vox in range(4)
        for shift in range(8)
    ]
    return out


TILE_FRAMES = _tile_frames()


@needs_sh2a
@pytest.mark.parametrize(("name", "frame"), TILE_FRAMES, ids=[n for n, _ in TILE_FRAMES])
def test_hook_draws_the_model_tiles(name: str, frame: bytes) -> None:
    """Every tile label, value and colour, pixel for pixel (the tile fill too: PR 3d sets
    the fill's interior colour, which PR 3c did not)."""
    _, screen = _run(frame)
    _assert_drawn_as_the_model(screen, frame, name)


def _memory_frames() -> list[tuple[str, bytes]]:
    memory = nl.MEMORY
    channels = (b"12 ", b"1L ", b"9U ", b"\x00\x00\x00", b"01\x07", b"   ")
    tags = (b"GB3XX RPT   ", b" " * 12, b"\x00" * 12, b"W" * 12, b"\x01AB\x7f\x80CD/-  x",
            b"  lead  2   ", b"abcdefghijkl", b'~}|{zyx  !"#')  # fmt: skip
    out = [
        (f"mem-s{state}-c{i}", nl.make_frame(base=memory, fields={5: state, 41: channel}))
        for state in range(11)
        for i, channel in enumerate(channels)
    ]
    out += [
        (f"mem-tag{i}", nl.make_frame(base=memory, fields={44: tag})) for i, tag in enumerate(tags)
    ]
    out += [  # not a memory state: neither the badge nor the tag
        (f"vfo-tag{sub}", nl.make_frame(base=memory, fields={8: sub}))
        for sub in (0, 0x10, 0x15, 0xF4)
        if sub & 0xF not in (nl.SUB_CLAR, nl.SUB_C4FM)
    ]
    return out


MEMORY_FRAMES = _memory_frames()


@needs_sh2a
@pytest.mark.parametrize(("name", "frame"), MEMORY_FRAMES, ids=[n for n, _ in MEMORY_FRAMES])
def test_hook_draws_the_model_channel_badge_and_tag(name: str, frame: bytes) -> None:
    """§7.10: the blue channel badge and the large tag, as ``render``; without a tag (PR 3d)
    the VFO-B row shows frame bytes 15-19 in grey."""
    _, screen = _run(frame)
    _assert_drawn_as_the_model(screen, frame, name)


def _channels() -> list[tuple[int, bytes]]:
    """Every channel text stock sends (§7.10): memory 01-99 and PMS 1L-9U, 5 MHz 01-10."""
    memory = [f"{n:02d} ".encode() for n in range(1, 100)]
    memory += [f"{n}{s} ".encode() for n in range(1, 10) for s in "LU"]
    five = [f"{n:02d} ".encode() for n in range(1, 11)]
    return (
        [(2, c) for c in memory]
        + [(8, c) for c in five]
        + [(s, b"   ") for s in (3, 4, 5, 6, 7, 9)]
    )


def test_channel_texts_ink_inside_the_badge() -> None:
    """§7.10: every channel text the hook can draw has its ink inside x 134-168, y 31-47."""
    x0, y0, x1, y1 = nl.CHANNEL_BOX
    for state, channel in _channels():
        frame = nl.make_frame(base=nl.MEMORY, fields={5: state})
        frame = frame[:41] + channel + frame[44:]
        canvas = nl.render(nl.Screen(frame), ART)
        ink = [
            (x, y)
            for y, row in enumerate(canvas.roles)
            for x, role in enumerate(row)
            if role == "channel-badge:text"
        ]
        assert ink, (state, channel)
        assert all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in ink), (state, channel)


def test_hook_texts_are_the_models() -> None:
    assert nl.CHANNEL_TEXTS[0] == ""
    for state, index in enumerate(nl.CHANNEL_STRING):
        frame = nl.make_frame({5: state, 8: nl.SUB_MEMORY, 41: b"12 "})
        text = nl.channel_badge(frame)
        if state < 2:
            assert text is None
            continue
        prefix = nl.CHANNEL_TEXTS[index]
        assert text == (prefix + "12" if state in (2, 8) else prefix)
    records = nl.tile_records()
    for b36 in range(128):
        for b37 in range(8):
            tiles = nl.tiles(nl.make_frame({36: b36, 37: b37}))
            assert all((t.label, t.value) in records for t in tiles)
    assert ("S", *nl.METERS) == nl.METER_NAMES


def test_printable_maps_every_other_byte_to_a_space() -> None:
    assert nl.printable(bytes(range(256))) == "".join(
        chr(b) if 32 <= b <= 126 else " " for b in range(256)
    )
    frame = nl.make_frame({72: b"AB\x00D    ", 80: b"\x0012"})
    assert nl.dgid_text(frame) == "AB D"
    assert nl.dgid_text(nl.make_frame({72: b"\x00BCDEFGH", 80: b"12"})) == "        12"
    assert nl.dgid_text(nl.make_frame({})) == ""


# --------------------------------------------------------------------------- DG-ID entry


def _dgid_frames() -> list[tuple[str, bytes]]:
    base = nl.RX
    texts = ((b"DGROOM01", b"12"), (b"\x00BCDEFGH", b"34"), (b"ABCD    ", b"\x009"),
             (bytes(8), bytes(2)), (b"WWWWWWWW", b"88"), (b"a\x01b\x7f\x80c  ", b"7 "),
             (b"  x     ", b"  "))  # fmt: skip
    return [
        (f"dgid{i}", nl.make_frame(base=base, fields={2: 0x10, 72: head, 80: tail}))
        for i, (head, tail) in enumerate(texts)
    ]


DGID_FRAMES = _dgid_frames()


def _run_dgid(frame: bytes, frame_id: int = 0x20, record: int | None = 0x08) -> _Screen:
    cpu = Cpu(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, frame_id, 1)
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
    if record is not None:
        cpu.write(RECORD_AT, record, 1)
    screen = _Screen(record)
    cpu.stubs = {
        nl.RECORD: screen.lookup,
        nl.STOCK_DGID: screen.stock,
        nl.SET_CLIP: screen.set_clip,
        nl.SET_COLOUR: screen.set_colour,
        nl.SET_FILL: screen.set_fill,
        nl.FILL_RECT: screen.fill,
    }
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.DGID_AT)
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    for k in range(0, nl.CTX_BYTES, 4):
        assert cpu.read(CTX + k, 4) == STOCK_CTX + k
    return screen


@needs_sh2a
@pytest.mark.parametrize(("name", "frame"), DGID_FRAMES, ids=[n for n, _ in DGID_FRAMES])
def test_dgid_entry_draws_the_model_text(name: str, frame: bytes) -> None:
    """With 159 = NEW the stock DG-ID routine is not called: the VFO-A box is cleared and
    the text drawn as ``render`` does, light blue, right-aligned, in the fitted font."""
    screen = _run_dgid(frame)
    assert screen.calls[0] == ("record", nl.FRAME_21)
    assert ("stock", COMMON) not in screen.calls
    canvas = nl.render(nl.Screen(frame), ART)
    x0, y0, x1, y1 = nl.VFO_A_BOX
    for y in range(y0, y1 + 1):
        assert [screen.pixels[x, y] for x in range(x0, x1 + 1)] == canvas.pixels[y][x0 : x1 + 1]
    assert all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in screen.pixels), name


@needs_sh2a
@pytest.mark.parametrize(("frame_id", "record"), [
    (0x20, None), (0x20, 0x00), (0x21, 0xF7), (0x40, 0x00), (0x41, 0x08), (0x30, 0x08),
    (0x22, 0x08),
])  # fmt: skip
def test_dgid_entry_leaves_other_pages_and_classic_to_stock(
    frame_id: int, record: int | None
) -> None:
    screen = _run_dgid(DGID_FRAMES[0][1], frame_id, record)
    tail = [("stock", COMMON)]
    if frame_id in nl.NEW_FRAMES:
        assert screen.calls == [("record", nl.FRAME_21), *tail]
    else:
        assert screen.calls == tail
    assert not screen.pixels


@needs_sh2a
def test_dgid_entry_falls_back_to_stock_when_the_save_area_does_not_keep_a_word() -> None:
    cpu = _ReadOnlySave(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, 0x20, 1)
    cpu.write(RECORD_AT, 0x08, 1)
    screen = _Screen(0x08)
    cpu.stubs = {nl.RECORD: screen.lookup, nl.STOCK_DGID: screen.stock}
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.DGID_AT)
    assert screen.calls == [("record", nl.FRAME_21), ("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


# --------------------------------------------------------------------------- meter entries


def _run_meter_text(outer: int, tx: int, frame: bytes | None = None) -> tuple[Cpu, _Screen]:
    """Run e_mtext; ``frame`` (byte i at r14 + i - 1) goes where the meter hook's r14 points."""
    cpu = Cpu(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    screen = _Screen(0x08)
    cpu.stubs = {nl.SET_CLIP: screen.set_clip, nl.SET_COLOUR: screen.set_colour,
                 nl.SET_FILL: screen.set_fill, nl.FILL_RECT: screen.fill}  # fmt: skip
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    for i, byte in enumerate(frame[1:] if frame is not None else b""):
        cpu.write(cpu.r[14] + i, byte, 1)
    cpu.call(nl.METER_BEGIN_AT)
    assert cpu.r[0] == 1
    assert not screen.calls
    for k in range(0, nl.CTX_BYTES, 4):  # what a needle would leave
        cpu.write(CTX + k, k ^ 0x3C3C3C3C, 4)
    cpu.r[4], cpu.r[5] = outer, tx
    cpu.call(nl.METER_TEXT_AT)
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    for k in range(0, nl.CTX_BYTES, 4):  # back as e_mbegin saved it
        assert cpu.read(CTX + k, 4) == STOCK_CTX + k
    return cpu, screen


@needs_sh2a
@pytest.mark.parametrize("selector", [*range(len(nl.METERS)), 9])
@pytest.mark.parametrize("mode", ["rx", "tx"])
def test_meter_text_draws_the_model_labels(mode: str, selector: int) -> None:
    """The outer scale's name and PO, or PO TX in red (§7.8, §7.11 TX rows), pixel for pixel."""
    tx = mode == "tx"
    frame = nl.make_frame({2: 2 if tx else 0, 3: selector << 4})
    outer = (selector + 1 if selector < len(nl.METERS) else 1) if tx else 0
    _, screen = _run_meter_text(outer, 2 if tx else 0)
    assert screen.calls[0] == ("clip", nl.BOXES["arc-art"])
    canvas = nl.render(nl.Screen(frame), ART)
    want = {
        (x, y): canvas.pixels[y][x]
        for y, row in enumerate(canvas.roles)
        for x, role in enumerate(row)
        if role.startswith(("scale-name", "tx-cue"))
    }
    assert screen.pixels == want


@needs_sh2a
@pytest.mark.parametrize("selector", [0, 2])
@pytest.mark.parametrize(("c", "d"), [(0x80, 0x00), (0x80, 0x20), (0x00, 0x20), (0x81, 0x18)])
def test_meter_text_draws_the_hi_swr_and_ext_tx_cues(c: int, d: int, selector: int) -> None:
    """HI-SWR (top right) and EXT TX (bottom right) in the meter box, pixel for pixel."""
    frame = nl.make_frame({2: 2, 3: selector << 4, 36: c, 37: d})
    _, screen = _run_meter_text(selector + 1, 2, frame)
    canvas = nl.render(nl.Screen(frame), ART)
    want = {
        (x, y): canvas.pixels[y][x]
        for y, row in enumerate(canvas.roles)
        for x, role in enumerate(row)
        if role.startswith(("scale-name", "tx-cue", "hi-swr", "ext-tx"))
    }
    hi = nl.BOXES["hi-swr"]
    assert any(x >= hi[0] and y <= hi[3] for x, y in want) == bool(c & 0x80)
    assert screen.pixels == want


@needs_sh2a
def test_meter_begin_reports_a_save_area_that_does_not_keep_a_word() -> None:
    cpu = _ReadOnlySave(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.call(nl.METER_BEGIN_AT)
    assert cpu.r[0] == 0
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


def test_patch_set_places_the_fonts_and_the_dgid_entry() -> None:
    with NEW_LAYOUT_TOML.open("rb") as handle:
        raw = tomllib.load(handle)
    sections = {s["address"]: s for s in raw["section"]}
    for at, name in ((nl.FONT11_AT, "nl-text-11"), (nl.FONT_TAG_AT, "nl-tag")):
        font = bytes.fromhex(sections[at]["data"]["bytes"])
        assert font == nl.mask_font(ART.strips[name]), name
        assert sections[at]["kind"] == "bytes"
        assert len(font) <= nl.FONT_MAX
    # in the free part of the frame block (layout_state2.md §20): after the last VFO-A
    # glyph, before the context save area
    glyph_end = max(d["address"] for d in raw["generated"] if d["name"].startswith("nl-a-"))
    assert glyph_end < 0x0C0CCD20 <= nl.FONT11_AT
    assert nl.FONT11_AT + nl.FONT_MAX == nl.FONT_TAG_AT
    assert nl.FONT_TAG_AT + nl.FONT_MAX <= nl.CTX_SAVE_AT
    (patch,) = [p for p in raw["patch"] if p["address"] == nl.DGID_LITERAL]
    assert patch["expected"] == f"{nl.STOCK_DGID:08x}"
    assert patch["replacement"] == {"u32_be": nl.DGID_AT}
    tag = nl.TAG_BOX
    assert tag[2] - tag[0] + 1 == nl.TAG_FIT


# --------------------------------------------------------------------------- MENU page


MENU_RECORD = 0x0C3F3800
MENU_ROWS = range(nl.MENU_CLEAR[1], nl.MENU_CLEAR[3] + 1)
MENU_LINES = [
    ("001", "AGC FAST DELAY", "300msec"),
    ("002", "AGC MID DELAY", "700msec"),
    ("003", "AGC SLOW DELAY", "3000msec"),
]
MENUS = {
    "first": nl.make_menu(MENU_LINES),
    "middle-default": nl.make_menu(MENU_LINES, cursor=1, defaults=0b101),
    "last-edit": nl.make_menu(MENU_LINES, cursor=2, edit=True, defaults=0b111),
    "wide": nl.make_menu(
        [
            ("116", "SCP SPAN FREQ", "1000kHz"),
            ("154", "WWWWWWWWWWWWWWWWWW", "WWWWWWWWWWW"),
            ("031", "CAT RATE", "38400bps"),
        ],
        cursor=1,
        edit=True,
    ),
    "odd-bytes": bytes([0x0A, 0xFF])
    + bytes(range(0x80, 0x80 + 56))
    + bytes(56)
    + b"159 DISPLAY     DISPLAY STYLE           NEW             ",
}


class _MenuScreen(_Screen):
    """The stock calls for the MENU page hook: the lookup answers each record it is asked."""

    def lookup(self, c: Cpu) -> None:
        which = c.r[4]
        self.calls.append(("record", which))
        self._done(c)
        if which == nl.FRAME_21:
            c.r[0] = 0 if self.record is None else RECORD_AT
        else:
            assert which == nl.FRAME_IDS[0]
            c.r[0] = COMMON


def _run_menu(
    frame: bytes, menu: bytes, frame_id: int = nl.MENU_FRAME_ID, record: int | None = 0x08
) -> tuple[Cpu, _MenuScreen]:
    cpu = Cpu(_cached_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    for k in range(0, nl.CTX_BYTES, 4):  # the context as the stock page routine left it
        cpu.write(CTX + k, STOCK_CTX + k, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, frame_id, 1)
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
    for i, byte in enumerate(menu):
        cpu.write(MENU_RECORD + i, byte, 1)
    if record is not None:
        cpu.write(RECORD_AT, record, 1)
    screen = _MenuScreen(record)
    cpu.stubs = {
        nl.RECORD: screen.lookup,
        nl.STOCK_MENU: screen.stock,
        nl.SET_CLIP: screen.set_clip,
        nl.SET_COLOUR: screen.set_colour,
        nl.SET_FILL: screen.set_fill,
        nl.FILL_RECT: screen.fill,
    }
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = MENU_RECORD
    cpu.call(nl.MENU_AT)
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    for k in range(0, nl.CTX_BYTES, 4):  # the context back as the stock routine left it
        assert cpu.read(CTX + k, 4) == STOCK_CTX + k
    return cpu, screen


@needs_sh2a
@pytest.mark.parametrize("accent", [0, 5, 6])
@pytest.mark.parametrize("name", list(MENUS))
def test_menu_hook_draws_the_model_menu_page(name: str, accent: int) -> None:
    """Stage 1 of the New MENU page: y 87-205 pixel for pixel as the model's ``_menu``."""
    frame = nl.make_frame(base=nl.RX, fields={3: accent})
    _, screen = _run_menu(frame, MENUS[name])
    assert screen.calls[:3] == [("stock", MENU_RECORD), ("record", nl.FRAME_21),
                                ("record", nl.FRAME_IDS[0])]  # fmt: skip
    canvas = nl.render(nl.Screen(frame, menu=MENUS[name]), ART)
    want = {(x, y): canvas.pixels[y][x] for y in MENU_ROWS for x in range(nl.SCREEN_W)}
    assert screen.pixels == want, name


@needs_sh2a
@pytest.mark.parametrize(("frame_id", "record"), [
    (0x40, None), (0x40, 0x00), (0x40, 0xF7), (0x41, 0x08), (0x20, 0x08), (0x21, 0x08),
    (0x30, 0x08), (0xC0, 0x08),
])  # fmt: skip
def test_menu_hook_leaves_other_pages_and_classic_to_stock(
    frame_id: int, record: int | None
) -> None:
    _, screen = _run_menu(nl.RX, MENUS["first"], frame_id, record)
    tail = [("stock", MENU_RECORD)]
    if frame_id == nl.MENU_FRAME_ID:
        assert screen.calls == [*tail, ("record", nl.FRAME_21)]
    else:  # rule P0: not even the record lookup
        assert screen.calls == tail
    assert not screen.pixels


def test_menu_model_reads_the_record_as_the_stock_page() -> None:
    record = MENUS["odd-bytes"]
    assert nl.menu_text(record, 0, "number") == ""  # bytes 0x80 and up: spaces, then trimmed
    assert nl.menu_text(record, 2, "number") == "159"
    assert nl.menu_text(record, 2, "name") == "DISPLAY STYLE"
    assert nl.menu_text(record, 2, "value") == "NEW"
    assert nl.menu_text(record, 1, "name") == ""  # zero bytes: spaces, then trimmed
    assert nl.menu_text(record, 0, "name") == ""
    last = MENUS["last-edit"]
    assert nl.menu_value_ink(last, 2) == nl.BAR_YELLOW
    assert nl.menu_value_ink(last, 0) == nl.TAG_BLUE
    middle = MENUS["middle-default"]
    assert [nl.menu_value_ink(middle, i) for i in range(3)] == [nl.TAG_BLUE, nl.WHITE, nl.TAG_BLUE]
    with pytest.raises(ValueError, match="menu record"):
        nl.Screen(nl.RX, menu=bytes(10))


def test_menu_rows_fit_the_frame_and_their_text_fits_the_row() -> None:
    small, large = ART.strips["nl-text-11"], ART.strips["nl-tag"]
    frame = nl.BOXES["scope-frame"]
    last = nl.MENU_TOP + nl.MENU_PITCH * (nl.MENU_LINES - 1) + nl.MENU_ROW_H - 1
    assert frame[1] < nl.MENU_TOP
    assert last < frame[3]
    assert frame[0] < nl.MENU_ROW_X[0]
    assert nl.MENU_ROW_X[1] < frame[2]
    for strip in (small, large):  # glyphs inside the row box on the row's baseline
        assert nl.MENU_BASELINE - strip.baseline_row >= 1
        assert nl.MENU_BASELINE - strip.baseline_row + strip.pixmap.height <= nl.MENU_ROW_H - 1
    # The widest stock names (MAIN V02.07 menu table, measured in nl-text-11) leave room
    # for any 11-character small value; the model falls back to the small font there.
    widest = max(small.width(n) for n in ("430M TX MAX POWER", "P-PRMTRC EQ3 LEVEL"))
    assert nl.MENU_NAME_X + widest + nl.MENU_GAP + small.width("W" * 11) <= nl.MENU_VALUE_RIGHT
    assert small.width("999") + nl.MENU_NUMBER_X < nl.MENU_NAME_X


def test_patch_set_places_the_menu_hook() -> None:
    raw = tomllib.loads(NEW_LAYOUT_TOML.read_text(encoding="utf-8"))
    (section,) = [s for s in raw["section"] if s["address"] == nl.MENU_AT]
    assert section["data"]["asm"] == nl.menu_asm()
    assert len(bytes.fromhex(section["data"]["bytes"])) <= nl.MENU_MAX
    assert nl.FONTB_AT + nl.FONTB_MAX <= nl.MENU_AT
    assert nl.MENU_AT + nl.MENU_MAX <= nl.CTX_SAVE_AT
    (patch,) = [p for p in raw["patch"] if p["address"] == nl.MENU_LITERAL]
    assert patch["expected"] == f"{nl.STOCK_MENU:08x}"
    assert patch["replacement"] == {"u32_be": nl.MENU_AT}
    source = nl.status_asm(ART)
    assert source.count("bra e_menu") == 1
    assert nl.STATUS_AT + nl.HELPER_BASE + 4 * len(nl.HELPERS) == nl.MENU_ENTRY_AT


# --------------------------------------------------------------------------- clock frame


def _clock_lookup(
    *, site: int, frame: int, previous: int, style: int | None
) -> tuple[int, list[tuple[int, int]]]:
    """Call the clock-frame hook as the record lookup, from return address ``site``."""
    cpu = Cpu(_cached_image())
    cpu.write(nl.PREV_FRAME_ADDRESS, previous, 1)
    if style is not None:
        cpu.write(RECORD_AT, style, 1)
    calls: list[tuple[int, int]] = []

    def lookup(c: Cpu) -> None:
        calls.append((c.r[4], c.pr))
        which = c.r[4]
        for n in range(8):
            c.r[n] = JUNK
        c.fpscr |= 0x00180000
        c.r[0] = RECORD_AT if which == nl.FRAME_21 and style is not None else COMMON

    cpu.stubs = {nl.RECORD: lookup}
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = frame
    cpu.pc, cpu.pr = nl.CLOCK_AT, site
    while cpu.pc != site:
        cpu.step()
        assert cpu.steps < 10_000
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]
    return cpu.r[0], calls


@needs_sh2a
@pytest.mark.parametrize("previous", [0x20, 0x21, 0x40])
def test_clock_hook_answers_no_header_record_on_new_pages(previous: int) -> None:
    """§7.15: the frame-0x75 routine's header lookup gets no record with 159 = NEW."""
    r0, calls = _clock_lookup(
        site=nl.CLOCK_SITE, frame=nl.FRAME_IDS[0], previous=previous, style=0x08
    )
    assert r0 == 0
    assert [c[0] for c in calls] == [nl.FRAME_21]


@needs_sh2a
@pytest.mark.parametrize(("site", "frame", "previous", "style"), [
    (nl.CLOCK_SITE, 0x20, 0x20, 0x00),  # Classic
    (nl.CLOCK_SITE, 0x20, 0x20, None),  # no style record
    (nl.CLOCK_SITE, 0x20, 0x20, 0xF7),  # every bit but NEW
    (nl.CLOCK_SITE, 0x20, 0x30, 0x08),  # the F menu stays Classic
    (nl.CLOCK_SITE, 0x20, 0x41, 0x08),
    (nl.CLOCK_SITE, 0x75, 0x20, 0x08),  # the routine's own clock record
    (nl.CLOCK_SITE + 2, 0x20, 0x20, 0x08),  # any other caller
    (0x0C009220, 0x20, 0x20, 0x08),
])  # fmt: skip
def test_clock_hook_is_the_stock_lookup_everywhere_else(
    site: int, frame: int, previous: int, style: int | None
) -> None:
    r0, calls = _clock_lookup(site=site, frame=frame, previous=previous, style=style)
    assert calls[-1] == (frame, site)  # the stock lookup, as called directly
    assert r0 in (COMMON, RECORD_AT)


def test_patch_set_places_the_clock_hook() -> None:
    raw = tomllib.loads(NEW_LAYOUT_TOML.read_text(encoding="utf-8"))
    (patch,) = [p for p in raw["patch"] if p["address"] == nl.CLOCK_LITERAL]
    assert patch["expected"] == f"{nl.RECORD:08x}"
    assert patch["replacement"] == {"u32_be": nl.CLOCK_AT}
    assert nl.menu_asm().split("\n")[4] == "\tbra c_record"


# --------------------------------------------------------------------------- PR 3d


def _top_frames() -> list[tuple[str, bytes]]:
    """The right column and the VFO-B row in every sub display, mode, state and accent."""
    base = nl.RX
    memory = nl.MEMORY
    out: list[tuple[str, bytes]] = []
    offsets = (b"+0120", b"-9990", b" 12\x00x", b"+.-+9")
    out += [
        (
            f"clar-{bits}-{i}",
            nl.make_frame(base=base, fields={2: bits << 2, 8: nl.SUB_CLAR, 15: raw}),
        )
        for bits in range(4)
        for i, raw in enumerate(offsets)
    ]
    calls = (b"JA1ABC-12 ", b"W" * 10, b"\x01ab\x7f      ", b" " * 10)
    distances = (b"  123", b"12.34", b"     ", b"1\x002 3")
    out += [
        (
            f"c4fm-{i}-{e:02x}-{u:02x}-{j}",
            nl.make_frame(
                base=base,
                fields={
                    2: 0x20,
                    8: nl.SUB_C4FM,
                    20: call,
                    30: distance,
                    35: e,
                    37: u,
                    44: b"R:JR1YXP-AB",
                },
            ),
        )
        for i, call in enumerate(calls)
        for e, u in ((0x88, 0x40), (0x80, 0xC0), (0x08, 0x40), (0x00, 0x00), (0x00, 0x80))
        for j, distance in enumerate(distances[: 1 + (e == 0) * 3])
    ]
    tags = (b"GB3XX RPT   ", b" " * 12, b"WWWWWWWWWWWW", b"abcdefghijkl")
    out += [
        (
            f"split-mem-s{state}-t{i}",
            nl.make_frame(base=memory, fields={5: state, 8: nl.SUB_SPLIT, 44: t}),
        )
        for state in (1, 2, 3, 8, 9, 10)
        for i, t in enumerate(tags)
    ]
    out += [(f"c4fm-tag{i}", nl.make_frame(base=base, fields={8: nl.SUB_C4FM, 44: t}))
            for i, t in enumerate(tags)]  # fmt: skip
    out += [(f"submode{m}", nl.make_frame(base=base, fields={2: m << 5})) for m in range(8)]
    out += [
        (f"modes-{m:02x}", nl.make_frame(base=base, fields={9: m}))
        for m in (0x00, 0x5B, 0xAC, 0xFF)
    ]
    out += [
        (f"state{st}", nl.make_frame(base=base, fields={5: st})) for st in (0, 3, 6, 10, 11, 255)
    ]
    out += [(f"sub{sub:x}", nl.make_frame(base=base, fields={8: sub})) for sub in (4, 0xF, 0x32)]
    out += [
        (f"accent{n}-{name}", nl.make_frame(base=frame, fields={3: n}))
        for n in (0, 5, 6, 9)
        for name, frame in (
            ("split", nl.RX),
            ("clar", nl.TX),
            ("memory", nl.MEMORY),
            ("c4fm", nl.make_frame(base=base, fields={2: 0xE0, 8: nl.SUB_C4FM, 35: 0x88})),
        )
    ]
    return out


TOP_FRAMES = _top_frames()


@needs_sh2a
@pytest.mark.parametrize(("name", "frame"), TOP_FRAMES, ids=[n for n, _ in TOP_FRAMES])
def test_hook_draws_the_model_right_column_and_vfo_b_row(name: str, frame: bytes) -> None:
    """§7.5, §7.10, §7.11: y 0-53 cleared, the arc box, the badges and the VFO-B row, and
    the status-line tag, pixel for pixel as ``render`` (receive and transmit alike)."""
    for tx in (0, 2):
        tx_frame = frame[:2] + bytes([frame[2] | tx]) + frame[3:]
        _, screen = _run(tx_frame)
        _assert_drawn_as_the_model(screen, tx_frame, name)


def test_top_texts_are_the_models() -> None:
    assert tuple(nl.state_badge(nl.make_frame({5: s})) for s in range(11)) == nl.STATE_TEXTS
    assert nl.state_badge(nl.make_frame({5: 11})) == nl.STATE_TEXTS[0]
    assert nl.MODE_TEXTS[:12] == nl.MODES
    assert set(nl.SUBMODE_TEXTS) == {"", *nl.C4FM_SUBMODES.values()}
    assert len(nl.HELPERS) == len(set(nl.HELPERS))
    source = nl.status_asm(ART)
    for i, name in enumerate(nl.HELPERS):  # the bra table the top section calls through
        assert f"\tbra {name}\n\tnop" in source, name
        assert f"0x{nl.STATUS_AT + nl.HELPER_BASE + 4 * i:08X}" in nl.top_asm()


def test_patch_set_places_the_top_section_and_the_digit_font() -> None:
    with NEW_LAYOUT_TOML.open("rb") as handle:
        raw = tomllib.load(handle)
    sections = {s["address"]: s for s in raw["section"]}
    top = sections[nl.TOP_AT]
    assert top["data"]["asm"] == nl.top_asm()
    assert len(bytes.fromhex(top["data"]["bytes"])) <= nl.TOP_MAX
    font = bytes.fromhex(sections[nl.FONTB_AT]["data"]["bytes"])
    assert font == nl.mask_font(ART.strips["nl-digits-b"], partial=True)
    assert sections[nl.FONTB_AT]["kind"] == "bytes"
    assert len(font) <= nl.FONTB_MAX
    # the New layout's free range 0x0C0CF000-0x0C0D59FF (layout_state2.md §20)
    assert nl.FONT_TAG_AT + nl.FONT_MAX <= nl.TOP_AT
    assert nl.TOP_AT + nl.TOP_MAX <= nl.FONTB_AT
    assert nl.FONTB_AT + nl.FONTB_MAX <= 0x0C0D5A00


def test_partial_mask_font_blanks_what_the_strip_lacks() -> None:
    strip = ART.strips["nl-digits-b"]
    table = nl.mask_font(strip, partial=True)
    for i in range(nl.FONT_GLYPHS):
        char = chr(nl.FONT_FIRST + i)
        at = nl.FONT_OFFSETS + 2 * i
        offset = int.from_bytes(table[at : at + 2], "big")
        assert table[i] == strip.advance(char)
        assert table[offset] == (len(nl.glyph_rects(strip, char)) if char in strip.chars else 0)
    assert strip.advance(" ") == strip.advances["0"]
