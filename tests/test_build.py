import json

import pytest

from builders import make_dat, make_sfl, patch_set_toml
from ft991a import __version__, known_files
from ft991a.build import MANIFEST_FORMAT, MANIFEST_NAME, BuildResult, apply_patch_sets
from ft991a.dsp_fw import L2_START, DspFirmware
from ft991a.errors import FormatError, PatchError
from ft991a.known_files import Kind, KnownFile, Model, Origin
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

DSP_BASE = make_dat(L2_START, [(L2_START, bytes(range(64)))])
DSP_SHA = known_files.sha256(DSP_BASE)
MAIN_BASE = make_sfl([(0x1000, bytes(range(16)))])
MAIN_SHA = known_files.sha256(MAIN_BASE)
REGION = [(L2_START, 64)]


def pin(  # noqa: PLR0913 - keyword-only knobs for test data
    monkeypatch: pytest.MonkeyPatch,
    raw: bytes = DSP_BASE,
    *,
    kind: Kind = Kind.DSP,
    origin: Origin = Origin.YAESU,
    verified: bool = True,
    model: Model = Model.FT991A,
) -> KnownFile:
    known = KnownFile(
        known_files.sha256(raw),
        kind,
        origin,
        "AH067_TEST.dat",
        "V9.99",
        "synthetic",
        verified,
        model,
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {known.sha256: known})
    return known


def dsp_set(entries: list[tuple[int, str, str]], name: str = "test-set") -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(base=DSP_SHA, name=name, regions=REGION, entries=entries)
    )


ONE = [(L2_START + 4, "04050607", "deadbeef")]


def test_builds_a_dsp_image_and_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = dsp_set(ONE)
    result = apply_patch_sets(DSP_BASE, [patch_set])
    assert result.name == "AH067_TEST.dat"
    built = DspFirmware.from_bytes(result.image)
    assert built.read(L2_START, 12) == bytes(range(4)) + b"\xde\xad\xbe\xef" + bytes(range(8, 12))
    assert json.loads(result.manifest) == {
        "format": MANIFEST_FORMAT,
        "tool": {"name": "ft991a", "version": __version__},
        "target": "dsp",
        "base": {"name": "AH067_TEST.dat", "version": "V9.99", "sha256": DSP_SHA},
        "assemblers": [],
        "sections": [],
        "reserved": [],
        "patch_sets": [{"name": "test-set", "sha256": patch_set.sha256, "entries": 1}],
        "output": {
            "name": "AH067_TEST.dat",
            "sha256": known_files.sha256(result.image),
            "size": len(result.image),
        },
    }
    assert result.manifest.endswith(b"}\n")
    assert result.manifest.startswith(b'{\n  "assemblers": [],\n  "base": {\n')  # sorted, indented
    assert MANIFEST_NAME == "manifest.json"


def test_builds_a_main_image(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, MAIN_BASE, kind=Kind.MAIN)
    patch_set = PatchSet.from_bytes(
        patch_set_toml(
            base=MAIN_SHA,
            target="main",
            regions=[(0x1000, 16)],
            entries=[(0x100E, "0e0f", "aabb"), (0x1000, "00", "11")],
        )
    )
    result = apply_patch_sets(MAIN_BASE, [patch_set])
    built = MainFirmware.from_bytes(result.image)
    assert built.read(0x1000, 16) == b"\x11" + bytes(range(1, 14)) + b"\xaa\xbb"
    assert json.loads(result.manifest)["target"] == "main"


def test_builds_are_reproducible_and_independent_of_patch_set_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pin(monkeypatch)
    first = dsp_set(ONE, name="b-set")
    second = dsp_set([(L2_START + 32, "20", "ff"), (L2_START, "00", "01")], name="a-set")
    one = apply_patch_sets(DSP_BASE, [first, second])
    two = apply_patch_sets(DSP_BASE, [second, first])
    assert one == two
    assert apply_patch_sets(DSP_BASE, [first, second]) == one
    names = [p["name"] for p in json.loads(one.manifest)["patch_sets"]]
    assert names == ["a-set", "b-set"]
    assert isinstance(one, BuildResult)


