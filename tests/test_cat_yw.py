"""The ``YW`` grammar and its conformance cases (WS7 D7.8, ``docs/cat/yw-sweep.md``)."""

import re

import pytest

from ft991a.cat.denylist import MAX_FRAME
from ft991a.cat.yw import (
    CARRIER_MODES,
    CONFORMANCE,
    DEAD_MAN_MS,
    INVALID_RUN_LIMIT,
    MAX_POINTS,
    MAX_POWER_W,
    MAX_SPAN_HZ,
    METER_MAX,
    MIN_POINTS,
    NEVER_TOKEN,
    NO_VALUE,
    PAGE_ANSWER,
    PREPARE,
    PREPARE_ANSWER,
    SESSION_MS,
    STATUS,
    STATUS_ANSWER,
    STOP,
    TOKEN_WINDOW_MS,
    Case,
    Flag,
    Point,
    Reason,
    State,
    Status,
    Step,
    Sweep,
    check_sweep,
    page_answer,
    page_frame,
    parse_page,
    parse_start,
    parse_status,
    start_frame,
    status_answer,
)
from ft991a.cat.yw_sim import SweepSimulatedRadio
from yw_runner import ask, fill, run_case

SWEEP = Sweep(1234, 14_100_000, 100_000, 11, "5")


def test_adr_0012_limits() -> None:
    assert (TOKEN_WINDOW_MS, DEAD_MAN_MS, SESSION_MS) == (2_000, 500, 60_000)
    assert (MAX_SPAN_HZ, MIN_POINTS, MAX_POINTS, MAX_POWER_W) == (1_000_000, 2, 101, 10)
    assert (INVALID_RUN_LIMIT, NO_VALUE, METER_MAX, NEVER_TOKEN) == (2, 999, 255, 0)
    assert dict(CARRIER_MODES) == {"4": "FM", "5": "AM"}


def test_forms() -> None:
    assert (PREPARE, STOP, STATUS) == ("YW1;", "YW0;", "YW;")
    assert start_frame(SWEEP) == "YW21234014100000010000001" + "15;"
    assert len(start_frame(SWEEP)) == 28 <= MAX_FRAME
    assert page_frame(7) == "YW3007;"
    assert page_frame(100) == "YW3100;"


def test_codes_are_stable() -> None:
    assert [int(s) for s in State] == [0, 1, 2, 3, 4, 5]
    assert [int(f) for f in Flag] == [0, 1, 2, 3, 4]
    assert {r.name: int(r) for r in Reason} == {
        "NONE": 0,
        "FINISHED": 1,
        "MALFORMED": 10,
        "NO_PREPARE": 11,
        "TOKEN_MISMATCH": 12,
        "TOKEN_EXPIRED": 13,
        "SPAN": 20,
        "POINTS": 21,
        "MODE": 22,
        "OUTSIDE_STOCK_LIMITS": 23,
        "CROSSES_FILTER_SLOT": 24,
        "TRANSMITTING": 30,
        "NOT_VFO": 31,
        "SCANNING": 32,
        "TUNER_ON": 33,
        "SPLIT_ON": 34,
        "CLARIFIER_ON": 35,
        "PROTECT_OFF": 36,
        "HOST_STOP": 40,
        "CAT_SET": 41,
        "REJECTED_FRAME": 42,
        "DEAD_MAN": 44,
        "SESSION_LIMIT": 45,
        "TOT": 46,
        "PTT_OR_PANEL": 50,
        "MENU_BAND_MODE": 51,
        "OTHER_TX_SOURCE": 52,
        "PLL_UNLOCK": 53,
        "TX_ENABLE_DROPPED": 54,
        "INVALID_READINGS": 55,
        "SWR_TRIP": 56,
        "BAND_EDGE": 57,
    }


