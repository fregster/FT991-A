import pytest
from hypothesis import given
from hypothesis import strategies as st

from builders import SHA_A, patch_set_toml
from ft991a import known_files
from ft991a.errors import PatchSetError
from ft991a.patchset import Assembly, Entry, NewSection, PatchSet, Region, Reserve, find_overlap

GOOD = """
format = 1
name = "dnr-v2a"
description = "Example."
target = "dsp"
base = "{base}"

[[region]]
name = "tables"
start = 0x1000
size = 0x10
evidence = "analysis/dsp/NOTES.md#3-dnr-code"

[[patch]]
address = 0x1004
expected = "01 02 03 04"
replacement = "0A0b0c0D"
reason = "why"
evidence = "analysis/dsp/NOTES.md#4-patch-assessment"
"""


def good(**replace: str) -> str:
    text = GOOD.replace("{base}", SHA_A)
    for old, new in replace.items():
        text = text.replace(old, new)
    return text


def test_parses_every_field() -> None:
    raw = good().encode()
    patch_set = PatchSet.from_bytes(raw)
    assert patch_set.name == "dnr-v2a"
    assert patch_set.description == "Example."
    assert patch_set.target is known_files.Kind.DSP
    assert patch_set.base == SHA_A
    assert patch_set.regions == (
        Region("tables", 0x1000, 0x10, "analysis/dsp/NOTES.md#3-dnr-code"),
    )
    assert patch_set.entries == (
        Entry(
            0x1004,
            b"\x01\x02\x03\x04",
            b"\x0a\x0b\x0c\x0d",
            "why",
            "analysis/dsp/NOTES.md#4-patch-assessment",
        ),
    )
    assert patch_set.sha256 == known_files.sha256(raw)
    assert patch_set.regions[0].end == 0x1010
    assert patch_set.entries[0].end == 0x1008


def test_main_target() -> None:
    assert PatchSet.from_bytes(patch_set_toml(target="main")).target is known_files.Kind.MAIN


def test_evidence_links_are_distinct_in_file_order() -> None:
    patch_set = PatchSet.from_bytes(good().encode())
    assert patch_set.evidence_links() == (
        "analysis/dsp/NOTES.md#3-dnr-code",
        "analysis/dsp/NOTES.md#4-patch-assessment",
    )
    same = PatchSet.from_bytes(patch_set_toml(entries=[(0x1000, "00", "01"), (0x1002, "00", "01")]))
    assert same.evidence_links() == ("notes/N.md#verified-section",)


