"""Host-model tests of every ADR 0012 control, through the ``YW`` simulator (WS7 D7.8).

The model (:mod:`ft991a.cat.yw_sim`) is the reference the D7.9 MAIN patch is tested
against. Each test names the control it shows.
"""

from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ft991a.cat import yw_sim
from ft991a.cat.catalogue import CATALOGUE, read_frames
from ft991a.cat.sim import TxSimulatedRadio, dip_load
from ft991a.cat.yw import (
    PREPARE,
    STATUS,
    STOP,
    Flag,
    Reason,
    State,
    Sweep,
    parse_page,
    parse_status,
    start_frame,
)
from ft991a.cat.yw_sim import (
    DEFAULT_TX_RANGES,
    HOLDS,
    KEY_UP_MS,
    POINT_TIMEOUT_MS,
    SETTLE_MS,
    STOP_REASONS,
    UNKEY_MS,
    WIDE_TX_RANGES,
    Event,
    SweepSimulatedRadio,
)
from ft991a.swr_protect import TRIP_RHO_PERCENT, cap_watts
from yw_runner import ask

if TYPE_CHECKING:
    from collections.abc import Iterator

IN_BAND = (14_100_000, 100_000, 11, "5")


def prepare(radio: SweepSimulatedRadio, *, port2: bool = False) -> int:
    if port2:
        radio.write_port2(PREPARE.encode())
        answer = radio.read_frame(0.0).decode()
    else:
        answer = ask(radio, PREPARE)
    assert answer.startswith("YW1"), answer
    return int(answer[3:7])


def start(
    radio: SweepSimulatedRadio,
    sweep: tuple[int, int, int, str] = IN_BAND,
    *,
    wait_ms: int = 0,
    token: int | None = None,
) -> str:
    got = prepare(radio)
    radio.advance(wait_ms)
    return ask(radio, start_frame(Sweep(got if token is None else token, *sweep)))


def status(radio: SweepSimulatedRadio) -> tuple[State, Reason, int, int]:
    parsed = parse_status(ask(radio, STATUS))
    assert parsed is not None
    return parsed.state, parsed.reason, parsed.done, parsed.total