def test_frequencies() -> None:
    assert SWEEP.frequencies() == list(range(14_100_000, 14_200_001, 10_000))
    assert Sweep(1, 7_000_000, 10, 3, "4").frequencies() == [7_000_000, 7_000_005, 7_000_010]
    assert Sweep(1, 7_000_000, 1, 2, "4").frequencies() == [7_000_000, 7_000_001]


def test_parse_start() -> None:
    assert parse_start(start_frame(SWEEP)[2:-1]) == SWEEP
    for bad in ("", "21234", start_frame(SWEEP)[2:-2], start_frame(SWEEP)[2:-1] + "0", "3" * 25):
        assert parse_start(bad) is None
    assert parse_start("2123401410000001000000110A".replace("A", "x")) is None


@pytest.mark.parametrize(
    ("sweep", "reason"),
    [
        (SWEEP, None),
        (Sweep(1, 14_000_000, 1_000_000, 101, "4"), None),
        (Sweep(1, 14_000_000, 1_000_001, 11, "5"), Reason.SPAN),
        (Sweep(1, 14_000_000, 0, 2, "5"), Reason.SPAN),
        (Sweep(1, 14_000_000, 9, 11, "5"), Reason.SPAN),
        (Sweep(1, 14_000_000, 10, 11, "5"), None),
        (Sweep(1, 14_000_000, 1, 2, "5"), None),
        (Sweep(1, 14_000_000, 100, 1, "5"), Reason.POINTS),
        (Sweep(1, 14_000_000, 100, 102, "5"), Reason.POINTS),
        (Sweep(1, 14_000_000, 100, 101, "5"), None),
        (Sweep(1, 14_000_000, 100, 2, "2"), Reason.MODE),
        (Sweep(1, 14_000_000, 100, 2, "6"), Reason.MODE),
    ],
)
def test_check_sweep(sweep: Sweep, reason: Reason | None) -> None:
    assert check_sweep(sweep) is reason


def test_status() -> None:
    answer = status_answer(State.STOPPED, Reason.DEAD_MAN, 7, 101)
    assert answer == "YW544007101;"
    assert STATUS_ANSWER.fullmatch(answer)
    assert parse_status(answer) == Status(State.STOPPED, Reason.DEAD_MAN, 7, 101)
    for bad in ("YW644007101;", "YW54400710;", "YW;", "YW0000000000;"):
        assert parse_status(bad) is None


@pytest.mark.parametrize(
    ("args", "answer", "point"),
    [
        (
            (0, 14_100_000, 42, 120, Flag.VALID),
            "YW300001410000004212" + "00;",
            Point(0, 14_100_000, 42, 120, Flag.VALID),
        ),
        (
            (1, 14_110_000, 0, 120, Flag.VALID),
            "YW300101411000000012" + "00;",
            Point(1, 14_110_000, 0, 120, Flag.VALID),
        ),
        (
            (2, 14_120_000, 0, 5, Flag.LOW_PO),
            "YW3002014120000999005" + "1;",
            Point(2, 14_120_000, None, 5, Flag.LOW_PO),
        ),
        (
            (3, 14_130_000, 255, 120, Flag.OVER_RANGE),
            "YW3003014130000999120" + "2;",
            Point(3, 14_130_000, None, 120, Flag.OVER_RANGE),
        ),
        (
            (4, 14_140_000, None, None, Flag.NOT_REACHED),
            "YW3004014140000999999" + "4;",
            Point(4, 14_140_000, None, None, Flag.NOT_REACHED),
        ),
        (
            (5, 14_150_000, None, 255, Flag.NO_READING),
            "YW3005014150000999255" + "3;",
            Point(5, 14_150_000, None, 255, Flag.NO_READING),
        ),
        (
            (6, 14_160_000, 255, 255, Flag.VALID),
            "YW3006014160000255255" + "0;",
            Point(6, 14_160_000, 255, 255, Flag.VALID),
        ),
    ],
)
def test_page(
    args: tuple[int, int, int | None, int | None, Flag], answer: str, point: Point
) -> None:
    assert page_answer(*args) == answer
    assert PAGE_ANSWER.fullmatch(answer)
    assert parse_page(answer) == point