def test_manifest_orders_same_named_sets_by_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    first = dsp_set([(L2_START, "00", "01")])
    second = dsp_set([(L2_START + 8, "08", "01")])
    hashes = [
        p["sha256"]
        for p in json.loads(apply_patch_sets(DSP_BASE, [first, second]).manifest)["patch_sets"]
    ]
    assert hashes == sorted([first.sha256, second.sha256])


def test_refuses_no_patch_sets() -> None:
    with pytest.raises(PatchError, match=r"^no patch sets given$"):
        apply_patch_sets(DSP_BASE, [])


def test_refuses_patch_sets_with_different_bases(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    other = PatchSet.from_bytes(patch_set_toml(base="b" * 64, regions=REGION, entries=ONE))
    with pytest.raises(
        PatchError,
        match=f"name different bases: {DSP_SHA}, {'b' * 64}|"
        f"name different bases: {'b' * 64}, {DSP_SHA}",
    ):
        apply_patch_sets(DSP_BASE, [dsp_set([(L2_START, "00", "01")]), other])


def test_refuses_a_base_file_with_the_wrong_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    with pytest.raises(
        PatchError, match=f"SHA-256 is {MAIN_SHA}, but the patch sets need {DSP_SHA}"
    ):
        apply_patch_sets(MAIN_BASE, [dsp_set(ONE)])


def test_refuses_an_unpinned_base() -> None:
    with pytest.raises(PatchError, match=f"base {DSP_SHA} is not pinned in known_files"):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


def test_refuses_a_third_party_base(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, origin=Origin.THIRD_PARTY)
    with pytest.raises(
        PatchError, match=r"AH067_TEST\.dat V9\.99 is not Yaesu stock firmware \(third-party\)"
    ):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


@pytest.mark.parametrize("model", [Model.FTDX10, Model.FTDX101, Model.FTX1, Model.SPA1])
def test_refuses_a_base_of_another_radio(monkeypatch: pytest.MonkeyPatch, model: Model) -> None:
    pin(monkeypatch, model=model)
    with pytest.raises(
        PatchError,
        match=rf"^base AH067_TEST\.dat V9\.99 is {model} firmware, not FT-991A$",
    ):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


def test_refuses_a_base_with_unverified_provenance(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, verified=False)
    with pytest.raises(PatchError, match=r"AH067_TEST.dat V9.99 has unverified provenance"):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


def test_refuses_a_target_that_does_not_match_the_base(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, kind=Kind.MAIN)
    with pytest.raises(PatchError, match="test-set targets dsp, but the base is main"):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


def test_refuses_overlapping_entries_in_one_set(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = dsp_set([(L2_START + 4, "0405", "0000"), (L2_START + 5, "05", "ff")])
    with pytest.raises(
        PatchError, match="patch test-set 0x11800004 overlaps patch test-set 0x11800005"
    ):
        apply_patch_sets(DSP_BASE, [patch_set])


def test_refuses_overlapping_entries_across_sets(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    first = dsp_set([(L2_START + 4, "04", "00")], name="first")
    second = dsp_set([(L2_START + 2, "020304", "000000")], name="second")
    with pytest.raises(PatchError, match="patch second 0x11800002 overlaps patch first 0x11800004"):
        apply_patch_sets(DSP_BASE, [first, second])


def test_adjacent_entries_are_not_an_overlap(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = dsp_set([(L2_START + 4, "04", "00"), (L2_START + 5, "05", "00")])
    built = DspFirmware.from_bytes(apply_patch_sets(DSP_BASE, [patch_set]).image)
    assert built.read(L2_START + 3, 4) == b"\x03\x00\x00\x06"


def test_refuses_an_expected_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = dsp_set([(L2_START, "00", "01"), (L2_START + 4, "04050600", "00000000")])
    with pytest.raises(
        PatchError,
        match="test-set: the base holds 04050607 at 0x11800004, not the expected 04050600",
    ):
        apply_patch_sets(DSP_BASE, [patch_set])


def test_refuses_an_entry_the_base_does_not_contain(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = PatchSet.from_bytes(
        patch_set_toml(
            base=DSP_SHA, regions=[(L2_START, 128)], entries=[(L2_START + 62, "3e3f00", "000000")]
        )
    )
    with pytest.raises(
        PatchError, match=r"test-set: cannot read the base at 0x1180003E: .*single section"
    ):
        apply_patch_sets(DSP_BASE, [patch_set])


def test_refuses_main_bytes_no_record_covers(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, MAIN_BASE, kind=Kind.MAIN)
    patch_set = PatchSet.from_bytes(
        patch_set_toml(
            base=MAIN_SHA, target="main", regions=[(0x1000, 32)], entries=[(0x1010, "ff", "00")]
        )
    )
    with pytest.raises(PatchError, match="not fully covered"):
        apply_patch_sets(MAIN_BASE, [patch_set])


def test_a_corrupt_pinned_base_is_a_format_error(monkeypatch: pytest.MonkeyPatch) -> None:
    corrupt = DSP_BASE[:-1] + b"\x01"
    pin(monkeypatch, corrupt)
    patch_set = PatchSet.from_bytes(
        patch_set_toml(base=known_files.sha256(corrupt), regions=REGION, entries=ONE)
    )
    with pytest.raises(FormatError):
        apply_patch_sets(corrupt, [patch_set])


def test_a_patch_lost_in_re_encoding_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    monkeypatch.setattr(DspFirmware, "to_bytes", lambda _self: DSP_BASE)
    with pytest.raises(AssertionError, match=r"^a patch did not survive re-encoding$"):
        apply_patch_sets(DSP_BASE, [dsp_set(ONE)])


def test_manifest_records_assembler_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)

    def asm_set(name: str, version: str, address: int) -> PatchSet:
        raw = patch_set_toml(
            base=DSP_SHA,
            name=name,
            regions=REGION,
            entries=[(address, f"{address - L2_START:02x}", "ff")],
        ).replace(
            b'replacement = "ff"',
            b'replacement = { arch = "tic6x", asm = "x", bytes = "ff", '
            b'assembler = "GNU assembler (GNU Binutils) ' + version.encode() + b'" }',
        )
        return PatchSet.from_bytes(raw)

    sets = [asm_set("b", "2.44", L2_START + 8), asm_set("a", "2.43.1", L2_START)]
    sets.append(asm_set("c", "2.43.1", L2_START + 16))
    manifest = json.loads(apply_patch_sets(DSP_BASE, sets).manifest)
    assert manifest["assemblers"] == [
        "GNU assembler (GNU Binutils) 2.43.1",
        "GNU assembler (GNU Binutils) 2.44",
    ]


WIDE = [(L2_START, 0x100)]


def section_set(
    sections: list[tuple[int, str, int | None]],
    entries: list[tuple[int, str, str]] | None = None,
    name: str = "test-set",
) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=DSP_SHA, name=name, regions=WIDE, entries=entries or [], sections=sections
        )
    )


def test_section_extends_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    result = apply_patch_sets(
        DSP_BASE, [section_set([(L2_START + 64, "a1a2a3a4b1b2b3b4", L2_START)])]
    )
    built = DspFirmware.from_bytes(result.image)
    assert len(built.sections) == 1
    assert built.read(L2_START + 60, 12) == bytes(range(60, 64)) + bytes.fromhex("a1a2a3a4b1b2b3b4")
    assert json.loads(result.manifest)["sections"] == [
        {
            "patch_set": "test-set",
            "address": "0x11800040",
            "size": 8,
            "record": "0x11800000",
            "record_size": [64, 72],
        }
    ]


def test_section_adds_a_record_and_combines_with_patches(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    patch_set = section_set([(L2_START + 0x80, "01020304", None)], entries=[(L2_START, "00", "ff")])
    result = apply_patch_sets(DSP_BASE, [patch_set])
    built = DspFirmware.from_bytes(result.image)
    assert [s.load_address for s in built.sections] == [L2_START, L2_START + 0x80]
    assert built.read(L2_START, 1) == b"\xff"
    (record,) = json.loads(result.manifest)["sections"]
    assert record["record"] == "0x11800080"
    assert record["record_size"] == [0, 4]


def test_sections_grow_one_record_in_address_order(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    later = section_set([(L2_START + 68, "0b0b0b0b", L2_START)], name="b")
    first = section_set([(L2_START + 64, "0a0a0a0a", L2_START)], name="a")
    result = apply_patch_sets(DSP_BASE, [later, first])
    sizes = [r["record_size"] for r in json.loads(result.manifest)["sections"]]
    assert sizes == [[64, 68], [68, 72]]
    assert DspFirmware.from_bytes(result.image).read(L2_START + 64, 8) == bytes.fromhex(
        "0a0a0a0a0b0b0b0b"
    )


@pytest.mark.parametrize(
    ("sections", "entries", "match"),
    [
        (
            [(L2_START + 64, "00000000", L2_START + 4)],
            None,
            r"^test-set: section 0x11800040\+4: no record loads at 0x11800004 in the base$",
        ),
        (
            [(L2_START + 68, "00000000", L2_START)],
            None,
            (
                r"^test-set: section 0x11800044\+4: record 0x11800000 is 0x40 bytes and ends at "
                r"0x11800040, so it cannot grow from 0x11800044$"
            ),
        ),
        (
            [(L2_START + 64, "000000", L2_START)],
            None,
            r"^test-set: section 0x11800040\+3: extension of 0x11800000 by 3 bytes must be",
        ),
        (
            [(L2_START + 60, "00000000", None)],
            None,
            r"^test-set: section 0x1180003C\+4: cannot add section 0x1180003C\+4: sections overlap",
        ),
        (
            [(L2_START + 4, "00", None)],
            [(L2_START + 4, "04", "05")],
            r"^patch test-set 0x11800004 overlaps section test-set 0x11800004$",
        ),
    ],
)
def test_section_refusals(
    monkeypatch: pytest.MonkeyPatch,
    sections: list[tuple[int, str, int | None]],
    entries: list[tuple[int, str, str]] | None,
    match: str,
) -> None:
    pin(monkeypatch)
    with pytest.raises(PatchError, match=match):
        apply_patch_sets(DSP_BASE, [section_set(sections, entries)])


DISPLAY_BASE = (0x0C000800).to_bytes(4, "big") + bytes(0x3FFC)
DISPLAY_SHA = known_files.sha256(DISPLAY_BASE)


def display_set(entries: list[tuple[int, str, str]]) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=DISPLAY_SHA, target="display", regions=[(0x0C000000, 0x4000)], entries=entries
        )
    )


def test_builds_a_display_image(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, DISPLAY_BASE, kind=Kind.DISPLAY)
    result = apply_patch_sets(DISPLAY_BASE, [display_set([(0x0C001174, "0000", "f81f")])])
    assert len(result.image) == len(DISPLAY_BASE)
    assert result.image[0x1174:0x1176] == b"\xf8\x1f"
    assert result.image[:0x1174] + result.image[0x1176:] == (
        DISPLAY_BASE[:0x1174] + DISPLAY_BASE[0x1176:]
    )
    assert json.loads(result.manifest)["target"] == "display"


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ((0x0C000004, "00000000", "fff80400"), "writes the reset PC and stack pointer"),
        ((0x0C002B00, "0000", "0009"), "writes the dead NOR-flash erase/program driver"),
        ((0x0C001174, "00000000", "0c002a86"), "points to 0x0C002A86 in the dead NOR-flash"),
    ],
)
def test_refuses_display_patches_into_the_flash_driver(
    monkeypatch: pytest.MonkeyPatch, entry: tuple[int, str, str], message: str
) -> None:
    pin(monkeypatch, DISPLAY_BASE, kind=Kind.DISPLAY)
    with pytest.raises(PatchError, match=message):
        apply_patch_sets(DISPLAY_BASE, [display_set([entry])])