def test_region_contains_is_inclusive_of_start_and_end() -> None:
    region = Region("r", 0x10, 4, "a.md#b")
    assert region.contains(0x10, 4)
    assert region.contains(0x13, 1)
    assert not region.contains(0x0F, 1)
    assert not region.contains(0x13, 2)


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        (b"\xff", "not valid UTF-8 TOML"),
        (b"format = ", "not valid UTF-8 TOML"),
        (good(**{"format = 1": "format = 1\nextra = 2"}).encode(), r"unknown key\(s\) extra"),
        (good(**{'name = "dnr-v2a"\n': ""}).encode(), r"missing key\(s\) name"),
        (good(**{"format = 1": "format = 2"}).encode(), "format must be 1, not 2"),
        (good(**{"format = 1": "format = true"}).encode(), "format must be 1, not True"),
        (good(**{'"dnr-v2a"': '"DNR"'}).encode(), "name 'DNR' must be lower-case"),
        (good(**{'"dnr-v2a"': '"-x"'}).encode(), "name '-x'"),
        (good(**{'"dnr-v2a"': "3"}).encode(), "name must be a non-empty string"),
        (good(**{'"Example."': '"  "'}).encode(), "description must be a non-empty string"),
        (good(**{'"dsp"': "3"}).encode(), "target must be a non-empty string"),
        (good(**{f'"{SHA_A}"': "3"}).encode(), "base must be a non-empty string"),
        (good(**{"start = 0x1000": "start = true"}).encode(), r"region\[0\]: start must be an int"),
        (
            good(**{'"dsp"': '"tft"'}).encode(),
            "target must be one of main, dsp, display, not 'tft'",
        ),
        (good(**{SHA_A: SHA_A.upper()}).encode(), "base must be a lower-case hex SHA-256"),
        (good(**{SHA_A: SHA_A[1:]}).encode(), "base must be a lower-case hex SHA-256"),
        (good(**{"[[region]]": "[[regionx]]"}).encode(), r"unknown key\(s\) regionx"),
        (good(**{"reason = ": "colour = 1\nreason = "}).encode(), r"patch\[0\]: unknown key"),
        (good(**{"size = 0x10\n": ""}).encode(), r"region\[0\]: missing key\(s\) size"),
        (good(**{"size = 0x10": "size = 0x10\na = 1\nb = 2"}).encode(), r"unknown key\(s\) a, b$"),
        (
            good(**{"size = 0x10\n": "", "start = 0x1000\n": ""}).encode(),
            r"missing key\(s\) size, start$",
        ),
        (
            good(**{'name = "tables"': "name = 3"}).encode(),
            r"region\[0\]: name must be a non-empty",
        ),
        (good(**{"size = 0x10": 'size = "16"'}).encode(), r"region\[0\]: size must be an integer"),
        (
            good(**{'evidence = "analysis/dsp/NOTES.md#3-dnr-code"': "evidence = 3"}).encode(),
            r"region\[0\]: evidence must be a non-empty string",
        ),
        (
            good(**{'reason = "why"': "reason = 3"}).encode(),
            r"patch\[0\]: reason must be a non-empty",
        ),
        (good(**{"address = 0x1004": "address = -4"}).encode(), r"patch\[0\]: address -0x4 is not"),
        (
            good(**{'expected = "01 02 03 04"': "expected = 1"}).encode(),
            r"patch\[0\]: expected must",
        ),
        (
            good(**{'replacement = "0A0b0c0D"': "replacement = 1"}).encode(),
            r"patch\[0\]: replacement",
        ),
        (
            good(
                **{'evidence = "analysis/dsp/NOTES.md#4-patch-assessment"': "evidence = 3"}
            ).encode(),
            r"patch\[0\]: evidence must be a non-empty string",
        ),
    ],
)
def test_refuses_malformed_files(raw: bytes, match: str) -> None:
    with pytest.raises(PatchSetError, match=f"^x\\.toml: (.*: )?{match}"):
        PatchSet.from_bytes(raw, source="x.toml")


def test_error_messages_name_the_source() -> None:
    with pytest.raises(PatchSetError, match=r"^x\.toml: format must be"):
        PatchSet.from_bytes(good(**{"format = 1": "format = 0"}).encode(), source="x.toml")
    with pytest.raises(PatchSetError, match=r"^<patch set>: format must be"):
        PatchSet.from_bytes(good(**{"format = 1": "format = 0"}).encode())


HEADER = f'format = 1\nname = "n"\ndescription = "d"\ntarget = "dsp"\nbase = "{SHA_A}"\n'
REGIONS = 'region = [{name = "t", start = 0x1000, size = 0x10, evidence = "a.md#b"}]'
PATCHES = (
    'patch = [{address = 0x1004, expected = "00", replacement = "01", reason = "r", '
    'evidence = "a.md#b"}]'
)


def test_inline_arrays_of_tables_are_accepted() -> None:
    assert len(PatchSet.from_bytes(f"{HEADER}{REGIONS}\n{PATCHES}\n".encode()).entries) == 1


@pytest.mark.parametrize(
    ("regions", "patches", "match"),
    [
        ('region = "x"', PATCHES, r"region must be a non-empty array of tables \(\[\[region\]\]\)"),
        ("region = []", PATCHES, "region must be a non-empty array"),
        ("region = [1]", PATCHES, "region must be a non-empty array"),
        (REGIONS, "patch = []", r"patch must be a non-empty array of tables \(\[\[patch\]\]\)"),
        (REGIONS, 'patch = [{address = 0x1004}, "x"]', "patch must be a non-empty array"),
    ],
)
def test_refuses_bad_arrays(regions: str, patches: str, match: str) -> None:
    with pytest.raises(PatchSetError, match=f"^a\\.toml: {match}"):
        PatchSet.from_bytes(f"{HEADER}{regions}\n{patches}\n".encode(), source="a.toml")


