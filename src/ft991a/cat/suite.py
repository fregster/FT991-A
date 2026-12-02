"""The CAT conformance suite, generated from the catalogue.

- **Read checks** (the default): every read form of every documented command, with each
  selector in :data:`ft991a.cat.catalogue.READ_SELECTORS`. Each answer must echo the
  selector and have the documented field widths. Nothing on the radio changes.
- **Set checks** (opt-in, ``allow_set=True``): for each command with both a set and a read
  form that is not in :data:`SET_SKIP`, the suite reads the current value, sets the same
  value and reads it back. For the on/off commands in :data:`TOGGLES` it first sets the
  opposite value and reads that back. **The original value is always restored and
  checked**; if that fails, the suite stops (:class:`SuiteAbortedError`).

- **Vendor reads** (always, after the documented reads): the project's own read commands
  (:data:`ft991a.cat.vendor.VENDOR_READS`, for example ``YI;``). An answer must match the
  registry. ``?;`` means the command is not in this build (a stock radio, or an image
  without it) and is reported as skipped, not as a failure. Each code is probed on its
  own, because an image can carry ``YX`` without ``YI``.

Before anything else the suite checks that the radio is not transmitting and that Auto
Information is off; otherwise it stops without sending anything else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from ft991a.cat.catalogue import CATALOGUE, Command, matches, read_frames
from ft991a.cat.denylist import check
from ft991a.cat.errors import CatError, CatRejectedError, RefusedFrameError, SuiteAbortedError
from ft991a.cat.vendor import VENDOR_READS, read_frame

if TYPE_CHECKING:
    from collections.abc import Mapping

    from ft991a.cat.transport import CatClient


class Status(StrEnum):
    """Outcome of one check."""

    PASS = "pass"  # noqa: S105 (a check outcome, not a password)
    FAIL = "fail"
    EMPTY = "empty"  # a memory channel that answered ?; (probably empty)
    DENIED = "denied"  # refused by the deny-list; never sent
    SKIPPED = "skipped"  # deliberately not exercised


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One check: the read frame it concerns, the outcome and the radio's answer."""

    frame: str
    status: Status
    answer: str | None = None
    detail: str = ""


@dataclass(slots=True)
class Report:
    """All results of a run, and why it stopped early, if it did."""

    results: list[CheckResult] = field(default_factory=list)
    aborted: str | None = None

    @property
    def ok(self) -> bool:
        """True if the run finished and nothing failed."""
        return self.aborted is None and all(r.status is not Status.FAIL for r in self.results)

    def count(self, status: Status) -> int:
        """Number of results with ``status``."""
        return sum(r.status is status for r in self.results)


#: Memory reads that may answer ``?;`` for an empty channel [unverified on a radio].
EMPTY_OK: Final = frozenset({"MR", "MT"})

#: Commands whose set form the suite never sends, even with the same value.
SET_SKIP: Final[Mapping[str, str]] = {
    "AC": "a tuner set can start a tuning cycle, which transmits",
    "AI": "auto information changes the protocol",
    "DT": "the clock moves between the read and the set",
    "FT": "set and answer use different values",
    "GT": "the auto answers (4-6) have no matching set value",
    "KM": "keyer memory text",
    "LM": "starts or stops voice recording",
    "MC": "selecting a channel can switch the radio from VFO to memory mode",
    "MT": "writes a memory channel",
    "MX": "transmit control",
    "PB": "voice message playback",
    "PS": "power switch",
    "SC": "starts or stops a scan",
    "TX": "transmit control",
    "VX": "VOX can key the transmitter",
}

#: Plain on/off commands (last field "0 off, 1 on") that are flipped and flipped back.
TOGGLES: Final = frozenset(
    {"BC", "BI", "CS", "FS", "KR", "LK", "NA", "NB", "NR", "RA", "RT", "TS", "XT"}
)


def validate_answer(read_frame: str, answer: str) -> str | None:
    """Describe what is wrong with ``answer`` to ``read_frame``, or return ``None``."""
    command = CATALOGUE[read_frame[:2]]
    selector, params = read_frame[2:-1], answer[2:-1]
    if command.answer is None:
        return "the command has no documented answer"
    if not params.startswith(selector):
        return f"answer does not echo the selector {selector!r}"
    if not matches(command.code, command.answer, params):
        return "answer does not have the documented field widths"
    return None


def _denial(text: str) -> str | None:
    try:
        check(text)
    except RefusedFrameError as exc:
        return str(exc)
    return None


