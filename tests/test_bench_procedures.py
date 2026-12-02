"""Every bench procedure in docs/bench/ follows the format in docs/bench/TEMPLATE.md."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# The nearest ancestor holding docs/bench (mutmut runs the tests from a copy in mutants/).
BENCH = next(
    p / "docs" / "bench"
    for p in Path(__file__).resolve().parents
    if (p / "docs" / "bench" / "TEMPLATE.md").is_file()
)
NOT_PROCEDURES = frozenset({"TEMPLATE.md", "README.md", "PLAN.md"})
PROCEDURES = sorted(p for p in BENCH.glob("*.md") if p.name not in NOT_PROCEDURES)

HEADER_FIELDS = (
    "ID",
    "Version",
    "Owner",
    "Targets",
    "Radio activity",
    "Needs first",
    "Status",
)
SECTIONS = (
    "## 1. Purpose",
    "## 2. Images under test",
    "## 3. Equipment and setup",
    "## 4. Before you start",
    "## 5. Steps",
    "## 6. Stop conditions",
    "## 7. Rollback",
    "## 8. Results log",
)
TARGETS = frozenset({"MAIN", "DSP", "TFT", "none"})
ACTIVITIES = frozenset({"receive only", "transmit into a dummy load", "flash"})
STATUS = re.compile(r"draft|reviewed \(\d{4}-\d{2}-\d{2}\)|retired")


def _squash(text: str) -> str:
    """Collapse whitespace so that re-wrapped lines still compare equal."""
    return " ".join(text.split())


def _standard_blocks() -> dict[str, str]:
    template = (BENCH / "TEMPLATE.md").read_text(encoding="utf-8")
    part = template.split("## Standard safety blocks", 1)[1].split("\n## ", 1)[0]
    blocks: dict[str, str] = {}
    for chunk in part.split("\n### ")[1:]:
        name, body = chunk.split("\n", 1)
        paragraph = next(p for p in body.split("\n\n") if p.strip().startswith("**"))
        blocks[name.strip()] = _squash(paragraph)
    return blocks


BLOCKS = _standard_blocks()


def _header(text: str) -> dict[str, str]:
    rows = re.findall(r"^\| ([^|]+?) \| (.+?) \|$", text.split("\n## ", 1)[0], re.MULTILINE)
    return {key: value for key, value in rows if key not in {"field", "---"}}


def _section(text: str, heading: str) -> str:
    return text.split(heading + "\n", 1)[1].split("\n## ", 1)[0]


def test_there_are_procedures() -> None:
    assert {p.stem for p in PROCEDURES} >= {
        "flash-main",
        "flash-dsp",
        "flash-tft",
        "smoke-test",
        "tx-sanity",
        "dnr-v2a",
    }


def test_template_defines_the_standard_blocks() -> None:
    assert set(BLOCKS) == {
        "General",
        "Receive only",
        "Signal generator protection",
        "Transmit into a dummy load only",
        "Flashing",
    }
    for name, block in BLOCKS.items():
        assert block.startswith(f"**{name}.**")


def test_results_log_template_exists() -> None:
    assert "## Common header" in (BENCH / "logs" / "TEMPLATE.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_title_and_header(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Bench procedure: ")
    header = _header(text)
    assert tuple(header) == HEADER_FIELDS
    assert header["ID"] == path.stem
    assert header["Version"].isdigit()
    assert set(header["Targets"].split(", ")) <= TARGETS
    assert set(header["Radio activity"].split(", ")) <= ACTIVITIES
    assert STATUS.fullmatch(header["Status"])


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_sections_in_order(path: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("## ")]
    assert headings == ["## Safety", *SECTIONS]


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_standard_safety_blocks(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    safety = _squash(_section(text, "## Safety"))
    activity = _header(text)["Radio activity"]
    required = {"General"}
    if "signal generator" in text.lower():
        required.add("Signal generator protection")
    if "transmit into a dummy load" in activity:
        required.add("Transmit into a dummy load only")
    if "flash" in activity.split(", "):
        required.add("Flashing")
    if "receive only" in activity:
        required.add("Receive only")
    for name in sorted(required):
        assert BLOCKS[name] in safety, f"{path.name}: standard block {name!r} missing or edited"


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_stop_conditions_and_rollback_are_not_empty(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "\n- " in _section(text, "## 6. Stop conditions")
    assert _section(text, "## 7. Rollback").strip()


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_flashing_procedures_prove_rollback_and_check_hashes(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    if "flash" not in _header(text)["Radio activity"].split(", "):
        pytest.skip("flashes nothing")
    before = _section(text, "## 4. Before you start").lower()
    assert "rollback" in before
    assert "stock" in before
    assert "sha-256" in _section(text, "## 2. Images under test").lower()


@pytest.mark.parametrize("path", PROCEDURES, ids=lambda p: p.stem)
def test_listed_in_readme(path: Path) -> None:
    assert f"({path.name})" in (BENCH / "README.md").read_text(encoding="utf-8")
