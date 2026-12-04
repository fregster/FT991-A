"""The host model of the scope layout records (``tools/display/layouts.py``).

It pins the 20-byte record format of ``analysis/tft/scope_layouts.md`` §7.1, the five state
records of §6 and §14 and their geometric invariants. State 1 must reproduce every stock immediate
that Patch C edits (checked against the real image when it is present), and state 2 must
reproduce M0OAI's published Patch C values (``analysis/tft/layout_state2.md``).
"""

import dataclasses
import importlib.util
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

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
STATE_1, STATE_2, STATE_3, STATE_4, STATE_5 = lm.STATES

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
#: Our state 2 departs from Patch C in SPECTRUM mode only (option (b), layout_state2.md
#: §13.1): the stock 59-row buffer, painter and centre lines, bottom-aligned at y 142.
SPECTRUM_MODE_SITES = {
    **dict.fromkeys(
        (0x0C015AFE, 0x0C015B44, 0x0C015B4E, 0x0C015BB2, 0x0C015BD0, 0x0C015BDA, 0x0C015C3A), 59
    ),
    0x0C015B2A: 58,
    0x0C0159B4: 59,
    0x0C0159C8: 142,
    0x0C0155F0: 59,
    0x0C015600: 142,
    0x0C015636: 59,
    0x0C015646: 142,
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


def test_the_five_records_encode_to_pinned_bytes() -> None:
    assert [lm.encode(s).hex() for s in lm.STATES] == [
        "005a26577381893d8a1da81d8a3bbb893c000000",
        "015a1e5776798149821497328e3bbf8148010000",
        "020000577658606a613395346168bf6069000000",
        "020000577658606a611d7f4a6168bf6069010000",
        "020000577658606a613395346168bf6069000000",
    ]
    assert STATE_5 == STATE_3  # 5-full: state 3's record, its path forced to SPECTRUM
    table = lm.encode_table()
    assert len(table) == 5 * lm.RECORD_SIZE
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


@pytest.mark.parametrize("index", range(5))
def test_every_state_keeps_the_section_6_invariants(index: int) -> None:
    assert lm.violations(lm.STATES[index]) == []


@pytest.mark.parametrize("index", range(5))
def test_invariants_spelled_out(index: int) -> None:
    s = lm.STATES[index]
    assert s.frame_h == s.spec_h + s.wf_h + 3
    assert s.full_h <= s.frame_h - 2
    assert s.full_y + s.full_h == s.frame_y + s.frame_h - 1
    assert s.spec_y == s.frame_y + 1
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
    assert [s.tx_layout for s in lm.STATES] == [0, 1, 0, 1, 0]  # 3 -> 1, 4 -> 2, 5 -> 1
    assert lm.STATES[STATE_3.tx_layout] == STATE_1
    assert lm.STATES[STATE_4.tx_layout] == STATE_2
    for state in lm.STATES:
        assert lm.STATES[state.tx_layout].meter_style != lm.HIDDEN


def test_states_1_and_2_are_stock_and_patch_c_split() -> None:
    assert (STATE_1.meter_h, STATE_1.spec_h, STATE_1.wf_h, STATE_1.full_h) == (38, 29, 29, 59)
    assert (STATE_2.meter_h, STATE_2.spec_h, STATE_2.wf_h, STATE_2.full_h) == (30, 20, 50, 59)
    assert (STATE_3.spec_h, STATE_3.wf_h) == (51, 52)  # 1 : 1, as stock
    assert (STATE_4.spec_h, STATE_4.wf_h) == (29, 74)  # compact proportions, 29 spectrum rows


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"wf_h": 30}, "WATER FALL mode: H != S + W + 3"),
        ({"full_h": 60, "full_y": 137}, "SPECTRUM mode: N > H - 2"),
        ({"full_h": 58}, "SPECTRUM mode: y + N != frame y + H - 1"),
        ({"spec_y": 139}, "spectrum y != frame y + 1"),
        ({"full_y": 139}, "SPECTRUM mode: y + N != frame y + H - 1"),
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
        ({"tx_layout": 5}, "tx_layout is not a record index"),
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


def test_state_2_gives_patch_c_published_values_outside_spectrum_mode() -> None:
    assert lm.site_values(STATE_2) == PATCH_C | SPECTRUM_MODE_SITES
    stock = lm.site_values(STATE_1)
    assert all(stock[a] == v for a, v in SPECTRUM_MODE_SITES.items() if v != 142)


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
    assert len(out) == 6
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
    frames = [n for n in images if n.startswith("frame-8") and n.endswith("-73")]
    assert len(frames) == 8
    for name in frames:
        assert list(rows(name)[0].rows) == lm.waterfall_frame_rows(STATE_2)
    assert list(rows("frame-159-73")[0].rows) == lm.spectrum_frame_rows(STATE_2)
    assert not [n for n in images if n.endswith("-71")]  # state 2: stock lines, §13.1
    assert len(rows("box-124-118")[0].rows) == STATE_2.box_h == STATE_3.box_h
    assert len(rows("box-145-36")[0].rows) == lm.BOX_145_ROWS
    # S3b: states 3 and 4's frames, and the SPECTRUM frame and centre lines of states 3-5
    for state, layout in ((3, STATE_3), (4, STATE_4)):
        for source in range(825, 833):
            got = list(rows(f"frame-{source}-106-s{state}")[0].rows)
            assert got == lm.waterfall_frame_rows(layout)
    assert list(rows("frame-159-106")[0].rows) == lm.spectrum_frame_rows(STATE_3)
    assert STATE_3.frame_h == STATE_4.frame_h == STATE_5.frame_h == 106
    line = [r % 6 for r in range(STATE_3.full_h - 1)] + [58]  # dashes, then the solid end
    for source in (152, 167):
        assert list(rows(f"centre-line-{source}-104")[0].rows) == line


# --------------------------------------------------------------------------- blit hook (b1)

PAINTER_SITES = {a for a, *_ in lm.GEOMETRY_SITES if a >= 0x0C015A12}


def test_hook_calls_cover_every_blit_site_once() -> None:
    sites = [s for _, params in lm.BLIT_CALLS for s in params.values()]
    assert len(sites) == len(set(sites)) == 32
    geometry = {a for a, *_ in lm.GEOMETRY_SITES} - PAINTER_SITES
    assert set(sites) == geometry | set(lm.OVERLAY_SITES)
    assert len(PAINTER_SITES) == 20
    returns = [ret for ret, _ in lm.BLIT_CALLS]
    assert len(set(returns)) == len(returns) == 21
    assert all(set(params) <= set(lm.PARAMS) for _, params in lm.BLIT_CALLS)