@pytest.mark.parametrize(
    ("regions", "entries", "match"),
    [
        ([(0x1000, 0x10), (0x100F, 0x10)], None, r"region 'r1000' overlaps region 'r100f'$"),
        ([(0x1000, 0)], None, r"region\[0\]: size 0x0 must be positive and stay below 0x100000000"),
        ([(0x1000, -1)], None, "size -0x1 must be positive"),
        ([(0xFFFFFFFF, 2)], None, "size 0x2 must be positive and stay below"),
        ([(-1, 2)], None, r"region\[0\]: start -0x1 is not a 32-bit address"),
        ([(1 << 32, 2)], None, "start 0x100000000 is not a 32-bit address"),
        (None, [(0x1004, "0102", "0a")], "expected is 2 bytes but replacement is 1"),
        (None, [(0x1004, "0102", "0102")], "replacement is identical to expected"),
        (None, [(0x1004, "", "01")], "expected must be a non-empty string"),
        (None, [(0x1004, "0g", "00")], "expected is not hex bytes: '0g'"),
        (None, [(0x1004, "00", "123")], "replacement is not hex bytes: '123'"),
        (None, [(0x0FFF, "0102", "0a0b")], r"patch\[0\]: 0xFFF\+2 is outside every declared"),
        (None, [(0x100F, "0102", "0a0b")], r"0x100F\+2 is outside every declared region"),
        (None, [(0x1004, "00", "01"), (0x2000, "00", "01")], r"patch\[1\]: 0x2000\+1"),
    ],
)
def test_refuses_inconsistent_regions_and_entries(
    regions: list[tuple[int, int]] | None,
    entries: list[tuple[int, str, str]] | None,
    match: str,
) -> None:
    with pytest.raises(PatchSetError, match=f"^s\\.toml: ((region|patch)\\[\\d\\]: )?{match}"):
        PatchSet.from_bytes(patch_set_toml(regions=regions, entries=entries), source="s.toml")


def test_entries_at_both_ends_of_a_region_and_in_a_second_region() -> None:
    entries = [(0x1000, "00", "01"), (0x100F, "00", "01"), (0x2000, "00000000", "00000001")]
    patch_set = PatchSet.from_bytes(
        patch_set_toml(regions=[(0x1000, 0x10), (0x2000, 4)], entries=entries)
    )
    assert [e.address for e in patch_set.entries] == [0x1000, 0x100F, 0x2000]


@pytest.mark.parametrize("address", ["true", "1.5", '"0x10"'])
def test_refuses_non_integer_addresses(address: str) -> None:
    with pytest.raises(PatchSetError, match="address must be an integer"):
        PatchSet.from_bytes(good(**{"address = 0x1004": f"address = {address}"}).encode())


@pytest.mark.parametrize(
    "link",
    [
        "/abs/NOTES.md#x",
        "../NOTES.md#x",
        "analysis/../../NOTES.md#x",
        "analysis/NOTES.txt#x",
        "analysis/NOTES.md",
        "analysis/NOTES.md#",
        "analysis/NOTES.md#a b",
        "https://example.com/NOTES.md#x",
        "analysis//NOTES.md#x",
    ],
)
def test_refuses_bad_evidence_links(link: str) -> None:
    match = r"must be a repository-relative 'path\.md#anchor' link"
    with pytest.raises(PatchSetError, match=match):
        PatchSet.from_bytes(patch_set_toml(evidence=link))


@pytest.mark.parametrize("link", ["NOTES.md#a", "a/b.c/N-1_x.md#3-dnr_code", "a/..b/c.md#x"])
def test_accepts_relative_evidence_links(link: str) -> None:
    assert PatchSet.from_bytes(patch_set_toml(evidence=link)).evidence_links() == (link,)