def run(radio: SweepSimulatedRadio, ms: int, poll_ms: int = 200) -> None:
    """Let time pass while polling like a well-behaved host."""
    for _ in range(ms // poll_ms):
        radio.advance(poll_ms)
        ask(radio, STATUS)


def page(radio: SweepSimulatedRadio, index: int) -> tuple[int | None, int | None, Flag]:
    point = parse_page(ask(radio, f"YW3{index:03d};"))
    assert point is not None
    return point.swr_raw, point.po, point.flag


def sweeping() -> SweepSimulatedRadio:
    radio = SweepSimulatedRadio()
    assert start(radio) == ""
    assert status(radio)[0] is State.SWEEPING
    return radio


def long_sweep() -> SweepSimulatedRadio:
    """101 points: about 12 s, so time-based tests do not run into the end."""
    radio = SweepSimulatedRadio()
    assert start(radio, (14_100_000, 100_000, 101, "5")) == ""
    return radio


def settled(radio: SweepSimulatedRadio) -> State:
    radio.advance(UNKEY_MS + 10)
    return status(radio)[0]


# --------------------------------------------------------------------------- the happy path


def test_a_full_sweep() -> None:
    radio = SweepSimulatedRadio(load=dip_load(14_150_000, 100_000))
    radio.state["MS;"] = "MS2;"
    assert start(radio) == ""
    assert (radio.tx, radio.sweeps, radio.keys) == ("1", 1, 0)
    assert radio.state["MS;"] == "MS3;"  # control 12: meter forced to SWR
    assert radio.state["MD0;"] == "MD05;"
    assert ask(radio, "TX;") == "TX1;"  # control 12: shown as transmit
    run(radio, 3_000)
    assert status(radio) == (State.DONE, Reason.FINISHED, 11, 11)
    swr = [page(radio, i)[0] for i in range(11)]
    assert swr == [71, 49, 32, 20, 12, 10, 12, 20, 32, 49, 71]
    assert {page(radio, i)[1:] for i in range(11)} == {(120, Flag.VALID)}
    assert ask(radio, "YW3011;") == "?;"
    assert radio.state["MS;"] == "MS2;"  # control 9: restored
    assert radio.state["FA;"] == "FA014150000;"  # ADR 0015: parked on the minimum
    assert radio.state["MD0;"] == "MD02;"
    assert radio.tx == "0"


def test_point_timing() -> None:
    radio = sweeping()
    radio.advance(KEY_UP_MS + SETTLE_MS)
    assert status(radio)[2] == 0  # first sample only
    radio.advance(10)
    assert status(radio)[2] == 1  # two agreeing samples
    assert radio.state["FA;"] == "FA014110000;"
    radio.advance(SETTLE_MS)
    assert status(radio)[2] == 1
    radio.advance(10)
    assert status(radio)[2] == 2


def test_pages_while_running_show_points_not_reached() -> None:
    radio = sweeping()
    assert page(radio, 0) == (None, None, Flag.NOT_REACHED)
    assert ask(radio, "YW3000;") == "YW3000014100000999999" + "4;"


def test_no_results_before_the_first_sweep() -> None:
    radio = SweepSimulatedRadio()
    assert ask(radio, "YW3000;") == "?;"
    assert status(radio) == (State.IDLE, Reason.NONE, 0, 0)


# --------------------------------------------------------------------------- control 1


def test_1_prepare_returns_a_new_token_each_time() -> None:
    radio = SweepSimulatedRadio()
    tokens = [prepare(radio) for _ in range(50)]
    assert len(set(tokens)) > 40
    assert 0 not in tokens
    assert status(radio)[0] is State.IDLE  # the status read cancelled the last prepare


def test_1_tokens_are_never_zero() -> None:
    radio = SweepSimulatedRadio()
    assert all(prepare(radio) for _ in range(20_000))


def test_1_start_echoes_the_token() -> None:
    radio = SweepSimulatedRadio(tokens=iter([42, 43]))
    assert start(radio, token=41) == "?;"
    assert status(radio) == (State.IDLE, Reason.TOKEN_MISMATCH, 0, 0)
    assert start(radio, token=43) == ""
    assert radio.sweeps == 1


@pytest.mark.parametrize(("wait_ms", "ok"), [(0, True), (2_000, True), (2_010, False)])
def test_1_token_expires_after_2_s(wait_ms: int, ok: bool) -> None:  # noqa: FBT001
    radio = SweepSimulatedRadio()
    assert start(radio, wait_ms=wait_ms) == ("" if ok else "?;")
    assert radio.sweeps == int(ok)
    if not ok:
        assert status(radio)[:2] == (State.IDLE, Reason.TOKEN_EXPIRED)


def test_1_a_token_is_used_once() -> None:
    radio = SweepSimulatedRadio(tokens=iter([7]))
    token = prepare(radio)
    frame = start_frame(Sweep(token, 14_100_000, 100_000, 11, "4"))
    assert ask(radio, frame[:-2] + "2;") == "?;"  # refused: AM/FM only
    assert ask(radio, frame) == "?;"
    assert status(radio)[1] is Reason.NO_PREPARE
    assert radio.sweeps == 0


@pytest.mark.parametrize("between", ["FA;", "YW;", "YW0;", "YW3000;", "TX0;", "QQ;", "YW9;"])
def test_1_anything_between_prepare_and_start_cancels(between: str) -> None:
    radio = SweepSimulatedRadio()
    token = prepare(radio)
    ask(radio, between)
    assert ask(radio, start_frame(Sweep(token, *IN_BAND))) == "?;"
    assert radio.sweeps == 0
    assert status(radio)[1] is Reason.NO_PREPARE


def test_1_a_frame_on_the_other_port_cancels() -> None:
    radio = SweepSimulatedRadio()
    token = prepare(radio)
    radio.write_port2(b"FA;")
    assert radio.read_frame(0.0) == b"FA014200000;"
    assert ask(radio, start_frame(Sweep(token, *IN_BAND))) == "?;"


def test_1_the_start_must_come_on_the_port_of_the_prepare() -> None:
    radio = SweepSimulatedRadio()
    token = prepare(radio, port2=True)
    assert ask(radio, start_frame(Sweep(token, *IN_BAND))) == "?;"
    token = prepare(radio, port2=True)
    radio.write_port2(start_frame(Sweep(token, *IN_BAND)).encode())
    assert radio.read_frame(0.0) == b""
    assert radio.sweeps == 1


def test_1_start_without_prepare() -> None:
    radio = SweepSimulatedRadio()
    assert ask(radio, start_frame(Sweep(1234, *IN_BAND))) == "?;"
    assert status(radio)[:2] == (State.IDLE, Reason.NO_PREPARE)


@pytest.mark.parametrize("params", ["", "x", "1234", "1234" + "0" * 30])
def test_1_malformed_start(params: str) -> None:
    radio = SweepSimulatedRadio()
    prepare(radio)
    assert ask(radio, f"YW2{params};") == "?;"
    assert status(radio)[1] is Reason.MALFORMED


def test_1_no_transmission_without_a_valid_pair_golden() -> None:
    radio = SweepSimulatedRadio()
    frames = [PREPARE, STATUS, STOP, "YW3000;", "YW2;", "YW;;", "YW", "yw1;", "TX0;", "FA;"]
    frames += [start_frame(Sweep(t, *IN_BAND)) for t in (0, 1234, 9999)]
    for frame in frames:
        ask(radio, frame)
        ask(radio, frame)
    assert radio.sweeps == 0
    assert radio.tx == "0"


ALPHABET = st.sampled_from(
    ["prepare", "start", "start-bad", "status", "stop", "page", "fa", "noise", "wait"]
)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(ALPHABET, st.integers(0, 300)), max_size=30))
def test_1_only_a_prepare_answered_then_echoed_at_once_starts(
    actions: list[tuple[str, int]],
) -> None:
    radio = SweepSimulatedRadio()
    last: tuple[str, int, int] | None = None  # (frame, its answer's token, time)
    for action, wait in actions:
        radio.advance(wait - wait % 10)
        before = radio.sweeps
        frame = {
            "prepare": PREPARE,
            "status": STATUS,
            "stop": STOP,
            "page": "YW3000;",
            "fa": "FA;",
            "noise": "Q;",
            "wait": "IF;",
        }.get(action)
        if action in {"start", "start-bad"}:
            token = last[1] if last is not None and last[0] == PREPARE else 1
            token += action == "start-bad"
            frame = start_frame(Sweep(token % 10_000, *IN_BAND))
        assert frame is not None
        answer = ask(radio, frame)
        if radio.sweeps != before:
            assert action == "start"
            assert last is not None
            assert last[0] == PREPARE
            assert radio.now_ms - last[2] <= 2_000
        token_now = int(answer[3:7]) if frame == PREPARE and answer != "?;" else -1
        last = (frame, token_now, radio.now_ms)
        if radio.sweep_state is State.SWEEPING:
            ask(radio, STOP)
            radio.advance(UNKEY_MS)
            last = None


