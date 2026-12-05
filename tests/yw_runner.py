"""Helpers for the ``YW`` tests: raw frames to the simulator, and the bench run over it."""

from pathlib import Path

from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient
from ft991a.cat.yw import CONFORMANCE, Case
from ft991a.cat.yw_bench import CaseResult, run_yw_bench
from ft991a.cat.yw_sim import SweepSimulatedRadio

PROCEDURE_TEXT = "| field | value |\n|---|---|\n| Radio activity | transmit into a dummy load |\n"


def ask(radio: SimulatedRadio, frame: str) -> str:
    radio.write(frame.encode("ascii"))
    return radio.read_frame(0.0).decode("ascii")


def procedure(root: Path, text: str = PROCEDURE_TEXT) -> Path:
    path = root / "docs" / "bench" / "swr-sweep.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def bench(
    radio: SweepSimulatedRadio, root: Path, cases: tuple[Case, ...] = CONFORMANCE
) -> list[CaseResult]:
    """Run the bench entry point over ``radio``; sleeping moves the model's clock."""
    client = CatClient(radio, timeout_s=0.0, settle_s=0.0)
    return run_yw_bench(
        client, procedure(root), cases=cases, sleep=lambda s: radio.advance(round(s * 1000))
    )
