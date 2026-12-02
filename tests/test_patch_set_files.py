"""Every committed patch set parses, and every evidence link in it resolves to a verified note.

This is the CI check that keeps ``evidence`` links honest when notes are edited.
"""

import json
from pathlib import Path

import pytest

from ft991a import evidence, patchset, values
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
    reserve = SCHEMA["properties"]["reserve"]["items"]
    assert set(reserve["required"]) == set(reserve["properties"]) == patchset._RESERVE_KEYS  # noqa: SLF001
    assert [set(a["required"]) for a in SCHEMA["anyOf"]] == [{"patch"}, {"section"}]
    section = SCHEMA["properties"]["section"]["items"]
    assert set(section["required"]) == patchset._SECTION_KEYS  # noqa: SLF001
    assert set(section["properties"]) == patchset._SECTION_KEYS | {"extends"}  # noqa: SLF001
    assert set(region["required"]) == set(region["properties"]) == patchset._REGION_KEYS  # noqa: SLF001
    assert set(entry["required"]) == set(entry["properties"]) == patchset._ENTRY_KEYS  # noqa: SLF001
    assert SCHEMA["properties"]["format"]["const"] == patchset.FORMAT_VERSION
    assert SCHEMA["properties"]["target"]["enum"] == list(patchset.TARGETS)
    assert SCHEMA["$defs"]["address"]["maximum"] == patchset.ADDRESS_LIMIT - 1
    asm = SCHEMA["$defs"]["asm"]
    assert set(asm["required"]) == patchset._ASM_KEYS  # noqa: SLF001
    assert set(asm["properties"]) == patchset._ASM_KEYS | {"symbols"}  # noqa: SLF001
    assert asm["properties"]["arch"]["enum"] == list(patchset.ARCHES)
    assert set(SCHEMA["$defs"]["typed"]["properties"]) == set(values.TYPES)
