"""Every relative link and note reference in the committed Markdown resolves (WS1 brief).

Two kinds of reference are checked in every tracked ``*.md`` file, outside fenced code:

- Markdown links ``[text](target)`` that are not URLs: the target must be a tracked file
  or directory, inside the repository, and a ``#anchor`` into a Markdown file must be one
  of its headings' GitHub anchors.
- Code spans naming a note section, ``path.md#anchor`` (the form patch ``evidence`` uses):
  the path is repository-relative, or relative to the citing file, and the anchor must exist.

Targets must be tracked, not merely present: a link to a git-ignored local file (firmware,
``analysis/*/out/``) works on one machine and is broken on GitHub. Patch-set ``evidence``
links are checked more strictly (verified sections) by ``tests/test_patch_set_files.py``.
"""

from __future__ import annotations

import posixpath
import re
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final
from urllib.parse import unquote

import pytest

from ft991a import evidence

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

# The nearest ancestor holding patches/ (mutmut runs the tests from a copy in mutants/).
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())

_FENCE: Final = re.compile(r" {0,3}(```|~~~)")
_CODE: Final = re.compile(r"`[^`]*`")
_LINK: Final = re.compile(r"(?<!!)\[[^\]]*\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
_NOTE_REF: Final = re.compile(r"`([\w./-]+\.md)#([\w-]+)`")
_SCHEME: Final = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")


def broken(
    files: Collection[str], read: Callable[[str], str], tracked: Collection[str]
) -> list[str]:
    """Every unresolved reference in the Markdown ``files`` (repository-relative paths)."""
    present = set(tracked)
    for path in tracked:
        while (path := posixpath.dirname(path)) and path not in present:
            present.add(path)
    headings: dict[str, set[str]] = {}

    def anchors(path: str) -> set[str]:
        if path not in headings:
            headings[path] = set(evidence.sections(read(path)))
        return headings[path]

    found = []
    for name in sorted(files):
        fenced = False
        for number, line in enumerate(read(name).splitlines(), 1):
            if _FENCE.match(line):
                fenced = not fenced
            elif not fenced:
                found += _line(
                    f"{name}:{number}",
                    name,
                    line,
                    tracked=tracked,
                    present=present,
                    anchors=anchors,
                )
    return found


def _line(  # noqa: PLR0913 - one line of one file, and the lookups it needs
    where: str,
    name: str,
    line: str,
    *,
    tracked: Collection[str],
    present: Collection[str],
    anchors: Callable[[str], set[str]],
) -> list[str]:
    found = [
        f"{where}: `{path}#{frag}` {problem}"
        for path, frag in _NOTE_REF.findall(line)
        if (problem := _note_ref(name, path, frag, tracked, anchors))
    ]
    found += [
        f"{where}: ({target}) {problem}"
        for target in _LINK.findall(_CODE.sub("", line))
        if not _SCHEME.match(target) and (problem := _link(name, target, present, anchors))
    ]
    return found


def _note_ref(
    name: str,
    path: str,
    frag: str,
    tracked: Collection[str],
    anchors: Callable[[str], set[str]],
) -> str | None:
    candidates = (path, posixpath.join(posixpath.dirname(name), path))
    target = next((t for c in candidates if (t := posixpath.normpath(c)) in tracked), None)
    if target is None:
        return "names no tracked file"
    return None if frag.lower() in anchors(target) else f"has no heading #{frag}"


def _link(
    name: str, target: str, present: Collection[str], anchors: Callable[[str], set[str]]
) -> str | None:
    path, _, frag = unquote(target).partition("#")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
    if resolved.startswith("../") or resolved == "..":
        return "points outside the repository"
    if resolved not in present:
        return "is not a tracked file or directory"
    if frag and resolved.endswith(".md") and frag.lower() not in anchors(resolved):
        return f"has no heading #{frag}"
    return None


def _tracked() -> list[str]:
    listing = b""  # pytest.skip below raises; this keeps static analysis from flagging it
    try:
        listing = subprocess.run(  # noqa: S603 - fixed argv, read-only
            ["git", "-C", str(REPO_ROOT), "ls-files", "-z"],  # noqa: S607 - git on PATH
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [p for p in listing.decode("utf-8").split("\0") if p]


def test_committed_markdown_references_resolve() -> None:
    tracked = _tracked()
    files = [p for p in tracked if p.endswith(".md")]
    assert len(files) > 100  # the whole tree, not an empty listing

    def read(path: str) -> str:
        return (REPO_ROOT / path).read_text(encoding="utf-8")

    assert broken(files, read, tracked) == []


SAMPLE: Final = {
    "docs/a.md": "# Top\n\n## Second part\n",
    "docs/sub/b.md": (
        "See [a](../a.md#second-part), [dir](../sub), [web](https://example.org) and\n"
        "[top](#b-title) and ![img](missing.png) and `docs/a.md#top` and `../a.md#top`.\n"
        "# B title\n"
        "Broken: [x](../a.md#nope), [y](gone.md), [z](../../../out.md), `docs/a.md#nope`,\n"
        "`docs/none.md#top`, [code `[k](gone2.md)`] and a [link with `code`](../a.md).\n"
        "```\n[fenced](gone3.md)\n```\n"
    ),
}


def test_the_checker_finds_each_kind_of_breakage() -> None:
    found = broken(SAMPLE, SAMPLE.__getitem__, [*SAMPLE, "docs/sub/c.txt"])
    assert found == [
        "docs/sub/b.md:4: `docs/a.md#nope` has no heading #nope",
        "docs/sub/b.md:4: (../a.md#nope) has no heading #nope",
        "docs/sub/b.md:4: (gone.md) is not a tracked file or directory",
        "docs/sub/b.md:4: (../../../out.md) points outside the repository",
        "docs/sub/b.md:5: `docs/none.md#top` names no tracked file",
    ]