def test_find_overlap() -> None:
    assert find_overlap([]) is None
    assert find_overlap([(0, 2, "a"), (2, 4, "b")]) is None
    assert find_overlap([(2, 4, "b"), (0, 3, "a")]) == ("a", "b")
    assert find_overlap([(0, 1, "a"), (5, 9, "c"), (3, 6, "b")]) == ("b", "c")


@given(
    st.lists(
        st.tuples(st.integers(0, 0xFF), st.binary(min_size=1, max_size=8)),
        min_size=1,
        max_size=6,
    )
)
def test_round_trips_generated_entries(raw_entries: list[tuple[int, bytes]]) -> None:
    entries = [
        (0x1000 + offset, data.hex(), bytes(b ^ 0xFF for b in data).hex())
        for offset, data in raw_entries
    ]
    patch_set = PatchSet.from_bytes(patch_set_toml(regions=[(0x1000, 0x108)], entries=entries))
    assert [
        (e.address, (e.expected or b"").hex(), e.replacement.hex()) for e in patch_set.entries
    ] == (entries)


def test_accepts_the_edges_of_the_address_space() -> None:
    top = PatchSet.from_bytes(
        patch_set_toml(regions=[(0, 1), (0xFFFFFFFF, 1)], entries=[(0, "00", "01")])
    )
    assert [r.end for r in top.regions] == [1, 1 << 32]
    assert top.entries[0].address == 0


ASM = (
    '{ arch = "tic6x", asm = "\\tnop\\n", bytes = "00000000", '
    'assembler = "GNU assembler (GNU Binutils) 2.43.1" }'
)


def typed(expected: str = '"01 02 03 04"', replacement: str = '"0A0b0c0D"') -> PatchSet:
    return PatchSet.from_bytes(
        good(**{'"01 02 03 04"': expected, '"0A0b0c0D"': replacement}).encode(), source="t.toml"
    )


def test_typed_values() -> None:
    entry = typed("{ f32_le = 0.9971 }", "{ u16_be = [0x1234, 0x5678] }").entries[0]
    assert entry.expected == bytes.fromhex("f2417f3f")
    assert entry.replacement == bytes.fromhex("12345678")
    assert entry.assemblies == ()
    assert typed("{ u32_le = [1] }", "{ u32_le = 2 }").entries[0].replacement == b"\x02\0\0\0"


def test_asm_values_are_locked_bytes() -> None:
    patch_set = typed(replacement=ASM)
    entry = patch_set.entries[0]
    assert entry.replacement == b"\0\0\0\0"
    assert entry.assemblies == (
        Assembly(0x1004, "tic6x", "\tnop\n", b"\0\0\0\0", "GNU assembler (GNU Binutils) 2.43.1"),
    )
    assert patch_set.assemblers() == ("GNU assembler (GNU Binutils) 2.43.1",)
    assert typed().assemblers() == ()


def test_asm_symbols_and_both_sides() -> None:
    other = ASM.replace("2.43.1", "2.44").replace('"00000000"', '"01000000"')
    with_symbols = other.replace("bytes", "symbols = { b = 2, a_1 = 0x11800040 }, bytes")
    patch_set = typed(ASM, with_symbols)
    old, new = patch_set.entries[0].assemblies
    assert old.symbols == ()
    assert old.address == new.address == 0x1004
    assert new.symbols == (("a_1", 0x11800040), ("b", 2))
    assert patch_set.assemblers() == (
        "GNU assembler (GNU Binutils) 2.43.1",
        "GNU assembler (GNU Binutils) 2.44",
    )


def test_h8sx_asm_patches_main_only() -> None:
    raw = patch_set_toml(target="main", entries=[(0x1004, "0102", "0a0b")]).replace(
        b'replacement = "0a0b"',
        b'replacement = { arch = "h8300-sx", asm = "rts", bytes = "5470", '
        b'assembler = "GNU assembler (GNU Binutils) 2.43.1" }',
    )
    assert PatchSet.from_bytes(raw).entries[0].assemblies[0].arch == "h8300-sx"
    with pytest.raises(
        PatchSetError, match=r"arch 'h8300-sx' cannot patch dsp firmware \(use tic6x\)$"
    ):
        typed(replacement=ASM.replace('"tic6x"', '"h8300-sx"'))
    with pytest.raises(
        PatchSetError, match=r"arch 'tic6x' cannot patch main firmware \(use h8300-sx\)$"
    ):
        PatchSet.from_bytes(raw.replace(b'"h8300-sx"', b'"tic6x"'))