def main_section_set(sections: list[tuple[int, str, int | None]]) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=MAIN_SHA,
            target="main",
            regions=[(0x1000, 16), (0x3E000, 0x100)],
            entries=[(0x1000, "00", "11")],
            sections=sections,
        )
    )


def test_main_section_adds_records_in_unused_flash(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, MAIN_BASE, kind=Kind.MAIN)
    data = bytes(range(1, 21))
    result = apply_patch_sets(MAIN_BASE, [main_section_set([(0x3E000, data.hex(), None)])])
    built = MainFirmware.from_bytes(result.image)
    assert built.read(0x3E000, 21) == data + b"\xff"
    assert built.read(0x1000, 2) == b"\x11\x01"
    assert [(r.address, len(r.data)) for r in built.records if r.is_data] == [
        (0x1000, 16),
        (0x3E000, 16),
        (0x3E010, 4),
    ]
    assert json.loads(result.manifest)["sections"] == [
        {
            "patch_set": "test-set",
            "address": "0x0003E000",
            "size": 20,
            "record": "0x0003E000",
            "record_size": [0, 20],
        }
    ]


def test_main_section_refuses_overlap_with_stock_records(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch, MAIN_BASE, kind=Kind.MAIN)
    patch_set = PatchSet.from_bytes(
        patch_set_toml(
            base=MAIN_SHA,
            target="main",
            regions=[(0x1000, 16)],
            entries=[],
            sections=[(0x100E, "00", None)],
        )
    )
    with pytest.raises(
        PatchError,
        match=r"^test-set: section 0x100E\+1: new section 0x100E\+1 overlaps the record at 0x1000$",
    ):
        apply_patch_sets(MAIN_BASE, [patch_set])