def test_hook_table_layout() -> None:
    table = lm.hook_table(lm.ENGINE_STATES)
    entry = lm.hook_entry_size(lm.ENGINE_STATES)
    assert entry == 88
    assert len(table) == 21 * entry + 4 == lm.HOOK_TABLE_SIZE
    assert table[-4:] == bytes(4)
    for k, (ret, params) in enumerate(lm.BLIT_CALLS):
        raw = table[k * entry : (k + 1) * entry]
        assert int.from_bytes(raw[:4], "big") == ret
        for state in range(5):
            fields = raw[4 + 12 * state : 16 + 12 * state]
            got = [int.from_bytes(fields[2 * i : 2 * i + 2], "big") for i in range(4)]
            *want, word = lm.call_entry(ret, params, state)
            assert got == want
            assert int.from_bytes(fields[8:], "big") == word
    one = lm.hook_table(1)
    assert one[:4] == table[:4]
    assert int.from_bytes(one[4:6], "big") == lm.STATES[0].frame_y
    assert int.from_bytes(one[8:10], "big") == lm.STATES[0].frame_h


def entries(state: int) -> dict[int, tuple[int, ...]]:
    return {ret: lm.call_entry(ret, params, state) for ret, params in lm.BLIT_CALLS}


def test_call_entries_of_states_1_and_2_are_c2s() -> None:
    """State 1 swaps no cell; its buffer words are the descriptors' stock buffers, its y, w
    and h the stock values. State 2 maps every image call and puts both spectra in C."""
    one, two = entries(0), entries(1)
    stock = lm.all_site_values(STATE_1)
    for ret, params in lm.BLIT_CALLS:
        assert one[ret][:3] == tuple(stock[params[p]] if p in params else lm.KEEP for p in "ywh")
    assert {ret for ret, e in one.items() if e[3]} == set(lm.BUFFER_CALLS)
    assert {one[r][4] for r in lm.BUFFER_CALLS} == {lm.BUFFER_A, lm.BUFFER_B, lm.BUFFER_C}
    assert {r for r, e in two.items() if e[3] == lm.KIND_CELLS} == lm.IMAGE_CALLS
    assert {r: e[4] for r, e in two.items() if e[3] == lm.KIND_BUFFER} == {
        0x0C01594C: lm.BUFFER_C,
        0x0C015974: lm.BUFFER_A,
        0x0C0159D8: lm.BUFFER_C,
    }
    assert all(e[4] == lm.CELL_MAP for e in two.values() if e[3] == lm.KIND_CELLS)
    assert lm.IMAGE_CALLS | set(lm.BUFFER_CALLS) <= {ret for ret, _ in lm.BLIT_CALLS}
    assert lm.BUFFER_B == lm.BUFFER_A + 29 * lm.ROW_BYTES


@pytest.mark.parametrize("state", [2, 3, 4])
def test_full_screen_states_skip_the_meter_and_split_the_buffers(state: int) -> None:
    """States 3-5 (§15): the meter's blits are skipped; frames, box and centre lines come
    from the state's cell map; the SPECTRUM path is two parts, the main blit C rows 0-58 at
    y 142 after an extra blit of A + B rows 1-45 at y 97; state 4's waterfall is A + B (58
    rows at y 127) and an extra blit of its 16-row tail."""
    got = entries(state)
    layout = lm.STATES[state]
    assert {r for r, e in got.items() if e[3] == lm.KIND_SKIP} == lm.METER_CALLS
    assert all(got[r][:3] == (lm.KEEP,) * 3 for r in lm.METER_CALLS)
    cells = {r for r, e in got.items() if e[3] == lm.KIND_CELLS}
    assert cells == lm.IMAGE_CALLS - lm.METER_CALLS
    assert {got[r][4] for r in cells} == {lm.CELL_MAPS[state]}
    assert got[0x0C0159D8] == (142, lm.KEEP, 59, lm.KIND_EXTRA, lm.EXTRA_SPECTRUM)
    assert got[0x0C01594C] == (97, lm.KEEP, layout.spec_h, lm.KIND_BUFFER, lm.BUFFER_C)
    if state == 3:
        assert got[0x0C015974] == (127, lm.KEEP, 58, lm.KIND_EXTRA, lm.EXTRA_WATERFALL)
    else:
        assert got[0x0C015974] == (149, lm.KEEP, 52, lm.KIND_BUFFER, lm.BUFFER_A)
    assert got[0x0C015924][:2] == got[0x0C0159AE][:2] == (96, lm.KEEP)
    assert got[0x0C015924][2] == got[0x0C0159AE][2] == 106
    assert got[0x0C015750][0] == 88  # R/T markers
    assert got[0x0C0153B2][0] == 191  # span labels
    assert got[0x0C00ACB2][2] == 118  # box 124


def test_extra_records_are_the_split_parts() -> None:
    """The SPECTRUM top part (through the idle waterfall cell) and state 4's waterfall tail
    (through the idle SPECTRUM cell), each with its y, h and buffer (§15)."""
    raw = lm.extra_records()
    top = lm.extra_record(lm.BUFFER_C, 0x0C37D2A8, 97, 45, lm.BUFFER_A + lm.ROW_BYTES)
    tail = lm.extra_record(lm.BUFFER_A, 0x0C37D2A4, 185, 16, lm.BUFFER_C + 29 * lm.ROW_BYTES)
    assert raw == top + tail
    assert STATE_3.full_h == 45 + 59  # A + B rows 1-45, then C rows 0-58
    assert STATE_4.wf_h == 58 + 16  # A + B rows 0-57, then C rows 29-44
    assert STATE_4.spec_h + 16 <= 59  # the spectrum (C rows 0-28) and the tail share C
    assert 1 + 45 <= 58  # the top part stays clear of A row 0 and inside A + B


def test_state_map_sends_transmit_to_the_meter_states() -> None:
    new = bytes([5, 5, 5, 5, 6, 5, 5, 5])  # NEW: byte 4 SPECTRUM ONLY, any other SPLIT
    classic = bytes([0, 1, 2, 3, 4, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0])
    assert lm.state_map(lm.STATES) == classic + new + new
    two = bytes([0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0])
    assert lm.state_map(lm.STATES[:2]) == two + new + new