@pytest.mark.parametrize(
    ("replacement", "match"),
    [
        (
            "{ f32_le = 1.0, u16_le = 1 }",
            "a typed value has exactly one type key, not f32_le, u16_le$",
        ),
        ("{}", "a typed value has exactly one type key, not $"),
        ("{ f64 = [1.0] }", "unknown value type 'f64'"),
        ("{ u32_le = [] }", "u32_le needs at least one value$"),
        ("{ u32_le = -1 }", r"u32_le value -1 is outside 0\.\.4294967295$"),
        ("3", "replacement must be a non-empty string$"),
        (ASM.replace("bytes", "colour = 1, bytes"), r"unknown key\(s\) colour$"),
        (ASM.replace('arch = "tic6x", ', ""), r"missing key\(s\) arch$"),
        (ASM.replace('"tic6x"', "1"), "replacement: arch must be a non-empty string$"),
        (
            ASM.replace('"GNU assembler (GNU Binutils) 2.43.1"', "1"),
            "replacement: assembler must be",
        ),
        (ASM.replace('"tic6x"', '"arm"'), r"arch 'arm' cannot patch dsp firmware \(use tic6x\)$"),
        (
            ASM.replace("GNU assembler (GNU Binutils)", "gas"),
            "assembler 'gas 2.43.1' must be the first",
        ),
        (ASM.replace('"00000000"', '"0g"'), "bytes is not hex bytes: '0g'$"),
        (ASM.replace('"\\tnop\\n"', '""'), "asm must be a non-empty string$"),
        (ASM.replace("bytes", "symbols = 3, bytes"), "symbols must be a table of NAME = address$"),
        (ASM.replace("bytes", "symbols = { 1x = 3 }, bytes"), "symbols must be a table"),
        (ASM.replace("bytes", 'symbols = { "a b" = 3 }, bytes'), "symbols must be a table"),
        (ASM.replace("bytes", "symbols = { x = -3 }, bytes"), r"symbols: x -0x3 is not a 32-bit"),
        (ASM.replace("bytes", 'symbols = { x = "3" }, bytes'), "symbols: x must be an integer$"),
    ],
)
def test_refuses_bad_typed_and_asm_values(replacement: str, match: str) -> None:
    with pytest.raises(PatchSetError, match=rf"^t\.toml: patch\[0\]: (replacement: )?{match}"):
        typed(replacement=replacement)


def test_typed_lengths_must_still_match() -> None:
    with pytest.raises(PatchSetError, match=r"expected is 4 bytes but replacement is 2$"):
        typed(replacement="{ u16_le = 1 }")


def test_sections_parse_with_and_without_patches() -> None:
    patch_set = PatchSet.from_bytes(
        patch_set_toml(entries=[], sections=[(0x1008, "aabbccdd", 0x1000), (0x100C, "00", None)])
    )
    assert patch_set.entries == ()
    assert patch_set.sections == (
        NewSection(0x1008, b"\xaa\xbb\xcc\xdd", 0x1000, "new code", "notes/N.md#verified-section"),
        NewSection(0x100C, b"\x00", None, "new code", "notes/N.md#verified-section"),
    )
    assert patch_set.sections[0].end == 0x100C
    both = PatchSet.from_bytes(patch_set_toml(sections=[(0x1008, "00", None)]))
    assert len(both.entries) == len(both.sections) == 1


def test_section_data_takes_typed_and_asm_values() -> None:
    raw = patch_set_toml(entries=[], sections=[(0x1008, "PLACEHOLDER", None)])
    asm = ASM.replace('"00000000"', '"01000000"').encode()
    patch_set = PatchSet.from_bytes(raw.replace(b'"PLACEHOLDER"', asm))
    (section,) = patch_set.sections
    assert section.data == b"\x01\0\0\0"
    assert section.assemblies[0].address == 0x1008
    assert patch_set.assemblers() == ("GNU assembler (GNU Binutils) 2.43.1",)
    typed_raw = raw.replace(b'"PLACEHOLDER"', b"{ u32_le = 7 }")
    assert PatchSet.from_bytes(typed_raw).sections[0].data == b"\x07\0\0\0"


