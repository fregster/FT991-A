"""The host model of the scope layout records (``tools/display/layouts.py``).

It pins the 20-byte record format of ``analysis/tft/scope_layouts.md`` §7.1, the four state
records of §6 and their geometric invariants. State 1 must reproduce every stock immediate
that Patch C edits (checked against the real image when it is present), and state 2 must
reproduce M0OAI's published Patch C values (``analysis/tft/layout_state2.md``).
"""

import dataclasses
import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
BASE = 0x0C000000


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
STATE_1, STATE_2, STATE_3, STATE_4 = lm.STATES

#: Patch C (M0OAI, Waterfall-Envy "Lite", MIT), as published in tools/patch_lite.py: the
#: value each record-driven site takes. Third-party until matched by our derivation below.
PATCH_C = {
    **dict.fromkeys(
        (0x0C015D02, 0x0C015D88, 0x0C015D92, 0x0C015DF6, 0x0C015E14, 0x0C015E1E, 0x0C015E7E), 20
    ),
    0x0C015D2E: 19,
    **dict.fromkeys((0x0C015F46, 0x0C015F4E, 0x0C015F62, 0x0C015F82), 49),
    **dict.fromkeys(
        (0x0C015AFE, 0x0C015B44, 0x0C015B4E, 0x0C015BB2, 0x0C015BD0, 0x0C015BDA, 0x0C015C3A), 71
    ),
    0x0C015B2A: 70,
    0x0C015902: 73,
    0x0C015914: 129,
    0x0C01592A: 20,
    0x0C01593C: 130,
    0x0C015952: 50,
    0x0C015964: 151,
    0x0C01598C: 73,
    0x0C01599E: 129,
    0x0C0159B4: 71,
    0x0C0159C8: 130,
    0x0C01539E: 191,
    0x0C0153DA: 191,
    0x0C01551C: 132,
    0x0C01555E: 132,
    0x0C0155F0: 71,
    0x0C015600: 130,
    0x0C015636: 71,
    0x0C015646: 130,
    **dict.fromkeys((0x0C015742, 0x0C01577E, 0x0C0157C0, 0x0C015806), 121),
    0x0C00AD82: 30,
    0x0C00AC96: 118,
    0x0C014FD0: 30,
    0x0C0150DC: 30,
}
#: Patch C's meter row maps (rows dropped from the label column and from the scale area).
PATCH_C_LABEL_DROP = frozenset({0, 1, 2, 17, 20, 35, 36, 37})
PATCH_C_SCALE_DROP = frozenset({0, 11, 13, 17, 20, 26, 28, 37})
STOCK_METER_SITES = dict(
    zip(lm.OVERLAY_SITES + lm.BAR_CLEAR_SITES, (14, 36, 94, 14, 36, 110, 106, 112), strict=True)
)
PATCH_C_METER_SITES = dict(
    zip(lm.OVERLAY_SITES + lm.BAR_CLEAR_SITES, (13, 35, 91, 13, 35, 106, 103, 107), strict=True)
)


def test_record_is_20_bytes_one_per_field_then_a_pad() -> None:
    assert lm.FIELDS == (
        "meter_style",
        "meter_y",
        "meter_h",
        "box_y",
        "box_h",
        "rt_y",
        "frame_y",
        "frame_h",
        "spec_y",
        "spec_h",
        "wf_y",
        "wf_h",
        "full_y",
        "full_h",
        "label_y",
        "touch_y",
        "touch_h",
        "tx_layout",
        "digits_style",
    )
    assert lm.RECORD_SIZE == 20
    assert lm.RECORD_SIZE % 4 == 0
    assert len(lm.FIELDS) + 1 == lm.RECORD_SIZE


def test_the_four_records_encode_to_pinned_bytes() -> None:
    assert [lm.encode(s).hex() for s in lm.STATES] == [
        "005a26577381893d8a1da81d8a3bbb893c000000",
        "015a1e5776798149821497328247bf8148010000",
        "020000577658606a613395346168bf6069000000",
        "020000577658606a611d7f4a6168bf6069010000",
    ]
    table = lm.encode_table()
    assert len(table) == 4 * lm.RECORD_SIZE
    assert table[lm.RECORD_SIZE : 2 * lm.RECORD_SIZE] == lm.encode(STATE_2)


def test_encode_and_decode_round_trip() -> None:
    for state in lm.STATES:
        assert lm.decode(lm.encode(state)) == state


@pytest.mark.parametrize("value", [-1, 256])
def test_encode_refuses_values_outside_a_byte(value: int) -> None:
    with pytest.raises(ValueError, match=r"^frame_y = .* does not fit one byte$"):
        lm.encode(dataclasses.replace(STATE_1, frame_y=value))


