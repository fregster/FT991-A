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


def _sessions(heading: str) -> list[Session]:
    return [
        Session(
            row[0],
            row[1],
            _ids(row[2]),
            () if row[3] == "none" else tuple(s.strip() for s in row[3].split(",")),
        )
        for row in _table(PLAN, heading)
    ]


SESSIONS = _sessions("## Sessions")
#: Sessions outside the round (WS10 performance): own images, after a round session.
OUTSIDE = _sessions("## Performance sessions (outside the round)")
PENDING = {row[0]: row[2] for row in _table(PLAN, "## Parts still to land")}
CONFIGS = ("A", "B", "C")


def _header(stem: str) -> dict[str, str]:
    text = (BENCH / f"{stem}.md").read_text(encoding="utf-8").split("\n## ", 1)[0]
    return dict(re.findall(r"^\| ([^|]+?) \| (.+?) \|$", text, re.MULTILINE))


def _readme_procedures() -> set[str]:
    return set(re.findall(r"\]\(([a-z0-9-]+)\.md\)", README)) - {"TEMPLATE", "PLAN"}


def _covered() -> set[str]:
    found: set[str] = set()
    for stem in EXISTING:
        if stem.startswith("round-"):
            text = (BENCH / f"{stem}.md").read_text(encoding="utf-8")
            line = next(ln for ln in text.splitlines() if ln.startswith("Covers: "))
            found |= set(_ids(line))
    return found


def test_plan_is_one_round_of_three_configurations() -> None:
    assert len({s.name for s in SESSIONS}) == len(SESSIONS)
    configs = [s.name.split("-")[0] for s in SESSIONS]
    assert configs == sorted(configs)
    for config in CONFIGS:
        chips = [s.chip for s in SESSIONS if s.name.startswith(f"{config}-")]
        assert sorted(chips) == sorted(CHIPS), config


def test_each_session_runs_one_checklist_of_its_configuration() -> None:
    for session in SESSIONS:
        rounds = [p for p in session.procedures if p.startswith("round-")]
        assert len(rounds) == 1, session.name
        assert rounds[0].startswith(f"round-{session.name.split('-')[0].lower()}-"), session.name


def test_every_procedure_is_scheduled_or_covered_by_a_checklist() -> None:
    scheduled = {p for s in SESSIONS + OUTSIDE for p in s.procedures}
    covered = _covered()
    assert covered <= EXISTING
    assert _readme_procedures() <= scheduled | covered
    assert scheduled | covered >= EXISTING


def test_every_scheduled_procedure_exists() -> None:
    for session in SESSIONS + OUTSIDE:
        assert set(session.procedures) <= EXISTING, session.name


def test_parts_still_to_land_name_a_pull_request_or_none_yet() -> None:
    assert PENDING
    for part, pr in PENDING.items():
        assert re.fullmatch(r"#\d+|none yet", pr), part


def test_each_session_changes_one_chip_that_its_procedures_target() -> None:
    for session in SESSIONS + OUTSIDE:
        assert session.chip in CHIPS, session.name
        assert f"flash-{session.chip.lower()}" in session.procedures, session.name
        assert "smoke-test" in session.procedures, session.name
        for procedure in session.procedures:
            targets = set(_header(procedure)["Targets"].split(", "))
            assert targets & {session.chip, "none"}, (session.name, procedure)


def test_sessions_come_after_the_sessions_they_need() -> None:
    """A round session may also need a session outside the round, once that one can run."""
    outside = {s.name: s for s in OUTSIDE}
    seen: set[str] = set()
    for session in SESSIONS:
        for need in session.after:
            assert need in seen or set(outside[need].after) <= seen, (session.name, need)
        seen.add(session.name)


def test_sessions_outside_the_round_run_no_checklist_and_follow_round_sessions() -> None:
    assert OUTSIDE
    names = {s.name for s in SESSIONS}
    for session in OUTSIDE:
        assert session.name not in names, session.name
        assert not any(p.startswith("round-") for p in session.procedures), session.name
        assert set(session.after) <= names, session.name


def test_checklists_come_after_what_they_need_first() -> None:
    done: set[str] = set()
    for session in SESSIONS:
        for procedure in session.procedures:
            if procedure.startswith("round-"):
                needs = set(_ids(_header(procedure)["Needs first"]))
                assert needs <= done, (session.name, procedure, needs - done)
            done.add(procedure)


def test_build_commands_match_the_checklists() -> None:
    commands = [tuple(m.split()) for m in BUILD.findall(PLAN)]
    allowed = {
        tuple(m.split())
        for stem in EXISTING
        if stem.startswith("round-")
        for m in BUILD.findall((BENCH / f"{stem}.md").read_text(encoding="utf-8"))
    }
    assert set(commands) == allowed
    for patch_sets in commands:
        assert all((ROOT / p).is_file() for p in patch_sets), patch_sets


@pytest.mark.parametrize(
    "name", ["## Build exclusions", "## Before the round", "## Final products"]
)
def test_plan_keeps_its_fixed_sections(name: str) -> None:
    assert f"\n{name}\n" in PLAN


def test_plan_never_copies_an_expected_hash() -> None:
    assert not re.search(r"\b[0-9a-f]{64}\b", PLAN)
