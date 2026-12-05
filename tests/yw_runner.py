"""Runs a ``YW`` conformance case (``ft991a.cat.yw.CONFORMANCE``) against the simulator.

Frames go straight to the simulated channel: the client refuses every ``YW`` frame (the
code is reserved), and the bench-round runner for a real radio waits on its own decision
(ADR 0014, Consequences). Waits move the simulator's clock, so a case runs at once.
"""

import re

from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.yw import Case
from ft991a.cat.yw_sim import SweepSimulatedRadio


def ask(radio: SimulatedRadio, frame: str) -> str:
    radio.write(frame.encode("ascii"))
    return radio.read_frame(0.0).decode("ascii")


def fill(text: str, values: dict[str, str]) -> str:
    """Put captured values in for ``{name}``; regex counts such as ``{6}`` stay."""
    return re.sub(r"\{([a-z]+)\}", lambda m: values[m[1]], text)


def run_case(radio: SweepSimulatedRadio, case: Case) -> list[tuple[str, str]]:
    """Run every step; return the exchanges. Raise AssertionError on the first mismatch."""
    values: dict[str, str] = {}
    log: list[tuple[str, str]] = []
    for step in case.steps:
        for _ in range(step.repeats):
            radio.advance(step.wait_ms)
            frame = fill(step.send, values)
            answer = ask(radio, frame)
            log.append((frame, answer))
            match = re.fullmatch(fill(step.expect, values), answer)
            assert match is not None, f"{case.name}: {frame} -> {answer!r}, wanted {step.expect}"
            values.update(match.groupdict())
            if step.until is None or re.fullmatch(step.until, answer):
                break
        else:
            msg = f"{case.name}: {step.send} never reached {step.until}"
            raise AssertionError(msg)
    return log
