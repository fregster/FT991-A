import json
from collections.abc import Callable
from dataclasses import replace

import pytest

from builders import SYNTHETIC_PREAMBLE, make_dat, make_sfl, patch_set_toml
from ft991a import __version__, known_files, preflight, sfl, srec
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import L2_START, DspFirmware
from ft991a.errors import PatchError
from ft991a.known_files import Kind, KnownFile, Model, Origin
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet, Region
from ft991a.preflight import Report, Status

LOAD = 0x0C000000
TFT = (0x0C000800).to_bytes(4, "big") + (0xFFF80400).to_bytes(4, "big") + bytes(0x4000 - 8)
TFT_REGION = (0x0C001000, 0x100)
NOP = (0x0C001000, "0000", "0009")


def pin(  # noqa: PLR0913 - keyword knobs for test data
    monkeypatch: pytest.MonkeyPatch,
    raw: bytes,
    kind: Kind,
    *,
    origin: Origin = Origin.YAESU,
    verified: bool = True,
    model: Model = Model.FT991A,
) -> None:
    known = KnownFile(
        known_files.sha256(raw), kind, origin, "STOCK", "V9.99", "test", verified, model=model
    )
    monkeypatch.setattr(known_files, "_BY_HASH", {known.sha256: known})


def a_set(  # noqa: PLR0913 - keyword knobs for test data
    base: bytes,
    target: str,
    regions: list[tuple[int, int]],
    entries: list[tuple[int, str, str]],
    *,
    name: str = "test-set",
    base_sha: str | None = None,
) -> PatchSet:
    sha = base_sha if base_sha is not None else known_files.sha256(base)
    return PatchSet.from_bytes(
        patch_set_toml(base=sha, target=target, name=name, regions=regions, entries=entries)
    )


def built(
    monkeypatch: pytest.MonkeyPatch,
    base: bytes,
    kind: Kind,
    regions: list[tuple[int, int]],
    entries: list[tuple[int, str, str]],
) -> tuple[bytes, list[PatchSet], bytes]:
    pin(monkeypatch, base, kind)
    sets = [a_set(base, str(kind), regions, entries)]
    result = apply_patch_sets(base, sets)
    return result.image, sets, result.manifest


def statuses(report: Report) -> dict[str, Status]:
    return {check.ident: check.status for check in report.checks}


def detail(report: Report, ident: str) -> str:
    return next(check.detail for check in report.checks if check.ident == ident)


def poke(raw: bytes, address: int, data: bytes) -> bytes:
    offset = address - LOAD
    return raw[:offset] + data + raw[offset + len(data) :]


# --------------------------------------------------------------------------- display


@pytest.fixture
def tft(monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, list[PatchSet], bytes]:
    return built(monkeypatch, TFT, Kind.DISPLAY, [TFT_REGION], [NOP])