def reserve_set(
    reserves: list[tuple[int, int]],
    sections: list[tuple[int, str, int | None]] | None = None,
    name: str = "test-set",
) -> PatchSet:
    return PatchSet.from_bytes(
        patch_set_toml(
            base=DSP_SHA,
            name=name,
            regions=[(L2_START, 0x40000)],
            entries=[(L2_START, "00", "ff")] if name == "test-set" else [],
            sections=sections or [(L2_START + 0x80, "01020304", None)],
            reserves=reserves,
        )
    )


def test_reserves_are_listed_in_the_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    one = reserve_set([(L2_START + 0x200, 8), (L2_START + 0x100, 4)])
    other = reserve_set(
        [(L2_START + 0x3FFF0, 0x10)], sections=[(L2_START + 0x90, "00000000", None)], name="b"
    )
    result = apply_patch_sets(DSP_BASE, [one, other])
    assert json.loads(result.manifest)["reserved"] == [
        {"patch_set": "test-set", "address": "0x11800100", "size": 4},
        {"patch_set": "test-set", "address": "0x11800200", "size": 8},
        {"patch_set": "b", "address": "0x1183FFF0", "size": 16},
    ]
    # a reserve right after a loaded record and right before another is fine
    edge = reserve_set([(L2_START + 0x40, 0x40)])
    assert json.loads(apply_patch_sets(DSP_BASE, [edge]).manifest)["reserved"][0]["size"] == 64