def preconditions(client: CatClient) -> None:
    """Stop unless the radio is receiving and Auto Information is off."""
    try:
        tx, ai = client.read("TX;"), client.read("AI;")
    except CatError as exc:
        msg = f"cannot read TX/AI state: {exc}"
        raise SuiteAbortedError(msg) from exc
    if tx != "TX0;":
        msg = f"the radio is transmitting ({tx}); unkey it and run again"
        raise SuiteAbortedError(msg)
    if ai != "AI0;":
        msg = f"Auto Information is on ({ai}); send AI0; or switch the radio off and on"
        raise SuiteAbortedError(msg)


def read_check(client: CatClient, frame: str) -> CheckResult:
    """Send one read frame and judge the answer."""
    if (denial := _denial(frame)) is not None:
        return CheckResult(frame, Status.DENIED, detail=denial)
    try:
        answer = client.read(frame)
    except CatRejectedError as exc:
        status = Status.EMPTY if frame[:2] in EMPTY_OK else Status.FAIL
        return CheckResult(frame, status, "?;", str(exc))
    except CatError as exc:
        return CheckResult(frame, Status.FAIL, detail=str(exc))
    problem = validate_answer(frame, answer)
    return CheckResult(frame, Status.FAIL if problem else Status.PASS, answer, problem or "")


def vendor_check(client: CatClient, code: str) -> CheckResult:
    """Send the read of vendor code ``code`` and judge the answer against the registry."""
    frame = read_frame(code)
    try:
        answer = client.read(frame)
    except CatRejectedError:
        return CheckResult(frame, Status.SKIPPED, "?;", "not in this build")
    except CatError as exc:
        return CheckResult(frame, Status.FAIL, detail=str(exc))
    if VENDOR_READS[code].fullmatch(answer) is None:
        return CheckResult(frame, Status.FAIL, answer, "answer does not match the registry")
    return CheckResult(frame, Status.PASS, answer)


def _flip(answer: str) -> str:
    return answer[:-2] + ("1" if answer[-2] == "0" else "0") + ";"


def _restore(client: CatClient, read_frame: str, original: str) -> None:
    try:
        client.set(original)
        now = client.read(read_frame)
    except CatError as exc:
        msg = f"could not restore {original}: {exc}. Set it by hand before using the radio."
        raise SuiteAbortedError(msg) from exc
    if now != original:
        msg = f"restoring {original} read back {now}. Set it by hand before using the radio."
        raise SuiteAbortedError(msg)


def set_check(client: CatClient, command: Command, read_frame: str) -> CheckResult:
    """Set the current value (and, for a toggle, its opposite), then restore and verify it."""
    label = f"{read_frame} (set)"
    if (denial := _denial(read_frame)) is not None:
        return CheckResult(label, Status.DENIED, detail=denial)
    try:
        original = client.read(read_frame)
    except CatError as exc:
        return CheckResult(label, Status.SKIPPED, detail=f"cannot read current value: {exc}")
    if (denial := _denial(original)) is not None:
        return CheckResult(label, Status.DENIED, original, denial)
    trials = [_flip(original), original] if command.code in TOGGLES else [original]
    problems: list[str] = []
    try:
        for value in trials:
            client.set(value)
            if (back := client.read(read_frame)) != value:
                problems.append(f"set {value}, read back {back}")
    except CatError as exc:
        problems.append(str(exc))
    finally:
        _restore(client, read_frame, original)
    status = Status.FAIL if problems else Status.PASS
    return CheckResult(label, status, original, "; ".join(problems))


def run(client: CatClient, *, allow_set: bool = False) -> Report:
    """Run the read checks, the vendor reads, then (if ``allow_set``) the set checks."""
    report = Report()
    try:
        preconditions(client)
        for command in CATALOGUE.values():
            report.results.extend(read_check(client, frame) for frame in read_frames(command))
        report.results.extend(vendor_check(client, code) for code in VENDOR_READS)
        if allow_set:
            for command in CATALOGUE.values():
                report.results.extend(_set_checks(client, command))
    except SuiteAbortedError as exc:
        report.aborted = str(exc)
    return report


def _set_checks(client: CatClient, command: Command) -> list[CheckResult]:
    label = f"{command.code} (set)"
    if command.set is None:
        return []
    if command.read is None:
        return [CheckResult(label, Status.SKIPPED, detail="no read form to check or restore")]
    if command.code in SET_SKIP:
        return [CheckResult(label, Status.SKIPPED, detail=SET_SKIP[command.code])]
    return [set_check(client, command, frame) for frame in read_frames(command)]