# --------------------------------------------------------------------------- control 2


@pytest.mark.parametrize(
    ("stored", "rho", "drive"),
    [
        (50, 0, 10),
        (100, 0, 10),
        (5, 0, 5),
        (8, 0, 8),
        (50, 66, 10),  # cap 12 W
        (50, 68, 8),
        (50, 70, 6),
        (50, 72, 5),
        (5, 72, 5),
        (7, 70, 6),
    ],
)
def test_2_power_is_the_lowest_of_10_w_the_setting_and_the_protect_curve(
    stored: int, rho: int, drive: int
) -> None:
    assert drive == min(10, stored, cap_watts(rho))
    radio = SweepSimulatedRadio(rho=lambda _f: rho, answers={"PC;": f"PC{stored:03d};"})
    start(radio)
    assert radio.drive_w == drive
    run(radio, 3_000)
    assert set(radio.drive_log) == {drive}
    assert radio.state["PC;"] == f"PC{stored:03d};"  # the stored setting never changes
    assert radio.drive_w == 0


def test_2_the_cap_follows_the_frequency() -> None:
    radio = SweepSimulatedRadio(rho=lambda f: 72 if f >= 14_150_000 else 60)
    start(radio)
    run(radio, 3_000)
    assert radio.drive_log == [10] * 5 + [5] * 6


@pytest.mark.parametrize("protect_on", [True, False])
def test_2_the_curve_applies_whatever_the_protect_menu_says(protect_on: bool) -> None:  # noqa: FBT001
    radio = SweepSimulatedRadio(protect_on=protect_on, rho=lambda _f: 70)
    assert start(radio) == ""  # ADR 0015 §2: no refusal with PROTECT off
    assert radio.drive_w == 6


# --------------------------------------------------------------------------- control 3


@pytest.mark.parametrize("mode", ["4", "5"])
def test_3_carrier_mode_and_restore(mode: str) -> None:
    radio = SweepSimulatedRadio()
    start(radio, (14_100_000, 100_000, 11, mode))
    assert radio.state["MD0;"] == f"MD0{mode};"
    run(radio, 3_000)
    assert radio.state["MD0;"] == "MD02;"


@pytest.mark.parametrize("mode", ["0", "1", "2", "3", "6", "9"])
def test_3_other_modes_refused(mode: str) -> None:
    radio = SweepSimulatedRadio()
    assert start(radio, (14_100_000, 100_000, 11, mode)) == "?;"
    assert status(radio)[1] is Reason.MODE


# --------------------------------------------------------------------------- control 4