def test_state_2_buffers_fit_the_stock_buffers() -> None:
    """§15: state 2's waterfall fits A + B (58 rows) and either spectrum fits C (59 rows)."""
    assert STATE_2.wf_h <= 58
    assert max(STATE_2.spec_h, STATE_2.full_h) <= 59


def test_cell_map_layout() -> None:
    raw = lm.cell_map({825: 0x0C0A7F8C, 124: 0x0C0A6FB4})
    assert raw == bytes.fromhex("0c0f36e80c0a6fb40c0f41dc0c0a7f8c00000000")
    assert lm.cell_pairs({124: 1}) + bytes(4) == lm.cell_map({124: 1})
    assert len(lm.cell_map(lm.DERIVED_CELLS)) == lm.CELL_MAP_SIZE == 24 * 8 + 4


def test_derived_cells_are_the_s2_images() -> None:
    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    with path.open("rb") as handle:
        images = tomllib.load(handle)["image"]
    later = ("-106-s3", "-106-s4", "-106", "-104", "-40", "-113")  # S3b and PR 3b
    s2 = [i for i in images if not i["name"].endswith(later)]
    drawn = {i["source"]: i["address"] for i in s2 if not i["name"].startswith(("wf-", "box-145"))}
    assert drawn == lm.DERIVED_CELLS
    sprites = [i["address"] for i in images if i["name"].startswith("wf-sprite-")]
    assert sprites == list(lm.WF_SPRITE_CELLS)
    by_name = {i["name"]: i["address"] for i in images}
    for state, frames in ((3, lm.S3_FRAMES), (4, lm.S4_FRAMES)):
        assert {s: by_name[f"frame-{s}-106-s{state}"] for s in frames} == frames
    assert {
        124: by_name["box-124-118"],
        159: by_name["frame-159-106"],
        152: by_name["centre-line-152-104"],
        167: by_name["centre-line-167-104"],
    } == lm.FULL_CELLS
    for state, cells in lm.NEW_CENTRE_CELLS.items():
        h = lm.NEW_CENTRE_HEIGHTS[state]
        assert {n: by_name[f"centre-line-{n}-{h}"] for n in lm.CENTRE_IMAGES} == cells
        for n in lm.CENTRE_IMAGES:
            (item,) = [i for i in images if i["name"] == f"centre-line-{n}-{h}"]
            assert item["source"] == n
            assert item["transforms"] == [{"op": "row-map", "rows": list(lm.centre_line_rows(h))}]
    s3b = [i for i in images if i not in s2]
    assert min(i["address"] for i in s3b) >= lm.SCROLL + 0x200  # after the engine's code


def test_tail_layout() -> None:
    assert lm.HOOK_TABLE + len(lm.engine_tail()) == lm.COLUMN_MAP
    tail = lm.engine_tail() + lm.byte_tables()
    assert lm.HOOK_TABLE + len(tail) == lm.TAIL_END
    assert lm.TOUCH_AREAS + len(lm.touch_areas()) <= lm.ENGINE_DATA_END  # Classic's reserve
    tables: list[int] = [lm.HOOK_TABLE, lm.STATE_MAP, lm.CELL_MAP, lm.CELL_MAP_3, lm.CELL_MAP_4]
    tables += [lm.CELL_MAP_5, lm.BLOCKS_C2, lm.EXTRA_SPECTRUM, lm.SCROLL_ROWS, lm.RECT_TABLE]
    tables += [lm.NEW_EXTRA_SPLIT, lm.NEW_EXTRA_ONLY, lm.NEW_CELL_MAP_SPLIT, lm.NEW_CELL_MAP_ONLY]
    tables += [lm.COLUMN_MAP, lm.WF3_COLUMNS, lm.WF3_ROWS, lm.FULL_COLUMNS, lm.FULL_ROWS]
    assert all(a % 4 == 0 for a in tables)

    def at(address: int, size: int) -> bytes:
        start = address - lm.HOOK_TABLE
        return bytes(tail[start : start + size])

    assert at(lm.HOOK_TABLE, lm.HOOK_TABLE_SIZE) == lm.hook_table(lm.ENGINE_STATES)
    assert at(lm.STATE_MAP, 32) == lm.state_map(lm.STATES)
    assert at(lm.CELL_MAP, lm.CELL_MAP_SIZE) == lm.cell_map(lm.DERIVED_CELLS)
    assert at(lm.CELL_MAP_3, 8 * 12 + 4) == lm.cell_map(lm.S3_FRAMES | lm.FULL_CELLS)[:0] + (
        lm.cell_pairs(lm.S3_FRAMES) + lm.cell_map(lm.FULL_CELLS)
    )
    assert at(lm.CELL_MAP_5, 8 * 4 + 4) == lm.cell_map(lm.FULL_CELLS)
    assert at(lm.CELL_MAP_4, 8 * 12 + 4) == lm.cell_pairs(lm.S4_FRAMES) + lm.cell_map(lm.FULL_CELLS)
    blocks = at(lm.BLOCKS_C2, 2 * lm.BLOCKS_SIZE)
    assert blocks == b"".join(lm.params_table(p, lm.ENGINE_STATES) for p in lm.PAINTERS)
    assert at(lm.EXTRA_SPECTRUM, 32) == lm.extra_records()
    assert at(lm.NEW_EXTRA_SPLIT, 32) == lm.new_extra_records()
    for state, cells in lm.NEW_CENTRE_CELLS.items():
        assert at(lm.NEW_CELL_MAPS[state], 20) == lm.cell_map(cells)
    assert at(lm.COLUMN_MAP, 20) == lm.column_map(20, 29)
    assert at(lm.WF3_COLUMNS, 51) == lm.column_map(51, 29)
    assert at(lm.WF3_ROWS, 51) == bytes(lm.sprite_rows(29, 51))
    assert at(lm.FULL_COLUMNS, 104) == lm.column_map(104, 59)
    assert at(lm.FULL_ROWS, 104) == bytes(lm.sprite_rows(59, 104))
    # the New indices: SPLIT 71 rows split at 58, the tail in C after 40 rows; SPECTRUM ONLY
    # never scrolls
    new = "0047" + "3a00" + f"{lm.BUFFER_C + 40 * 598:08x}" + "0000000000000000"
    assert at(lm.SCROLL_ROWS, 56) == bytes.fromhex(
        "001d00000000000000320000000000000034000100000000004a3a010c378c460000000000000000" + new
    )
    # bar-zone rows per state (both edges inclusive): stock 106-112, compact 103-107, and
    # hidden meters row 205 alone
    assert at(lm.RECT_TABLE, 28) == bytes.fromhex(
        "006a00700067006b" + "00cd00cd" * 3 + "006a0070" * 2
    )