Sets = list[tuple[list[tuple[int, int]], list[tuple[int, str, int | None]] | None, str]]


@pytest.mark.parametrize(
    ("sets", "match"),
    [
        (
            [([(L2_START + 0x3C, 8)], None, "test-set")],
            (
                r"^test-set: reserve 0x1180003C\+0x8: overlaps the record loaded at "
                r"0x11800000\.\.0x11800040$"
            ),
        ),
        (
            [([(L2_START, 4)], [(L2_START + 0x80, "01020304", None)], "b")],
            r"^b: reserve 0x11800000\+0x4: overlaps the record loaded at 0x11800000\.\.0x11800040$",
        ),
        (
            [([(L2_START + 0x7C, 8)], None, "test-set")],
            r"^reserve test-set 0x1180007C overlaps section test-set 0x11800080$",
        ),
        (
            [([(L2_START + 0x84, 4)], [(L2_START + 0x80, "0102030405060708", None)], "test-set")],
            r"^section test-set 0x11800080 overlaps reserve test-set 0x11800084$",
        ),
        (
            [
                ([(L2_START + 0x100, 8)], None, "test-set"),
                ([(L2_START + 0x104, 8)], [(L2_START + 0x90, "00000000", None)], "b"),
            ],
            r"^reserve test-set 0x11800100 overlaps reserve b 0x11800104$",
        ),
        (
            [([(L2_START, 4)], None, "test-set")],
            r"^patch test-set 0x11800000 overlaps reserve test-set 0x11800000$",
        ),
    ],
)
def test_refuses_overlapping_reserves(
    monkeypatch: pytest.MonkeyPatch, sets: Sets, match: str
) -> None:
    pin(monkeypatch)
    built = [reserve_set(reserves, sections, name) for reserves, sections, name in sets]
    with pytest.raises(PatchError, match=match):
        apply_patch_sets(DSP_BASE, built)


