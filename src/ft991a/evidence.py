"""Resolve patch ``evidence`` links to sections of the analysis notes.

A link is ``<repository-relative path>.md#<anchor>``, where the anchor is the GitHub
anchor of a Markdown heading. A link resolves when the file exists inside the repository,
the heading exists, and that section (the heading line and its text up to the next
heading of any level) carries the tag *verified* (``[verified]`` or ``**verified**``;
*unverified* does not count).

This is a necessary check, not a sufficient one: it proves the link points at a section
someone tagged verified, and the reviewer still reads the note.
"""

from __future__ import annotations

import collections
import re
from typing import TYPE_CHECKING, Final

from ft991a.errors import EvidenceError

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

_HEADING_RE: Final = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*")
_FENCE_RE: Final = re.compile(r" {0,3}(```|~~~)")
_VERIFIED_RE: Final = re.compile(r"(?<![a-z])verified(?![a-z])", re.IGNORECASE)
_NOT_ANCHOR_RE: Final = re.compile(r"[^\w\- ]")


def anchor(heading: str) -> str:
    """The GitHub anchor for a heading's text (lower case, punctuation dropped, spaces → ``-``)."""
    return _NOT_ANCHOR_RE.sub("", heading.strip().lower()).replace(" ", "-")


def sections(markdown: str) -> dict[str, str]:
    """Map each heading's anchor to its section: the heading line up to the next heading.

    Headings inside fenced code blocks are ignored. Repeated anchors get GitHub's ``-1``,
    ``-2`` … suffixes.
    """
    found: dict[str, list[str]] = {}
    seen: collections.Counter[str] = collections.Counter()
    current: list[str] | None = None
    fenced = False
    for line in markdown.splitlines():
        if _FENCE_RE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING_RE.fullmatch(line)
        if heading is not None:
            base = anchor(heading[2])
            key = f"{base}-{seen[base]}" if seen[base] else base
            seen[base] += 1
            current = found.setdefault(key, [])
        if current is not None:
            current.append(line)
    return {key: "\n".join(lines) for key, lines in found.items()}


def check(links: Iterable[str], root: Path) -> None:
    """Check that every link resolves to a section tagged verified under ``root``.

    Raises:
        EvidenceError: a link points outside ``root``, at a missing file or heading, or at a
            section that is not tagged verified.
    """
    base = root.resolve()
    cache: dict[str, dict[str, str]] = {}
    for link in links:
        path_text, _, key = link.partition("#")
        path = (base / path_text).resolve()
        if not path.is_relative_to(base):
            msg = f"evidence {link}: points outside the repository"
            raise EvidenceError(msg)
        if path_text not in cache:
            if not path.is_file():
                msg = f"evidence {link}: {path_text} does not exist"
                raise EvidenceError(msg)
            cache[path_text] = sections(path.read_text(encoding="utf-8"))
        section = cache[path_text].get(key)
        if section is None:
            msg = f"evidence {link}: {path_text} has no heading with anchor #{key}"
            raise EvidenceError(msg)
        if not _VERIFIED_RE.search(section):
            msg = f"evidence {link}: that section is not tagged verified"
            raise EvidenceError(msg)
