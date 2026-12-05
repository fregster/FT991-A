"""The host model of the New layout (``tools/display/new_layout.py``).

These are the host tests of ``analysis/tft/scope_layouts.md`` §7.5-§7.12 for PR 1 (the art
and the model): the accent and contrast rules of §7.12 with the RF-P red zone as the only
whitelisted red, the geometry of §7.5 on rendered frames, the touch table and its codes, the
tile, badge, bar and spectrum-fill rules, and the pins of every generated image. No firmware
is needed: the art is drawn from the patch set's parameters and the vendored fonts.
"""

import functools
import importlib.util
import itertools
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from ft991a import build, fonts, tft_generated, tft_images
from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_new_layout", REPO_ROOT / "tools" / "display" / "new_layout.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load()
ART = nl.load_art(REPO_ROOT, REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml")
PATCH_SET = PatchSet.from_bytes(nl.PATCH_SET.read_bytes(), source=nl.PATCH_SET.name)
BLOCK_END = tft_images.FRAME_BLOCK[1]
ACCENT_IDS = range(len(nl.ACCENTS))


@functools.cache
def rendered(sample: str, nibble: int):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return nl.render(nl.with_accent(nl.SAMPLES[sample], nibble), ART)


def frame_with(**fields: int | bytes) -> bytes:
    frame: bytes = nl.make_frame({int(k[1:]): v for k, v in fields.items()})
    return frame


def inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def strictly_inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    """Inside the box and off its 1 px edge (where outlines go)."""
    return inside(inner, (outer[0] + 1, outer[1] + 1, outer[2] - 1, outer[3] - 1))


# ------------------------------------------------------------------- rule P0, accents (§7.12)


def test_rule_p0_gates_on_the_main_screen_frames() -> None:
    assert nl.FRAME_IDS == (0x20, 0x21)
    assert nl.FRAME_ID_ADDRESS == 0x0C37D30C


def test_accent_order_and_fallback() -> None:
    names = [nl.accent(n).name for n in range(16)]
    assert names[:7] == ["BLUE", "GRAY", "GREEN", "ORANGE", "PURPLE", "RED", "SKY BLUE"]
    assert set(names[7:]) == {"BLUE"}  # 7-15 fall back to BLUE, as stock does
    assert [a.filled for a in nl.ACCENTS] == [True] * 5 + [False, True]  # RED is outline-only


@pytest.mark.parametrize("quantised", [False, True], ids=["design", "rgb565"])
def test_contrast_rules(quantised: bool) -> None:  # noqa: FBT001
    def c(a: int, b: int) -> float:
        if quantised:
            a, b = (nl.rgb888(tft_images.rgb565(x)) for x in (a, b))
        ratio: float = nl.contrast(a, b)
        return ratio

    for a in nl.ACCENTS:
        assert c(a.outline, nl.BLACK) >= 3.0, a.name  # non-text contrast
        assert c(a.label, nl.TILE_FILL) >= 4.5, a.name
        if a.filled:
            assert c(a.badge_text, a.outline) >= 4.5, a.name
        else:
            assert c(a.badge_text, nl.BLACK) >= 4.5, a.name
    pairs = [
        (nl.WHITE, nl.TILE_FILL),
        (nl.VALUE_OFF, nl.TILE_FILL),
        (nl.WHITE, nl.MODE_A_FILL),
        (nl.MODE_B_TEXT, nl.MODE_B_FILL),
        (nl.WHITE, nl.CHANNEL_FILL),
        (nl.WHITE, nl.HI_SWR_FILL),
        (nl.TX_RED, nl.BLACK),
        (nl.TAG_BLUE, nl.BLACK),
        (nl.GREY_DIGITS, nl.BLACK),
        (nl.SCALE_NAME, nl.BLACK),
        (nl.MODE_B_TEXT, nl.BLACK),
    ]
    for text, fill in pairs:
        assert c(text, fill) >= 4.5, (hex(text), hex(fill))
    assert nl.contrast(nl.WHITE, nl.VALUE_OFF) >= 2.5  # on and off stay distinct


def test_the_design_table_values() -> None:
    assert [round(nl.contrast(a.outline, nl.BLACK), 1) for a in nl.ACCENTS] == [
        4.5, 8.0, 9.3, 9.0, 6.0, 6.1, 11.5,
    ]  # fmt: skip
    assert round(nl.contrast(nl.VALUE_OFF, nl.TILE_FILL), 2) == 4.66


@pytest.mark.parametrize("sample", sorted(nl.SAMPLES))
@pytest.mark.parametrize("nibble", ACCENT_IDS)
def test_red_only_for_tx_hi_swr_and_the_rf_p_zone(sample: str, nibble: int) -> None:
    canvas = rendered(sample, nibble)
    accent = nl.accent(nibble)
    frame = nl.SAMPLES[sample].frame
    red_segments = nl.red_zone(frame[9] >> 4, nl.frequency(frame[10:15]))
    for y, row in enumerate(canvas.pixels):
        for x, word in enumerate(row):
            if not nl.is_red(word):
                continue
            role = canvas.roles[y][x]
            assert nl.kind(role) in nl.RED_ROLES, (sample, accent.name, x, y, role)
            if nl.kind(role) == "accent-outline":
                assert accent.name == "RED", (x, y)
            if nl.kind(role) == "rfp-red":
                assert int(role.split(":")[1]) in red_segments
            if nl.kind(role) == "tx-cue":
                assert frame[2] & 2  # only on the TX bit


def test_no_filled_red_shape_with_the_red_accent() -> None:
    canvas = rendered("rx", 5)
    filled = {canvas.roles[y][x] for y in range(nl.SCREEN_H) for x in range(nl.SCREEN_W)}
    assert "accent-fill" not in {nl.kind(r) for r in filled}


@pytest.mark.parametrize("sample", sorted(nl.SAMPLES))
def test_never_list_does_not_follow_the_accent(sample: str) -> None:
    base = rendered(sample, 0)
    for nibble in ACCENT_IDS[1:]:
        other = rendered(sample, nibble)
        for y in range(nl.SCREEN_H):
            for x in range(nl.SCREEN_W):
                roles = (base.roles[y][x], other.roles[y][x])
                if {nl.kind(r) for r in roles} & nl.NEVER_ACCENT_ROLES:
                    assert roles[0] == roles[1], (x, y, roles)
                    assert other.pixels[y][x] == base.pixels[y][x], (x, y, roles)


def test_accent_elements_follow_the_accent() -> None:
    for nibble, accent in enumerate(nl.ACCENTS):
        canvas = rendered("rx", nibble)
        x0, y0, *_ = nl.BOXES["scope-frame"]
        assert canvas.pixels[y0][x0] == tft_images.rgb565(accent.outline)
        tile = nl.BOXES["tile-0"]
        assert canvas.pixels[tile[1]][tile[0]] == tft_images.rgb565(accent.outline)
        assert canvas.pixels[nl.STATUS_RULE_Y][160] == tft_images.rgb565(accent.outline)
        labels = {
            canvas.pixels[y][x]
            for y in range(nl.SCREEN_H)
            for x in range(nl.SCREEN_W)
            if canvas.roles[y][x] == "tile-label:0"
        }
        assert labels == {tft_images.rgb565(accent.label)}


# ------------------------------------------------------------------- geometry (§7.5)


@pytest.mark.parametrize("sample", sorted(nl.SAMPLES))
def test_every_element_is_inside_its_box(sample: str) -> None:
    ink = rendered(sample, 0).ink
    expect = {
        "digits:vfo-a": "vfo-a",
        "digits:vfo-b": "vfo-b-row",
        "tag:tag": "tag",
        "channel-badge": "channel-badge",
        "channel-badge-split": "channel-badge-split",
        "c4fm": "c4fm",
        "emergency": "emergency",
        "tag:status": "dsp-badges",
        "multi-label": "multi-label",
        "status-text": "vfo-b-text",
        "clock": "clock",
        "scale:outer": "arc-art",
        "scale:inner": "arc-art",
        "needle:outer": "arc-art",
        "needle:inner": "arc-art",
        "scale-name:outer": "arc-art",
        "scale-name:inner": "arc-art",
        "tx-cue:po": "arc-art",
        "tx-cue:tx": "arc-art",
        "spectrum": "spectrum",
        "spectrum:full": "spectrum-only",
        "dsp-badge": "dsp-badges",
        "waterfall": "waterfall",
        "stock": "soft-keys",
    }
    # the marker lines lie over the sub-state's spectrum only
    only = nl.SAMPLES[sample].scope == nl.SPECTRUM_ONLY
    expect["marker:rx"] = expect["tx-marker"] = "spectrum-only" if only else "spectrum"
    for role, box in ink.items():
        k = nl.kind(role)
        if role.startswith(("tile-label:", "tile-value:", "tile:")):
            assert inside(box, nl.BOXES[f"tile-{role.split(':')[1]}"]), role
            if k != "tile":
                assert strictly_inside(box, nl.BOXES[f"tile-{role.split(':')[1]}"]), role
        elif k in ("badge", "badge-text"):
            assert inside(box, nl.BOXES[role.split(":")[1]]), role
        elif k in ("rfp", "rfp-red"):
            assert inside(box, nl.BOXES["status-text"]), role
            if role != "rfp:tick":
                assert inside(box, nl.BOXES["bar"]), role
        elif k in ("hi-swr", "gps"):
            assert inside(box, nl.BOXES["hi-swr" if k == "hi-swr" else "gps"]), role
        elif role in {"channel-badge:text", "channel-badge-split:text", "emergency:text"}:
            assert strictly_inside(box, nl.BOXES[k]), role
        elif role in expect:
            assert inside(box, nl.BOXES[expect[role]]), (role, box)
        else:
            assert k in ("accent-outline", "accent-fill", "divider", "background"), role


def test_status_line_items_sit_in_rows_77_to_86() -> None:
    for sample in nl.SAMPLES:
        for role, box in rendered(sample, 0).ink.items():
            kinds = ("rfp", "rfp-red", "gps", "clock", "status-text", "dsp-badge")
            if nl.kind(role) in kinds:
                assert box[1] >= 77, role
                assert box[3] <= 86, role


def test_the_two_arc_images_tile_the_art() -> None:
    outer, inner = ART.arcs["nl-arc-s"], ART.arcs["nl-arc-po-inner"]
    art = nl.BOXES["arc-art"]
    assert outer.width == inner.width == art[2] - art[0] + 1 == 126
    assert outer.height + inner.height == art[3] - art[1] + 1 == 50
    assert (art[0], art[1]) == nl.ARC_OUTER_AT
    assert (art[0], art[1] + outer.height) == nl.ARC_INNER_AT
    for name in nl.ARC_IMAGES.values():
        assert (ART.arcs[name].width, ART.arcs[name].height) == (outer.width, outer.height)


@pytest.mark.parametrize("name", [*nl.ARC_IMAGES.values(), "nl-arc-po-inner"])
def test_arc_rules_and_needles_at_every_value(name: str) -> None:
    spec = ART.specs[name]
    arc = tft_generated.arc_scale(spec, fonts.load(REPO_ROOT, ["saira-medium"])["saira-medium"])
    assert tft_generated.arc_problems(arc, spec.width, spec.height) == []
    for step in range(nl.NEEDLE_STEPS):
        for x, y in nl.needle(spec, step):
            assert 0 <= x < spec.width, (step, x)
            assert 0 <= y < spec.height, (step, y)


def test_needle_follows_the_step() -> None:
    spec = ART.specs["nl-arc-s"]
    xs = [nl.needle(spec, step)[1][0] for step in range(nl.NEEDLE_STEPS)]
    assert xs == sorted(xs)
    assert nl.needle(spec, -5) == nl.needle(spec, 0)
    assert nl.needle(spec, 300) == nl.needle(spec, nl.NEEDLE_STEPS - 1)


# ------------------------------------------------------------------- AGC / NB / DNR (#99)


def test_dsp_state_is_hidden_when_agc_is_0() -> None:
    assert nl.dsp_state(frame_with(f35=0xF8, f38=0x30)) is None  # AGC 0: no data
    state = nl.dsp_state(frame_with(f35=0xF9, f38=0x20))  # bits 7-3 are stock's
    assert state == nl.DspState("FAST", nb=True, dnr=False)
    assert nl.dsp_badges(state) == ("AGC-F", "NB")
    assert nl.dsp_badges(nl.dsp_state(frame_with(f35=7, f38=0x10))) == ("AGC-AS", "DNR")
    assert nl.dsp_badges(nl.dsp_state(frame_with(f35=4, f38=0))) == ("AGC-OFF",)
    assert nl.dsp_badges(None) == ()
    # WS7 rx-state-bits: 1 FAST, 2 MID, 3 SLOW, 4 OFF, 5-7 AUTO-FAST/MID/SLOW.
    texts = [nl.AGC_TEXT[name] for name in nl.AGC_CODES]
    assert texts == ["AGC-F", "AGC-M", "AGC-S", "AGC-OFF", "AGC-AF", "AGC-AM", "AGC-AS"]


def test_ext_tx_sits_in_the_meter_box_and_the_clock_stays() -> None:
    """EXT TX (safety) at the arc art's bottom right, on black, clear of the inner needle.

    It replaced the clock until 2026-12-05; the maintainer asked to keep the clock.
    """
    assert not nl.is_red(tft_images.rgb565(nl.EXT_TX_RGB))
    art_box = nl.BOXES["arc-art"]
    inner = ART.specs["nl-arc-po-inner"]
    needle_right = (
        max(
            b
            for step in range(nl.NEEDLE_STEPS)
            for _, _, b in nl.needle_spans(nl.needle(inner, step))
        )
        + nl.ARC_INNER_AT[0]
    )
    for sample in ("rx", "tx", "tx-po"):
        screen = nl.with_accent(nl.SAMPLES[sample], 0)
        frame = bytearray(screen.frame)
        frame[37] |= nl.EXT_TX_BIT
        canvas = nl.render(replace(screen, frame=bytes(frame)), ART)
        ink = canvas.ink["ext-tx"]
        assert inside(ink, art_box)
        assert ink[0] > needle_right
        assert inside(canvas.ink["clock"], nl.BOXES["clock"])
        arcs = [(nl.ARC_OUTER_AT, ART.arcs[a]) for a in nl.ARC_IMAGES.values()]
        arcs.append((nl.ARC_INNER_AT, ART.arcs["nl-arc-po-inner"]))
        for y, row in enumerate(canvas.roles):
            for x, role in enumerate(row):
                if role != "ext-tx":
                    continue
                for (ax, ay), pixmap in arcs:  # never on a scale pixel of any arc
                    if 0 <= y - ay < pixmap.height and 0 <= x - ax < pixmap.width:
                        assert pixmap.rows[y - ay][x - ax] == 0, (sample, x, y)
        plain = nl.render(screen, ART)
        assert "ext-tx" not in plain.ink


def test_hi_swr_sits_top_right_in_the_meter_box_and_frees_the_status_line() -> None:
    """HI-SWR (maintainer, 2026-12-05): top right of the arc art, clear of every needle.

    The tone and REC / PLAY badges no longer give way to it.
    """
    box = nl.BOXES["hi-swr"]
    art_box = nl.BOXES["arc-art"]
    assert inside(box, art_box)
    assert box[2] == art_box[2] - 1
    assert box[1] == art_box[1]
    for at, image in [(nl.ARC_OUTER_AT, a) for a in nl.ARC_IMAGES.values()] + [
        (nl.ARC_INNER_AT, "nl-arc-po-inner")
    ]:
        for step in range(nl.NEEDLE_STEPS):
            for row, first, last in nl.needle_spans(nl.needle(ART.specs[image], step)):
                y = row + at[1]
                assert not (box[1] <= y <= box[3] and first + at[0] <= box[2]
                            and last + at[0] >= box[0]), (image, step)  # fmt: skip
    frame = bytearray(nl.SAMPLES["tx"].frame)
    frame[36] |= 0x80
    frame[37] |= 2 << 3  # DEC
    frame[38] |= 0x80  # REC
    canvas = nl.render(replace(nl.SAMPLES["tx"], frame=bytes(frame)), ART)
    assert inside(canvas.ink["hi-swr"], box)
    assert strictly_inside(canvas.ink["hi-swr:text"], box)
    assert "badge-text:tone-badge" in canvas.ink
    assert "badge-text:rec-badge" in canvas.ink
    frame[36] &= ~0x80
    assert "hi-swr" not in nl.render(replace(nl.SAMPLES["tx"], frame=bytes(frame)), ART).ink


def test_dsp_badges_fit_and_give_way_to_vfo_b_in_memory_states() -> None:
    strip = ART.strips["nl-text-9"]
    box = nl.BOXES["dsp-badges"]
    widest = max(strip.width(t) for t in nl.AGC_TEXT.values())
    assert widest + 4 + strip.width("NB") + 4 + strip.width("DNR") <= box[2] - box[0] + 1
    assert "dsp-badge" in rendered("rx", 0).ink
    memory = nl.with_accent(nl.SAMPLES["memory"], 0)
    frame = bytearray(memory.frame)
    frame[35] |= 0x01
    canvas = nl.render(replace(memory, frame=bytes(frame)), ART)
    assert "dsp-badge" not in canvas.ink


# ------------------------------------------------------------------- calibration (§7.8)


def test_needle_steps_follow_the_stock_bar() -> None:
    assert nl.NEEDLE_STEPS == 73
    assert [nl.needle_step(n) for n in (0, 1, 2, 73, 74, 75)] == [0, 0, 1, 72, 72, 72]
    assert nl.STAND_IN_TABLE[0] == 1
    assert nl.STAND_IN_TABLE[255] == nl.METER_SEGMENTS
    assert list(nl.STAND_IN_TABLE) == sorted(nl.STAND_IN_TABLE)


@pytest.mark.parametrize("name", ["nl-arc-s", *nl.ARC_IMAGES.values(), "nl-arc-po-inner"])
def test_every_arc_tick_sits_at_a_stock_column(name: str) -> None:
    scale = next((k for k, v in nl.ARC_IMAGES.items() if v == name), "PO")
    # Every stock scale starts at column 46 (S0, 0 W, SWR 1.0, ...): the bar's first segment.
    columns = [nl.METER_X0, *(c for _, c in nl.STOCK_SCALES[scale])]
    stock = {round(nl.fraction(c), 4) for c in columns}
    ticks = {round(t.at, 4) for t in ART.specs[name].ticks}
    labels = {round(lab.at, 4) for lab in ART.specs[name].labels}
    assert ticks <= stock | {1.0}, (name, ticks - stock)
    assert labels <= stock, (name, labels - stock)
    assert nl.fraction(nl.METER_X0 + nl.SCALE_COLUMNS) == 1.0


def test_needle_spans_cover_the_line_once_per_row() -> None:
    spec = ART.specs["nl-arc-s"]
    for step in range(nl.NEEDLE_STEPS):
        ends = nl.needle(spec, step)
        spans = nl.needle_spans(ends, width=1)
        pixels = set(nl.line_pixels(ends))
        assert {(x, y) for y, a, b in spans for x in range(a, b + 1)} == pixels
        assert [y for y, *_ in spans] == sorted({y for _, y in pixels})
        wide = nl.needle_spans(ends)  # the drawn needle: each row one more pixel to the right
        assert nl.NEEDLE_WIDTH == 2
        assert wide == tuple((y, a, b + 1) for y, a, b in spans)
        assert all(b < spec.width for _, _, b in wide)
    assert nl.line_pixels(((3, 3), (3, 3))) == ((3, 3),)


def test_po_accessor_stage_n2() -> None:
    rx, tx = nl.SAMPLES["rx"], nl.SAMPLES["tx-po"]
    assert nl.po_step(rx) is None
    assert nl.po_step(tx) == nl.needle_step(nl.STAND_IN_TABLE[tx.meter])
    assert nl.po_step(nl.SAMPLES["tx"]) is None  # METER = SWR: no PO value in N2
    table = tuple(range(1, 257))
    assert nl.po_step(replace(tx, table=table)) == nl.needle_step(table[tx.meter])


def test_po_in_tx_source_and_its_masking() -> None:
    tx = nl.SAMPLES["tx"]  # METER = SWR, so stage N2 has no PO
    frame = bytearray(tx.frame)
    frame[10] = (frame[10] & 0x0F) | (5 << 5) | nl.PO_MARKER
    frame[14] = (frame[14] & 0xF0) | 0x9
    marked = replace(tx, frame=bytes(frame))
    assert nl.po7(marked.frame) == (5 << 4) | 9
    assert nl.po_step(marked) == nl.needle_step(nl.STAND_IN_TABLE[((5 << 4) | 9) << 1])
    assert nl.vfo_a_bytes(marked.frame) == nl.vfo_a_bytes(tx.frame)  # nibbles masked in TX
    assert nl.vfo_a_text(nl.vfo_a_bytes(marked.frame)) == nl.vfo_a_text(tx.frame[10:15])
    assert nl.render(marked, ART).ink["needle:inner"]
    frame[2] &= ~2 & 0xFF  # receive: the marker is ignored and nothing is masked
    rx = bytes(frame)
    assert nl.po7(rx) is None
    assert nl.vfo_a_bytes(rx) == rx[10:15]


def _ink(strip: object, text: str) -> tuple[int, int, int, int] | None:
    canvas = nl.Canvas()
    canvas.text(strip, text, (100, 100), nl.WHITE, "t")
    box: tuple[int, int, int, int] | None = canvas.ink.get("t")
    return box


def _fits(strip: object, text: str, box: tuple[int, int, int, int], baseline: int) -> bool:
    canvas = nl.Canvas()
    canvas.text_centred(strip, text, box, baseline, rgb=nl.WHITE, role="t")
    return text.strip() == "" or strictly_inside(canvas.ink["t"], box)


def test_every_badge_text_fits_its_badge() -> None:
    strip = ART.strips["nl-text-9"]
    texts = {*nl.STATES.values(), *nl.MODES, "VFO-B", "CLAR", "RX TX", "TX", "RX"}
    for text in texts:
        box = nl.BOXES["badge-mode-a"]
        assert _fits(strip, text, box, box[1] + nl.BADGE_BASELINE_OFFSET), text
    for name, text in (
        ("hi-swr", "HI-SWR"),
        ("vox-badge", "VOX"),
        ("rec-badge", "REC"),
        ("rec-badge", "PLAY"),
    ):
        box = nl.BOXES[name]
        canvas = nl.Canvas()
        canvas.text_centred(strip, text, box, box[1] + nl.BADGE_BASELINE_OFFSET, rgb=1, role="t")
        assert inside(canvas.ink["t"], box), text
    for text in ("ENC", "DEC", "DCS", "REC"):
        box = nl.BOXES["tone-badge"]
        canvas = nl.Canvas()
        canvas.text_centred(strip, text, box, box[1] + nl.BADGE_BASELINE_OFFSET, rgb=1, role="t")
        assert inside(canvas.ink["t"], box), text


def test_every_channel_badge_text_fits() -> None:
    strip, box = ART.strips["nl-text-11"], nl.BOXES["channel-badge"]
    texts = ["M-99", "M-00", "P-9L", "P-9U", "5M-10", "EMG", "QMB", "HOME", "MT", "PMS"]
    for text in texts:
        assert _fits(strip, text, box, box[1] + 12), text


def test_every_tile_text_fits_its_tile() -> None:
    strip = ART.strips["nl-text-11"]
    pairs = [
        ("ATT", "OFF"), ("ATT", "ON"), ("IPO", "AMP1"), ("IPO", "AMP2"), ("IPO", "IPO"),
        ("IPO", "-"), ("TUNER", "ATAS"), ("TUNER", "OFF"), ("SPLIT", "OFF"), ("RPT", "DUP"),
        ("VOX", "D.VOX"),
    ]  # fmt: skip
    for label, value in pairs:
        box = nl.BOXES["tile-0"]
        assert _fits(strip, f"{label} {value}", box, nl.TILE_BASELINE), (label, value)


def test_digits_fit_their_boxes_at_the_widest() -> None:
    b, box_b = ART.strips["nl-digits-b"], nl.BOXES["vfo-b"]
    canvas = nl.Canvas()
    canvas.text_right(b, "888.888.88", (box_b[2], box_b[1] + b.baseline_row), 1, "t")
    assert inside(canvas.ink["t"], box_b)
    assert b.pixmap.height == 17  # y 33-49
    box_a, baseline = nl.BOXES["vfo-a"], nl.vfo_a_baseline(ART)
    for digit in "0123456789":
        canvas = nl.Canvas()
        for char, pen in zip(
            f"{digit * 3}.{digit * 3}.{digit * 2}", nl.vfo_a_pens(ART), strict=True
        ):
            canvas.text(ART.strips[nl.vfo_a_glyph(char)], char, (pen, baseline), 1, "t")
        assert inside(canvas.ink["t"], box_a), digit
    assert max(ART.strips[nl.vfo_a_glyph(c)].pixmap.height for c in nl.VFO_A_CHARS) <= 25


def test_vfo_a_glyphs_are_semi_condensed_at_30_px() -> None:
    """#169: Saira Semi Condensed Italic at 30 px/em, one image per character."""
    for char in nl.VFO_A_CHARS:
        image = next(i for i in PATCH_SET.images if i.name == nl.vfo_a_glyph(char))
        assert isinstance(image.generator, tft_generated.GlyphStrip)
        assert (image.generator.font, image.generator.size) == ("saira-semicondensed-italic", 30)
        assert image.generator.chars == char
    assert nl.vfo_a_pens(ART)[0] >= nl.BOXES["vfo-a"][0]


def test_tags_fit_the_tag_box() -> None:
    box = nl.BOXES["tag"]
    for text in ("A", "GB3XX RPT", "ABCDEFGHIJKL", "WWWWWWWWWWWW", "mmmmmmmmmmmm", "|-/~_^"):
        canvas = nl.Canvas()
        canvas.text_right(nl._fitted_tag(ART, text), text, (box[2], box[3] - 4), 1, "t")  # noqa: SLF001
        assert inside(canvas.ink["t"], box), text
    assert nl._fitted_tag(ART, "ABCDEFGHIJKL") is ART.strips["nl-tag"]  # noqa: SLF001
    assert nl._fitted_tag(ART, "WWWWWWWWWWWW") is ART.strips["nl-text-11"]  # noqa: SLF001


def test_text_strips_cover_printable_ascii() -> None:
    printable = "".join(chr(c) for c in range(0x20, 0x7F))
    for name in ("nl-text-9", "nl-text-11", "nl-tag"):
        assert ART.strips[name].chars == printable
        for char in printable[1:]:  # every glyph but the space draws ink
            assert _ink(ART.strips[name], char) is not None, (name, char)
    assert ART.strips["nl-digits-b"].chars == "0123456789.-+"


def test_strips_are_one_bit_masks() -> None:
    for strip in ART.strips.values():
        assert {p for row in strip.pixmap.rows for p in row} == {strip.key, 0xFFFF}


# ------------------------------------------------------------------- touch (§7.5)


def test_touch_table_entries() -> None:
    table = nl.touch_table(nl.RX)
    assert len(table) == 9
    assert table[:4] == nl.SOFT_KEYS
    assert [(t.x, t.y, t.w, t.h) for t in table[:4]] == [
        (3, 209, 71, 28), (84, 209, 71, 28), (165, 209, 71, 28), (246, 209, 71, 28),
    ]  # fmt: skip
    assert [(t.code, t.x, t.y, t.w, t.h) for t in table[4:]] == [
        (5, 1, 52, 78, 27), (6, 80, 52, 78, 27), (7, 159, 52, 78, 27), (8, 238, 52, 78, 27),
        (0xF0, 2, 89, 315, 114),
    ]  # fmt: skip


@pytest.mark.parametrize("frame", [nl.RX, nl.TX, nl.MEMORY], ids=["rx", "tx", "memory"])
def test_touch_areas_do_not_overlap_and_cover_their_tiles(frame: bytes) -> None:
    table = nl.touch_table(frame)
    for y in range(nl.SCREEN_H):
        for x in range(nl.SCREEN_W):
            assert sum(t.covers(x, y) for t in table) <= 1, (x, y)
    for i, entry in enumerate(table[4:8]):
        x0, y0, x1, y1 = nl.BOXES[f"tile-{i}"]
        assert all(entry.covers(x, y) for x in (x0, x1) for y in (y0, y1))
        assert entry.x + entry.w <= nl.SCREEN_W - 1
    assert all(t.code not in nl.F_MENU_CODES for t in table)
    assert {t.code for t in table[4:8]} <= {5, 6, 7, 8, 9}


def test_hit_spans_the_gaps_between_tiles() -> None:
    table = nl.touch_table(nl.RX)
    assert [nl.hit(table, x, 65) for x in (1, 79, 80, 158, 159, 237, 238, 316)] == [
        5, 5, 6, 6, 7, 7, 8, 8,
    ]  # fmt: skip
    assert nl.hit(table, 40, 52) == 5
    assert nl.hit(table, 40, 79) == 5
    assert nl.hit(table, 40, 80) is None
    assert nl.hit(table, 160, 150) == 0xF0
    assert nl.hit(table, 0, 65) is None
    assert nl.hit(table, 10, 220) == 0


def test_tile_four_code_follows_its_role() -> None:
    vox = frame_with(b36=0x01)
    assert nl.touch_table(vox)[7].code == nl.VOX_CODE
    assert nl.touch_table(frame_with(b36=0x01, b37=0x01))[7].code == nl.SPLIT_CODE
    assert nl.touch_table(frame_with())[7].code == nl.SPLIT_CODE


def test_the_engine_writes_the_model_tiles() -> None:
    """The engine's tile entries and tile-4 rule (layouts.py, PR 3c) are the model's, for
    every value of frame bytes 36 and 37."""
    spec = importlib.util.spec_from_file_location(
        "ft991a_layouts_tiles", REPO_ROOT / "tools" / "display" / "layouts.py"
    )
    assert spec is not None
    assert spec.loader is not None
    lm = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = lm
    spec.loader.exec_module(lm)
    entries = lm.tile_entries()
    for b36, b37 in itertools.product(range(256), range(256)):
        tiles = nl.touch_table(frame_with(b36=b36, b37=b37))[4:8]
        assert [t.code for t in tiles[:3]] == list(lm.TILE_CODES[:3])
        assert tiles[3].code == lm.tile_code(b36, b37), (b36, b37)
    tiles = nl.touch_table(nl.RX)[4:8]
    assert entries == b"".join(
        bytes((code, 0)) + b"".join(v.to_bytes(2, "big") for v in (t.x, t.y, t.w, t.h))
        for code, t in zip(lm.TILE_CODES, tiles, strict=True)
    )
    assert lm.NEW_ENTRIES == len(nl.touch_table(nl.RX)) == lm.S1_ENTRIES + nl.TILE_COUNT
    assert lm.VOX_TILE_CODE == nl.VOX_CODE


# ------------------------------------------------------------------- decoding


@pytest.mark.parametrize(
    ("b36", "b37", "expected"),
    [
        (0x00, 0x00, [("ATT", "OFF", False), ("IPO", "-", False), ("TUNER", "OFF", False),
                      ("SPLIT", "OFF", False)]),
        (0x10, 0x00, [("ATT", "ON", True)]),
        (0x04, 0x00, [None, ("IPO", "AMP1", True)]),
        (0x08, 0x00, [None, ("IPO", "AMP2", True)]),
        (0x0C, 0x00, [None, ("IPO", "IPO", False)]),
        (0x20, 0x00, [None, None, ("TUNER", "ON", True)]),
        (0x40, 0x00, [None, None, ("TUNER", "ATAS", True)]),
        (0x60, 0x00, [None, None, ("TUNER", "OFF", False)]),
        (0x01, 0x01, [None, None, None, ("SPLIT", "ON", True)]),
        (0x00, 0x02, [None, None, None, ("RPT", "DUP", True)]),
        (0x00, 0x03, [None, None, None, ("RPT", "-", True)]),
        (0x02, 0x04, [None, None, None, ("RPT", "+", True)]),
        (0x01, 0x00, [None, None, None, ("VOX", "ON", True)]),
        (0x02, 0x00, [None, None, None, ("VOX", "D.VOX", True)]),
        (0x00, 0x05, [None, None, None, ("SPLIT", "OFF", False)]),
    ],
)  # fmt: skip
def test_tiles(b36: int, b37: int, expected: list[tuple[str, str, bool] | None]) -> None:
    got = nl.tiles(frame_with(b36=b36, b37=b37))
    for tile, want in zip(got, expected, strict=False):
        if want is not None:
            assert (tile.label, tile.value, tile.active) == want


@pytest.mark.parametrize(
    ("state", "channel", "badge", "text"),
    [
        (1, b"   ", "VFO-A", None),
        (10, b"   ", "MCK", None),
        (2, b"12 ", "MEM", "M-12"),
        (2, b"1L ", "MEM", "P-1L"),
        (2, b"9U ", "MEM", "P-9U"),
        (8, b"01", "MEM", "5M-01"),
        (9, b"   ", "MEM", "EMG"),
        (6, b"   ", "QMB", "QMB"),
        (4, b"   ", "HOME", "HOME"),
        (3, b"   ", "MT", "MT"),
        (7, b"   ", "MT", "MT"),
        (5, b"   ", "PMS", "PMS"),
        (0, b"   ", "VFO-A", None),
    ],
)
def test_state_and_channel_badges(state: int, channel: bytes, badge: str, text: str | None) -> None:
    frame = frame_with(b5=state, b41=channel)
    assert nl.state_badge(frame) == badge
    assert nl.channel_badge(frame) == text


def test_tag_is_trimmed() -> None:
    assert nl.tag(frame_with(b44=b"GB3XX RPT   ")) == "GB3XX RPT"
    assert nl.tag(frame_with(b44=b"\0" * 12)) == ""
    assert nl.tag(frame_with()) == ""


@pytest.mark.parametrize(
    ("hz", "text"),
    [
        (14_074_000, "14.074.00"),
        (145_500_000, "145.500.00"),
        (7_000_010, "7.000.01"),
        (1_800_000, "1.800.00"),
        (470_000_000, "470.000.00"),
        (0, "0.000.00"),
    ],
)
def test_vfo_a_text(hz: int, text: str) -> None:
    raw = nl.bcd(hz)
    assert nl.frequency(raw) == hz
    assert nl.vfo_a_text(raw) == text


def test_keypad_blanks() -> None:
    raw = bytes([0x00, 0x14, 0xAA, 0xAA, 0xAA])  # "14" typed, the rest blank
    assert nl.vfo_a_text(raw) == "14.   .  "
    assert nl.frequency(raw) == 14_000_000


def test_frame_size_is_checked() -> None:
    with pytest.raises(ValueError, match="82 bytes"):
        nl.Screen(b"\x20")


# ------------------------------------------------------------------- RF-P bar (§7.9)


def test_rf_p_zones_on_hf() -> None:
    hz = 14_074_000
    assert nl.full_scale(hz) == 100
    assert sorted(nl.yellow_zone(1, hz)) == [25, 26, 27]  # 81.25-87.5 W
    assert sorted(nl.red_zone(1, hz)) == [28, 29, 30, 31]  # above 90 W
    assert nl.red_zone(nl.AM, hz) == frozenset(range(8, 32))  # above 25 W
    assert nl.yellow_zone(nl.AM, hz) == frozenset()


def test_rf_p_zones_on_vhf() -> None:
    hz = 145_000_000
    assert nl.full_scale(hz) == 50
    assert nl.red_zone(1, hz) == frozenset()
    assert nl.yellow_zone(1, hz) == frozenset()
    frame = frame_with(b6=1, b7=20, b9=nl.AM << 4, b10=nl.bcd(hz))
    segments = nl.bar_segments(frame)  # the 20 W AM cap never reaches the red zone
    assert segments.count(nl.BAR_ON) == 13
    assert nl.BAR_RED not in segments
    full = nl.bar_segments(frame_with(b6=1, b7=50, b10=nl.bcd(hz)))
    assert full == (nl.BAR_ON,) * 32


def test_rf_p_bar_colours_and_ticks() -> None:
    frame = frame_with(b6=1, b7=100, b9=0x11, b10=nl.bcd(7_100_000))
    segments = nl.bar_segments(frame)
    assert segments == (nl.BAR_ON,) * 25 + (nl.BAR_YELLOW,) * 3 + (nl.BAR_RED,) * 4
    assert nl.bar_ticks(frame) == (30, 51, 75)
    assert nl.bar_ticks(frame_with(b6=1, b10=nl.bcd(145_000_000))) == (36, 75, 123)
    half = nl.bar_segments(frame_with(b6=1, b7=50, b9=0x11, b10=nl.bcd(7_100_000)))
    assert half == (nl.BAR_ON,) * 16 + (nl.BAR_OFF,) * 16
    capped = nl.bar_segments(frame_with(b6=1, b7=255, b10=nl.bcd(145_000_000)))
    assert capped == (nl.BAR_ON,) * 32


def test_other_multi_functions_are_a_plain_bar() -> None:
    frame = frame_with(b6=2, b7=100, b10=nl.bcd(7_100_000))
    assert nl.bar_segments(frame) == (nl.BAR_ON,) * 32
    assert nl.bar_ticks(frame) == ()
    assert nl.lit_segments(1, 100) == 0
    assert nl.lit_segments(2, 100) == 1  # 0.64 rounds up


# ------------------------------------------------------------------- spectrum fill (§7.7)


def test_level_matches_the_stock_painter_rule() -> None:
    assert [nl.level(v, 59) for v in (0, 3, 4, 255)] == [0, 0, 0, 58]
    assert nl.level(255, 40) == 39
    assert nl.level(128, 40) == 19
    assert nl.level(10, 40) == 0  # floor(400 / 255) - 1; rounding would give 1


def test_row_h_is_lit_from_its_own_sample_up() -> None:
    for height in (nl.SPECTRUM_ROWS, nl.SPECTRUM_ONLY_ROWS):
        for h in range(height):
            sample = ((h + 1) * 255 + height - 1) // height
            assert nl.level(sample, height) >= h
            assert sample == 0 or nl.level(sample - 1, height) < h or h == 0


@pytest.mark.parametrize(("ref", "k"), [(0, 0), (40, 48), (100, 240)])
def test_level_sprite(ref: int, k: int) -> None:
    palette = nl.palettes()["blue"]
    sprite = nl.level_sprite(40, ref, k, palette)
    key = tft_images.rgb565(tft_images.DEFAULT_KEY)
    rows = nl.row_colours(40, ref, k, palette)
    assert len(sprite) == 40
    for h in range(40):
        for lvl in range(40):
            assert sprite[h][lvl] == (rows[h] if h <= lvl else key)
    indices = [palette.index(c) if c != nl.FLOOR_565 else 0 for c in rows]
    assert indices == sorted(indices)  # monotonic from floor to top


def test_top_pixel_matches_the_waterfall_within_one_row() -> None:
    palette = nl.palettes()["blue"]
    rows = nl.row_colours(40, 0, 0, palette)
    for value in range(256):
        top = rows[nl.level(value, 40)]
        # a dark ramp start can repeat a word after RGB565 rounding: any index with that word
        indices = [0] if top == nl.FLOOR_565 else [i for i, c in enumerate(palette) if c == top]
        want = nl.waterfall.colour_index(4 * value)
        assert min(abs(i - want) for i in indices) <= 2, value


def test_below_the_window_is_the_stock_floor_colour() -> None:
    palette = nl.palettes()["blue"]
    rows = nl.row_colours(40, 200, 0, palette)
    assert rows[0] == nl.FLOOR_565 == 0x2104
    assert rows[-1] != nl.FLOOR_565


# ------------------------------------------------------------------- the patch set and pins


def test_every_generated_image_matches_its_pin() -> None:
    loaded = fonts.load(REPO_ROOT, ["saira-italic", "saira-medium", "saira-semicondensed-italic"])
    images = [i for i in PATCH_SET.images if i.generator is not None]
    assert [i.name for i in images] == [
        *(nl.vfo_a_glyph(c) for c in nl.VFO_A_CHARS), "nl-digits-b", "nl-text-9", "nl-text-11",
        "nl-tag", "nl-arc-s",
        "nl-arc-po", "nl-arc-alc", "nl-arc-swr", "nl-arc-comp", "nl-arc-id", "nl-arc-vdd",
        "nl-arc-po-inner",
    ]  # fmt: skip
    for image in images:
        assert build.derive(b"", image, loaded).sha256 == image.sha256, image.name


def test_art_is_packed_down_from_the_top_of_the_block() -> None:
    loaded = fonts.load(REPO_ROOT, ["saira-italic", "saira-medium", "saira-semicondensed-italic"])
    glyphs = {nl.vfo_a_glyph(c) for c in nl.VFO_A_CHARS}
    cursor = nl.GLYPHS_AT  # the VFO-A glyphs: packed up from the New layout's floor
    for image in (i for i in PATCH_SET.images if i.name in glyphs):
        assert image.address == cursor, image.name
        cursor += tft_images.block_size(build.derive(b"", image, loaded))
    assert cursor <= nl.DIGITS_AT
    cursor = BLOCK_END
    for image in (i for i in PATCH_SET.images if i.name not in glyphs):
        size = tft_images.block_size(build.derive(b"", image, loaded))
        cursor = (cursor - size) & ~3
        assert image.address == cursor, image.name
        assert image.slot is None
        assert image.retarget is None
    assert BLOCK_END - cursor < 40 * 1024  # the §7.4 budget for New-layout art is ~50 KB
    assert cursor > 0x0C0C0000  # the bottom of the freed block stays for S2/S3


def test_keyed_strips_use_the_default_key() -> None:
    for image in PATCH_SET.images:
        if isinstance(image.generator, tft_generated.GlyphStrip):
            assert image.encoding is tft_images.ImageType.KEYED_RLE
            assert image.key is None
            assert image.generator.background is None
            assert image.generator.foreground == nl.WHITE


# ------------------------------------------------------------------- scope sub-states (§7.13)


def test_power_on_sub_state_comes_from_menu_158_only() -> None:
    assert nl.power_on_scope(5) == nl.SPECTRUM_ONLY
    assert [nl.power_on_scope(v) for v in (1, 2, 3, 4)] == [nl.SPLIT] * 4


def test_a_scope_tap_toggles_in_receive_and_is_a_no_op_in_transmit() -> None:
    assert nl.after_scope_tap(nl.SPLIT, transmitting=False) == nl.SPECTRUM_ONLY
    assert nl.after_scope_tap(nl.SPECTRUM_ONLY, transmitting=False) == nl.SPLIT
    for scope in (nl.SPLIT, nl.SPECTRUM_ONLY):
        assert nl.after_scope_tap(scope, transmitting=True) == scope


def test_unknown_sub_state_is_refused() -> None:
    with pytest.raises(ValueError, match="sub-state"):
        nl.Screen(nl.RX, scope="full")


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_buffer_map_uses_only_the_verified_buffers(scope: str) -> None:
    buffers = {
        nl.BUFFER_A: nl.BUFFER_A + nl.BUFFER_A_ROWS * nl.ROW_BYTES,
        nl.BUFFER_C: nl.BUFFER_C + nl.BUFFER_C_ROWS * nl.ROW_BYTES,
    }
    assert buffers == {0x0C3146B8: 0x0C31CE34, 0x0C374888: 0x0C37D25A}  # §12.2-§12.3
    segments = nl.buffer_map(scope)
    for seg in segments:
        assert seg.start >= nl.BUFFER_A or seg.start >= nl.BUFFER_C
        assert seg.end <= buffers[seg.base], seg
    spans = sorted((s.start, s.end) for s in segments)
    assert all(a[1] <= b[0] for a, b in itertools.pairwise(spans))  # no overlap
    for what in ("spectrum", "waterfall"):
        parts = [s for s in segments if s.what == what]
        for a, b in itertools.pairwise(parts):
            assert b.screen_y == a.screen_y + a.rows  # one picture, top to bottom
    rows = {s.what: sum(t.rows for t in segments if t.what == s.what) for s in segments}
    if scope == nl.SPLIT:
        assert rows == {"spectrum": 40, "waterfall": 71}
        fall = [s for s in segments if s.what == "waterfall"]
        assert (fall[0].base, fall[0].first) == (nl.BUFFER_A, 0)  # the stock line is row 0
        spare = nl.BUFFER_A_ROWS + nl.BUFFER_C_ROWS - 111
    else:
        assert rows == {"spectrum": nl.SPECTRUM_ONLY_ROWS}
        assert all(s.start != nl.BUFFER_A for s in segments)  # the stock line painter's row
        spare = nl.BUFFER_A_ROWS - 1 + nl.BUFFER_C_ROWS - nl.SPECTRUM_ONLY_ROWS
    # The per-row colour tables (2 bytes per row, both heights) fit in the spare rows.
    assert spare * nl.ROW_BYTES >= 2 * (nl.SPECTRUM_ROWS + nl.SPECTRUM_ONLY_ROWS)
    assert spare == (6 if scope == nl.SPLIT else 3)


@pytest.mark.parametrize("height", [nl.SPECTRUM_ROWS, nl.SPECTRUM_ONLY_ROWS])
def test_the_row_table_painter_matches_the_sprite(height: int) -> None:
    palette = nl.palettes()["blue"]
    sprite = nl.level_sprite(height, 40, 8, palette)
    colours = nl.row_colours(height, 40, 8, palette)
    key = tft_images.rgb565(tft_images.DEFAULT_KEY)
    for lvl in range(height):
        for h in range(height):
            word = sprite[h][lvl]
            assert (colours[h] if h <= lvl else 0) == (0 if word == key else word)


def test_spectrum_only_fills_the_scope_and_drops_the_waterfall() -> None:
    canvas = rendered("rx-spectrum", 0)
    kinds = {nl.kind(r) for row in canvas.roles for r in row}
    assert "waterfall" not in kinds
    assert "divider" not in kinds
    assert canvas.ink["spectrum:full"][3] == nl.BOXES["scope-frame"][3] - 1
    split = rendered("rx", 0)
    assert split.ink["spectrum"][3] == nl.BOXES["spectrum"][3]


# ------------------------------------------------------------------- output


def test_png_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = nl.png(rendered("rx", 0))
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert data[16:24] == (320).to_bytes(4, "big") + (240).to_bytes(4, "big")
    assert nl.main(["tables"]) == 0
    out = capsys.readouterr().out
    assert "BLUE        #3C64FF" in out
    assert "0xf0   2  89 315 114" in out
    assert nl.rgb888(0xFFFF) == 0xFFFFFF
    assert nl.rgb888(0xF800) == 0xFF0000
    assert nl.is_red(0xF800)
    assert not nl.is_red(tft_images.rgb565(0xFF8C28))
    assert nl.main(["preview", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("*.png"))) == len(nl.SAMPLES) * len(nl.ACCENTS)


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_engine_data_keeps_the_engine_rules(scope: str) -> None:
    """The S3a rules (layout_state2.md §18): the painter, scroll and blits agree."""
    data = nl.engine_data(scope)
    assert 0 <= data.split < data.rows
    assert (data.split == 0) == (data.second == 0)
    rows, split, tail = data.scroll
    assert 0 <= split < rows or rows == split == 0  # W = 0: no scroll
    assert (split == 0) == (tail == 0)
    assert (split or rows) <= nl.SPLIT_HEAD_MAX
    assert not (split and rows == nl.STOCK_WATERFALL_ROWS)
    for blit in data.blits:
        assert blit.main.rows > 0
        assert blit.extra is None or blit.extra.screen_y == blit.main.screen_y + blit.main.rows


def test_engine_data_split() -> None:
    data = nl.engine_data(nl.SPLIT)
    c_row = nl.BUFFER_C + nl.SPECTRUM_ROWS * nl.ROW_BYTES
    assert (data.path, data.rows, data.buffer, data.split, data.second) == (
        nl.PATH_WATERFALL,
        nl.SPECTRUM_ROWS,
        nl.BUFFER_C,
        0,
        0,
    )
    assert data.scroll == (nl.WATERFALL_ROWS, nl.BUFFER_A_ROWS, c_row) == (71, 58, c_row)
    spectrum, fall = data.blits
    assert (spectrum.call, spectrum.main.start, spectrum.extra) == ("spectrum", nl.BUFFER_C, None)
    assert fall.call == "waterfall"
    assert (fall.main.start, fall.main.rows) == (nl.BUFFER_A, 58)
    assert fall.extra is not None
    assert (fall.extra.start, fall.extra.rows, fall.extra.screen_y) == (c_row, 13, 189)


def test_engine_data_spectrum_only() -> None:
    data = nl.engine_data(nl.SPECTRUM_ONLY)
    assert (data.path, data.rows, data.split) == (nl.PATH_SPECTRUM, 113, 57)
    assert (data.buffer, data.second) == (nl.BUFFER_A + nl.ROW_BYTES, nl.BUFFER_C)
    assert data.scroll == (nl.NO_SCROLL_ROWS, 0, 0)
    (only,) = data.blits
    assert only.call == "spectrum"
    assert only.extra is not None
    assert (only.main.rows, only.extra.rows, only.extra.screen_y) == (57, 56, 147)


def test_row_tables_sit_in_rows_no_state_uses() -> None:
    end = nl.BUFFER_C + nl.BUFFER_C_ROWS * nl.ROW_BYTES
    tables = [
        (nl.table_address(scope), nl.table_address(scope) + 2 * nl.engine_data(scope).rows)
        for scope in (nl.SPLIT, nl.SPECTRUM_ONLY)
    ]
    assert tables[0][0] >= tables[1][1]  # SPLIT's table follows SPECTRUM ONLY's
    for start, stop in tables:
        assert nl.TABLES_AT <= start < stop <= end
        for scope in (nl.SPLIT, nl.SPECTRUM_ONLY):
            for segment in nl.buffer_map(scope):
                assert stop <= segment.start or start >= segment.end


def test_the_marker_lines_cover_the_spectrum_only() -> None:
    assert nl.marker_rows(nl.SPLIT) == nl.SPECTRUM_ROWS == 40
    assert nl.marker_rows(nl.SPECTRUM_ONLY) == nl.SPECTRUM_ONLY_ROWS == 113
    assert nl.MARKER_Y == nl.BOXES["spectrum"][1] == nl.BOXES["spectrum-only"][1]
    for which in (nl.RX_MARKER, nl.TX_MARKER):
        for rows in (40, 113):
            pixels = nl.marker_pixels(which, rows)
            assert len(pixels) == rows
            assert pixels[-1] == nl.MARKERS[which].colour
            assert pixels[:6] == pixels[6:12]


def test_marker_x_is_the_stock_formula() -> None:
    assert nl.marker_x(14_000_000, 14_000_000, 100_000) == 9 + 150
    assert nl.marker_x(13_950_000, 14_000_000, 100_000) == 9
    assert nl.marker_x(14_010_000, 14_000_000, 100_000) == 189


def test_the_split_preview_keeps_its_markers_above_the_divider() -> None:
    canvas = nl.render(nl.SAMPLES["rx"])
    rows = {
        y
        for y in range(nl.SCREEN_H)
        for x in (99, 189)
        if canvas.roles[y][x] in {"marker:rx", "tx-marker"}
    }
    assert rows
    assert max(rows) == nl.MARKER_Y + 39 < nl.DIVIDER_Y