def test_an_invalid_point_never_carries_a_value_that_reads_as_a_match() -> None:
    for flag in Flag:
        if flag is not Flag.VALID:
            answer = page_answer(0, 14_100_000, 0, 120, flag)
            assert answer[15:18] == "999"
    assert page_answer(0, 14_100_000, None, 120, Flag.VALID)[15:18] == "999"


@pytest.mark.parametrize(
    "answer",
    [
        "YW3000014100000999120" + "0;",  # valid flag with no value
        "YW3000014100000256120" + "0;",  # valid flag, value off the meter
        "YW3000014100000042256" + "0;",  # valid flag, PO off the meter
        "YW3000014100000042999" + "0;",  # valid flag, no PO
        "YW3000014100000000120" + "1;",  # an invalid point that would read 1.0:1
        "YW3000014100000255120" + "2;",  # over range carrying a value
        "YW3000014100000999256" + "1;",  # PO off the meter
        "YW3000014100000999998" + "1;",
        "YW3000014100000999120" + "5;",
        "YW300014100000999120" + "1;",
    ],
)
def test_dishonest_or_malformed_pages_are_rejected(answer: str) -> None:
    assert parse_page(answer) is None


def test_prepare_answer() -> None:
    match = PREPARE_ANSWER.fullmatch("YW10042;")
    assert match is not None
    assert int(match["token"]) == 42
    assert PREPARE_ANSWER.fullmatch("YW1042;") is None


# --------------------------------------------------------------------------- conformance


@pytest.mark.parametrize("case", CONFORMANCE, ids=lambda case: case.name)
def test_conformance_case_passes_on_the_model(case: Case) -> None:
    radio = SweepSimulatedRadio()
    log = run_case(radio, case)
    assert log
    assert radio.tx == "0"
    assert radio.drive_w == 0


@pytest.mark.parametrize("case", CONFORMANCE, ids=lambda case: case.name)
def test_a_case_that_sends_a_start_form_is_marked_as_keying(case: Case) -> None:
    starts = any(step.send.startswith("YW2") for step in case.steps)
    assert case.keys is starts


def test_only_marked_cases_key_the_model() -> None:
    for case in CONFORMANCE:
        radio = SweepSimulatedRadio()
        run_case(radio, case)
        assert radio.keys == 0  # never through stock TX1
        if not case.keys:
            assert radio.sweeps == 0, case.name


def test_cases_cover_the_cat_checkable_controls() -> None:
    covered = {control for case in CONFORMANCE for control in case.controls}
    # 2 (power) and the operator events of 7 need the bench (W4); see docs/cat/yw-sweep.md.
    assert covered == {1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}
    assert len({case.name for case in CONFORMANCE}) == len(CONFORMANCE)


def test_every_frame_fits_the_receive_record() -> None:
    for case in CONFORMANCE:
        for step in case.steps:
            assert len(fill(step.send, {"token": "0001", "ag": "000"})) <= MAX_FRAME


def test_the_runner_reports_a_mismatch_and_a_step_that_never_settles() -> None:
    radio = SweepSimulatedRadio()
    with pytest.raises(AssertionError, match="wanted"):
        run_case(radio, Case("x", (), (Step(STATUS, "YW1.*"),), keys=False))
    never = Step(STATUS, r"YW.*", until="never", repeats=3)
    with pytest.raises(AssertionError, match="never reached"):
        run_case(radio, Case("y", (), (never,), keys=False))
    assert ask(radio, "FA;") == "FA014200000;"
    assert fill(r"FA{fa}\d{6}", {"fa": "1"}) == r"FA1\d{6}"
    assert re.fullmatch(fill(r"\d{2}", {}), "12")