@pytest.mark.parametrize(
    ("sweep", "reason"),
    [
        ((14_000_000, 350_000, 11, "5"), None),
        ((14_000_000, 350_001, 11, "5"), Reason.OUTSIDE_STOCK_LIMITS),
        ((13_999_999, 100_000, 11, "5"), Reason.OUTSIDE_STOCK_LIMITS),
        ((14_300_000, 100_000, 11, "5"), Reason.OUTSIDE_STOCK_LIMITS),
        ((15_000_000, 100_000, 11, "5"), Reason.OUTSIDE_STOCK_LIMITS),
        ((7_150_000, 100_000, 11, "5"), Reason.OUTSIDE_STOCK_LIMITS),
        ((7_100_000, 100_000, 11, "5"), None),
    ],
)
def test_4_the_whole_range_is_checked_before_keying(
    sweep: tuple[int, int, int, str], reason: Reason | None
) -> None:
    radio = SweepSimulatedRadio()
    assert start(radio, sweep) == ("" if reason is None else "?;")
    assert radio.sweeps == (reason is None)
    if reason is not None:
        assert status(radio)[:2] == (State.IDLE, reason)
        assert radio.state["FA;"] == "FA014200000;"  # never clipped, never retuned


def test_4_extended_tx_does_not_widen_the_sweep() -> None:
    radio = SweepSimulatedRadio(ext_tx=True)
    assert start(radio, (14_400_000, 100_000, 11, "5")) == "?;"
    assert status(radio)[1] is Reason.OUTSIDE_STOCK_LIMITS


def test_4_a_range_must_stay_in_one_filter_slot() -> None:
    slots = [(14_000_000, 14_200_000), (14_200_001, 14_350_000)]
    radio = SweepSimulatedRadio(filter_slots=slots)
    assert start(radio, (14_150_000, 100_000, 11, "5")) == "?;"
    assert status(radio)[1] is Reason.CROSSES_FILTER_SLOT
    assert start(radio, (14_100_000, 100_000, 11, "5")) == ""


def test_4_the_stock_band_edge_check_runs_on_every_step() -> None:
    radio = sweeping()
    radio.tx_ranges = [(14_000_000, 14_125_000)]  # e.g. a table the stock check now applies
    run(radio, 3_000)
    state, reason, done, _ = status(radio)
    assert (state, reason, done) == (State.STOPPED, Reason.BAND_EDGE, 3)
    assert page(radio, 3)[2] is Flag.NOT_REACHED


def test_4_the_stock_check_uses_the_wide_table_with_extended_tx() -> None:
    radio = SweepSimulatedRadio(
        ext_tx=True, tx_ranges=[*DEFAULT_TX_RANGES, (144_000_000, 146_000_000)]
    )
    assert WIDE_TX_RANGES[0][1] < 144_000_000
    assert start(radio, (144_100_000, 100_000, 11, "5")) == ""
    run(radio, 1_000)
    assert status(radio)[:3] == (State.STOPPED, Reason.BAND_EDGE, 1)
    assert radio.state["FA;"] == "FA014200000;"


# --------------------------------------------------------------------------- control 5


@pytest.mark.parametrize(
    ("sweep", "reason"),
    [
        ((14_000_000, 1_000_001, 11, "5"), Reason.SPAN),
        ((14_000_000, 100_000, 102, "5"), Reason.POINTS),
        ((14_000_000, 100_000, 1, "5"), Reason.POINTS),
    ],
)
def test_5_span_and_points_are_bounded(sweep: tuple[int, int, int, str], reason: Reason) -> None:
    radio = SweepSimulatedRadio(tx_ranges=[(1_800_000, 56_000_000)])
    assert start(radio, sweep) == "?;"
    assert status(radio)[1] is reason


def test_5_the_largest_sweep_fits_the_session() -> None:
    radio = SweepSimulatedRadio(tx_ranges=[(28_000_000, 29_700_000)])
    assert start(radio, (28_000_000, 1_000_000, 101, "4")) == ""
    run(radio, 20_000)
    assert status(radio) == (State.DONE, Reason.FINISHED, 101, 101)


def test_5_the_session_ends_at_60_s(monkeypatch: pytest.MonkeyPatch) -> None:
    # With the 500 ms point timeout, 101 points always end before 60 s: the session limit
    # is a backstop. Lengthen the timeout to reach it.
    monkeypatch.setattr(yw_sim, "POINT_TIMEOUT_MS", 1_000)
    calls: dict[int, int] = {}

    def slow(freq: int) -> tuple[int, int, bool]:  # agrees only after 70 samples
        calls[freq] = calls.get(freq, 0) + 1
        return 120, 20 + (calls[freq] % 2 * 10 if calls[freq] < 70 else 0), False

    radio = SweepSimulatedRadio(load=slow, tx_ranges=[(28_000_000, 29_700_000)])
    assert start(radio, (28_000_000, 1_000_000, 101, "4")) == ""
    run(radio, 59_900, poll_ms=100)
    assert status(radio)[0] is State.SWEEPING
    radio.advance(100)
    assert status(radio)[:2] == (State.UNKEYING, Reason.SESSION_LIMIT)
    assert 70 < status(radio)[2] < 101