def test_section_evidence_is_collected() -> None:
    raw = patch_set_toml(entries=[], sections=[(0x1008, "00", None)], evidence="a.md#x")
    head, tail = raw.rsplit(b'evidence = "a.md#x"', 1)  # the section's own evidence
    changed = head + b'evidence = "b.md#y"' + tail
    assert PatchSet.from_bytes(changed).evidence_links() == ("a.md#x", "b.md#y")


def test_needs_a_patch_or_a_section() -> None:
    with pytest.raises(
        PatchSetError,
        match=(
            r"^s\.toml: needs at least one \[\[patch\]\], \[\[section\]\], "
            r"\[\[image\]\], \[\[generated\]\] or \[\[repack\]\]$"
        ),
    ):
        PatchSet.from_bytes(patch_set_toml(entries=[]), source="s.toml")


@pytest.mark.parametrize(
    ("sections", "match"),
    [
        ([(0x1010, "00", None)], r"0x1010\+1 is outside every declared region$"),
        ([(0x100F, "0000", None)], r"0x100F\+2 is outside every declared region$"),
        ([(0x1004, "00", 0x1004)], "extends 0x1004 must be below the new bytes at 0x1004$"),
        ([(0x1004, "00", 0x2000)], "extends 0x2000 must be below"),
        ([(0x1004, "00", -1)], "extends -0x1 is not a 32-bit address$"),
        ([(0x1004, "", None)], "data must be a non-empty string$"),
    ],
)
def test_refuses_bad_sections(sections: list[tuple[int, str, int | None]], match: str) -> None:
    with pytest.raises(PatchSetError, match=rf"^s\.toml: section\[0\]: {match}"):
        PatchSet.from_bytes(patch_set_toml(entries=[], sections=sections), source="s.toml")


def test_refuses_unknown_section_keys() -> None:
    raw = patch_set_toml(entries=[], sections=[(0x1004, "00", None)])
    with pytest.raises(PatchSetError, match=r"section\[0\]: unknown key\(s\) colour$"):
        PatchSet.from_bytes(raw.replace(b'reason = "new code"', b'reason = "x"\ncolour = 1'))
    with pytest.raises(PatchSetError, match=r"section\[0\]: missing key\(s\) reason$"):
        PatchSet.from_bytes(raw.replace(b'reason = "new code"\n', b""))
    display = patch_set_toml(target="display", entries=[], sections=[(0x1004, "00", None)])
    asm = '{ arch = "sh2a", asm = "\\t.byte 0\\n", bytes = "00", assembler = "GNU assembler x" }'
    with pytest.raises(PatchSetError, match=r"section\[0\]: display section data must be an asm"):
        PatchSet.from_bytes(display)
    (section,) = PatchSet.from_bytes(
        display.replace(b'data = "00"', f"data = {asm}".encode())
    ).sections
    assert (section.address, section.data, section.extends) == (0x1004, b"\x00", None)
    extends = patch_set_toml(target="display", entries=[], sections=[(0x1004, "00", 0x1000)])
    with pytest.raises(PatchSetError, match=r"extends is DSP-only; MAIN and display sections"):
        PatchSet.from_bytes(extends)


def test_main_sections_parse_but_cannot_extend() -> None:
    main = PatchSet.from_bytes(
        patch_set_toml(target="main", entries=[], sections=[(0x1004, "00", None)])
    )
    assert main.sections == (
        NewSection(0x1004, b"\x00", None, "new code", "notes/N.md#verified-section"),
    )
    extends = patch_set_toml(target="main", entries=[], sections=[(0x1004, "00", 0x1000)])
    with pytest.raises(
        PatchSetError,
        match=r"^s\.toml: section\[0\]: extends is DSP-only; MAIN and display sections always",
    ):
        PatchSet.from_bytes(extends, source="s.toml")