@pytest.mark.parametrize("raw", [bytes(19), bytes(21), bytes(19) + b"\x01"])
def test_decode_refuses_a_wrong_length_or_pad(raw: bytes) -> None:
    with pytest.raises(ValueError, match=r"^a layout record is 20 bytes with a zero pad$"):
        lm.decode(raw)


@pytest.mark.parametrize("index", range(4))
def test_every_state_keeps_the_section_6_invariants(index: int) -> None:
    assert lm.violations(lm.STATES[index]) == []


@pytest.mark.parametrize("index", range(4))
def test_invariants_spelled_out(index: int) -> None:
    s = lm.STATES[index]
    assert s.frame_h == s.spec_h + s.wf_h + 3
    assert s.full_h == s.frame_h - 2
    assert s.spec_y == s.full_y == s.frame_y + 1
    assert s.wf_y == s.spec_y + s.spec_h + 1
    assert s.label_y == s.frame_y + s.frame_h - 11
    assert (s.touch_y, s.touch_h) == (s.frame_y, s.frame_h - 1)
    assert s.frame_y + s.frame_h <= 206
    assert s.box_y + s.box_h <= 206
    assert s.label_y + lm.LABEL_H <= s.frame_y + s.frame_h - 1
    assert s.meter_y + s.meter_h <= s.rt_y
    assert s.rt_y == s.frame_y - 8
    for value in dataclasses.astuple(s):
        assert 0 <= value <= 239


def test_transmit_shows_the_matching_meter_state() -> None:
    assert [s.tx_layout for s in lm.STATES] == [0, 1, 0, 1]  # state 3 -> 1, state 4 -> 2
    assert lm.STATES[STATE_3.tx_layout] == STATE_1
    assert lm.STATES[STATE_4.tx_layout] == STATE_2
    for state in lm.STATES:
        assert lm.STATES[state.tx_layout].meter_style != lm.HIDDEN


def test_states_1_and_2_are_stock_and_patch_c_split() -> None:
    assert (STATE_1.meter_h, STATE_1.spec_h, STATE_1.wf_h, STATE_1.full_h) == (38, 29, 29, 59)
    assert (STATE_2.meter_h, STATE_2.spec_h, STATE_2.wf_h, STATE_2.full_h) == (30, 20, 50, 71)
    assert (STATE_3.spec_h, STATE_3.wf_h) == (51, 52)  # 1 : 1, as stock
    assert (STATE_4.spec_h, STATE_4.wf_h) == (29, 74)  # compact proportions, 29 spectrum rows


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"wf_h": 30}, "WATER FALL mode: H != S + W + 3"),
        ({"full_h": 58}, "SPECTRUM mode: N != H - 2"),
        ({"spec_y": 139}, "spectrum y != frame y + 1"),
        ({"full_y": 139}, "spectrum y != frame y + 1"),
        ({"wf_y": 169}, "waterfall y != spectrum y + S + 1"),
        ({"label_y": 186}, "label y != frame y + H - 11"),
        ({"touch_y": 136}, "touch rectangle != frame"),
        ({"touch_h": 61}, "touch rectangle != frame"),
        ({"box_h": 120}, "reaches the soft keys at y 206"),
        ({"box_y": 86}, "overlaps the info row (y 59-86)"),
        ({"rt_y": 86}, "overlaps the info row (y 59-86)"),
        ({"box_y": 138}, "frame outside its background box"),
        ({"box_h": 110}, "frame outside its background box"),
        ({"rt_y": 131}, "R/T markers overlap the frame"),
        ({"meter_h": 40}, "meter does not fit between the box top and the R/T markers"),
        ({"meter_y": 86}, "meter does not fit between the box top and the R/T markers"),
        ({"tx_layout": 4}, "tx_layout is not a record index"),
        ({"digits_style": 1}, "digits_style other than 0 (stock) is reserved"),
        ({"meter_style": lm.HIDDEN}, "a hidden meter has y and h = 0"),
    ],
)
def test_each_rule_is_reported(change: dict[str, int], message: str) -> None:
    assert message in lm.violations(dataclasses.replace(STATE_1, **change))


def test_the_frame_reaching_the_soft_keys_is_reported() -> None:
    late = dataclasses.replace(
        STATE_1, frame_y=146, spec_y=147, wf_y=177, full_y=147, label_y=196, touch_y=146
    )
    assert "reaches the soft keys at y 206" in lm.violations(late)
    hidden = dataclasses.replace(STATE_3, meter_y=90)
    assert lm.violations(hidden) == ["a hidden meter has y and h = 0"]