def test_5_a_point_times_out() -> None:
    samples = iter([20, 40] * 1000)
    radio = SweepSimulatedRadio(load=lambda _f: (120, next(samples), False))
    start(radio)
    radio.advance(300)
    ask(radio, STATUS)
    radio.advance(KEY_UP_MS + POINT_TIMEOUT_MS - 10 - 300)
    assert status(radio)[2] == 0
    radio.advance(10)
    assert status(radio)[2] == 1
    assert page(radio, 0) == (None, 120, Flag.NO_READING)


def test_5_the_stock_tot_stops_the_sweep() -> None:
    radio = sweeping()
    radio.press(Event.TOT)
    assert status(radio)[:2] == (State.UNKEYING, Reason.TOT)


# --------------------------------------------------------------------------- control 6


@pytest.mark.parametrize(("poll_ms", "alive"), [(500, True), (510, False)])
def test_6_dead_man(poll_ms: int, alive: bool) -> None:  # noqa: FBT001
    radio = long_sweep()
    for _ in range(4):
        radio.advance(poll_ms)
        ask(radio, STATUS)
    state, reason, _, _ = status(radio)
    if alive:
        assert state is State.SWEEPING
    else:
        assert reason is Reason.DEAD_MAN
        assert radio.drive_w == 0
        assert settled(radio) is State.STOPPED
        assert radio.tx == "0"


def test_6_only_the_status_read_on_the_session_port_feeds_the_dead_man() -> None:
    radio = long_sweep()
    radio.advance(300)
    ask(radio, "FA;")
    ask(radio, "YW3000;")
    radio.write_port2(STATUS.encode())
    assert radio.read_frame(0.0).startswith(b"YW2")
    radio.advance(210)
    assert status(radio)[:2] == (State.UNKEYING, Reason.DEAD_MAN)


def test_6_reads_from_the_other_port_do_not_stop_the_sweep() -> None:
    radio = sweeping()
    radio.write_port2(b"FA;")
    assert radio.read_frame(0.0) == b"FA014100000;"
    assert status(radio)[0] is State.SWEEPING


# --------------------------------------------------------------------------- control 7


@pytest.mark.parametrize(
    ("frame", "answer", "reason"),
    [
        (STOP, "", Reason.HOST_STOP),
        ("TX0;", "", Reason.HOST_STOP),
        ("TX1;", "?;", Reason.CAT_SET),
        ("TX2;", "?;", Reason.CAT_SET),
        ("MX1;", "?;", Reason.CAT_SET),
        ("MX0;", "", Reason.CAT_SET),
        ("AG0100;", "", Reason.CAT_SET),
        ("FA014150000;", "?;", Reason.CAT_SET),
        ("MD02;", "", Reason.CAT_SET),
        (PREPARE, "?;", Reason.CAT_SET),
        (start_frame(Sweep(1, *IN_BAND)), "?;", Reason.CAT_SET),
        ("QQ;", "?;", Reason.REJECTED_FRAME),
        ("FA1;", "?;", Reason.REJECTED_FRAME),
        ("YW9;", "?;", Reason.REJECTED_FRAME),
        ("YW", "?;", Reason.REJECTED_FRAME),
        ("YW31;", "?;", Reason.REJECTED_FRAME),
    ],
)
def test_7_stop_on_any_set_and_on_noise(frame: str, answer: str, reason: Reason) -> None:
    radio = sweeping()
    assert ask(radio, frame) == answer
    assert status(radio)[:2] == (State.UNKEYING, reason)
    assert radio.drive_w == 0
    assert settled(radio) is State.STOPPED
    assert (radio.tx, radio.keys) == ("0", 0)


def test_7_a_set_on_the_other_port_stops() -> None:
    radio = sweeping()
    radio.write_port2(b"AG0100;")
    assert status(radio)[1] is Reason.CAT_SET


@pytest.mark.parametrize("frame", ["FA;", "RM6;", "TX;", "IF;", "YW3000;", STATUS])
def test_7_reads_do_not_stop(frame: str) -> None:
    radio = sweeping()
    ask(radio, frame)
    assert status(radio)[0] is State.SWEEPING


@pytest.mark.parametrize("event", list(Event))
def test_7_stop_on_every_radio_event(event: Event) -> None:
    radio = sweeping()
    radio.press(event)
    assert status(radio)[:2] == (State.UNKEYING, STOP_REASONS[event])
    assert radio.drive_w == 0
    radio.release()
    assert settled(radio) is State.STOPPED


