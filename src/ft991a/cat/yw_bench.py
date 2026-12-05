"""The one entry point that may send ``YW`` to a radio: the bench conformance run (ADR 0015 §4).

:func:`run_yw_bench` runs the ``YW`` conformance cases (:data:`ft991a.cat.yw.CONFORMANCE`)
over a :class:`ft991a.cat.transport.CatClient`. It is part of the WS9 conformance suite and
obeys ADR 0015 §4:

- it runs only under the bench procedure ``docs/bench/swr-sweep.md``, and only if that
  procedure's header says *Radio activity: transmit into a dummy load*;
- ``YW`` frames go through :meth:`CatClient.send_yw`, which nothing else calls (a test checks);
  every other frame goes through :meth:`CatClient.read` or :meth:`CatClient.set` and the
  deny-list, so the run can never send ``TX1;``;
- after every case it sends the stop form and ``TX0;``, whatever happened.

Only the human maintainer runs it against a radio (CLAUDE.md rule 3). Tests run it against
the simulator (:mod:`ft991a.cat.yw_sim`).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from ft991a.cat.denylist import check
from ft991a.cat.errors import CatError, CatRejectedError, SuiteAbortedError
from ft991a.cat.suite import preconditions
from ft991a.cat.yw import CONFORMANCE, STOP, Case

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from ft991a.cat.transport import CatClient

#: The bench procedure the run must be started under.
PROCEDURE_PATH: Final = ("docs", "bench", "swr-sweep.md")
#: The header row that procedure must carry.
DUMMY_LOAD_ROW: Final = re.compile(
    r"^\| Radio activity \| transmit into a dummy load \|$", re.MULTILINE
)


@dataclass(slots=True)
class CaseResult:
    """One case: whether it passed, why not, and every exchange (frame, answer)."""

    name: str
    passed: bool = True
    detail: str = ""
    exchanges: list[tuple[str, str]] = field(default_factory=list)


def fill(text: str, values: dict[str, str]) -> str:
    """Put captured values in for ``{name}``; regular-expression counts such as ``{6}`` stay."""
    return re.sub(r"\{([a-z]+)\}", lambda m: values[m[1]], text)


def check_procedure(procedure: Path) -> None:
    """Refuse unless ``procedure`` is ``docs/bench/swr-sweep.md`` and requires a dummy load.

    Raises:
        SuiteAbortedError: it is another file, missing, or does not require a dummy load.
    """
    if procedure.parts[-3:] != PROCEDURE_PATH:
        msg = f"{procedure} is not {'/'.join(PROCEDURE_PATH)}; YW runs only under that procedure"
        raise SuiteAbortedError(msg)
    if not procedure.is_file():
        msg = f"{procedure} does not exist yet (D7.9 writes it)"
        raise SuiteAbortedError(msg)
    if DUMMY_LOAD_ROW.search(procedure.read_text(encoding="utf-8")) is None:
        msg = f"{procedure} does not require a dummy load (Radio activity)"
        raise SuiteAbortedError(msg)


def exchange(client: CatClient, frame: str) -> str:
    """Send one frame of a case and return the answer (``""`` for none, ``?;`` for a refusal).

    Raises:
        RefusedFrameError: a non-``YW`` frame the deny-list refuses; nothing was sent.
        CatError: the link failed.
    """
    if frame.startswith("YW"):
        return client.send_yw(frame)
    try:
        if check(frame).is_read:
            return client.read(frame)
        client.set(frame)
    except CatRejectedError:
        return "?;"
    return ""


def run_case(client: CatClient, case: Case, sleep: Callable[[float], None]) -> CaseResult:
    """Run one case; a mismatch or a link error ends it. Always stop and unkey afterwards."""
    result = CaseResult(case.name)
    values: dict[str, str] = {}
    try:
        for step in case.steps:
            for _ in range(step.repeats):
                sleep(step.wait_ms / 1000)
                frame = fill(step.send, values)
                answer = exchange(client, frame)
                result.exchanges.append((frame, answer))
                match = re.fullmatch(fill(step.expect, values), answer)
                if match is None:
                    result.passed = False
                    result.detail = f"{frame} answered {answer!r}, wanted {step.expect}"
                    return result
                values.update(match.groupdict())
                if step.until is None or re.fullmatch(step.until, answer):
                    break
            else:
                result.passed = False
                result.detail = f"{step.send} never reached {step.until}"
                return result
    except CatError as exc:
        result.passed = False
        result.detail = str(exc)
        return result
    finally:
        _safe_stop(client)
    return result


def _safe_stop(client: CatClient) -> None:
    try:
        client.send_yw(STOP)
        client.set("TX0;")
    except CatError as exc:
        msg = f"could not stop the sweep: {exc}. Switch the radio to receive by hand."
        raise SuiteAbortedError(msg) from exc


def run_yw_bench(
    client: CatClient,
    procedure: Path,
    *,
    cases: Sequence[Case] = CONFORMANCE,
    sleep: Callable[[float], None] = time.sleep,
) -> list[CaseResult]:
    """Run the ``YW`` conformance cases under the dummy-load bench procedure ``procedure``.

    Raises:
        SuiteAbortedError: the procedure check or the suite's preconditions failed (nothing
            was sent after them), or a case could not be stopped.
        RefusedFrameError: a case holds a frame the deny-list refuses (a bug in the case).
    """
    check_procedure(procedure)
    preconditions(client)
    for case in cases:
        for step in case.steps:
            if not step.send.startswith("YW"):
                check(fill(step.send, dict.fromkeys(_names(step.send), "000")))
    return [run_case(client, case, sleep) for case in cases]


def _names(text: str) -> list[str]:
    return re.findall(r"\{([a-z]+)\}", text)
