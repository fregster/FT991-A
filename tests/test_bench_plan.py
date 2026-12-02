"""docs/bench/PLAN.md schedules every bench procedure, in an order the procedures allow."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

# The nearest ancestor holding docs/bench (mutmut runs the tests from a copy in mutants/).
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs" / "bench").is_dir())
BENCH = ROOT / "docs" / "bench"
PLAN = (BENCH / "PLAN.md").read_text(encoding="utf-8")
README = (BENCH / "README.md").read_text(encoding="utf-8")
NOT_PROCEDURES = frozenset({"TEMPLATE", "README", "PLAN"})
EXISTING = frozenset(p.stem for p in BENCH.glob("*.md")) - NOT_PROCEDURES
CHIPS = frozenset({"MAIN", "DSP", "TFT"})
BUILD = re.compile(r"uv run ft991a build <[^>]+>((?: \S+\.toml)+) -o \S+")


@dataclass(frozen=True)
class Session:
    name: str
    chip: str
    procedures: tuple[str, ...]
    after: tuple[str, ...]


def _table(text: str, heading: str) -> list[list[str]]:
    part = text.split(heading + "\n", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in part.splitlines() if line.startswith("| ")]
    return [[cell.strip() for cell in row.strip("|").split("|")] for row in rows[1:]]


def _ids(cell: str) -> tuple[str, ...]:
    return tuple(re.findall(r"`([a-z0-9-]+)`", cell))


SESSIONS = [
    Session(
        row[0],
        row[1],
        _ids(row[2]),
        () if row[3] == "none" else tuple(s.strip() for s in row[3].split(",")),
    )
    for row in _table(PLAN, "## Sessions")
]
PENDING = {row[0].strip("`"): row[2] for row in _table(PLAN, "## Waiting for a merge")}


def _header(stem: str) -> dict[str, str]:
    text = (BENCH / f"{stem}.md").read_text(encoding="utf-8").split("\n## ", 1)[0]
    return dict(re.findall(r"^\| ([^|]+?) \| (.+?) \|$", text, re.MULTILINE))


def _readme_procedures() -> set[str]:
    return set(re.findall(r"\]\(([a-z0-9-]+)\.md\)", README)) - {"TEMPLATE", "PLAN"}


def _feature_procedures() -> set[str]:
    part = README.split("## Feature procedures", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"\]\(([a-z0-9-]+)\.md\)", part))


def test_plan_has_sessions() -> None:
    assert len(SESSIONS) >= 5
    assert len({s.name for s in SESSIONS}) == len(SESSIONS)


def test_every_readme_procedure_is_scheduled() -> None:
    scheduled = {p for s in SESSIONS for p in s.procedures}
    assert _readme_procedures() <= scheduled
    assert scheduled >= EXISTING


def test_every_scheduled_procedure_exists_or_waits_for_a_named_pr() -> None:
    for session in SESSIONS:
        for procedure in session.procedures:
            assert procedure in EXISTING or procedure in PENDING, (session.name, procedure)
    for procedure, pr in PENDING.items():
        assert re.fullmatch(r"#\d+", pr), procedure


def test_each_session_changes_one_chip_that_its_procedures_target() -> None:
    for session in SESSIONS:
        assert session.chip in CHIPS, session.name
        assert f"flash-{session.chip.lower()}" in session.procedures, session.name
        assert "smoke-test" in session.procedures, session.name
        for procedure in session.procedures:
            if procedure in EXISTING:
                targets = set(_header(procedure)["Targets"].split(", "))
                assert targets & {session.chip, "none"}, (session.name, procedure)


def test_sessions_come_after_the_sessions_they_need() -> None:
    seen: set[str] = set()
    for session in SESSIONS:
        assert set(session.after) <= seen, session.name
        seen.add(session.name)


def test_procedures_come_after_what_they_need_first() -> None:
    known = EXISTING | set(PENDING)
    done: set[str] = set()
    for session in SESSIONS:
        for procedure in session.procedures:
            if procedure in _feature_procedures():
                needs = _header(procedure)["Needs first"]
                wanted = {p for p in known if re.search(rf"(?<![\w-]){p}(?![\w-])", needs)}
                assert wanted <= done, (session.name, procedure, wanted - done)
            done.add(procedure)


def test_build_commands_match_the_procedures() -> None:
    commands = [tuple(m.split()) for m in BUILD.findall(PLAN)]
    assert commands
    allowed = {
        tuple(m.split())
        for stem in EXISTING
        for m in BUILD.findall((BENCH / f"{stem}.md").read_text(encoding="utf-8"))
    }
    checked = 0
    for patch_sets in commands:
        if all((ROOT / p).is_file() for p in patch_sets):
            assert patch_sets in allowed, patch_sets
            checked += 1
    assert checked


@pytest.mark.parametrize("name", ["## Build exclusions", "## Before the first session"])
def test_plan_keeps_its_fixed_sections(name: str) -> None:
    assert f"\n{name}\n" in PLAN


def test_plan_never_copies_an_expected_hash() -> None:
    assert not re.search(r"\b[0-9a-f]{64}\b", PLAN)