def test_7_every_event_has_a_reason() -> None:
    assert set(STOP_REASONS) == set(Event)
    assert {Event.PTT, Event.OTHER_SOURCE} == HOLDS


def test_7_invalid_readings_on_consecutive_points() -> None:
    radio = SweepSimulatedRadio(load=lambda f: (5 if f >= 14_130_000 else 120, 20, False))
    start(radio)
    run(radio, 3_000)
    assert status(radio) == (State.STOPPED, Reason.INVALID_READINGS, 5, 11)
    assert [page(radio, i)[2] for i in range(6)] == [
        Flag.VALID,
        Flag.VALID,
        Flag.VALID,
        Flag.LOW_PO,
        Flag.LOW_PO,
        Flag.NOT_REACHED,
    ]


def test_7_one_invalid_point_does_not_stop() -> None:
    radio = SweepSimulatedRadio(load=lambda f: (5 if f == 14_130_000 else 120, 20, False))
    start(radio)
    run(radio, 4_000)
    assert status(radio) == (State.DONE, Reason.FINISHED, 11, 11)
    assert page(radio, 3) == (None, 5, Flag.LOW_PO)


def test_7_over_range_is_not_invalid() -> None:
    radio = SweepSimulatedRadio(load=lambda _f: (120, 255, True))
    start(radio)
    run(radio, 3_000)
    assert status(radio) == (State.DONE, Reason.FINISHED, 11, 11)
    assert {page(radio, i) for i in range(11)} == {(None, 120, Flag.OVER_RANGE)}


@pytest.mark.parametrize(
    ("rho", "trips"), [(TRIP_RHO_PERCENT - 1, False), (TRIP_RHO_PERCENT, True)]
)
def test_7_swr_trip_level(rho: int, trips: bool) -> None:  # noqa: FBT001
    radio = SweepSimulatedRadio(rho=lambda _f: rho)
    start(radio)
    run(radio, 3_000)
    assert (status(radio)[1] is Reason.SWR_TRIP) is trips


def test_7_swr_trip() -> None:
    radio = SweepSimulatedRadio(rho=lambda f: 80 if f >= 14_120_000 else 0)
    start(radio)
    run(radio, 3_000)
    assert status(radio) == (State.STOPPED, Reason.SWR_TRIP, 3, 11)
    assert page(radio, 2) == (None, 120, Flag.OVER_RANGE)
    assert page(radio, 3)[2] is Flag.NOT_REACHED


# --------------------------------------------------------------------------- control 8


def test_8_never_resumes_after_a_stop() -> None:
    radio = sweeping()
    ask(radio, STOP)
    run(radio, 5_000)
    assert status(radio)[:2] == (State.STOPPED, Reason.HOST_STOP)
    assert radio.sweeps == 1
    assert radio.tx == "0"


def test_8_no_resume_after_reset() -> None:
    radio = sweeping()
    radio.advance(400)
    radio.power_cycle()
    assert (radio.tx, radio.drive_w) == ("0", 0)
    assert status(radio) == (State.IDLE, Reason.NONE, 0, 0)
    assert ask(radio, "YW3000;") == "?;"  # RAM-only: nothing kept
    radio.advance(10_000)
    assert radio.sweeps == 1
    assert radio.state["FA;"] == "FA014200000;"
    assert radio.state["MD0;"] == "MD02;"
    assert radio.state["MS;"] == "MS0;"


def test_8_a_prepare_does_not_survive_a_reset() -> None:
    radio = SweepSimulatedRadio()
    token = prepare(radio)
    radio.power_cycle()
    assert ask(radio, start_frame(Sweep(token, *IN_BAND))) == "?;"
    assert radio.sweeps == 0


def test_8_a_new_pair_starts_a_new_sweep() -> None:
    radio = sweeping()
    ask(radio, STOP)
    radio.advance(UNKEY_MS)
    assert start(radio) == ""
    assert radio.sweeps == 2
    assert status(radio)[:2] == (State.SWEEPING, Reason.NONE)


def test_8_no_prepare_while_unkeying() -> None:
    radio = sweeping()
    radio.press(Event.PTT)
    assert ask(radio, PREPARE) == "?;"
    assert status(radio)[:2] == (State.UNKEYING, Reason.PTT_OR_PANEL)


# --------------------------------------------------------------------------- control 9


