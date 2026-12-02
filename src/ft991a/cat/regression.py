"""Stock-regression mode: record the radio's answers, and diff two recordings.

Record a read-only run on stock firmware, record another on the image under test, and
diff them. Answers that change by themselves (meters, busy, the clock, status flags) are
in :data:`VOLATILE` and left out of the diff unless asked for. So are the project's vendor
reads (``YI;``, ``YX;``): they answer ``?;`` on stock and differ on every project build by
design, so they would hide nothing but noise in a stock regression. This module returns and
parses text; the CLI does the file I/O.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a.cat.errors import CatError
from ft991a.cat.vendor import VENDOR_READS

if TYPE_CHECKING:
    from ft991a.cat.suite import Report

FORMAT: Final = 1

#: Codes whose answers change without anyone touching the radio.
VOLATILE: Final = frozenset({"BY", "DT", "RI", "RM", "SM"})


@dataclass(frozen=True, slots=True)
class Recording:
    """A recorded run: a label and, per read frame, the status and answer."""

    label: str
    aborted: str | None
    answers: dict[str, tuple[str, str | None]]


@dataclass(frozen=True, slots=True)
class Difference:
    """A frame whose recorded outcome differs. ``None`` means absent from that recording."""

    frame: str
    old: tuple[str, str | None] | None
    new: tuple[str, str | None] | None


def record(report: Report, label: str) -> str:
    """JSON text for ``report`` (read checks only)."""
    answers = {
        r.frame: {"status": r.status.value, "answer": r.answer}
        for r in report.results
        if not r.frame.endswith("(set)")
    }
    document = {"format": FORMAT, "label": label, "aborted": report.aborted, "answers": answers}
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def _bad(why: str) -> CatError:
    return CatError(f"not a CAT recording: {why}")


def load(text: str) -> Recording:
    """Parse a recording written by :func:`record`."""
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise _bad(exc.msg) from exc
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        msg = f"expected an object with format {FORMAT}"
        raise _bad(msg)
    label, aborted, raw = document.get("label"), document.get("aborted"), document.get("answers")
    if not isinstance(label, str) or not isinstance(raw, dict):
        msg = "missing label or answers"
        raise _bad(msg)
    if aborted is not None and not isinstance(aborted, str):
        msg = "aborted must be text or null"
        raise _bad(msg)
    answers: dict[str, tuple[str, str | None]] = {}
    for frame, entry in raw.items():
        status = entry.get("status") if isinstance(entry, dict) else None
        answer = entry.get("answer") if isinstance(entry, dict) else None
        if not isinstance(status, str) or not (answer is None or isinstance(answer, str)):
            msg = f"bad entry for {frame}"
            raise _bad(msg)
        answers[frame] = (status, answer)
    return Recording(label, aborted, answers)


def diff(
    old: Recording,
    new: Recording,
    *,
    include_volatile: bool = False,
    include_vendor: bool = False,
) -> list[Difference]:
    """Frames whose status or answer differ between two recordings, in frame order."""
    differences = []
    for frame in sorted(old.answers.keys() | new.answers.keys()):
        if not include_volatile and frame[:2] in VOLATILE:
            continue
        if not include_vendor and frame[:2] in VENDOR_READS:
            continue
        before, after = old.answers.get(frame), new.answers.get(frame)
        if before != after:
            differences.append(Difference(frame, before, after))
    return differences
