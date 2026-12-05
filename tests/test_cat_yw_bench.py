"""The one entry point that may send ``YW`` to a radio (ADR 0015 §4, WS7 D7.8)."""

from pathlib import Path

import pytest

from ft991a.cat.errors import (
    CatProtocolError,
    DeniedCommandError,
    MalformedFrameError,
    SuiteAbortedError,
)
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient
from ft991a.cat.yw import CONFORMANCE, STATUS, Case, Step
from ft991a.cat.yw_bench import check_procedure, exchange, run_yw_bench
from ft991a.cat.yw_sim import SweepSimulatedRadio
from yw_runner import PROCEDURE_TEXT, bench, procedure

PACKAGE = next(p for p in Path(__file__).resolve().parents if (p / "src").is_dir()) / "src"


def test_only_the_bench_entry_point_sends_yw() -> None:
    callers = sorted(
        path.name
        for path in (PACKAGE / "ft991a").rglob("*.py")
        if ".send_yw(" in path.read_text(encoding="utf-8")
    )
    assert callers == ["yw_bench.py"]
    text = (PACKAGE / "ft991a" / "cat" / "yw_bench.py").read_text(encoding="utf-8")
    assert ".key()" not in text
    assert "TX1" not in text.replace("``TX1;``", "")


@pytest.mark.parametrize("frame", ["YW1;", "YW2", "YW;", "YW0;", "YW3000;"])
def test_read_and_set_still_refuse_yw(frame: str) -> None:
    client = CatClient(SweepSimulatedRadio())
    with pytest.raises(DeniedCommandError):
        client.read(frame if frame.endswith(";") else frame + ";")
    with pytest.raises(DeniedCommandError):
        client.set(frame if frame.endswith(";") else frame + ";")


@pytest.mark.parametrize("frame", ["TX1;", "YW;TX1;", "yw1;", "YW1", "YWA;", "YW" + "1" * 27 + ";"])
def test_send_yw_takes_one_yw_frame_only(frame: str) -> None:
    radio = SweepSimulatedRadio()
    with pytest.raises(MalformedFrameError):
        CatClient(radio).send_yw(frame)
    assert radio.received == []


class _Timing(SimulatedRadio):
    def __init__(self) -> None:
        super().__init__(answers={"YW;": "YW000000000;"})
        self.timeouts: list[float] = []

    def read_frame(self, timeout_s: float) -> bytes:
        self.timeouts.append(timeout_s)
        return super().read_frame(timeout_s)


def test_send_yw_waits_for_reads_and_settles_for_sets() -> None:
    radio = _Timing()
    client = CatClient(radio, timeout_s=1.5, settle_s=0.25)
    assert client.send_yw(STATUS) == "YW000000000;"
    for frame in ("YW1;", "YW3000;", "YW0;", "YW2;", "YW9;"):
        client.send_yw(frame)
    assert radio.timeouts == [1.5, 1.5, 1.5, 0.25, 0.25, 0.25]


def test_send_yw_rejects_a_non_ascii_answer() -> None:
    radio = SweepSimulatedRadio(answers={"YW;": "YWé;"})
    radio.faults["YW;"] = "YWé;".encode()
    with pytest.raises(CatProtocolError):
        CatClient(radio).send_yw(STATUS)


# --------------------------------------------------------------------------- the procedure


def test_the_procedure_must_be_the_dummy_load_sweep_procedure(tmp_path: Path) -> None:
    check_procedure(procedure(tmp_path))
    other = tmp_path / "docs" / "bench" / "swr-scale.md"
    other.write_text(PROCEDURE_TEXT, encoding="utf-8")
    with pytest.raises(SuiteAbortedError, match=r"is not docs/bench/swr-sweep\.md"):
        check_procedure(other)
    with pytest.raises(SuiteAbortedError, match="does not exist"):
        check_procedure(tmp_path / "x" / "docs" / "bench" / "swr-sweep.md")
    receive = procedure(
        tmp_path, PROCEDURE_TEXT.replace("transmit into a dummy load", "receive only")
    )
    with pytest.raises(SuiteAbortedError, match="dummy load"):
        check_procedure(receive)


def test_the_repository_has_no_sweep_procedure_yet() -> None:
    # D7.9 writes docs/bench/swr-sweep.md; until then the entry point cannot run.
    with pytest.raises(SuiteAbortedError, match="does not exist"):
        check_procedure(PACKAGE.parent / "docs" / "bench" / "swr-sweep.md")


def test_nothing_is_sent_without_the_procedure(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio()
    with pytest.raises(SuiteAbortedError):
        run_yw_bench(CatClient(radio), tmp_path / "swr-sweep.md")
    assert radio.received == []


def test_nothing_is_sent_if_the_radio_is_transmitting(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio()
    radio.tx = "1"
    with pytest.raises(SuiteAbortedError, match="transmitting"):
        bench(radio, tmp_path)
    assert radio.received == [b"TX;", b"AI;"]


def test_a_case_with_a_denied_frame_is_refused_before_anything_keys(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio()
    case = Case("bad", (), (Step("YW1;", r"YW1\d{4};"), Step("TX1;")), keys=False)
    with pytest.raises(DeniedCommandError):
        bench(radio, tmp_path, (*CONFORMANCE[:1], case))
    assert radio.received == [b"TX;", b"AI;"]


# --------------------------------------------------------------------------- the run


def test_a_mismatch_fails_the_case_and_stops(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio()
    [result] = bench(radio, tmp_path, (Case("x", (), (Step(STATUS, "YW1.*"),), keys=False),))
    assert not result.passed
    assert "wanted YW1" in result.detail
    assert radio.received[-2:] == [b"YW0;", b"TX0;"]


def test_a_step_that_never_settles_fails(tmp_path: Path) -> None:
    never = Step(STATUS, r"YW.*", until="never", repeats=3)
    [result] = bench(SweepSimulatedRadio(), tmp_path, (Case("y", (), (never,), keys=False),))
    assert not result.passed
    assert result.detail == "YW; never reached never"
    assert len(result.exchanges) == 3


def test_a_link_error_fails_the_case(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio(faults={"FA;": b""})
    [result] = bench(radio, tmp_path, (Case("z", (), (Step("FA;", "FA.*"),), keys=False),))
    assert not result.passed
    assert "no complete answer" in result.detail


def test_a_failed_stop_aborts(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio(faults={"TX0;": b"?;"})
    with pytest.raises(SuiteAbortedError, match="could not stop"):
        bench(radio, tmp_path, CONFORMANCE[:1])


def test_exchange_routes_frames() -> None:
    radio = SweepSimulatedRadio()
    client = CatClient(radio, timeout_s=0.0, settle_s=0.0)
    assert exchange(client, "FA;") == "FA014200000;"
    assert exchange(client, "AG0100;") == ""
    assert exchange(client, "YW3000;") == "?;"
    radio.faults["RT1;"] = b"?;"
    assert exchange(client, "RT1;") == "?;"
    assert exchange(client, "FT3;") == ""
    with pytest.raises(DeniedCommandError):
        exchange(client, "TX1;")


def test_the_sweeps_in_a_full_run(tmp_path: Path) -> None:
    radio = SweepSimulatedRadio()
    results = bench(radio, tmp_path)
    assert all(r.passed for r in results), [r.detail for r in results if not r.passed]
    assert radio.sweeps == 7  # the full sweep and the six stop cases
    assert radio.keys == 0
    assert all(f != b"TX1;" for f in radio.received)