def test_9_restore_waits_for_receive_a_timeout_is_not_enough() -> None:
    radio = sweeping()
    radio.press(Event.PTT)  # the operator keys: the radio stays in transmit
    radio.advance(30_000)
    assert status(radio)[:2] == (State.UNKEYING, Reason.PTT_OR_PANEL)
    assert radio.state["MS;"] == "MS3;"
    assert radio.state["FA;"] == "FA014100000;"
    assert ask(radio, "TX;") == "TX2;"
    radio.release()
    assert status(radio)[0] is State.UNKEYING
    radio.advance(UNKEY_MS)
    assert status(radio)[0] is State.STOPPED
    assert radio.state["MS;"] == "MS0;"
    assert radio.state["FA;"] == "FA014200000;"
    assert radio.state["MD0;"] == "MD02;"
    assert ask(radio, "TX;") == "TX0;"


def test_9_restore_happens_after_the_key_up_sequence() -> None:
    radio = sweeping()
    ask(radio, STOP)
    assert radio.state["FA;"] == "FA014100000;"
    radio.advance(UNKEY_MS - 10)
    assert status(radio)[0] is State.UNKEYING
    radio.advance(10)
    assert radio.state["FA;"] == "FA014200000;"


def test_9_split_and_power_are_never_touched() -> None:
    radio = sweeping()
    assert radio.state["FT;"] == "FT0;"
    assert radio.state["PC;"] == "PC050;"
    run(radio, 3_000)
    assert radio.state["FT;"] == "FT0;"
    assert radio.state["PC;"] == "PC050;"


def test_9_frames_while_unkeying() -> None:
    radio = sweeping()
    ask(radio, STOP)
    assert ask(radio, "TX1;") == "?;"
    assert ask(radio, "TX0;") == ""
    assert ask(radio, "FA014000000;") == "?;"  # still transmitting: the stock gate refuses
    assert status(radio)[:2] == (State.UNKEYING, Reason.HOST_STOP)
    assert settled(radio) is State.STOPPED
    assert radio.keys == 0


@pytest.mark.parametrize(
    ("swr", "original", "parked"),
    [
        # a single minimum wins wherever the original frequency is
        ({14_160_000: 10}, 14_200_000, 14_160_000),
        # a tie goes to the point nearest the original frequency
        ({14_120_000: 10, 14_180_000: 10}, 14_200_000, 14_180_000),
        ({14_120_000: 10, 14_180_000: 10}, 14_100_000, 14_120_000),
        # equally near: the lower frequency
        ({14_140_000: 10, 14_160_000: 10}, 14_150_000, 14_140_000),
    ],
)
def test_9_a_complete_sweep_parks_on_the_minimum(
    swr: dict[int, int], original: int, parked: int
) -> None:
    radio = SweepSimulatedRadio(
        load=lambda f: (120, swr.get(f, 50), False),
        answers={"FA;": f"FA{original:09d};", "MD0;": "MD01;", "MS;": "MS2;"},
    )
    start(radio)
    run(radio, 3_000)
    assert status(radio)[:2] == (State.DONE, Reason.FINISHED)
    assert radio.state["FA;"] == f"FA{parked:09d};"
    assert (radio.state["MD0;"], radio.state["MS;"], radio.state["PC;"]) == (
        "MD01;",
        "MS2;",
        "PC050;",
    )


def test_9_invalid_points_are_never_the_minimum() -> None:
    loads = {14_100_000: (5, 0, False), 14_110_000: (120, 255, True)}
    radio = SweepSimulatedRadio(load=lambda f: loads.get(f, (120, 40, False)))
    start(radio)
    run(radio, 3_000)
    assert status(radio)[:2] == (State.DONE, Reason.FINISHED)
    assert radio.state["FA;"] == "FA014200000;"  # the tie at 40 goes nearest the original


def test_9_no_valid_point_restores_the_original_frequency() -> None:
    radio = SweepSimulatedRadio(load=lambda _f: (120, 255, True))
    radio.state["FA;"] = "FA014050000;"
    start(radio)
    run(radio, 3_000)
    assert status(radio)[:2] == (State.DONE, Reason.FINISHED)
    assert radio.state["FA;"] == "FA014050000;"


def test_9_a_stopped_sweep_restores_the_original_frequency() -> None:
    radio = SweepSimulatedRadio(load=lambda f: (120, 10 if f == 14_100_000 else 50, False))
    start(radio)
    run(radio, 600)
    assert page(radio, 0)[2] is Flag.VALID
    ask(radio, STOP)
    radio.advance(UNKEY_MS)
    assert status(radio)[:2] == (State.STOPPED, Reason.HOST_STOP)
    assert radio.state["FA;"] == "FA014200000;"


# --------------------------------------------------------------------------- control 10