def test_all_site_values_needs_meter_row_maps() -> None:
    assert lm.all_site_values(STATE_1)[0x0C014EF8] == 14
    assert lm.all_site_values(STATE_2)[0x0C014EFC] == 35
    with pytest.raises(ValueError, match="meter style 2 has no row maps"):
        lm.all_site_values(STATE_3)
    assert lm.site_values(STATE_3)[0x0C00AC96] == 118


def test_hook_asm_names_its_table_and_state_count() -> None:
    text = lm.hook_asm(lm.HOOK_TABLE, 5)
    assert "\tadd #64,r1" in text
    assert "\tadd #-60,r1" in text
    assert "\tmov #8,r3" in text
    assert "\tadd #-32,r3" in text
    assert f"91:\t.long 0x{lm.HOOK_TABLE:08X}" in text
    assert "93:\t.long 0x0C37D30C" in text
    assert "94:\t.long 0x0C025A00" in text
    literals = "86:\t.long 0x0C001B80\n87:\t.long 0x0C31CF79\n"
    assert text.endswith(f"{literals}88:\t.long 0x{lm.STATE_MAP:08X}\n89:\t.long 0x0C31CFC9\n")
    rect = lm.rect_asm(lm.RECT_TABLE)
    assert "91:\t.long 0x0C01514C" in rect
    assert "94:\t.long 0x0C03740C" in rect
    assert f"95:\t.long 0x{lm.RECT_TABLE:08X}" in rect
    assert rect.endswith(f"{literals}88:\t.long 0x{lm.STATE_MAP:08X}\n89:\t.long 0x0C31CFC9\n")


def test_index_asm_reads_the_map_by_state_byte_and_tx_bit() -> None:
    lines = lm.index_asm("r2", "r3", "81")
    assert lines[:3] == ("\tmov.l 86f,r2", "\tmov.b @r2,r2", "\textu.b r2,r2")
    assert lines.count("\tshlr r3") == 2  # bit 1 of frame byte 2 into T
    assert lines[-1] == "\tmov.b @r2,r2"
    assert lm.TX_BYTE == 0x0C31CF78 + 1


def code(*halfwords: int) -> bytes:
    """A synthetic image: ``halfwords`` at the load address."""
    return b"".join(h.to_bytes(2, "big") for h in halfwords) + bytes(64)


def test_trace_call_follows_moves_and_pushes() -> None:
    image = code(
        0xE13D,  # mov #61,r1 (site)
        0x2F16,  # mov.l r1,@-r15 -> h
        0x0D00,  # movi20 #316,r13 (not a site)
        0x013C,
        0x2FD6,  # mov.l r13,@-r15 -> w
        0x026A,  # sts fpscr,r2
        0x2219,  # and r1,r2
        0x426A,  # lds r2,fpscr
        0x0900,  # movi20 #137,r9 (site)
        0x0089,
        0x6893,  # mov r9,r8
        0x678F,  # exts.w r8,r7 -> y
        0xD401,  # mov.l @(4,PC),r4
        0x6442,  # mov.l @r4,r4
        0x434B,  # jsr/n @r3
    )
    assert lm.trace_call(image, BASE, [BASE, BASE + 16]) == (
        BASE + 30,
        {"h": BASE, "y": BASE + 16},
    )
    # the site's register is overwritten before the call: nothing lands
    clobbered = code(0xE75A, 0xD701, 0x434B)
    assert lm.trace_call(clobbered, BASE, [BASE]) == (BASE + 6, {})


def test_trace_call_stops_on_unknown_code() -> None:
    with pytest.raises(ValueError, match="0x7F0C at 0x0C000002 is outside the model"):
        lm.trace_call(code(0xE75A, 0x7F0C), BASE, [BASE])
    with pytest.raises(ValueError, match="no call within 64 bytes of 0x0C000000"):
        lm.trace_call(code(*[0x426A] * 40), BASE, [BASE])


@pytest.mark.firmware
def test_hook_calls_and_literals_on_firmware(
    firmware_file: Callable[[str, str], bytes],
) -> None:
    """State 1 through the hook is stock: each site lands where the table writes it."""
    image = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")

    def half(address: int) -> int:
        return int.from_bytes(image[address - BASE : address - BASE + 2], "big")

    for ret, params in lm.BLIT_CALLS:
        start = min(params.values())
        assert lm.trace_call(image, start, list(params.values())) == (ret, params)
        load = half(ret - 4)  # the mov.l before jsr/n loads a hooked word
        assert load >> 12 == 0xD
        assert ((ret - 4) & ~3) + 4 + 4 * (load & 0xFF) in lm.HOOK_LITERALS
    for word in lm.HOOK_LITERALS:
        assert int.from_bytes(image[word - BASE : word - BASE + 4], "big") == lm.BLIT
        loads = [
            a
            for a in range(BASE, 0x0C070000, 2)
            if half(a) >> 12 == 0xD and (a & ~3) + 4 + 4 * (half(a) & 0xFF) == word
        ]
        assert loads
        for a in loads:
            register = (half(a) >> 8) & 15
            assert half(a + 2) == 0x400B | register << 8 | 0x40, hex(a)


def tabbed(text: str) -> str:
    """``text`` as the assembler snippet stores it: every line starts with a tab."""
    lines = text.splitlines()
    return "".join(f"{x if x.startswith(chr(9)) else chr(9) + x}\n" for x in lines)