def test_refuses_a_reserve_outside_l2(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    raw = patch_set_toml(
        base=DSP_SHA,
        regions=[(L2_START, 0x40000), (L2_START + 0x40000, 0x10), (L2_START - 0x10, 0x10)],
        entries=[(L2_START, "00", "ff")],
        reserves=[(L2_START + 0x40000, 0x10)],
    )
    with pytest.raises(
        PatchError,
        match=r"^test-set: reserve 0x11840000\+0x10: outside L2 RAM 0x11800000\.\.0x11840000$",
    ):
        apply_patch_sets(DSP_BASE, [PatchSet.from_bytes(raw)])
    below = raw.replace(b"address = 293863424", f"address = {L2_START - 0x10}".encode())
    with pytest.raises(PatchError, match=r"reserve 0x117FFFF0\+0x10: outside L2 RAM"):
        apply_patch_sets(DSP_BASE, [PatchSet.from_bytes(below)])


def test_checks_expected_sha256_against_the_base(monkeypatch: pytest.MonkeyPatch) -> None:
    pin(monkeypatch)
    stock = bytes(range(4, 40))  # 36 bytes: over the 32 a set may spell out
    raw = patch_set_toml(
        base=DSP_SHA, regions=REGION, entries=[(L2_START + 4, stock.hex(), "00" * 36)]
    )
    good = f'expected_sha256 = "{known_files.sha256(stock)}"'.encode()
    hashed = raw.replace(f'expected = "{stock.hex()}"'.encode(), good)
    built = DspFirmware.from_bytes(apply_patch_sets(DSP_BASE, [PatchSet.from_bytes(hashed)]).image)
    assert built.read(L2_START, 44) == bytes(range(4)) + bytes(36) + bytes(range(40, 44))
    wrong = hashed.replace(known_files.sha256(stock).encode(), b"0" * 64)
    with pytest.raises(
        PatchError,
        match=rf"^test-set: the base's 36 bytes at 0x11800004 have SHA-256 "
        rf"{known_files.sha256(stock)}, not the expected_sha256 0{{64}}$",
    ):
        apply_patch_sets(DSP_BASE, [PatchSet.from_bytes(wrong)])