def test_10_low_po_is_invalid_never_1_to_1() -> None:
    radio = SweepSimulatedRadio(load=lambda f: (19 if f == 14_150_000 else 20, 0, False))
    start(radio)
    run(radio, 4_000)
    assert page(radio, 4) == (0, 20, Flag.VALID)
    assert page(radio, 5) == (None, 19, Flag.LOW_PO)
    assert ask(radio, "YW3005;")[15:18] == "999"


def test_10_over_range_by_value_or_by_flag() -> None:
    loads = {14_100_000: (120, 255, False), 14_110_000: (120, 254, True)}
    radio = SweepSimulatedRadio(load=lambda f: loads.get(f, (120, 254, False)))
    start(radio)
    run(radio, 3_000)
    assert [page(radio, i) for i in range(3)] == [
        (None, 120, Flag.OVER_RANGE),
        (None, 120, Flag.OVER_RANGE),
        (254, 120, Flag.VALID),
    ]


def test_10_samples_must_agree() -> None:
    samples = iter([10, 14, 17] + [20] * 1000)
    radio = SweepSimulatedRadio(load=lambda _f: (120, next(samples), False))
    start(radio)
    run(radio, 3_000)
    assert page(radio, 0) == (17, 120, Flag.VALID)


def test_10_first_samples_after_key_up_are_not_used() -> None:
    calls: list[int] = []

    def load(freq: int) -> tuple[int, int, bool]:
        calls.append(freq)
        return 120, 20, False

    radio = SweepSimulatedRadio(load=load)
    start(radio)
    radio.advance(KEY_UP_MS + SETTLE_MS - 10)
    assert calls == []
    radio.advance(10)
    assert calls == [14_100_000]


# --------------------------------------------------------------------------- control 11


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        ({"SC;": "SC1;"}, Reason.SCANNING),
        ({"AC;": "AC001;"}, Reason.TUNER_ON),
        ({"AC;": "AC002;"}, Reason.TUNER_ON),
        ({"FT;": "FT1;"}, Reason.SPLIT_ON),
        ({"RT;": "RT1;"}, Reason.CLARIFIER_ON),
        ({"XT;": "XT1;"}, Reason.CLARIFIER_ON),
    ],
)
def test_11_preconditions_at_prepare(setup: dict[str, str], reason: Reason) -> None:
    radio = SweepSimulatedRadio(answers=setup)
    assert ask(radio, PREPARE) == "?;"
    assert status(radio)[:2] == (State.IDLE, reason)


def test_11_memory_mode_and_receiving() -> None:
    radio = SweepSimulatedRadio()
    radio.vfo_state = "1"
    assert ask(radio, PREPARE) == "?;"
    assert status(radio)[1] is Reason.NOT_VFO
    radio.vfo_state = "0"
    ask(radio, "TX1;")
    assert ask(radio, PREPARE) == "?;"
    assert status(radio)[1] is Reason.TRANSMITTING
    ask(radio, "TX0;")


def test_11_rechecked_at_start() -> None:
    radio = SweepSimulatedRadio()
    token = prepare(radio)
    radio.state["RT;"] = "RT1;"  # e.g. a panel change between the two frames
    assert ask(radio, start_frame(Sweep(token, *IN_BAND))) == "?;"
    assert status(radio)[1] is Reason.CLARIFIER_ON


def test_11_another_source_transmitting() -> None:
    radio = SweepSimulatedRadio()
    radio.press(Event.PTT)
    assert ask(radio, PREPARE) == "?;"
    assert status(radio)[1] is Reason.TRANSMITTING
    radio.release()
    assert radio.tx == "0"
    prepare(radio)


# --------------------------------------------------------------------------- stock behaviour


def test_every_stock_read_answers_as_stock_when_idle() -> None:
    sweep, stock = SweepSimulatedRadio(), TxSimulatedRadio()
    for command in CATALOGUE.values():
        for frame in read_frames(command):
            assert ask(sweep, frame) == ask(stock, frame), frame


@pytest.mark.parametrize("frame", ["FA007100000;", "MD05;", "TX1;", "TX0;", "AG0100;", "QQ;"])
def test_stock_sets_answer_as_stock_when_idle(frame: str) -> None:
    sweep, stock = SweepSimulatedRadio(), TxSimulatedRadio()
    sweep.write(frame.encode())
    stock.write(frame.encode())
    assert sweep.read_frame(0.0) == stock.read_frame(0.0)
    assert sweep.state == stock.state
    assert sweep.tx == stock.tx


def test_default_token_stream_is_deterministic() -> None:
    first: Iterator[int] = SweepSimulatedRadio().tokens
    second: Iterator[int] = SweepSimulatedRadio().tokens
    assert [next(first) for _ in range(5)] == [next(second) for _ in range(5)]