def test_state_1_gives_every_stock_value() -> None:
    values = lm.site_values(STATE_1)
    assert len(values) == len(lm.GEOMETRY_SITES) == 46
    old = (
        [29] * 7
        + [28] * 5
        + [59] * 7
        + [58, 61, 137, 29, 138, 29, 168, 61, 137, 59, 138, 187, 187, 140, 140]
        + [59, 138, 59, 138, 129, 129, 129, 129, 38, 115, 38, 38]
    )
    stock = dict(zip(PATCH_C, old, strict=True))
    assert values == stock


def test_state_2_gives_patch_c_published_values() -> None:
    assert lm.site_values(STATE_2) == PATCH_C


def test_meter_row_maps_give_the_overlay_and_bar_sites() -> None:
    assert lm.meter_style_sites(frozenset(), frozenset()) == STOCK_METER_SITES
    compact = lm.meter_style_sites(PATCH_C_LABEL_DROP, PATCH_C_SCALE_DROP)
    assert compact == PATCH_C_METER_SITES
    assert lm.METER_ROWS - len(PATCH_C_LABEL_DROP) == STATE_2.meter_h


@pytest.mark.parametrize(
    ("label", "scale", "message"),
    [
        ({1}, set(), "must drop the same number of rows"),
        (set(range(4, 18)), set(range(14)), "the overlay from row 4 loses all its rows"),
        (set(range(20, 34)), set(range(14)), "the overlay from row 20 loses all its rows"),
        ({0, 1, 2, 3, 36, 37}, {16, 17, 18, 19, 20, 21}, "the bar zone loses all its rows"),
    ],
)
def test_meter_row_maps_are_refused_when_they_break_a_part(
    label: set[int], scale: set[int], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        lm.meter_style_sites(frozenset(label), frozenset(scale))


def test_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert lm.main([]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 5
    assert out[2].startswith("2      01 5a 1e 57 76 79 81 49")


@pytest.mark.firmware
def test_stock_image_holds_every_state_1_value(
    firmware_file: Callable[[str, str], bytes],
) -> None:
    image = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")

    def word(address: int) -> int:
        return int.from_bytes(image[address - BASE : address - BASE + 2], "big")

    values = lm.site_values(STATE_1) | STOCK_METER_SITES
    for address, kind, register, _, _, _ in lm.GEOMETRY_SITES:
        if kind == "mov":
            assert word(address) == 0xE000 | register << 8 | values[address], hex(address)
        else:
            assert word(address) == register << 8, hex(address)
            assert word(address + 2) == values[address], hex(address)
    registers = dict(
        zip(lm.OVERLAY_SITES + lm.BAR_CLEAR_SITES, (12, 12, 7, 12, 12, 7, 6, 12), strict=True)
    )
    for address, register in registers.items():
        assert word(address) == 0xE000 | register << 8 | values[address], hex(address)


def test_state_2_image_row_maps_follow_from_the_record() -> None:
    """Every row map in scope-layout-s2.toml is what the model derives from state 2."""
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package
    from ft991a.tft_images import RowMap  # noqa: PLC0415

    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    images = {i.name: i for i in PatchSet.from_bytes(path.read_bytes(), source=path.name).images}

    def rows(name: str) -> tuple[RowMap, ...]:
        return tuple(t for t in images[name].transforms if isinstance(t, RowMap))

    scale, label = lm.meter_rows(lm.COMPACT_LABEL_DROP, lm.COMPACT_SCALE_DROP)
    assert len(scale) == len(label) == STATE_2.meter_h
    meters = [n for n in images if n.startswith(("meter-bg-", "meter-bar-"))]
    assert len(meters) == 12
    for name in meters:
        (row_map,) = rows(name)
        assert list(row_map.rows) == scale
        ((start, end, band),) = ((b.start, b.end, b.rows) for b in row_map.bands)
        assert (start, end, list(band)) == (0, lm.LABEL_COLUMNS, label)
    frames = [n for n in images if n.startswith("frame-8")]
    assert len(frames) == 8
    for name in frames:
        assert list(rows(name)[0].rows) == lm.waterfall_frame_rows(STATE_2)
    assert list(rows("frame-159-73")[0].rows) == lm.spectrum_frame_rows(STATE_2)
    for name in ("centre-line-152-71", "centre-line-167-71"):
        assert list(rows(name)[0].rows) == lm.centre_line_rows(STATE_2)
    assert len(rows("box-124-118")[0].rows) == STATE_2.box_h
    assert len(rows("box-145-36")[0].rows) == lm.BOX_145_ROWS
