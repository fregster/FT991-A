"""The host model of the scope layout records (``tools/display/layouts.py``).

It pins the 20-byte record format of ``analysis/tft/scope_layouts.md`` §7.1, the four state
records of §6 and their geometric invariants. State 1 must reproduce every stock immediate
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
    table = lm.hook_table(lm.STATES[:2])
    entry = lm.hook_entry_size(2)
    assert entry == 20
    assert len(table) == 21 * entry + 4
    assert table[-4:] == bytes(4)
    values = [lm.all_site_values(s) for s in lm.STATES[:2]]
    for k, (ret, params) in enumerate(lm.BLIT_CALLS):
        raw = table[k * entry : (k + 1) * entry]
        assert int.from_bytes(raw[:4], "big") == ret
        for state in range(2):
            fields = raw[4 + 8 * state : 12 + 8 * state]
            got = [int.from_bytes(fields[2 * i : 2 * i + 2], "big") for i in range(4)]
            want = [values[state][params[p]] if p in params else lm.KEEP for p in lm.PARAMS]
            assert got == [*want, 0]
    one = lm.hook_table(lm.STATES[:1])
    assert one[:4] == table[:4]
    assert int.from_bytes(one[4:6], "big") == lm.STATES[0].frame_y
    assert int.from_bytes(one[8:10], "big") == lm.STATES[0].frame_h


def test_all_site_values_needs_meter_row_maps() -> None:
    assert lm.all_site_values(STATE_1)[0x0C014EF8] == 14
    assert lm.all_site_values(STATE_2)[0x0C014EFC] == 35
    with pytest.raises(ValueError, match="meter style 2 has no row maps"):
        lm.all_site_values(STATE_3)


def test_hook_asm_names_its_table_and_state_count() -> None:
    text = lm.hook_asm(0x0C001C90, 2)
    assert "\tadd #20,r1" in text
    assert "\tadd #-16,r1" in text
    assert "\tmov #2,r3" in text
    assert "7:\t.long 0x0C001C90" in text
    assert "8:\t.long 0x0C001B80" in text
    assert text.endswith("9:\t.long 0x0C025A00\n")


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


def test_engine_patches_match_the_model() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    entries = {e.address: e for e in PatchSet.from_bytes(path.read_bytes()).entries}
    table = lm.HOOK + 0x50
    assert entries[table].replacement == lm.hook_table(lm.STATES[:1])
    hook = entries[lm.HOOK]
    assert len(hook.replacement) == 0x50
    assert hook.replacement[-12:] == bytes.fromhex("0c001c900c001b800c025a00")
    for word in lm.HOOK_LITERALS:
        assert entries[word].expected == lm.BLIT.to_bytes(4, "big")
        assert entries[word].replacement == lm.HOOK.to_bytes(4, "big")
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    (asm,) = [p["replacement"]["asm"] for p in raw["patch"] if p["address"] == lm.HOOK]
    lines = lm.hook_asm(table, 1).splitlines()
    assert asm == "".join(f"{x if x.startswith(chr(9)) else chr(9) + x}\n" for x in lines)


def test_hook_never_moves_the_stack() -> None:
    """The hook only rewrites @r15 and @(4,r15); it never pushes, pops or adjusts r15."""
    lines = [line.split("\t")[-1] for line in lm.hook_asm(0x0C001C90, 2).splitlines()]
    stores = [line for line in lines if "r15" in line]
    assert stores == ["mov.l r2,@r15", "mov.l r2,@(4,r15)"]
    assert not any(line.endswith((",r15", "@-r15", "@r15+")) for line in lines)


def test_stack_writes_only_hit_slots_the_caller_pushed() -> None:
    """A w or h value is in the table only where the call pushed that slot itself.

    ``trace_call`` reports w and h only from the call's own last two pushes, with no other
    change to r15 before ``jsr/n`` (any other r15 instruction stops the model), so @r15 and
    @(4,r15) at the hook are exactly those two argument words.
    """
    table = lm.hook_table(lm.STATES[:2])
    entry = lm.hook_entry_size(2)
    for k, (_, params) in enumerate(lm.BLIT_CALLS):
        for state in range(2):
            base = k * entry + 4 + 8 * state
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
    hook_end = lm.HOOK + 0x50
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
    block = lm.painter_params(spectrum, lm.STATES[0])
    assert len(block) == lm.PARAMS_SIZE
    assert block[:4] == bytes.fromhex("003b003b")
    words = [int.from_bytes(block[k : k + 4], "big") for k in range(4, 48, 4)]
    assert words == [
        spectrum.buffer,
        spectrum.column,
        spectrum.level,
        spectrum.default,
        *spectrum.sprites,
        0,
    ]
    assert lm.painter_params(waterfall, lm.STATES[0])[:4] == bytes.fromhex("001d001d")
    assert lm.params_table(waterfall, lm.STATES[:1]) == lm.painter_params(waterfall, lm.STATES[0])
    with pytest.raises(ValueError, match="only state 1 has painter parameters"):
        lm.painter_params(spectrum, STATE_2)


def test_params_block_layout_and_limits() -> None:
    words = tuple(range(1, 11))
    block = lm.params_block(lm.WATERFALL_ONLY, 20, 29, words, 0x0C0B0000)
    assert len(block) == lm.PARAMS_SIZE
    assert block[:4] == bytes((1, 20, 0, 29))
    assert int.from_bytes(block[44:], "big") == 0x0C0B0000
    with pytest.raises(ValueError, match="six sprites"):
        lm.params_block(lm.ALWAYS, 20, 29, words[:9], 0)
    for mode, rows, stride in ((3, 20, 29), (-1, 20, 29), (0, 0, 29), (0, 256, 29), (0, 20, 0)):
        with pytest.raises(ValueError, match="out of range"):
            lm.params_block(mode, rows, stride, words, 0)
    assert [p.mode for p in lm.PAINTERS] == [lm.SPECTRUM_ONLY, lm.WATERFALL_ONLY]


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
    paint = lm.paint_asm(2)
    assert "\tmov #2,r2" in paint
    assert "4:\tmov.b @(1,r14),r0" in paint
    assert "12:\tmov.l @(16,r14),r12" in paint
    assert f"\tmov #{lm.PARAMS_SIZE},r0" in paint.replace("1:\t", "\t")
    assert paint.count(f"\tmovi20 #{lm.COLUMNS},r2") == 2


def test_painter_patches_match_the_model() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    entries = {e.address: e for e in PatchSet.from_bytes(path.read_bytes()).entries}
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    asm = {p["address"]: p["replacement"]["asm"] for p in raw["patch"] if "asm" in str(p)}

    def tabbed(text: str) -> str:
        lines = text.splitlines()
        return "".join(f"{x if x.startswith(chr(9)) else chr(9) + x}\n" for x in lines)

    assert asm[lm.PAINT] == tabbed(lm.paint_asm(1))
    assert lm.PAINT + len(entries[lm.PAINT].replacement) <= lm.SCROLL
    scroll_end = lm.SCROLL + len(entries[lm.SCROLL].replacement) + 4  # + the rows table
    assert scroll_end <= lm.BLOCKS
    blocks = lm.BLOCKS
    for painter in lm.PAINTERS:
        table = lm.params_table(painter, lm.STATES[:1])
        assert entries[blocks].replacement == table
        start = painter.entry + painter.entry % 4
        assert asm[start] == tabbed(lm.entry_asm(blocks))
        if start != painter.entry:
            assert entries[painter.entry].replacement == bytes.fromhex("0009")
        blocks += len(table)


def test_scroll_hook_model_and_patches() -> None:
    from ft991a.patchset import PatchSet  # noqa: PLC0415 - the model itself needs no package

    assert lm.scroll_rows(lm.STATES[:2]) == bytes.fromhex("0000001d00000032")
    text = lm.scroll_asm(2, 0x0C001F80)
    assert "\tmov #2,r7" in text
    assert f"\tmovi20 #{28 * 598},r0" in text
    assert text.endswith("95:\t.long 0x0C015F78\n")
    path = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    entries = {e.address: e for e in PatchSet.from_bytes(path.read_bytes()).entries}
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    (asm,) = [p["replacement"]["asm"] for p in raw["patch"] if p["address"] == lm.SCROLL]
    table = lm.SCROLL + len(entries[lm.SCROLL].replacement)
    lines = lm.scroll_asm(1, table).splitlines()
    assert asm == "".join(f"{x if x.startswith(chr(9)) else chr(9) + x}\n" for x in lines)
    assert entries[table].replacement == lm.scroll_rows(lm.STATES[:1])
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

    def tabbed(text: str) -> str:
        lines = text.splitlines()
        return "".join(f"{x if x.startswith(chr(9)) else chr(9) + x}\n" for x in lines)

    s2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
    s1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
    with s2.open("rb") as handle:
        raw = tomllib.load(handle)
    asm = {p["address"]: p["replacement"]["asm"] for p in raw["patch"] if "asm" in str(p)}
    assert asm[lm.FORCE] == tabbed(lm.force_asm())
    assert asm[lm.PATH_CODE] == tabbed(lm.path_asm())
    entries = {e.address: e for e in PatchSet.from_bytes(s2.read_bytes()).entries}
    assert len(entries[lm.FORCE].replacement) == len(lm.FORCE_STOCK)
    assert entries[lm.PATH_TABLE].replacement == lm.path_table((0, 0, 0, 0, 2))
    s1_entries = {e.address: e for e in PatchSet.from_bytes(s1.read_bytes()).entries}
    assert s1_entries[lm.WRAP_TABLE].replacement == lm.wrap_table((0, 4))
    with s1.open("rb") as handle:
        (filt,) = [p for p in tomllib.load(handle)["patch"] if p["address"] == lm.HOOK - 0x40]
    assert "\tadd #1,r0\n\tmov.b @(r0,r1),r0\n\tmov.b r0,@r1\n" in filt["replacement"]["asm"]
