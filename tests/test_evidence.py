from pathlib import Path

import pytest

from ft991a import evidence
from ft991a.errors import EvidenceError, PatchSetError

NOTES = """\
# Title

Intro, verified elsewhere.

## 1. Plain section

Nothing tagged here; this one is [unverified] and **UNVERIFIED**.

## 2. Container format (`.dat`)  [verified]

### 2.1 Child [inferred]

Child text.

```text
# not a heading
```

## Repeat

**verified**

## Repeat ##

[Verified] text

## Repeat

prose: nothing

~~~
## fenced too
~~~
"""


def test_anchor_matches_github() -> None:
    assert evidence.anchor("2. Container format (`.dat`)  [verified]") == (
        "2-container-format-dat--verified"
    )
    assert evidence.anchor(" 3.1 DNR (IFDSP 0x1180A7CC) ") == "31-dnr-ifdsp-0x1180a7cc"
    assert evidence.anchor("A_b-C d") == "a_b-c-d"


def test_sections_split_at_every_heading_and_skip_fences() -> None:
    found = evidence.sections(NOTES)
    assert list(found) == [
        "title",
        "1-plain-section",
        "2-container-format-dat--verified",
        "21-child-inferred",
        "repeat",
        "repeat-1",
        "repeat-2",
    ]
    assert found["title"] == "# Title\n\nIntro, verified elsewhere.\n"
    assert found["21-child-inferred"].endswith("# not a heading\n```\n")
    assert found["repeat-2"].endswith("~~~\n## fenced too\n~~~")


def test_text_before_the_first_heading_is_ignored() -> None:
    assert evidence.sections("preamble\n#nospace\n#  Real\nbody") == {"real": "#  Real\nbody"}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "N.md").write_text(NOTES, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "link",
    [
        "notes/N.md#title",
        "notes/N.md#2-container-format-dat--verified",
        "notes/N.md#repeat",
        "notes/N.md#repeat-1",
    ],
)
def test_resolves_sections_tagged_verified(root: Path, link: str) -> None:
    evidence.check([link, link], root)


@pytest.mark.parametrize(
    ("link", "match"),
    [
        ("notes/N.md#1-plain-section", "1-plain-section: that section is not tagged verified"),
        ("notes/N.md#21-child-inferred", "not tagged verified"),
        ("notes/N.md#repeat-2", "not tagged verified"),
        ("notes/N.md#missing", "notes/N.md has no heading with anchor #missing"),
        ("notes/M.md#title", "notes/M.md#title: notes/M.md does not exist"),
        ("notes/../../N.md#title", "points outside the repository"),
        ("notes#title", "notes does not exist"),
    ],
)
def test_refuses_unresolved_links(root: Path, link: str, match: str) -> None:
    with pytest.raises(EvidenceError, match=match):
        evidence.check(["notes/N.md#title", link], root)


def test_evidence_error_is_a_patch_set_error() -> None:
    assert issubclass(EvidenceError, PatchSetError)


def test_check_resolves_relative_roots(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(root / "notes")
    evidence.check(["N.md#title"], Path())
    with pytest.raises(EvidenceError, match="outside"):
        evidence.check(["../N.md#title"], Path())