def test_a_clean_display_build_passes(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    report = preflight.run(image, TFT, sets, manifest)
    assert report.passed
    assert list(statuses(report)) == [
        "G1",
        "G2",
        "G3",
        "G4",
        "T1",
        "T2",
        "T3",
        "T4",
        "T5",
        "T6",
        "T7",
    ]
    assert set(statuses(report).values()) == {Status.PASS}
    assert report.target is Kind.DISPLAY
    assert report.changes == ((0x0C001001, 0x0C001002),)
    assert report.image_sha256 == known_files.sha256(image)
    assert report.stock_sha256 == known_files.sha256(TFT)
    assert report.manifest_sha256 == known_files.sha256(manifest)
    assert report.patch_sets == (("test-set", sets[0].sha256),)
    assert detail(report, "G1") == f"Yaesu STOCK V9.99, provenance verified, {sets[0].base}"
    assert detail(report, "G2") == f"rebuilt byte for byte: {known_files.sha256(image)}"
    assert detail(report, "G3") == (
        f"output, base and patch-set hashes match (built by ft991a {__version__})"
    )
    assert detail(report, "G4") == "1 bytes in 1 ranges, all inside the 1 declared regions"
    assert detail(report, "T1") == "0x4000 bytes, the same as stock"
    assert detail(report, "T2") == "PC, SP = 0x0C000800, 0xFFF80400, as stock"
    assert detail(report, "T3") == "no byte changed in 0x0C002A84-0x0C002F33"
    assert detail(report, "T6") == (
        "no new mov.l literal in 0x00000000-0x03FFFFFF outside image data"
    )
    assert detail(report, "T7") == "no [[image]], [[generated]] or [[repack]] records"


def test_markdown_report(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    text = preflight.run(image, TFT, sets, manifest).to_markdown("x|y.bin", "stock.bin")
    tft_src = "flash-tft §4.3; display_options §12"
    rows = [
        (
            "G1",
            "base identified",
            "flash-* §2; known_files",
            f"Yaesu STOCK V9.99, provenance verified, {known_files.sha256(TFT)}",
        ),
        (
            "G2",
            "rebuild matches",
            "flash-main/dsp §2 (`ft991a build`)",
            f"rebuilt byte for byte: {known_files.sha256(image)}",
        ),
        (
            "G3",
            "manifest matches",
            "flash-main/dsp §2 (manifest)",
            f"output, base and patch-set hashes match (built by ft991a {__version__})",
        ),
        (
            "G4",
            "diff confined to declared regions",
            "flash-tft §4.3; display_options §6.4",
            "1 bytes in 1 ranges, all inside the 1 declared regions",
        ),
        ("T1", "size equals stock", tft_src, "0x4000 bytes, the same as stock"),
        ("T2", "reset vectors intact", tft_src, "PC, SP = 0x0C000800, 0xFFF80400, as stock"),
        (
            "T3",
            "vectors and flash driver unchanged",
            tft_src,
            "no byte changed in 0x0C002A84-0x0C002F33",
        ),
        (
            "T4",
            "no new reference into the flash driver",
            tft_src,
            "no new aligned word, branch or mov.l literal reaches the driver",
        ),
        (
            "T5",
            "no new literal into 0x20000000-0x23FFFFFF",
            tft_src,
            "no new mov.l literal in 0x20000000-0x23FFFFFF or the driver",
        ),
        (
            "T6",
            "new literals into 0x00000000-0x03FFFFFF",
            tft_src,
            "no new mov.l literal in 0x00000000-0x03FFFFFF outside image data",
        ),
        (
            "T7",
            "derived and repacked images",
            "analysis/tft/images.md",
            "no [[image]], [[generated]] or [[repack]] records",
        ),
    ]
    assert text == "\n".join(
        [
            "## ft991a preflight: PASS",
            "",
            "| input | value |",
            "|---|---|",
            f"| tool | ft991a {__version__} |",
            "| target | display |",
            f"| image | `x\\|y.bin` `{known_files.sha256(image)}` |",
            f"| stock | `stock.bin` `{known_files.sha256(TFT)}` |",
            f"| patch set | `test-set` `{sets[0].sha256}` |",
            f"| manifest | `{known_files.sha256(manifest)}` |",
            "",
            "| ID | check | source | result | detail |",
            "|---|---|---|---|---|",
            *(f"| {i} | {t} | {src} | **PASS** | {d} |" for i, t, src, d in rows),
            "",
            (
                "Changed byte ranges: 1 bytes in 1 ranges. Ranges less than 16 bytes apart are "
                "shown merged, with the count of changed bytes in each."
            ),
            "",
            "- `0x0C001001`-`0x0C001001`: 1 of 1 bytes changed",
            "",
        ]
    )
    lines = text.splitlines()
    assert lines[0] == "## ft991a preflight: PASS"
    assert f"| tool | ft991a {__version__} |" in lines
    assert "| target | display |" in lines
    assert f"| image | `x\\|y.bin` `{known_files.sha256(image)}` |" in lines
    assert f"| stock | `stock.bin` `{known_files.sha256(TFT)}` |" in lines
    assert f"| patch set | `test-set` `{sets[0].sha256}` |" in lines
    assert f"| manifest | `{known_files.sha256(manifest)}` |" in lines
    assert "| ID | check | source | result | detail |" in lines
    assert any(line.startswith("| T4 | no new reference into the flash driver |") for line in lines)
    assert "**PASS** | 0x4000 bytes, the same as stock |" in text
    assert "Changed byte ranges: 1 bytes in 1 ranges." in text
    assert lines[-1] == "- `0x0C001001`-`0x0C001001`: 1 of 1 bytes changed"
    assert text.endswith("changed\n")


def test_markdown_merges_close_ranges_and_marks_failures() -> None:
    checks = (preflight.Check("X1", "a", "b", Status.FAIL, "two\nlines"),)
    spans = ((0x10, 0x12), (0x21, 0x22), (0x32, 0x33), (0x40, 0x41))
    report = Report(Kind.DSP, "i", "s", (), "m", checks, spans)
    text = report.to_markdown("i", "s")
    assert text.startswith("## ft991a preflight: FAIL\n")
    assert "| X1 | a | b | **FAIL** | two lines |" in text
    assert "- `0x00000010`-`0x00000021`: 3 of 18 bytes changed" in text
    assert "- `0x00000032`-`0x00000040`: 2 of 15 bytes changed" in text
    assert "less than 16 bytes apart" in text
    unparsed = replace(report, changes=None).to_markdown("i", "s")
    assert unparsed.endswith("Changed byte ranges: not available (a file did not parse).\n")


def test_warnings_do_not_fail_a_report() -> None:
    warn = preflight.Check("T6", "a", "b", Status.WARN, "c")
    assert Report(Kind.DISPLAY, "i", "s", (), "m", (warn,), ()).passed


def test_a_new_low_literal_is_listed_as_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = [(0x0C001000, "0000000000000000", "d000000000001234"), (0x0C001012, "0000", "d1ff")]
    image, sets, manifest = built(monkeypatch, TFT, Kind.DISPLAY, [TFT_REGION], entries)
    report = preflight.run(image, TFT, sets, manifest)
    assert report.passed
    assert statuses(report)["T6"] is Status.WARN
    assert detail(report, "T6") == (
        "2 new, review each: mov.l at 0x0C001000 loads 0x00001234 (literal at 0x0C001004), "
        "mov.l at 0x0C001012 loads 0x00000000 (literal at 0x0C001410)"
    )
    monkeypatch.setattr(preflight, "LOW_WINDOW_SEVERITY", Status.FAIL)
    assert not preflight.run(image, TFT, sets, manifest).passed


def test_a_literal_past_the_end_is_not_a_literal(
    tft: tuple[bytes, list[PatchSet], bytes],
) -> None:
    image, sets, manifest = tft
    image = poke(image, 0x0C003FFE, b"\xd0\x00")
    assert statuses(preflight.run(image, TFT, sets, manifest))["T6"] is Status.PASS


def test_size_vectors_and_driver(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    grown = preflight.run(image + bytes(4), TFT, sets, manifest)
    assert detail(grown, "T1") == "0x4004 bytes; stock is 0x4000"
    assert detail(grown, "G4") == "outside every declared region: 0x0C004000-0x0C004003"
    assert statuses(grown)["G2"] is Status.FAIL
    assert grown.changes == ((0x0C001001, 0x0C001002), (0x0C004000, 0x0C004004))

    moved = preflight.run(poke(image, LOAD + 4, b"\xff\xf8\x04\x04"), TFT, sets, manifest)
    assert detail(moved, "T2") == (
        "PC, SP are 0x0C000800, 0xFFF80404; stock is 0x0C000800, 0xFFF80400"
    )
    assert detail(moved, "T3") == "changed: 0x0C000000-0x0C000007 (the reset PC and stack pointer)"
    empty = preflight.run(b"", TFT, sets, manifest)
    assert detail(empty, "T2") == "PC, SP are missing; stock is 0x0C000800, 0xFFF80400"

    driver = preflight.run(poke(image, 0x0C002F33, b"\x01"), TFT, sets, manifest)
    assert statuses(driver)["T3"] is Status.FAIL
    assert "0x0C002A84-0x0C002F33 (the dead NOR-flash" in detail(driver, "T3")
    assert statuses(driver)["T2"] is Status.PASS


@pytest.mark.parametrize("extra", [b"\x01", b"\x01\x02", b"\x01\x02\x03"])
def test_odd_sizes_are_checked_not_crashed(
    tft: tuple[bytes, list[PatchSet], bytes], extra: bytes
) -> None:
    image, sets, manifest = tft
    report = preflight.run(image + extra, TFT, sets, manifest)
    assert detail(report, "T1") == f"0x{0x4000 + len(extra):X} bytes; stock is 0x4000"
    assert statuses(report)["T4"] is Status.PASS
    assert report.changes == ((0x0C001001, 0x0C001002), (0x0C004000, 0x0C004000 + len(extra)))


def test_the_vectors_must_be_the_stock_values(monkeypatch: pytest.MonkeyPatch) -> None:
    odd = (0x0C000804).to_bytes(4, "big") + TFT[4:]
    image, sets, manifest = built(monkeypatch, odd, Kind.DISPLAY, [TFT_REGION], [NOP])
    report = preflight.run(image, odd, sets, manifest)
    assert statuses(report)["T2"] is Status.FAIL
    assert statuses(report)["T3"] is Status.PASS


@pytest.mark.parametrize(
    ("address", "data", "found"),
    [
        (0x0C001010, "0c002b00", "word at 0x0C001010 = 0x0C002B00"),
        (0x0C002000, "a57e", "0xA57E at 0x0C002000 branches to 0x0C002B00"),
        (0x0C003000, "ad7e", "0xAD7E at 0x0C003000 branches to 0x0C002B00"),
        (0x0C003002, "ad3f", "0xAD3F at 0x0C003002 branches to 0x0C002A84"),
        (0x0C002B04, "89bf", "0x89BF at 0x0C002B04 branches to 0x0C002A86"),
        (0x0C002A00, "8940", "0x8940 at 0x0C002A00 branches to 0x0C002A84"),
        (0x0C002F80, "8dbe", "0x8DBE at 0x0C002F80 branches to 0x0C002F00"),
        (0x0C002F82, "8bbe", "0x8BBE at 0x0C002F82 branches to 0x0C002F02"),
        (0x0C002F84, "8fbe", "0x8FBE at 0x0C002F84 branches to 0x0C002F04"),
        (0x0C002F86, "b001", "0xB001 at 0x0C002F86 branches to 0x0C002F8C"),
    ],
)
def test_new_references_into_the_driver_fail(
    tft: tuple[bytes, list[PatchSet], bytes], address: int, data: str, found: str
) -> None:
    image, sets, manifest = tft
    report = preflight.run(poke(image, address, bytes.fromhex(data)), TFT, sets, manifest)
    driver = found.endswith(("2B00", "2A84", "2A86", "2F00", "2F02", "2F04"))
    assert statuses(report)["T4"] is (Status.FAIL if driver else Status.PASS)
    if driver:
        assert detail(report, "T4") == f"new: {found}"
    else:
        assert detail(report, "T4") == (
            "no new aligned word, branch or mov.l literal reaches the driver"
        )


def test_literals_into_the_driver_and_the_flash_window(
    tft: tuple[bytes, list[PatchSet], bytes],
) -> None:
    image, sets, manifest = tft
    window = poke(poke(image, 0x0C001020, b"\xd0\x01\xd1\x01"), 0x0C001028, b"\x20\x00\x0a\xaa")
    report = preflight.run(window, TFT, sets, manifest)
    assert statuses(report)["T4"] is Status.PASS
    assert detail(report, "T5") == (
        "new: mov.l at 0x0C001020 loads 0x20000AAA (literal at 0x0C001028), "
        "mov.l at 0x0C001022 loads 0x20000AAA (literal at 0x0C001028)"
    )
    driver = poke(poke(image, 0x0C001020, b"\xd0\x01"), 0x0C001028, b"\x0c\x00\x2a\x90")
    report = preflight.run(driver, TFT, sets, manifest)
    assert detail(report, "T4") == (
        "new: word at 0x0C001028 = 0x0C002A90, "
        "mov.l at 0x0C001020 loads 0x0C002A90 (literal at 0x0C001028)"
    )
    assert statuses(report)["T5"] is Status.FAIL
    assert statuses(report)["T6"] is Status.PASS
    assert detail(preflight.run(image, TFT, sets, manifest), "T5") == (
        "no new mov.l literal in 0x20000000-0x23FFFFFF or the driver"
    )


def test_references_stock_already_has_are_not_new(monkeypatch: pytest.MonkeyPatch) -> None:
    stock = poke(TFT, 0x0C001F00, bytes.fromhex("0c002b00d0ffa5fb"))
    image, sets, manifest = built(monkeypatch, stock, Kind.DISPLAY, [TFT_REGION], [NOP])
    report = preflight.run(image, stock, sets, manifest)
    assert report.passed
    assert set(statuses(report).values()) == {Status.PASS}


def test_long_lists_are_shortened(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    for index in range(10):
        image = poke(image, 0x0C003000 + 4 * index, b"\x0c\x00\x2b\x00")
    report = preflight.run(image, TFT, sets, manifest)
    assert detail(report, "T4").endswith("= 0x0C002B00 and 2 more")
    assert detail(report, "T4").count("word at") == 8
    nine = poke(image, 0x0C003024, bytes(4))
    assert detail(preflight.run(nine, TFT, sets, manifest), "T4").endswith(" and 1 more")
    eight = poke(image, 0x0C003020, bytes(8))
    assert "more" not in detail(preflight.run(eight, TFT, sets, manifest), "T4")
    assert detail(report, "G4").startswith("outside every declared region: 0x0C003000-0x0C003000, ")
    assert detail(report, "G4").endswith(" and 12 more")


def test_changes_cross_chunks_and_reach_the_end(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    edited = poke(poke(image, 0x0C000FFF, b"\x01\x01"), 0x0C003FFF, b"\x01")
    edited = poke(poke(edited, 0x0C001FFF, b"\x01"), LOAD, b"\x0d")
    report = preflight.run(edited, TFT, sets, manifest)
    assert report.changes == (
        (LOAD, LOAD + 1),
        (0x0C000FFF, 0x0C001002),
        (0x0C001FFF, 0x0C002000),
        (0x0C003FFF, 0x0C004000),
    )
    shorter = preflight.run(image[:-4], TFT, sets, manifest)
    assert shorter.changes == ((0x0C001001, 0x0C001002), (0x0C003FFC, 0x0C004000))


def test_outside_subtracts_overlapping_regions() -> None:
    regions = [Region("a", 2, 2, "e"), Region("b", 3, 3, "e"), Region("c", 8, 1, "e")]
    regions += [Region("d", 20, 1, "e"), Region("z", 0, 1, "e")]
    assert preflight._outside([(1, 10)], regions) == [(1, 2), (6, 8), (9, 10)]  # noqa: SLF001
    assert preflight._outside([(2, 4), (5, 6)], regions) == []  # noqa: SLF001
    assert preflight._outside([(30, 31)], regions) == [(30, 31)]  # noqa: SLF001


# --------------------------------------------------------------------------- base and manifest


def test_base_problems(monkeypatch: pytest.MonkeyPatch) -> None:
    image, sets, manifest = built(monkeypatch, TFT, Kind.DISPLAY, [TFT_REGION], [NOP])
    pin(monkeypatch, TFT, Kind.DISPLAY, origin=Origin.THIRD_PARTY, verified=False)
    report = preflight.run(image, TFT, sets, manifest)
    assert detail(report, "G1") == (
        "stock STOCK V9.99 is not a Yaesu file; stock STOCK V9.99 has unverified provenance"
    )
    assert statuses(report)["G2"] is Status.FAIL
    assert detail(report, "G2").startswith("could not check: base STOCK V9.99 is not Yaesu")

    monkeypatch.setattr(known_files, "_BY_HASH", {})
    report = preflight.run(image, TFT, sets, manifest)
    assert detail(report, "G1") == f"stock {sets[0].base} is not pinned in known_files"
    assert report.target is Kind.DISPLAY

    other = a_set(TFT, "display", [TFT_REGION], [NOP], name="other", base_sha="b" * 64)
    third = a_set(TFT, "display", [TFT_REGION], [NOP], name="third", base_sha="b" * 64)
    pin(monkeypatch, TFT, Kind.DISPLAY)
    report = preflight.run(image, TFT, [*sets, other, third], manifest)
    assert detail(report, "G1") == "patch sets other, third name a different base"


def test_a_stock_file_of_another_radio(monkeypatch: pytest.MonkeyPatch) -> None:
    image, sets, manifest = built(monkeypatch, TFT, Kind.DISPLAY, [TFT_REGION], [NOP])
    pin(monkeypatch, TFT, Kind.DISPLAY, model=Model.FTDX10)
    report = preflight.run(image, TFT, sets, manifest)
    assert statuses(report)["G1"] is Status.FAIL
    assert detail(report, "G1") == f"stock STOCK V9.99 is {Model.FTDX10} firmware"


def test_a_stock_file_of_another_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    image, sets, manifest = built(monkeypatch, TFT, Kind.DISPLAY, [TFT_REGION], [NOP])
    pin(monkeypatch, TFT, Kind.MAIN)
    second = a_set(TFT, "display", [TFT_REGION], [NOP], name="second")
    report = preflight.run(image, TFT, [*sets, second], manifest)
    assert report.target is Kind.MAIN
    assert detail(report, "G1") == "patch sets second, test-set do not target main"
    assert detail(report, "M1").startswith("could not check: ")
    pin(monkeypatch, TFT, Kind.UPDATER)
    report = preflight.run(image, TFT, sets, manifest)
    assert report.target is Kind.DISPLAY
    assert detail(report, "G1") == "stock is updater, but the patch sets target display"


def test_the_target_must_be_known(monkeypatch: pytest.MonkeyPatch) -> None:
    dsp = a_set(TFT, "dsp", [(0x1000, 0x10)], [(0x1004, "0102", "0a0b")])
    sets = [a_set(TFT, "display", [TFT_REGION], [NOP]), dsp]
    monkeypatch.setattr(known_files, "_BY_HASH", {})
    with pytest.raises(
        PatchError, match="cannot tell the target: the patch sets name display, dsp"
    ):
        preflight.run(TFT, TFT, sets, b"")
    with pytest.raises(PatchError, match=r"^no patch sets given$"):
        preflight.run(TFT, TFT, [], b"")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda _: b"not json", "not a build manifest: JSONDecodeError"),
        (lambda _: b"[]", "not a build manifest: TypeError"),
        (lambda m: {**m, "tool": {}}, "not a build manifest: KeyError('version')"),
        (
            lambda m: {**m, "output": {"sha256": "0"}},
            "output.sha256 is 0, not the image's hash",
        ),
        (
            lambda m: {**m, "base": {"sha256": "1"}, "patch_sets": []},
            (
                "base.sha256 is 1, not the stock file's hash; its patch_sets are not the patch "
                "sets given"
            ),
        ),
    ],
)
def test_manifest_problems(
    tft: tuple[bytes, list[PatchSet], bytes],
    change: Callable[[dict[str, object]], object],
    message: str,
) -> None:
    image, sets, manifest = tft
    changed = change(json.loads(manifest))
    raw = changed if isinstance(changed, bytes) else json.dumps(changed).encode()
    report = preflight.run(image, TFT, sets, raw)
    assert statuses(report)["G3"] is Status.FAIL
    assert detail(report, "G3").startswith(message)
    assert statuses(report)["G2"] is Status.PASS


def test_a_rebuild_that_differs(tft: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = tft
    other = poke(image, 0x0C001003, b"\x09")
    report = preflight.run(other, TFT, sets, manifest)
    assert detail(report, "G2") == (
        f"the rebuild is {known_files.sha256(image)}, but the image is {known_files.sha256(other)}"
    )


# --------------------------------------------------------------------------- MAIN

VECTORS = bytes.fromhex("000006cc000004000000040000000000")
MAIN = make_sfl([(0x0, VECTORS), (0x1000, bytes(range(16)))])
MAIN_ENTRY = (0x1004, "0405", "0a0b")


def sfl_of(records: list[srec.Record], preamble: tuple[bytes, ...] = SYNTHETIC_PREAMBLE) -> bytes:
    lines = tuple(srec.format_record(r) for r in records)
    draft = sfl.encode(sfl.SflFile(preamble, lines))
    return MainFirmware.from_bytes(draft, verify_checksum=False).to_bytes()


def main_records(
    *data: tuple[int, bytes], extra: tuple[srec.Record, ...] = ()
) -> list[srec.Record]:
    return [
        srec.Record("0", 0, b"HEW     mot"),
        *(srec.Record("2", a, d) for a, d in data),
        *extra,
        srec.Record("8", 0, b""),
    ]


@pytest.fixture
def main(monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, list[PatchSet], bytes]:
    return built(monkeypatch, MAIN, Kind.MAIN, [(0x1000, 16)], [MAIN_ENTRY])


def test_a_clean_main_build_passes(main: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = main
    report = preflight.run(image, MAIN, sets, manifest)
    assert report.passed
    assert list(statuses(report)) == ["G1", "G2", "G3", "G4", "M1", "M2", "M3", "M4", "M5"]
    assert set(statuses(report).values()) == {Status.PASS}
    assert report.changes == ((0x1004, 0x1006),)
    checksum = MainFirmware.from_bytes(image).computed_checksum()
    assert detail(report, "M1") == (
        f"record checksums and CHECK SUM {checksum:08X} valid; re-encodes byte for byte"
    )
    assert detail(report, "M2") == "5 lines, as stock apart from the CHECK SUM value"
    assert detail(report, "M3") == "all 4 stock records kept in order (type, address, length)"
    assert detail(report, "M4") == "0 added data records, all inside 0x0-0x5FFFF"
    assert detail(report, "M5") == "0x000006CC, 0x00000400, 0x00000400, as stock"


def test_main_structure_failures(
    main: tuple[bytes, list[PatchSet], bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    image, sets, manifest = main
    decoded = sfl.decode(image)
    wrong = sfl.encode(decoded.with_header_checksum(0x1234))
    report = preflight.run(wrong, MAIN, sets, manifest)
    computed = MainFirmware.from_bytes(image).computed_checksum()
    assert detail(report, "M1") == (
        f"could not check: header CHECK SUM 00001234 != computed {computed:08X}"
    )
    assert statuses(report)["M2"] is Status.PASS
    assert report.changes == ((0x1004, 0x1006),)
    assert [statuses(report)[i] for i in ("M3", "M4", "M5")] == [Status.PASS] * 3

    monkeypatch.setattr(MainFirmware, "to_bytes", lambda self: b"")  # noqa: ARG005
    report = preflight.run(image, MAIN, sets, manifest)
    assert detail(report, "M1") == "decodes, but does not re-encode byte for byte"

    garbage = preflight.run(b";x\r\n", MAIN, sets, manifest)
    assert garbage.changes is None
    assert detail(garbage, "G4") == "could not check: no data lines after the preamble"


def test_main_preamble_and_vectors(main: tuple[bytes, list[PatchSet], bytes]) -> None:
    _, sets, manifest = main
    preamble = (*SYNTHETIC_PREAMBLE[:1], b"; ** [FILENAME]     OTHER.SFL", *SYNTHETIC_PREAMBLE[2:])
    renamed = sfl_of(main_records((0, VECTORS), (0x1000, bytes(range(16)))), preamble)
    report = preflight.run(renamed, MAIN, sets, manifest)
    assert detail(report, "M2") == "the preamble differs from stock beyond the CHECK SUM value"
    assert statuses(report)["M1"] is Status.PASS

    vectors = sfl_of(main_records((0, bytes(16)), (0x1000, bytes(range(16)))))
    report = preflight.run(vectors, MAIN, sets, manifest)
    assert detail(report, "M5") == "vectors are 0x00000000, 0x00000000, 0x00000000; stock differs"
    later = bytes(12) + b"\x01\x01\x01\x01"
    fine = sfl_of(main_records((0, VECTORS[:12] + later[12:]), (0x1000, bytes(range(16)))))
    assert statuses(preflight.run(fine, MAIN, sets, manifest))["M5"] is Status.PASS


def test_main_records(main: tuple[bytes, list[PatchSet], bytes]) -> None:
    _, sets, manifest = main
    split = sfl_of(main_records((0, VECTORS), (0x1000, bytes(range(8))), (0x1008, bytes(8))))
    report = preflight.run(split, MAIN, sets, manifest)
    assert detail(report, "M3") == "stock records missing, moved or resized: S2 0x1000+16"
    assert detail(report, "M4") == "2 added data records, all inside 0x0-0x5FFFF"

    added = sfl_of(
        main_records(
            (0, VECTORS),
            (0x1000, bytes(range(16))),
            (0x5FFF0, bytes(16)),
            (0x60000, b"\x01"),
            extra=(srec.Record("5", 4, b""),),
        )
    )
    report = preflight.run(added, MAIN, sets, manifest)
    assert statuses(report)["M3"] is Status.PASS
    assert detail(report, "M4") == (
        "not a data record inside the CHECK SUM range 0x0-0x5FFFF: S2 0x60000+1, S5 0x4+0"
    )
    assert detail(report, "G4") == "outside every declared region: 0x0005FFF0-0x00060000"

    below = (*SYNTHETIC_PREAMBLE[:2], b"; ** [CHECK SUM]    00000000(00100-5FFFF) **", b"")
    low_stock = sfl_of(main_records((0, VECTORS), (0x1000, bytes(range(16)))), below)
    low = sfl_of(main_records((0, VECTORS), (0x80, b"\x01"), (0x1000, bytes(range(16)))), below)
    report = preflight.run(low, low_stock, sets, manifest)
    assert detail(report, "M4") == (
        "not a data record inside the CHECK SUM range 0x100-0x5FFFF: S2 0x80+1"
    )
    edge = sfl_of(main_records((0, VECTORS), (0x100, b"\x01"), (0x1000, bytes(range(16)))), below)
    assert statuses(preflight.run(edge, low_stock, sets, manifest))["M4"] is Status.PASS


def test_main_records_missing_at_the_end(main: tuple[bytes, list[PatchSet], bytes]) -> None:
    _, sets, manifest = main
    records = main_records((0, VECTORS), (0x1000, bytes(range(16))))[:-1]
    report = preflight.run(sfl_of(records), MAIN, sets, manifest)
    assert detail(report, "M3") == "stock records missing, moved or resized: S8 0x0+0"
    swapped = main_records((0x1000, bytes(range(16))), (0, VECTORS))
    report = preflight.run(sfl_of(swapped), MAIN, sets, manifest)
    assert detail(report, "M3") == (
        "stock records missing, moved or resized: stock records out of order"
    )


# --------------------------------------------------------------------------- DSP

DSP = make_dat(L2_START + 4, [(L2_START, bytes(range(64))), (L2_START + 0x100, bytes(16))])
DSP_ENTRY = (L2_START + 4, "04050607", "deadbeef")


@pytest.fixture
def dsp(monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, list[PatchSet], bytes]:
    return built(monkeypatch, DSP, Kind.DSP, [(L2_START, 64)], [DSP_ENTRY])


def test_a_clean_dsp_build_passes(dsp: tuple[bytes, list[PatchSet], bytes]) -> None:
    image, sets, manifest = dsp
    report = preflight.run(image, DSP, sets, manifest)
    assert report.passed
    assert list(statuses(report)) == ["G1", "G2", "G3", "G4", "D1", "D2", "D3"]
    assert set(statuses(report).values()) == {Status.PASS}
    assert report.changes == ((L2_START + 4, L2_START + 8),)
    assert detail(report, "D1") == (
        f"{len(image)} bytes (limit 262144), checksum {sum(image[8:]):08X}, 2 sections "
        "inside L2, no overlaps, terminator present"
    )
    assert detail(report, "D2") == "entry 0x11800004, as stock"
    assert detail(report, "D3") == "all 2 stock sections kept in order; 0 grown, 0 added"


def test_dsp_failures(
    dsp: tuple[bytes, list[PatchSet], bytes], monkeypatch: pytest.MonkeyPatch
) -> None:
    image, sets, manifest = dsp
    corrupt = image[:-5] + b"\x01" + image[-4:]
    report = preflight.run(corrupt, DSP, sets, manifest)
    assert detail(report, "D1").startswith("could not check: stored checksum")
    assert report.changes is None

    entry = make_dat(L2_START, [(L2_START, bytes(range(64))), (L2_START + 0x100, bytes(16))])
    report = preflight.run(entry, DSP, sets, manifest)
    assert detail(report, "D2") == "entry 0x11800000; stock is 0x11800004"

    for sections in (
        [(L2_START, bytes(range(64)))],
        [(L2_START, bytes(range(64))), (L2_START + 0x104, bytes(16))],
        [(L2_START, bytes(range(60))), (L2_START + 0x100, bytes(16))],
    ):
        report = preflight.run(make_dat(L2_START + 4, sections), DSP, sets, manifest)
        assert detail(report, "D3").startswith("stock sections missing, moved or shrunk: 0x")

    grown = make_dat(
        L2_START + 4,
        [
            (L2_START, bytes(range(64)) + bytes(4)),
            (L2_START + 0x100, bytes(16)),
            (L2_START + 0x200, bytes(4)),
        ],
    )
    report = preflight.run(grown, DSP, sets, manifest)
    assert detail(report, "D3") == "all 2 stock sections kept in order; 1 grown, 1 added"
    assert report.changes == (
        (L2_START + 0x40, L2_START + 0x44),
        (L2_START + 0x200, L2_START + 0x204),
    )

    monkeypatch.setattr(DspFirmware, "to_bytes", lambda self: b"")  # noqa: ARG005
    report = preflight.run(image, DSP, sets, manifest)
    assert detail(report, "D1") == "parses, but does not re-serialise byte for byte"


def test_the_dsp_window_is_l2() -> None:
    base, data, covered = preflight._flat(Kind.DSP, DSP)  # noqa: SLF001
    assert (base, len(data), len(covered)) == (L2_START, 0x40000, 0x40000)
    assert covered[:64] == b"\x01" * 64
    assert covered[64:0x100] == bytes(0xC0)