@pytest.mark.parametrize(
    ("old", "new", "match"),
    [
        (b"address = 4100", b'address = "x"', r"section\[0\]: address must be an integer"),
        (b'reason = "new code"', b"reason = 1", r"section\[0\]: reason must be a non-empty"),
        (b'evidence = "notes/N.md#verified-section"\n', b'evidence = ""\n', r"section\[0\]: "),
    ],
)
def test_section_errors_name_the_section(old: bytes, new: bytes, match: str) -> None:
    raw = patch_set_toml(entries=[], sections=[(0x1004, "00", None)])
    head, sep, tail = raw.rpartition(old)
    assert sep
    with pytest.raises(PatchSetError, match=match):
        PatchSet.from_bytes(head + new + tail, source="s.toml")


def test_section_must_be_an_array_of_tables() -> None:
    raw = b"section = 1\n" + patch_set_toml(entries=[])
    with pytest.raises(PatchSetError, match=r"^s\.toml: section must be a non-empty array"):
        PatchSet.from_bytes(raw, source="s.toml")


def test_reserves_parse_and_carry_evidence() -> None:
    raw = patch_set_toml(reserves=[(0x1008, 8)], evidence="a.md#x")
    head, tail = raw.rsplit(b'evidence = "a.md#x"', 1)  # the reserve's own evidence
    patch_set = PatchSet.from_bytes(head + b'evidence = "b.md#y"' + tail)
    assert patch_set.reserves == (Reserve(0x1008, 8, "state", "b.md#y"),)
    assert patch_set.reserves[0].end == 0x1010
    assert patch_set.evidence_links() == ("a.md#x", "b.md#y")
    assert PatchSet.from_bytes(patch_set_toml()).reserves == ()


def test_a_reserve_alone_is_not_a_change() -> None:
    with pytest.raises(
        PatchSetError, match=r"needs at least one \[\[patch\]\], .* or \[\[repack\]\]$"
    ):
        PatchSet.from_bytes(patch_set_toml(entries=[], reserves=[(0x1008, 4)]))


@pytest.mark.parametrize(
    ("reserve", "match"),
    [
        ((0x1008, 0), r"0x1008\+0x0 must be non-empty and word-aligned$"),
        ((0x1008, -4), r"0x1008\+-0x4 must be non-empty and word-aligned$"),
        ((0x1006, 4), r"0x1006\+0x4 must be non-empty and word-aligned$"),
        ((0x1008, 6), r"0x1008\+0x6 must be non-empty and word-aligned$"),
        ((0x100C, 8), r"0x100C\+0x8 is outside every declared region$"),
        ((0x0FFC, 8), r"0xFFC\+0x8 is outside every declared region$"),
        ((-4, 4), r"address -0x4 is not a 32-bit address$"),
    ],
)
def test_refuses_bad_reserves(reserve: tuple[int, int], match: str) -> None:
    with pytest.raises(PatchSetError, match=rf"^s\.toml: reserve\[0\]: {match}"):
        PatchSet.from_bytes(patch_set_toml(reserves=[reserve]), source="s.toml")


def test_reserve_keys_and_target() -> None:
    raw = patch_set_toml(reserves=[(0x1008, 4)])
    with pytest.raises(PatchSetError, match=r"reserve\[0\]: unknown key\(s\) colour$"):
        PatchSet.from_bytes(raw.replace(b'reason = "state"', b'reason = "x"\ncolour = 1'))
    with pytest.raises(PatchSetError, match=r"reserve\[0\]: missing key\(s\) reason$"):
        PatchSet.from_bytes(raw.replace(b'reason = "state"\n', b""))
    with pytest.raises(PatchSetError, match=r"reserve\[0\]: size must be an integer$"):
        PatchSet.from_bytes(raw.replace(b"size = 4", b'size = "4"'))
    for target in ("main", "display"):
        with pytest.raises(
            PatchSetError,
            match=r"reserve\[0\]: reserve is DSP-only \(run-time RAM for new DSP code\)$",
        ):
            PatchSet.from_bytes(patch_set_toml(target=target, reserves=[(0x1008, 4)]))