def s2_raw() -> dict[str, Any]:
    with (REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml").open("rb") as handle:
        return tomllib.load(handle)


def test_engine_patches_match_the_model() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    patch_set = PatchSet.from_bytes(path.read_bytes())
    entries = {e.address: e for e in patch_set.entries}
    hook = entries[lm.HOOK]
    assert lm.HOOK + len(hook.replacement) <= lm.HOOK + 0x150  # its pad region
    assert hook.replacement[-28:] == (
        lm.HOOK_TABLE.to_bytes(4, "big")
        + bytes.fromhex("0c37d30c0c025a000c001b800c31cf79")
        + lm.STATE_MAP.to_bytes(4, "big")
        + lm.SCOPE_RECORD.to_bytes(4, "big")
    )
    for word in lm.HOOK_LITERALS:
        assert entries[word].expected == lm.BLIT.to_bytes(4, "big")
        assert entries[word].replacement == lm.HOOK.to_bytes(4, "big")
    rect = entries[lm.RECT_LITERAL]
    assert (rect.expected, rect.replacement) == (
        lm.RECT.to_bytes(4, "big"),
        lm.RECT_HOOK.to_bytes(4, "big"),
    )
    raw = s2_raw()
    (asm,) = [p["replacement"]["asm"] for p in raw["patch"] if p["address"] == lm.HOOK]
    assert asm == tabbed(lm.hook_asm(lm.HOOK_TABLE, lm.ENGINE_STATES))
    sections = {s["address"]: s["data"] for s in raw["section"]}
    assert set(sections) == {
        lm.RECT_HOOK,
        lm.HOOK_TABLE,
        lm.COLUMN_MAP,
        lm.PAINT,
        lm.SCROLL,
        lm.TOUCH,
        lm.TOUCH_AREAS,
        lm.TILES,
        lm.TILE_TABLE,
        lm.START,
        lm.TAP,
        lm.NEW_CODE,
        lm.FRAME_SAVE,
    }
    assert sections[lm.NEW_CODE]["asm"] == tabbed(lm.new_code())
    assert sections[lm.FRAME_SAVE]["asm"] == "\t.space 684\n"
    assert sections[lm.TAP]["asm"] == tabbed(lm.tap_asm())
    cell = entries[lm.TAP_CELL]
    assert (cell.expected, cell.replacement) == (bytes(4), lm.TAP.to_bytes(4, "big"))
    assert sections[lm.START]["asm"] == tabbed(lm.start_asm())
    for load, memcpy_load, pool, op_load, op_memcpy in lm.START_SITES:
        assert entries[load].expected == op_load.to_bytes(2, "big")
        assert entries[load].replacement == (op_load & 0xF0FF | 0x0300).to_bytes(2, "big")
        assert entries[memcpy_load].expected == op_memcpy.to_bytes(2, "big")
        assert entries[memcpy_load].replacement == bytes.fromhex("0009")
        assert entries[pool].expected == lm.SCOPE_RECORD.to_bytes(4, "big")
        assert entries[pool].replacement == lm.START.to_bytes(4, "big")
    assert sections[lm.TOUCH]["asm"] == tabbed(lm.touch_asm(lm.TOUCH_AREAS))
    (hit,) = [p["replacement"]["asm"] for p in raw["patch"] if p["address"] == lm.HIT_HOOK]
    assert hit == tabbed(lm.hit_hook_asm())
    assert sections[lm.RECT_HOOK]["asm"] == tabbed(lm.rect_asm(lm.RECT_TABLE))
    data = {s.address: s.data for s in patch_set.sections}
    assert len(data[lm.RECT_HOOK]) <= lm.HOOK_TABLE - lm.RECT_HOOK
    assert data[lm.HOOK_TABLE] == lm.engine_tail()
    assert data[lm.COLUMN_MAP] == lm.byte_tables()
    kinds = {s.address: s.kind for s in patch_set.sections}
    assert {a for a, k in kinds.items() if k == "bytes"} == {lm.COLUMN_MAP, lm.TILE_TABLE}
    assert sections[lm.TILES]["asm"] == tabbed(lm.tiles_asm())
    assert data[lm.TILE_TABLE] == lm.tile_entries()
    assert lm.TAP + len(data[lm.TAP]) <= lm.TILES
    assert lm.TILES + len(data[lm.TILES]) <= lm.TILE_TABLE
    assert lm.TILE_TABLE + len(data[lm.TILE_TABLE]) <= lm.TOUCH
    assert data[lm.TOUCH_AREAS] == lm.touch_areas()
    assert lm.ENGINE_DATA <= lm.HOOK_TABLE
    assert lm.TOUCH_AREAS + len(data[lm.TOUCH_AREAS]) <= lm.ENGINE_DATA_END
    assert lm.RECT_HOOK + len(data[lm.RECT_HOOK]) <= lm.TAP
    assert lm.TAP + len(data[lm.TAP]) <= lm.TOUCH
    assert lm.TOUCH + len(data[lm.TOUCH]) <= lm.START
    assert lm.START + len(data[lm.START]) <= lm.PAINT


def test_hook_never_moves_the_stack() -> None:
    """Outside kind 3, the hook only rewrites @r15 and @(4,r15); it never pushes, pops or
    adjusts r15. Kind 3's extra blit pushes nine words and pops all nine before the jump."""
    extra = {line.split("\t")[-1] for line in lm.extra_asm()}
    for text in (lm.hook_asm(lm.HOOK_TABLE, 5), lm.rect_asm(lm.RECT_TABLE)):
        lines = [line.split("\t")[-1] for line in text.splitlines()]
        lines = [line for line in lines if line not in extra]
        stores = [line for line in lines if "r15" in line and not line.startswith("mov.l @(4")]
        assert stores in (["mov.l r2,@r15", "mov.l r2,@(4,r15)"], ["mov.l r2,@r15"])
        assert not any(line.endswith((",r15", "@-r15", "@r15+")) for line in lines)
    body = [line.split("\t")[-1] for line in lm.extra_asm()]
    pushes = sum(line.endswith("@-r15") for line in body)
    pops = sum(line.endswith("@r15+,pr") or "@r15+," in line for line in body)
    assert (pushes, pops, body.count("add #12,r15")) == (9, 6, 1)
    assert body.index("jsr/n @r3") < body.index("add #12,r15") < body.index("lds.l @r15+,pr")


def test_stack_writes_only_hit_slots_the_caller_pushed() -> None:
    """A w or h value is in the table only where the call pushed that slot itself.

    ``trace_call`` reports w and h only from the call's own last two pushes, with no other
    change to r15 before ``jsr/n`` (any other r15 instruction stops the model), so @r15 and
    @(4,r15) at the hook are exactly those two argument words.
    """
    table = lm.hook_table(5)
    entry = lm.hook_entry_size(5)
    for k, (ret, params) in enumerate(lm.BLIT_CALLS):
        for state in range(5):
            if lm.call_entry(ret, params, state)[3] == lm.KIND_SKIP:
                continue  # never reaches the blit
            base = k * entry + 4 + 12 * state
            w, h = (int.from_bytes(table[base + i : base + i + 2], "big") for i in (2, 4))
            assert (w != lm.KEEP) == ("w" in params)
            assert (h != lm.KEEP) == ("h" in params)


@pytest.mark.firmware
def test_only_the_seven_words_reach_the_hook_and_return_addresses_are_exact(
    firmware_file: Callable[[str, str], bytes],
) -> None:
    """Built with S1 and tft-waterfall: nothing else points at the hook or branches into it.

    Every way in is a ``jsr/n`` after a load from one of the seven words, so PR is that
    call's address + 2. The one other load of such a word, 5-lite's stub at 0x0C015850,
    subtracts 128 before its ``jsr/n``, so it calls the path routine, never the hook. The
    table matches PR exactly (``cmp/eq``) against 21 of those 31 addresses; the other 10 are
    distinct from all 21, so they pass through.
    """
    from ft991a.build import apply_patch_sets  # noqa: PLC0415
    from ft991a.patchset import PatchSet  # noqa: PLC0415

    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    paths = [
        REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml",
        REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml",
        REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml",
    ]
    image = apply_patch_sets(stock, [PatchSet.from_bytes(p.read_bytes()) for p in paths]).image

    def half(address: int) -> int:
        return int.from_bytes(image[address - BASE : address - BASE + 2], "big")

    pointing = [
        BASE + offset
        for offset in range(0, len(image) - 3, 4)
        if int.from_bytes(image[offset : offset + 4], "big") == lm.HOOK
    ]
    assert sorted(pointing) == sorted(lm.HOOK_LITERALS)
    hook_end = lm.HOOK + 0x150
    returns = set()
    for a in range(BASE, 0x0C070000, 2):
        op = half(a)
        if op >> 12 == 0xD and (a & ~3) + 4 + 4 * (op & 0xFF) in lm.HOOK_LITERALS:
            if a == lm.FORCE:  # 5-lite: the same word, 128 below it, is the path routine
                assert (half(a + 2), half(a + 4)) == (0x7380, 0x434B), hex(a)  # add #-128
                continue
            assert half(a + 2) == 0x404B | (op & 0x0F00), hex(a)
            returns.add(a + 4)
        if op >> 12 in (0xA, 0xB) and not lm.HOOK <= a < hook_end:  # bra / bsr
            target = a + 4 + 2 * ((op & 0xFFF) - ((op & 0x800) << 1))
            assert not lm.HOOK <= target < hook_end, hex(a)
    assert len(returns) == 31
    assert {ret for ret, _ in lm.BLIT_CALLS} <= returns


# --------------------------------------------------------------------------- our painters


def test_painter_params_hold_the_stock_constants() -> None:
    spectrum, waterfall = lm.PAINTERS
    block = lm.painter_params(spectrum, 0)
    assert len(block) == lm.PARAMS_SIZE
    assert block[:4] == bytes.fromhex("003b003b")
    words = [int.from_bytes(block[k : k + 4], "big") for k in range(4, 48, 4)]
    assert block[48:] == bytes((0, 0)) + (59).to_bytes(2, "big") + bytes(8)
    assert words == [
        spectrum.buffer,
        spectrum.column,
        spectrum.level,
        spectrum.default,
        *spectrum.sprites,
        0,
    ]
    assert lm.painter_params(waterfall, 0)[:4] == bytes.fromhex("001d001d")
    assert lm.params_table(waterfall, 1) == lm.painter_params(waterfall, 0)


def words_of(block: bytes) -> list[int]:
    return [int.from_bytes(block[k : k + 4], "big") for k in range(4, 48, 4)]


def test_state_2_painter_params() -> None:
    """SPECTRUM: stock constants, SPECTRUM mode only. WATER FALL: 20 rows into C from the
    derived sprites (data after the 4-byte cell) through the column map, WATER FALL only."""
    spectrum, waterfall = lm.PAINTERS
    stock = lm.painter_params(spectrum, 0)
    two = lm.painter_params(spectrum, 1)
    assert two == bytes((lm.SPECTRUM_ONLY,)) + stock[1:]
    block = lm.painter_params(waterfall, 1)
    assert block[:4] == bytes((lm.WATERFALL_ONLY, 20, 0, 29))
    assert words_of(block) == [
        lm.BUFFER_C,
        waterfall.column,
        waterfall.level,
        *(c + 4 for c in lm.WF_SPRITE_CELLS),
        lm.COLUMN_MAP,
    ]
    assert block[48:] == bytes((0, 0, 0, 20)) + bytes(8)


@pytest.mark.parametrize(("state", "mode"), [(2, lm.SPECTRUM_ONLY), (3, lm.SPECTRUM_ONLY), (4, 0)])
def test_full_screen_spectrum_blocks_split_104_rows(state: int, mode: int) -> None:
    """States 3-5, SPECTRUM painter: 104 rows, A + B rows 1-45 then C, from the stock 59-row
    sprites through the row and column maps; SPECTRUM mode only (state 5: always)."""
    spectrum, _ = lm.PAINTERS
    block = lm.painter_params(spectrum, state)
    assert block[:4] == bytes((mode, 104, 0, 59))
    words = words_of(block)
    assert words[0] == lm.BUFFER_A + lm.ROW_BYTES
    assert words[1:10] == words_of(lm.painter_params(spectrum, 0))[1:10]
    assert words[10] == lm.FULL_COLUMNS
    tail = bytes((45, 0, 0, 59)) + lm.BUFFER_C.to_bytes(4, "big") + lm.FULL_ROWS.to_bytes(4, "big")
    assert block[48:] == tail


@pytest.mark.parametrize(("state", "mode", "rows"), [(2, 1, 51), (3, 1, 29), (4, lm.NEVER, 51)])
def test_full_screen_waterfall_spectrum_blocks(state: int, mode: int, rows: int) -> None:
    """States 3 and 4, WATER FALL painter: ``spec_h`` rows into C from the stock 29-row
    sprites (state 3 through its maps), WATER FALL mode only; state 5 never paints it."""
    _, waterfall = lm.PAINTERS
    block = lm.painter_params(waterfall, state)
    assert block[:4] == bytes((mode, rows, 0, 29))
    words = words_of(block)
    assert words[:10] == [lm.BUFFER_C, *words_of(lm.painter_params(waterfall, 0))[1:10]]
    maps = (lm.WF3_COLUMNS, lm.WF3_ROWS) if rows == 51 else (0, 0)
    assert words[10] == maps[0]
    assert block[48:] == bytes((0, 0, 0, 29)) + bytes(4) + maps[1].to_bytes(4, "big")


def test_params_block_layout_and_limits() -> None:
    words = tuple(range(1, 11))
    block = lm.params_block(lm.WATERFALL_ONLY, 20, 29, words, 0x0C0B0000)
    assert len(block) == lm.PARAMS_SIZE == 60
    assert block[:4] == bytes((1, 20, 0, 29))
    assert int.from_bytes(block[44:48], "big") == 0x0C0B0000
    assert block[48:] == bytes((0, 0, 0, 20)) + bytes(8)
    assert lm.params_block(lm.NEVER, 20, 29, words, 0)[0] == 3  # mode 3: never paints
    split = lm.params_block(
        lm.ALWAYS, 104, 59, words, 0, split=45, second=0x0C374888, source_rows=59, row_map=0x10
    )
    assert split[48:] == bytes((45, 0, 0, 59)) + bytes.fromhex("0c37488800000010")
    table = lm.params_block(lm.ALWAYS, 113, 1, words, 0, fill=lm.FILL_TABLE, source_rows=1)
    assert table[48:52] == bytes((0, 1, 0, 1))
    for extra, message in (
        ({"split": 20, "second": 1}, "split 20 needs"),
        ({"split": 3}, "split 3 needs"),
        ({"second": 4}, "split 0 needs"),
        ({"fill": 2}, "fill 2"),
        ({"fill": 1, "row_map": 4}, "fill 1"),
        ({"source_rows": 59}, "59 sprite rows for N = 20"),
        ({"row_map": 4}, "20 sprite rows for N = 20"),
    ):
        with pytest.raises(ValueError, match=message):
            lm.params_block(lm.ALWAYS, 20, 29, words, 0, **extra)
    with pytest.raises(ValueError, match="six sprites"):
        lm.params_block(lm.ALWAYS, 20, 29, words[:9], 0)
    for mode, rows, stride in ((4, 20, 29), (-1, 20, 29), (0, 0, 29), (0, 256, 29), (0, 20, 0)):
        with pytest.raises(ValueError, match="out of range"):
            lm.params_block(mode, rows, stride, words, 0)
    assert [p.mode for p in lm.PAINTERS] == [lm.SPECTRUM_ONLY, lm.WATERFALL_ONLY]


def test_paint_column_model() -> None:
    """Rows below the split go to part 0, the rest to part 1 from its row 0; the key is 0;
    a row map picks sprite rows; the row table fills heights up to the level."""
    sprite = {r: 100 + r for r in range(10)} | {3: lm.KEY}
    plain = lm.paint_column(5, 2, sprite.__getitem__)
    assert plain == [(0, 0, 100), (0, 1, 101), (0, 2, 102), (0, 3, 0), (0, 4, 104)]
    split = lm.paint_column(5, 2, sprite.__getitem__, split=2, row_map=[9, 8, 7, 6, 5])
    assert split == [(0, 0, 109), (0, 1, 108), (1, 0, 107), (1, 1, 106), (1, 2, 105)]
    table = lm.paint_column(4, 1, sprite.__getitem__, fill=lm.FILL_TABLE, table=[7, 8, 9, 10])
    assert table == [(0, 0, 0), (0, 1, 0), (0, 2, 8), (0, 3, 7)]


def test_sprite_row_and_column_maps() -> None:
    rows = lm.sprite_rows(29, 20)
    assert (len(rows), rows[0], rows[-1]) == (20, 0, 28)
    assert rows == sorted(set(rows))
    assert lm.sprite_rows(29, 29) == list(range(29))
    assert list(lm.column_map(20, 29)) == rows
    assert lm.column_map(59, 59) == bytes(range(59))
    # halves round up: 1 * 28 / 19 = 1.47 -> 1, 2 * 28 / 19 = 2.95 -> 3
    assert [lm.nearest(i, 29, 20) for i in (1, 2)] == [1, 3]
    assert lm.nearest(1, 3, 5) == 1  # 0.5 rounds up


def test_waterfall_sprite_images_are_the_row_maps() -> None:
    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    with path.open("rb") as handle:
        images = {i["name"]: i for i in tomllib.load(handle)["image"]}
    _, waterfall = lm.PAINTERS
    for index in waterfall.images:
        image = images[f"wf-sprite-{index}-20"]
        assert image["source"] == index
        assert image["encoding"] == "raw"
        assert image["transforms"] == [{"op": "row-map", "rows": lm.sprite_rows(29, 20)}]


def test_painter_asm_text() -> None:
    entry = lm.entry_asm(0x0C001E90)
    assert entry.splitlines()[-1] == f"2:\t.long 0x{lm.PAINT:08X}"
    assert "1:\t.long 0x0C001E90" in entry
    paint = lm.paint_asm()
    assert "\tmov #8,r2" in paint
    assert "4:\tmov.b @(1,r14),r0" in paint
    assert "12:\tmov.l @(16,r14),r12" in paint
    assert f"\tmov #{lm.PARAMS_SIZE},r0" in paint.replace("1:\t", "\t")
    assert paint.count(f"\tmovi20 #{lm.COLUMNS},r2") == 2


def test_painter_patches_match_the_model() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    patch_set = PatchSet.from_bytes(path.read_bytes())
    entries = {e.address: e for e in patch_set.entries}
    raw = s2_raw()
    asm = {p["address"]: p["replacement"]["asm"] for p in raw["patch"] if "asm" in str(p)}
    (paint,) = [s["data"]["asm"] for s in raw["section"] if s["address"] == lm.PAINT]
    assert paint == tabbed(lm.paint_asm())
    (code,) = [s.data for s in patch_set.sections if s.address == lm.PAINT]
    assert lm.PAINT + len(code) <= lm.SCROLL
    assert 0x0C001D90 not in entries  # the pad painter is gone (S3a)
    blocks = lm.BLOCKS_C2
    for painter in lm.PAINTERS:
        start = painter.entry + painter.entry % 4
        assert asm[start] == tabbed(lm.entry_asm(blocks))
        if start != painter.entry:
            assert entries[painter.entry].replacement == bytes.fromhex("0009")
        blocks += lm.BLOCKS_SIZE
    assert blocks == lm.EXTRA_SPECTRUM
    assert not {0x0C001F80, 0x0C001F84, 0x0C001FB4, lm.HOOK + 0x50} & set(entries)


def test_scroll_hook_model_and_patches() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    assert lm.scroll_rows(2) == bytes.fromhex("001d0000000000000032000000000000")
    assert lm.scroll_record(74, 58, 0x0C37927E) == bytes.fromhex("004a3a000c37927e")
    assert lm.scroll_record(52, gated=True) == bytes.fromhex("0034000100000000")
    assert lm.scroll_record(0) == bytes(8)
    assert lm.scroll_record(1) == bytes.fromhex("0001000000000000")
    assert "\tbf 28f" in lm.scroll_asm(0x0C001F80)  # the count is tested before the loop
    for bad, extra, message in (
        ((50, 50, 4), {}, "split at 50"),
        ((50, 10, 0), {}, "split at 10"),
        ((50, 0, 4), {}, "split at 0"),
        ((60, 0, 0), {}, "60 rows split at 0"),
        ((74, 59, 4), {}, "split at 59"),
        ((29, 10, 4), {}, "stock height"),
        ((29, 0, 0), {"gated": True}, "stock height"),
        ((0, 0, 0), {"gated": True}, "never scrolls"),
        ((0, 0, 4), {}, "never scrolls"),
    ):
        with pytest.raises(ValueError, match=message):
            lm.scroll_record(*bad, **extra)
    text = lm.scroll_asm(0x0C001F80)
    assert "\tmov #8,r7" in text
    assert f"\tmovi20 #{28 * 598},r0" in text
    assert "95:\t.long 0x0C015F78\n96:\t.long 0x0C019D02\n" in text
    assert "\ttst #64,r0" in text  # the gate: record byte 0 bit 6, WATER FALL mode
    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    patch_set = PatchSet.from_bytes(path.read_bytes())
    entries = {e.address: e for e in patch_set.entries}
    (asm,) = [s["data"]["asm"] for s in s2_raw()["section"] if s["address"] == lm.SCROLL]
    assert asm == tabbed(lm.scroll_asm(lm.SCROLL_ROWS))
    (code,) = [s.data for s in patch_set.sections if s.address == lm.SCROLL]
    assert lm.SCROLL + len(code) <= lm.SCROLL + 0x200
    assert 0x0C001EF0 not in entries  # the pad scroll hook is gone (S3b)
    literal = entries[lm.COPY_LITERAL]
    assert (literal.expected, literal.replacement) == (
        lm.COPY.to_bytes(4, "big"),
        lm.SCROLL.to_bytes(4, "big"),
    )


def test_wrap_and_path_tables() -> None:
    assert lm.wrap_table((0, 4)) == bytes((4, 0, 0, 0, 0))
    assert lm.wrap_table((0, 1, 4)) == bytes((1, 4, 0, 0, 0))
    assert lm.wrap_table((0, 1, 2, 3, 4)) == bytes((1, 2, 3, 4, 0))
    for bad in ((), (1, 0), (0, 5), (0, -1)):
        with pytest.raises(ValueError, match="must start at 0"):
            lm.wrap_table(bad)
    assert lm.path_table((0, 0, 0, 0, 2)) == bytes((0, 0, 0, 0, 2))
    for bad_paths in ((0, 0, 0, 0), (0, 0, 0, 0, 3), (0, 0, 0, 0, -1)):
        with pytest.raises(ValueError, match="need 5 paths"):
            lm.path_table(bad_paths)
    assert lm.WRAP_TABLE + lm.STATE_BYTES <= lm.PATH_TABLE
    assert lm.PATH_TABLE + lm.STATE_BYTES <= lm.PATH_CODE
    assert lm.STATE_BYTE - lm.PATH_CODE == -64


def test_path_patches_match_the_model() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    s2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    s1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
    with s2.open("rb") as handle:
        raw = tomllib.load(handle)
    asm = {p["address"]: p["replacement"]["asm"] for p in raw["patch"] if "asm" in str(p)}
    assert asm[lm.FORCE] == tabbed(lm.force_asm())
    assert asm[lm.PATH_CODE] == tabbed(lm.path_asm())
    entries = {e.address: e for e in PatchSet.from_bytes(s2.read_bytes()).entries}
    assert len(entries[lm.FORCE].replacement) == len(lm.FORCE_STOCK)
    assert entries[lm.PATH_TABLE].replacement == lm.path_table(lm.PATHS)
    assert lm.PATHS == (0, 0, 0, 0, 2)
    s1_entries = {e.address: e for e in PatchSet.from_bytes(s1.read_bytes()).entries}
    assert s1_entries[lm.WRAP_TABLE].replacement == lm.wrap_table(lm.CYCLE)
    assert lm.CYCLE == (0, 1, 2, 3, 4)
    with s1.open("rb") as handle:
        (filt,) = [p for p in tomllib.load(handle)["patch"] if p["address"] == lm.HOOK - 0x40]
    assert filt["replacement"]["asm"] == tabbed(lm.filter_asm())
    with s1.open("rb") as handle:
        (step,) = [p for p in tomllib.load(handle)["patch"] if p["address"] == lm.ADVANCE]
    assert step["replacement"]["asm"] == tabbed(lm.advance_asm())
    assert "\tadd #1,r0\n\tmov.b @(r0,r1),r0\n\trts\n\tmov.b r0,@r1\n" in step["replacement"]["asm"]


def test_start_state_follows_menu_158_in_both_styles() -> None:
    """Layout - 1 from byte 0x52 bits 1-2 and 4 (values 5-7 give state 1); a change sets
    it in either style (PR 3b: NEW too), an unchanged value keeps the state."""
    assert [lm.start_value(v << 1 & 6 | v << 2 & 0x10) for v in range(8)] == [
        0,
        1,
        2,
        3,
        4,
        0,
        0,
        0,
    ]
    assert lm.start_state(0x00, 0x04, 3) == 2
    assert lm.start_state(0x04, 0x44, 3) == 3  # only menu 115 changed
    assert lm.start_state(0x00, 0x0C, 3) == 2  # NEW powers on in 158's state
    assert lm.start_state(0x08, 0x18, 0) == 4  # NEW, 158 = 5: SPECTRUM ONLY
    assert lm.start_state(0x0C, 0x0C, 4) == 4  # NEW, unchanged: a tap's state holds
