"""Every committed patch set parses, and every evidence link in it resolves to a verified note.

This is the CI check that keeps ``evidence`` links honest when notes are edited.
"""

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from ft991a import evidence, patchset, tft_generated, tft_images, values
from ft991a.patchset import PatchSet

# The nearest ancestor holding patches/ (mutmut runs the tests from a copy in mutants/,
# which has tests/ but not patches/ or analysis/).
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
PATCH_SETS = sorted(
    [
        *(REPO_ROOT / "patches").rglob("*.toml"),
        *(REPO_ROOT / "tests" / "golden" / "patchsets").glob("*.toml"),
    ]
)
SCHEMA = json.loads(
    (REPO_ROOT / "patches" / "schema" / "patch-set.schema.json").read_text(encoding="utf-8")
)


def test_at_least_the_reference_patch_set_is_found() -> None:
    assert any(p.name == "third-party-dnr-retune.toml" for p in PATCH_SETS)


@pytest.mark.parametrize("path", PATCH_SETS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_committed_patch_set_is_valid_and_evidenced(path: Path) -> None:
    patch_set = PatchSet.from_bytes(path.read_bytes(), source=str(path))
    evidence.check(patch_set.evidence_links(), REPO_ROOT)


def test_schema_matches_the_parser() -> None:
    region = SCHEMA["properties"]["region"]["items"]
    entry = SCHEMA["properties"]["patch"]["items"]
    assert set(SCHEMA["required"]) == patchset._TOP_KEYS  # noqa: SLF001
    assert set(SCHEMA["properties"]) == patchset._TOP_KEYS | patchset._CHANGE_KEYS | {"reserve"}  # noqa: SLF001
    assert [set(a["required"]) for a in SCHEMA["anyOf"]] == [
        {"patch"},
        {"section"},
        {"image"},
        {"generated"},
        {"repack"},
    ]
    generated = SCHEMA["properties"]["generated"]["items"]
    assert set(generated["required"]) == patchset._GENERATED_KEYS  # noqa: SLF001
    assert set(generated["properties"]) == patchset._GENERATED_KEYS | patchset._IMAGE_OPTIONAL  # noqa: SLF001
    assert generated["properties"]["generator"]["enum"] == list(tft_generated.GENERATORS)
    strip = SCHEMA["$defs"]["glyph_strip"]
    assert set(strip["required"]) == {"font", "size", "chars", "fg", "bg"}
    assert set(strip["properties"]) == set(strip["required"]) | {"cell_width", "matte"}
    arc = SCHEMA["$defs"]["arc_scale"]
    assert set(arc["required"]) == set(arc["properties"]) == tft_generated._ARC_KEYS  # noqa: SLF001
    image = SCHEMA["properties"]["image"]["items"]
    assert set(image["required"]) == patchset._IMAGE_KEYS  # noqa: SLF001
    assert set(image["properties"]) == patchset._IMAGE_KEYS | patchset._IMAGE_OPTIONAL  # noqa: SLF001
    assert image["properties"]["encoding"]["enum"] == list(tft_images.ENCODINGS)
    repack = SCHEMA["properties"]["repack"]["items"]
    assert set(repack["required"]) == set(repack["properties"]) == patchset._REPACK_KEYS  # noqa: SLF001
    ops = [t["properties"]["op"]["const"] for t in SCHEMA["$defs"]["transform"]["oneOf"]]
    assert ops == ["row-map", "crop", "recolour"]
    reserve = SCHEMA["properties"]["reserve"]["items"]
    assert set(reserve["required"]) == set(reserve["properties"]) == patchset._RESERVE_KEYS  # noqa: SLF001
    section = SCHEMA["properties"]["section"]["items"]
    assert set(section["required"]) == patchset._SECTION_KEYS  # noqa: SLF001
    assert set(section["properties"]) == patchset._SECTION_KEYS | {"extends", "kind"}  # noqa: SLF001
    assert set(region["required"]) == set(region["properties"]) == patchset._REGION_KEYS  # noqa: SLF001
    assert set(entry["required"]) == patchset._ENTRY_KEYS  # noqa: SLF001
    assert set(entry["properties"]) == patchset._ENTRY_KEYS | patchset._EXPECTED_KEYS  # noqa: SLF001
    assert [a["required"] for a in entry["oneOf"]] == [["expected"], ["expected_sha256"]]
    assert SCHEMA["properties"]["format"]["const"] == patchset.FORMAT_VERSION
    assert SCHEMA["properties"]["target"]["enum"] == list(patchset.TARGETS)
    assert SCHEMA["$defs"]["address"]["maximum"] == patchset.ADDRESS_LIMIT - 1
    asm = SCHEMA["$defs"]["asm"]
    assert set(asm["required"]) == patchset._ASM_KEYS  # noqa: SLF001
    assert set(asm["properties"]) == patchset._ASM_KEYS | {"symbols"}  # noqa: SLF001
    assert asm["properties"]["arch"]["enum"] == list(patchset.ARCHES)
    assert set(SCHEMA["$defs"]["typed"]["properties"]) == set(values.TYPES)


def _display_tool(name: str) -> ModuleType:
    """``tools/display/<name>.py`` (the tools are scripts, not a package)."""
    spec = importlib.util.spec_from_file_location(
        f"ft991a_{name}", REPO_ROOT / "tools" / "display" / f"{name}.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _scope_layout_byte_tables() -> bytes:
    """S2's row and column maps (``tools/display/layouts.py`` ``byte_tables``)."""
    tables: bytes = _display_tool("layouts").byte_tables()
    return tables


def _tile_entries() -> bytes:
    """The New-layout tile entries of table 0 (``tools/display/layouts.py`` ``tile_entries``)."""
    entries: bytes = _display_tool("layouts").tile_entries()
    return entries


def _status_tables() -> bytes:
    """The New-layout status hook's colours and bar tables (``new_layout.py`` ``status_tables``)."""
    tables: bytes = _display_tool("new_layout").status_tables()
    return tables


def _mask_font(strip: str, *, partial: bool = False) -> Callable[[], bytes]:
    """The New-layout mask font of ``strip`` (``new_layout.py`` ``mask_font``)."""

    def build() -> bytes:
        nl = _display_tool("new_layout")
        font: bytes = nl.mask_font(nl.load_art().strips[strip], partial=partial)
        return font

    return build


#: Every ``kind = "bytes"`` section, by (patch-set file, address), and the model that
#: generates its bytes. T7 does not read these words as pointers, so a bytes section must
#: never be written by hand (patches/README.md): a new one needs an entry here.
BYTES_SECTIONS: dict[tuple[str, int], Callable[[], bytes]] = {
    ("patches/scope-layout/scope-layout-s2.toml", 0x0C0C9888): _scope_layout_byte_tables,
    ("patches/scope-layout/scope-layout-s2.toml", 0x0C0B2180): _tile_entries,
    ("patches/scope-layout/new-layout.toml", 0x0C0D8A00): _status_tables,
    ("patches/scope-layout/new-layout.toml", 0x0C0CD000): _mask_font("nl-text-11"),
    ("patches/scope-layout/new-layout.toml", 0x0C0CE000): _mask_font("nl-tag"),
    ("patches/scope-layout/new-layout.toml", 0x0C0D0000): _mask_font("nl-digits-b", partial=True),
}


def test_every_bytes_section_is_generated_by_its_model() -> None:
    found = {
        (path.relative_to(REPO_ROOT).as_posix(), section.address): section.data
        for path in PATCH_SETS
        for section in PatchSet.from_bytes(path.read_bytes(), source=path.name).sections
        if section.kind == patchset.SECTION_BYTES
    }
    assert set(found) == set(BYTES_SECTIONS)
    for key, data in found.items():
        assert data == BYTES_SECTIONS[key](), key