@pytest.mark.parametrize(
    ("old", "new", "match"),
    [
        (b'reason = "state"', b"reason = 3", r"reserve\[0\]: reason must be a non-empty"),
        (b'evidence = "notes/N.md#verified-section"\n', b'evidence = ""\n', r"reserve\[0\]: "),
    ],
)
def test_reserve_errors_name_the_source(old: bytes, new: bytes, match: str) -> None:
    raw = patch_set_toml(reserves=[(0x1008, 4)])
    head, tail = raw.rsplit(old, 1)
    with pytest.raises(PatchSetError, match=rf"^s\.toml: {match}"):
        PatchSet.from_bytes(head + new + tail, source="s.toml")


def test_reserve_must_be_tables() -> None:
    raw = b"reserve = 3\n" + patch_set_toml()
    with pytest.raises(PatchSetError, match=r"^s\.toml: reserve must be"):
        PatchSet.from_bytes(raw, source="s.toml")


def _hashed(raw: bytes, old: str) -> bytes:
    """``raw`` with ``expected = "<old>"`` given as ``expected_sha256`` instead."""
    digest = known_files.sha256(bytes.fromhex(old))
    return raw.replace(f'expected = "{old}"'.encode(), f'expected_sha256 = "{digest}"'.encode())


def test_expected_sha256_stands_in_for_the_stock_bytes() -> None:
    old = "00" * 40
    raw = patch_set_toml(regions=[(0x1000, 0x40)], entries=[(0x1004, old, "01" * 40)])
    (entry,) = PatchSet.from_bytes(_hashed(raw, old)).entries
    assert entry.expected is None
    assert entry.expected_sha256 == entry.expected_digest == known_files.sha256(bytes(40))
    assert entry.holds(bytes(40))
    assert not entry.holds(bytes(39) + b"\x01")
    (short,) = PatchSet.from_bytes(patch_set_toml(entries=[(0x1004, "0a", "0b")])).entries
    assert short.expected_sha256 is None
    assert short.expected_digest == known_files.sha256(b"\x0a")
    assert short.holds(b"\x0a")
    assert not short.holds(b"\x0b")


def test_expected_is_capped_at_32_bytes() -> None:
    fits = patch_set_toml(regions=[(0x1000, 0x40)], entries=[(0x1000, "00" * 32, "01" * 32)])
    assert len(PatchSet.from_bytes(fits).entries[0].replacement) == 32
    over = patch_set_toml(regions=[(0x1000, 0x40)], entries=[(0x1000, "00" * 33, "01" * 33)])
    with pytest.raises(
        PatchSetError,
        match=r"^s\.toml: patch\[0\]: expected spells out 33 stock bytes, more than 32: give "
        r"expected_sha256 \(their SHA-256\) instead$",
    ):
        PatchSet.from_bytes(over, source="s.toml")


OLD_SHA = known_files.sha256(b"\x01\x02")
NEW_SHA = known_files.sha256(b"\x0a\x0b")


@pytest.mark.parametrize(
    ("line", "address", "match"),
    [
        (f'expected = "0102"\nexpected_sha256 = "{OLD_SHA}"', 0x1004, r"give expected or .*one\)"),
        ("", 0x1004, r"give expected or expected_sha256 \(exactly one\)"),
        ('expected_sha256 = "AB"', 0x1004, "expected_sha256 must be a lower-case hex SHA-256"),
        (f'expected_sha256 = "{NEW_SHA}"', 0x1004, r"replacement is identical to expected"),
        (f'expected_sha256 = "{OLD_SHA}"', 0x100F, r"0x100F\+2 is outside every declared region"),
    ],
)
def test_refuses_a_bad_expected_sha256(line: str, address: int, match: str) -> None:
    raw = patch_set_toml(entries=[(address, "0102", "0a0b")])
    raw = raw.replace(b'expected = "0102"', line.encode())
    with pytest.raises(PatchSetError, match=rf"^s\.toml: patch\[0\]: {match}"):
        PatchSet.from_bytes(raw, source="s.toml")
