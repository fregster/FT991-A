import dataclasses
import itertools
import re
import signal
from pathlib import Path

import pytest

from ft991a.cat import swr_scan
from ft991a.cat.errors import CatError, CatTimeoutError, ScanAbortedError, ScanRefusedError
from ft991a.cat.sim import TxSimulatedRadio, VirtualClock, dip_load
from ft991a.cat.swr_scan import (
    BANDS,
    Point,
    ScanConfig,
    ScanInterruptedError,
    ScanResult,
    Status,
    classify,
    plan,
    plot,
    provisional_swr,
    scan,
    to_csv,
)
from ft991a.cat.transport import CatClient

# Poll and settle times that are exact in binary, so the virtual clock never rounds.
CONFIG = ScanConfig(
    band="20m",
    start_hz=14_100_000,
    stop_hz=14_200_000,
    power_w=5,
    points=5,
    poll_s=0.0625,
    min_settle_s=0.125,
)
FREQS = [14_100_000, 14_125_000, 14_150_000, 14_175_000, 14_200_000]
T0 = 1000.0  # the virtual clock does not start at zero, as a real monotonic clock does not


def _clock() -> VirtualClock:
    clock = VirtualClock()
    clock.now = T0
    return clock


def _run(
    radio: TxSimulatedRadio, config: ScanConfig = CONFIG
) -> tuple[ScanResult, VirtualClock, list[Point]]:
    clock = _clock()
    seen: list[Point] = []
    result = scan(CatClient(radio), config, clock=clock, sleep=clock.sleep, progress=seen.append)
    return result, clock, seen


def _sent(radio: TxSimulatedRadio) -> list[str]:
    return [frame.decode("ascii") for frame in radio.received]


def _assert_left_safe(radio: TxSimulatedRadio, result: ScanResult) -> None:
    """The radio is in receive, the last frames are TX0 then the restore, and state is back."""
    assert radio.tx == "0"
    assert result.tx0_confirmed
    assert result.restored is True
    assert result.restore_detail == "restored MD02; PC050; FA014200000;"
    sent = _sent(radio)
    assert sent[-8:] == ["TX0;", "TX;", "MD02;", "MD0;", "PC050;", "PC;", "FA014200000;", "FA;"]
    assert radio.state["MD0;"] == "MD02;"
    assert radio.state["PC;"] == "PC050;"
    assert radio.state["FA;"] == "FA014200000;"


# --------------------------------------------------------------------------- plan


def test_plan_spaces_the_points_evenly_and_rounds() -> None:
    assert plan(CONFIG) == FREQS
    config = dataclasses.replace(CONFIG, start_hz=14_100_000, stop_hz=14_100_010, points=4)
    assert plan(config) == [14_100_000, 14_100_003, 14_100_007, 14_100_010]
    two = dataclasses.replace(CONFIG, points=2)
    assert plan(two) == [14_100_000, 14_200_000]
    three = dataclasses.replace(CONFIG, stop_hz=14_100_003, points=3)
    assert plan(three) == [14_100_000, 14_100_002, 14_100_003]  # 1.5 rounds up


def test_plan_defaults() -> None:
    config = ScanConfig(band="40m", start_hz=7_003_000, stop_hz=7_197_000, power_w=10)
    assert config.points == 21
    assert config.mode == "AM"
    assert config.po_min == 20
    assert len(plan(config)) == 21
    assert (config.tolerance, config.min_settle_s, config.poll_s) == (3, 0.15, 0.05)
    assert (config.point_timeout_s, config.unkey_timeout_s) == (2.0, 1.0)


def test_limits() -> None:
    assert swr_scan.MAX_SPAN_HZ == 1_000_000
    assert (swr_scan.MIN_POINTS, swr_scan.MAX_POINTS, swr_scan.DEFAULT_POINTS) == (2, 51, 21)
    assert (swr_scan.MIN_POWER_W, swr_scan.MAX_POWER_W) == (5, 10)
    assert swr_scan.SESSION_CAP_S == 60.0
    assert swr_scan.BAND_GUARD_HZ == 3_000
    assert swr_scan.MODES == {"AM": "5", "FM": "4"}
    assert swr_scan.UNKEY_ATTEMPTS == 3
    assert swr_scan.MAX_TOT_MIN == 3
    assert swr_scan.MAX_MIN_SETTLE_S == 1.0


def test_bands_are_amateur_allocations_common_to_all_regions() -> None:
    assert {name: (b.low_hz, b.high_hz) for name, b in BANDS.items()} == {
        "160m": (1_810_000, 1_850_000),
        "80m": (3_500_000, 3_800_000),
        "40m": (7_000_000, 7_200_000),
        "30m": (10_100_000, 10_150_000),
        "20m": (14_000_000, 14_350_000),
        "17m": (18_068_000, 18_168_000),
        "15m": (21_000_000, 21_450_000),
        "12m": (24_890_000, 24_990_000),
        "10m": (28_000_000, 29_700_000),
        "6m": (50_000_000, 50_500_000),
    }
    assert all(b.name == name for name, b in BANDS.items())


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {"band": "2m"},
            "unknown band '2m'; choose one of 160m, 80m, 40m, 30m, 20m, 17m, 15m, 12m, 10m, 6m",
        ),
        ({"points": 1}, "points must be 2-51, not 1"),
        ({"points": 52}, "points must be 2-51, not 52"),
        ({"power_w": 4}, "power must be 5-10 W, not 4"),
        ({"power_w": 11}, "power must be 5-10 W, not 11"),
        ({"mode": "USB"}, "mode must be one of AM, FM, not 'USB'"),
        ({"po_min": 0}, "the PO threshold must be 1-254, not 0"),
        ({"po_min": 255}, "the PO threshold must be 1-254, not 255"),
        ({"min_settle_s": -0.01}, "the settle time must be 0-1.0 s, not -0.01"),
        ({"min_settle_s": 1.01}, "the settle time must be 0-1.0 s, not 1.01"),
        ({"start_hz": 14_200_000}, "the start frequency must be below the stop frequency"),
        ({"start_hz": 14_300_000}, "the start frequency must be below the stop frequency"),
        (
            {"band": "10m", "start_hz": 28_003_000, "stop_hz": 29_003_001},
            "the span is limited to 1000000 Hz",
        ),
        (
            {"start_hz": 14_002_999},
            (
                "14002999-14200000 Hz is not inside 20m (14003000-14347000 Hz, 3000 Hz in from the "
                "band edges)"
            ),
        ),
        (
            {"stop_hz": 14_347_001},
            (
                "14100000-14347001 Hz is not inside 20m (14003000-14347000 Hz, 3000 Hz in from the "
                "band edges)"
            ),
        ),
        (
            {"band": "40m"},
            (
                "14100000-14200000 Hz is not inside 40m (7003000-7197000 Hz, 3000 Hz in from the "
                "band edges)"
            ),
        ),
    ],
)
def test_plan_refuses(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ScanRefusedError) as exc:
        plan(dataclasses.replace(CONFIG, **changes))  # type: ignore[arg-type]
    assert str(exc.value) == message


@pytest.mark.parametrize(
    "changes",
    [
        {"points": 51},
        {"power_w": 10},
        {"po_min": 1},
        {"po_min": 254},
        {"min_settle_s": 0.0},
        {"min_settle_s": 1.0},
        {"mode": "FM"},
        {"start_hz": 14_003_000, "stop_hz": 14_347_000},
        {"band": "10m", "start_hz": 28_003_000, "stop_hz": 29_003_000},
    ],
)
def test_plan_accepts_the_limits(changes: dict[str, object]) -> None:
    config = dataclasses.replace(CONFIG, **changes)  # type: ignore[arg-type]
    frequencies = plan(config)
    assert frequencies[0] == config.start_hz
    assert frequencies[-1] == config.stop_hz


def test_a_refused_setting_sends_nothing() -> None:
    radio = TxSimulatedRadio()
    with pytest.raises(ScanRefusedError):
        _run(radio, dataclasses.replace(CONFIG, power_w=50))
    assert radio.received == []


# --------------------------------------------------------------------------- scale


@pytest.mark.parametrize(
    ("raw", "swr"),
    [
        (0, 1.0),
        (13, 1.1),
        (65, 1.5),
        (80, 1.75),
        (95, 2.0),
        (130, 3.0),
        (192, 3.99),
        (193, 4.01),
        (255, 5.0),
    ],
)
def test_provisional_swr(raw: int, swr: float) -> None:
    assert provisional_swr(raw) == swr


def test_provisional_swr_rounds_to_two_decimals() -> None:
    assert provisional_swr(1) == 1.01
    assert provisional_swr(254) == 4.98


@pytest.mark.parametrize("raw", [-1, 256])
def test_provisional_swr_outside_the_scale(raw: int) -> None:
    with pytest.raises(ValueError, match=f"RM6 value {raw} is outside 0-255"):
        provisional_swr(raw)


@pytest.mark.parametrize(
    ("po", "swr", "high", "status"),
    [
        (20, 0, False, Status.VALID),
        (19, 0, False, Status.LOW_PO),
        (0, 0, False, Status.LOW_PO),
        (19, 255, True, Status.LOW_PO),
        (20, 254, False, Status.VALID),
        (20, 255, False, Status.OVER_RANGE),
        (20, 10, True, Status.OVER_RANGE),
    ],
)
def test_classify(po: int, swr: int, *, high: bool, status: Status) -> None:
    assert classify(po, swr, high=high, po_min=20) is status


def test_an_invalid_point_never_has_an_swr() -> None:
    point = Point(0, 14_100_000, 0, 0, False, Status.LOW_PO, 2, 0.15)  # noqa: FBT003
    assert point.swr is None
    over = dataclasses.replace(point, po_raw=100, swr_raw=255, status=Status.OVER_RANGE)
    assert over.swr is None
    valid = dataclasses.replace(point, po_raw=100, swr_raw=0, status=Status.VALID)
    assert valid.swr == 1.0


# --------------------------------------------------------------------------- a full scan


def test_scan_measures_every_point_and_restores() -> None:
    radio = TxSimulatedRadio(load=dip_load(14_150_000, 50_000))
    result, clock, seen = _run(radio)
    assert result.complete
    assert result.aborted is None
    assert [p.freq_hz for p in result.points] == FREQS
    assert seen == result.points
    assert [p.swr_raw for p in result.points] == [255, 71, 10, 71, 255]
    assert [p.status for p in result.points] == [
        Status.OVER_RANGE,
        Status.VALID,
        Status.VALID,
        Status.VALID,
        Status.OVER_RANGE,
    ]
    assert [p.hi_swr for p in result.points] == [True, False, False, False, True]
    assert [p.swr for p in result.points] == [None, 1.6, 1.08, 1.6, None]
    assert all(p.po_raw == 120 for p in result.points)
    # read 1 is stale (0), read 2 is new, read 3 agrees at the settle time and is accepted
    assert {(p.reads, p.settle_s) for p in result.points} == {(3, 0.125)}
    assert clock.now - T0 == 5 * 0.125
    assert radio.keys == 5
    _assert_left_safe(radio, result)


def test_scan_sends_the_documented_sequence() -> None:
    radio = TxSimulatedRadio(settle_reads=0)
    result, _clock, _seen = _run(radio, dataclasses.replace(CONFIG, points=2, min_settle_s=0.0))
    assert {(p.reads, p.settle_s) for p in result.points} == {(2, 0.062)}  # 0.0625, 3 decimals
    assert _sent(radio) == [
        *("TX;", "AI;", "MX;", "FT;", "AC;", "SC;", "UL;", "EX036;", "IF;", "FA;", "MD0;", "PC;"),
        *("MD05;", "PC005;", "MD0;", "PC;"),
        *("TX;", "FA014100000;", "IF;", "PC;", "TX1;"),
        *("TX;", "RM5;", "RM6;", "RI0;", "TX;", "RM5;", "RM6;", "RI0;"),
        *("TX0;", "TX;"),
        *("TX;", "FA014200000;", "IF;", "PC;", "TX1;"),
        *("TX;", "RM5;", "RM6;", "RI0;", "TX;", "RM5;", "RM6;", "RI0;"),
        *("TX0;", "TX;"),
        *("TX0;", "TX;", "MD02;", "MD0;", "PC050;", "PC;", "FA014200000;", "FA;"),
    ]


def test_fm_and_power() -> None:
    radio = TxSimulatedRadio()
    seen_modes: list[str] = []
    radio.on_key = lambda r, _n: seen_modes.append(r.state["MD0;"] + r.state["PC;"])
    result, _clock, _seen = _run(radio, dataclasses.replace(CONFIG, mode="FM", power_w=10))
    assert result.complete
    assert set(seen_modes) == {"MD04;PC010;"}


def test_low_po_points_are_invalid() -> None:
    radio = TxSimulatedRadio(load=lambda hz: (19 if hz == 14_125_000 else 20, 0, False))
    result, _clock, _seen = _run(radio)
    assert result.complete
    assert [p.status for p in result.points][:3] == [Status.VALID, Status.LOW_PO, Status.VALID]
    assert [p.swr for p in result.points][:3] == [1.0, None, 1.0]


def test_a_custom_po_threshold() -> None:
    radio = TxSimulatedRadio()  # PO 120
    result, _clock, _seen = _run(radio, dataclasses.replace(CONFIG, po_min=121))
    assert {p.status for p in result.points} == {Status.LOW_PO}


def test_readings_must_agree_within_the_tolerance() -> None:
    readings = iter([50, 54, 57, 60, 62, 62])

    def drifting(_hz: int) -> tuple[int, int, bool]:
        return 100, next(readings), False

    radio = TxSimulatedRadio(load=drifting, settle_reads=0)
    config = dataclasses.replace(CONFIG, points=2, min_settle_s=0.0)
    result, _clock, _seen = _run(radio, config)
    # 50 → 54 (4, too far) → 57 (3, agrees)
    assert (result.points[0].swr_raw, result.points[0].reads) == (57, 3)
    # 60 → 62 (2, agrees)
    assert (result.points[1].swr_raw, result.points[1].reads) == (62, 2)


def test_po_within_the_tolerance_agrees() -> None:
    samples = itertools.cycle([(100, 50, False), (103, 50, False)])
    radio = TxSimulatedRadio(load=lambda _hz: next(samples), settle_reads=0)
    result, _clock, _seen = _run(radio, dataclasses.replace(CONFIG, points=2, min_settle_s=0.0))
    assert (result.points[0].po_raw, result.points[0].reads) == (103, 2)


def test_po_must_agree_and_the_flag_must_match() -> None:
    samples = iter([(100, 50, False), (104, 50, False), (104, 50, True), (104, 50, True)])
    radio = TxSimulatedRadio(load=lambda _hz: next(samples), settle_reads=0)
    config = dataclasses.replace(CONFIG, points=2, min_settle_s=0.0, tolerance=3)
    radio.on_key = lambda r, n: (
        setattr(r, "load", (lambda _hz: (100, 50, False))) if n == 2 else None
    )
    result, _clock, _seen = _run(radio, config)
    assert result.points[0].reads == 4
    assert result.points[0].status is Status.OVER_RANGE


# --------------------------------------------------------------------------- preconditions


@pytest.mark.parametrize(
    ("answers", "kwargs", "message"),
    [
        ({}, {"tx": "2"}, "the radio is transmitting (TX2;)"),
        ({}, {"tx": "1"}, "the radio is transmitting (TX1;)"),
        (
            {"AI;": "AI1;"},
            {},
            "Auto Information is on: its unsolicited answers would mix in (AI1;)",
        ),
        ({"MX;": "MX1;"}, {}, "MOX is on (MX1;)"),
        ({"FT;": "FT1;"}, {}, "split is on: transmit is on VFO-B (FT1;)"),
        ({"AC;": "AC001;"}, {}, "the tuner is on: switch it off (the scan never does) (AC001;)"),
        ({"SC;": "SC1;"}, {}, "the radio is scanning (SC1;)"),
        ({"UL;": "UL1;"}, {}, "the PLL is unlocked (UL1;)"),
        (
            {"EX036;": "EX03600;"},
            {},
            (
                "set menu 036 TX TOT to 1-3 min (it is 00; 00 is off): it is the only thing on the "
                "radio that ends a carrier if this PC stops"
            ),
        ),
        (
            {"EX036;": "EX03604;"},
            {},
            (
                "set menu 036 TX TOT to 1-3 min (it is 04; 00 is off): it is the only thing on the "
                "radio that ends a carrier if this PC stops"
            ),
        ),
        ({}, {"vfo_state": "1"}, "before the scan: the radio is not in VFO mode (IF P7 = 1)"),
        ({"RT;": "RT1;"}, {}, "before the scan: turn the RX and TX clarifiers (RIT/XIT) off"),
        ({"XT;": "XT1;"}, {}, "before the scan: turn the RX and TX clarifiers (RIT/XIT) off"),
        ({}, {"shift": "1"}, "before the scan: a repeater shift is on (IF P10 = 1)"),
    ],
)
def test_preconditions_refuse_and_change_nothing(
    answers: dict[str, str], kwargs: dict[str, str], message: str
) -> None:
    radio = TxSimulatedRadio(answers=answers)
    for name, value in kwargs.items():
        setattr(radio, name, value)
    with pytest.raises(ScanRefusedError) as exc:
        _run(radio)
    assert str(exc.value) == message
    assert radio.keys == 0
    sent = _sent(radio)
    assert all(frame.endswith(";") and len(frame) <= 6 for frame in sent), sent  # reads only
    assert not any(frame.startswith(("TX1", "TX0", "FA0", "MD0", "PC0")) for frame in sent)


@pytest.mark.parametrize("tot", ["01", "02", "03"])
def test_tx_tot_of_one_to_three_minutes_is_accepted(tot: str) -> None:
    result, _clock, _seen = _run(TxSimulatedRadio(answers={"EX036;": f"EX036{tot};"}))
    assert result.complete


def test_preconditions_read_failures_change_nothing() -> None:
    radio = TxSimulatedRadio(faults={"PC;": b""})
    with pytest.raises(CatTimeoutError):
        _run(radio)
    assert radio.keys == 0


@pytest.mark.parametrize(
    ("faults", "message"),
    [
        ({"FA;": b"FA14200000;"}, "'FA;': unexpected answer 'FA14200000;'"),
        ({"MD0;": b"MD0;"}, "'MD0;': unexpected answer 'MD0;'"),
        ({"PC;": b"PC05;"}, "'PC;': unexpected answer 'PC05;'"),
        ({"EX036;": b"EX0361;"}, "'EX036;': unexpected answer 'EX0361;'"),
    ],
)
def test_preconditions_reject_malformed_answers(faults: dict[str, bytes], message: str) -> None:
    radio = TxSimulatedRadio(faults=faults)
    with pytest.raises(CatError, match=re.escape(message)):
        _run(radio)
    assert radio.keys == 0


def test_malformed_if_is_refused() -> None:
    radio = TxSimulatedRadio(faults={"IF;": b"IF000014200000+00000020000;"})
    with pytest.raises(CatError, match="'IF;': unexpected answer"):
        _run(radio)


# --------------------------------------------------------------------------- set-up


def test_power_that_does_not_read_back_aborts_and_restores() -> None:
    radio = TxSimulatedRadio(power_limit=4)
    result, _clock, _seen = _run(radio)
    assert result.aborted == "'PC;' reads back 'PC004;' after setting 'PC005;'"
    assert radio.keys == 0
    assert result.points == []
    assert not result.complete
    assert result.tx0_confirmed
    # PC050 is clamped to 4 as well, so the restore reports it
    assert result.restored is False
    assert result.restore_detail == "PC; reads PC004; after restoring PC050;"


def test_mode_that_does_not_read_back_aborts() -> None:
    radio = TxSimulatedRadio(faults={"MD05;": b""}, answers={"MD0;": "MD02;"})
    radio.state["MD0;"] = "MD02;"
    result, _clock, _seen = _run(radio)
    assert result.aborted == "'MD0;' reads back 'MD02;' after setting 'MD05;'"
    assert radio.keys == 0
    _assert_left_safe(radio, result)


# --------------------------------------------------------------------------- abort paths


def _fault_at(key: int, frame: str, raw: bytes) -> TxSimulatedRadio:
    radio = TxSimulatedRadio()

    def on_key(r: TxSimulatedRadio, n: int) -> None:
        if n == key:
            r.faults[frame] = raw

    radio.on_key = on_key
    return radio


def _clear_after_abort(radio: TxSimulatedRadio, frame: str) -> None:
    """Let the cleanup through: the fault was for the scan, not for the TX0 that follows."""
    original = radio.write

    def write(data: bytes) -> None:
        if data == b"TX0;":
            radio.faults.pop(frame, None)
        original(data)

    radio.write = write  # type: ignore[method-assign]


@pytest.mark.parametrize(
    ("frame", "raw", "message"),
    [
        ("RM6;", b"", "'RM6;': no complete answer within 1.0 s"),
        ("RM5;", b"?;", "'RM5;': the radio answered ?;"),
        ("RM6;", b"RM6999;", "RM6: value 999 is above 255"),
        ("RM5;", b"RM51;", "'RM5;': unexpected answer 'RM51;'"),
        ("RI0;", b"RI02;", "'RI0;': unexpected answer 'RI02;'"),
        ("TX;", b"TX3;", "'TX;': unexpected answer 'TX3;'"),
    ],
)
def test_unexpected_answers_while_keyed_abort_with_tx0(
    frame: str, raw: bytes, message: str
) -> None:
    radio = _fault_at(3, frame, raw)
    _clear_after_abort(radio, frame)
    result, _clock, _seen = _run(radio)
    assert result.aborted == message
    assert len(result.points) == 2
    assert not result.complete
    _assert_left_safe(radio, result)


def test_another_transmit_source_aborts() -> None:
    radio = TxSimulatedRadio()

    def on_key(r: TxSimulatedRadio, n: int) -> None:
        if n == 2:
            r.tx = "2"  # the PTT arbiter cleared CAT TX: mic PTT has the transmitter

    radio.on_key = on_key
    original = radio.write

    def write(data: bytes) -> None:
        original(data)
        if data == b"TX0;" and radio.tx == "2":
            radio.tx = "0"  # the operator lets go of the PTT

    radio.write = write  # type: ignore[method-assign]
    result, _clock, _seen = _run(radio)
    assert result.aborted == "point 1: the radio left CAT transmit (TX answered 2)"
    assert len(result.points) == 1
    _assert_left_safe(radio, result)


def test_the_radio_dropping_transmit_aborts() -> None:
    radio = TxSimulatedRadio()
    radio.on_key = lambda r, n: setattr(r, "tx", "0") if n == 4 else None
    result, _clock, _seen = _run(radio)
    assert result.aborted == "point 3: the radio left CAT transmit (TX answered 0)"
    assert len(result.points) == 3
    _assert_left_safe(radio, result)


def test_transmitting_before_a_point_aborts() -> None:
    radio = TxSimulatedRadio()
    original = radio.write

    def write(data: bytes) -> None:
        original(data)
        if data == b"TX0;" and radio.keys == 1 and radio.tx == "0":
            radio.tx = "2"  # someone keys between points
            radio.keys += 10

    radio.write = write  # type: ignore[method-assign]
    result, _clock, _seen = _run(radio)
    assert result.aborted == "point 0: the radio did not return to receive (TX answered 2)"
    assert not result.tx0_confirmed
    assert result.restored is None
    assert result.restore_detail == ""
    assert radio.keys == 11


def test_tx_before_keying_aborts() -> None:
    radio = TxSimulatedRadio()
    original = radio.write
    state = {"armed": False}

    def write(data: bytes) -> None:
        original(data)
        if data == b"TX;" and radio.keys == 1 and radio.tx == "0" and not state["armed"]:
            state["armed"] = True  # the unkey of point 0 is confirmed; now another source keys
            radio.tx = "2"
            radio.state["TX;"] = "TX2;"

    radio.write = write  # type: ignore[method-assign]
    original_process = radio._process  # noqa: SLF001

    def process(text: str) -> str:
        if text == "TX0;" and radio.tx == "2":
            radio.tx = "0"
        return original_process(text)

    radio._process = process  # type: ignore[method-assign]  # noqa: SLF001
    result, _clock, _seen = _run(radio)
    assert result.aborted == ("point 1: TX answered 2 before keying (another transmit source?)")
    assert radio.keys == 1
    _assert_left_safe(radio, result)


def test_fa_refused_aborts() -> None:
    radio = _fault_at(1, "FA014125000;", b"?;")
    result, _clock, _seen = _run(radio)
    assert result.aborted == "'FA014125000;': the radio answered ?;"
    assert radio.keys == 1
    _assert_left_safe(radio, result)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: setattr(r, "vfo_state", "1"), "point 1: the radio is not in VFO mode"),
        (lambda r: r.state.update({"RT;": "RT1;"}), "point 1: turn the RX and TX clarifiers"),
        (lambda r: setattr(r, "shift", "2"), "point 1: a repeater shift is on (IF P10 = 2)"),
        (lambda r: r.state.update({"MD0;": "MD02;"}), "point 1: frequency, mode or power"),
        (lambda r: r.state.update({"PC;": "PC100;"}), "point 1: frequency, mode or power"),
    ],
)
def test_state_changed_by_the_operator_aborts(change: object, message: str) -> None:
    radio = TxSimulatedRadio()
    radio.on_key = lambda r, n: change(r) if n == 1 else None  # type: ignore[operator]
    result, _clock, _seen = _run(radio)
    assert result.aborted is not None
    assert result.aborted.startswith(message)
    assert radio.keys == 1
    assert radio.tx == "0"
    assert result.tx0_confirmed


def test_frequency_that_does_not_stick_aborts() -> None:
    radio = TxSimulatedRadio(faults={"FA014125000;": b""})  # silently ignored by the radio
    result, _clock, _seen = _run(radio)
    assert result.aborted is not None
    assert result.aborted.startswith("point 1: frequency, mode or power changed (")
    assert "freq_hz=14100000" in result.aborted
    assert "PC005;" in result.aborted
    _assert_left_safe(radio, result)


def test_meters_that_never_settle_abort() -> None:
    values = iter(range(0, 10_000, 10))
    radio = TxSimulatedRadio(load=lambda _hz: (100, next(values) % 250, False))
    result, clock, _seen = _run(radio, dataclasses.replace(CONFIG, point_timeout_s=1.0))
    assert result.aborted == "point 0: meters did not settle in 1.0 s"
    assert clock.now - T0 == 1.0625  # 1.0 itself is still allowed
    assert result.points == []
    _assert_left_safe(radio, result)


def test_the_session_cap_aborts() -> None:
    clock = _clock()
    radio = TxSimulatedRadio()

    def on_key(_r: TxSimulatedRadio, n: int) -> None:
        if n == 2:
            clock.now = T0 + 60.0625

    radio.on_key = on_key
    result = scan(CatClient(radio), CONFIG, clock=clock, sleep=clock.sleep)
    assert result.aborted == "the session reached its 60 s cap"
    assert len(result.points) == 1
    assert radio.keys == 2
    _assert_left_safe(radio, result)


def test_the_session_cap_is_checked_before_keying() -> None:
    clock = _clock()
    radio = TxSimulatedRadio()
    original = radio.write

    def write(data: bytes) -> None:
        original(data)
        if data == b"TX0;" and radio.keys == 1:
            clock.now = T0 + 60.1

    radio.write = write  # type: ignore[method-assign]
    result = scan(CatClient(radio), CONFIG, clock=clock, sleep=clock.sleep)
    assert result.aborted == "the session reached its 60 s cap"
    assert radio.keys == 1
    _assert_left_safe(radio, result)


def test_the_session_cap_exactly() -> None:
    clock = _clock()
    radio = TxSimulatedRadio()
    original = radio.write

    def write(data: bytes) -> None:
        original(data)
        if data == b"TX0;" and radio.keys == 1:
            clock.now = T0 + 60.0 - 0.125  # point 1 runs to exactly 60.0, which is allowed

    radio.write = write  # type: ignore[method-assign]
    result = scan(
        CatClient(radio), dataclasses.replace(CONFIG, points=2), clock=clock, sleep=clock.sleep
    )
    assert result.aborted is None
    assert result.complete


def test_unkey_waits_for_receive() -> None:
    radio = TxSimulatedRadio()
    relay = {"switching": 0}
    original = radio._process  # noqa: SLF001

    def process(text: str) -> str:
        if text == "TX0;" and radio.keys == 1 and radio.tx == "1":
            relay["switching"] = 2  # receive comes back after two more TX reads
            return ""
        if text == "TX;" and relay["switching"]:
            relay["switching"] -= 1
            if not relay["switching"]:
                radio.tx = "0"
        return original(text)

    radio._process = process  # type: ignore[method-assign]  # noqa: SLF001
    result, clock, _seen = _run(radio, dataclasses.replace(CONFIG, points=2))
    assert result.complete
    sent = _sent(radio)
    first = sent.index("TX0;")
    # TX answers 1, then 0; then point 1 checks TX before its FA
    assert sent[first : first + 5] == ["TX0;", "TX;", "TX;", "TX;", "FA014200000;"]
    assert clock.now - T0 == 2 * 0.125 + 0.0625


def test_unkey_timeout_aborts() -> None:
    radio = TxSimulatedRadio()
    original = radio._process  # noqa: SLF001

    def process(text: str) -> str:
        if text == "TX0;" and radio.keys == 1 and not radio.state.get("stuck"):
            return ""  # TX0 ignored: the radio stays keyed for this point
        return original(text)

    radio._process = process  # type: ignore[method-assign]  # noqa: SLF001
    clock = _clock()
    sends: list[float] = []
    orig_write = radio.write

    def write(data: bytes) -> None:
        if data == b"TX0;":
            sends.append(clock.now)
            if len(sends) > 1:
                radio.state["stuck"] = "no"  # the cleanup's TX0 works
        orig_write(data)

    radio.write = write  # type: ignore[method-assign]
    result = scan(CatClient(radio), CONFIG, clock=clock, sleep=clock.sleep)
    assert result.aborted == "point 0: the radio did not return to receive (TX answered 1)"
    assert sends[1] - sends[0] == 1.0625
    _assert_left_safe(radio, result)


# --------------------------------------------------------------------------- interrupts


def test_keyboard_interrupt_unkeys_and_restores() -> None:
    radio = TxSimulatedRadio()

    def on_key(_r: TxSimulatedRadio, n: int) -> None:
        if n == 3:
            raise KeyboardInterrupt

    radio.on_key = on_key
    result, _clock, _seen = _run(radio)
    assert result.aborted == "interrupted (Ctrl-C)"
    assert len(result.points) == 2
    _assert_left_safe(radio, result)


@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM"])
def test_signals_unkey_and_restore(name: str) -> None:
    number = getattr(signal, name)
    before = signal.getsignal(number)
    radio = TxSimulatedRadio()

    def on_key(_r: TxSimulatedRadio, n: int) -> None:
        if n == 2:
            handler = signal.getsignal(number)
            assert callable(handler)
            handler(number, None)

    radio.on_key = on_key
    result, _clock, _seen = _run(radio)
    assert result.aborted == f"interrupted (interrupted by {name})"
    assert len(result.points) == 1
    _assert_left_safe(radio, result)
    assert signal.getsignal(number) is before


def test_signals_during_cleanup_are_ignored() -> None:
    radio = TxSimulatedRadio()
    received: list[str] = []

    def on_key(_r: TxSimulatedRadio, n: int) -> None:
        if n == 1:
            raise KeyboardInterrupt

    radio.on_key = on_key
    original = radio.write

    def write(data: bytes) -> None:
        if data == b"TX0;":
            handler = signal.getsignal(signal.SIGINT)
            assert callable(handler)
            handler(signal.SIGINT, None)  # a second Ctrl-C while unkeying
            received.append("sent")
        original(data)

    radio.write = write  # type: ignore[method-assign]
    result, _clock, _seen = _run(radio)
    assert received == ["sent"]
    _assert_left_safe(radio, result)


def test_signal_guard_records_and_raises() -> None:
    guard = swr_scan._SignalGuard()  # noqa: SLF001
    assert guard.cleaning is False
    with pytest.raises(ScanInterruptedError, match="interrupted by SIGTERM"):
        guard.handler(signal.SIGTERM, None)
    guard.cleaning = True
    guard.handler(signal.SIGINT, None)
    assert guard.received == ["SIGTERM", "SIGINT"]
    assert not issubclass(ScanInterruptedError, Exception)


def test_signal_guard_covers_the_stop_signals() -> None:
    names = {signal.Signals(n).name for n in swr_scan._SIGNALS}  # noqa: SLF001
    assert {"SIGINT", "SIGTERM"} <= names
    assert names <= {"SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"}
    assert names == {n for n in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK") if hasattr(signal, n)}


def test_other_errors_still_unkey() -> None:
    radio = TxSimulatedRadio()

    def on_key(_r: TxSimulatedRadio, n: int) -> None:
        if n == 2:
            msg = "a bug"
            raise RuntimeError(msg)

    radio.on_key = on_key
    with pytest.raises(RuntimeError, match="a bug"):
        _run(radio)
    assert radio.tx == "0"
    assert _sent(radio)[-8:-6] == ["TX0;", "TX;"]


# --------------------------------------------------------------------------- unkey failures


def test_a_dead_link_cannot_confirm_receive() -> None:
    radio = TxSimulatedRadio()

    def on_key(r: TxSimulatedRadio, n: int) -> None:
        if n == 2:
            r.faults.update({"TX;": b"", "TX0;": b"", "RM5;": b""})

    radio.on_key = on_key
    result, _clock, _seen = _run(radio)
    assert result.aborted == "'TX;': no complete answer within 1.0 s"
    assert not result.tx0_confirmed
    assert result.restored is None
    assert _sent(radio).count("TX0;") == 1 + 3  # point 0, then three attempts
    assert not result.complete


def test_receive_is_retried() -> None:
    radio = TxSimulatedRadio()
    radio.on_key = lambda r, n: r.faults.update({"RM5;": b""}) if n == 1 else None
    answers = iter([b"TX1;", b"?;"])
    original = radio.write

    def write(data: bytes) -> None:
        if data == b"TX;" and radio.faults.get("RM5;") == b"" and "TX0;" in _sent(radio):
            nxt = next(answers, None)
            if nxt is not None:
                radio.received.append(data)
                radio._pending.append(nxt)  # noqa: SLF001
                return
        original(data)

    radio.write = write  # type: ignore[method-assign]
    result, _clock, _seen = _run(radio)
    assert result.tx0_confirmed
    assert _sent(radio).count("TX0;") == 3
    assert result.restored is True


def test_restore_failure_is_reported() -> None:
    radio = TxSimulatedRadio(faults={"MD02;": b"?;"})
    result, _clock, _seen = _run(radio)
    assert result.aborted is None
    assert result.restored is False
    assert result.restore_detail == "'MD02;': the radio answered ?;"
    assert not result.complete


def test_complete_needs_every_point() -> None:
    points = [Point(i, f, 100, 0, False, Status.VALID, 2, 0.2) for i, f in enumerate(FREQS)]  # noqa: FBT003
    done = ScanResult(CONFIG, points, tx0_confirmed=True, restored=True)
    assert done.complete
    assert not dataclasses.replace(done, points=points[:4]).complete
    assert not dataclasses.replace(done, aborted="x").complete
    assert not dataclasses.replace(done, tx0_confirmed=False).complete
    assert not dataclasses.replace(done, restored=False).complete
    assert not dataclasses.replace(done, restored=None).complete


# --------------------------------------------------------------------------- output


def _result() -> ScanResult:
    radio = TxSimulatedRadio(load=dip_load(14_150_000, 50_000))
    result, _clock, _seen = _run(radio)
    return result


def test_csv() -> None:
    assert to_csv(_result()) == (
        "# ft991a SWR scan, tier A (stock CAT). SWR scale unverified until bench B0 "
        "(docs/bench/swr-scale.md): swr_provisional is provisional.\n"
        "# band 20m, 14100000-14200000 Hz, 5 points, AM, 5 W, PO threshold 20\n"
        "index,freq_hz,po_raw,swr_raw,hi_swr,status,swr_provisional,reads,settle_s\n"
        "0,14100000,120,255,1,over-range,,3,0.125\n"
        "1,14125000,120,71,0,valid,1.60,3,0.125\n"
        "2,14150000,120,10,0,valid,1.08,3,0.125\n"
        "3,14175000,120,71,0,valid,1.60,3,0.125\n"
        "4,14200000,120,255,1,over-range,,3,0.125\n"
    )


def test_csv_records_an_abort() -> None:
    result = _result()
    result.aborted = "point 5: something"
    assert to_csv(result).endswith(
        "4,14200000,120,255,1,over-range,,3,0.125\n# ABORTED: point 5: something\n"
    )


def test_plot() -> None:
    result = _result()
    result.points.append(Point(5, 14_210_000, 3, 0, False, Status.LOW_PO, 2, 0.2))  # noqa: FBT003
    result.points.append(Point(6, 14_220_000, 99, 255 - 1, False, Status.VALID, 2, 0.2))  # noqa: FBT003
    result.points.append(Point(7, 14_230_000, 99, 0, False, Status.VALID, 2, 0.2))  # noqa: FBT003
    assert list(plot(result.points)) == [
        (
            "Provisional SWR. SWR scale unverified until bench B0 (docs/bench/swr-scale.md): "
            "swr_provisional is provisional."
        ),
        "        MHz   SWR  1.0       2.0       3.0       4.0       5.0",
        "                   |---------|---------|---------|---------|",
        "  14.100000    --  INVALID: over range (>= about 5:1)",
        "  14.125000  1.60  |######",
        "  14.150000  1.08  |#",
        "  14.175000  1.60  |######",
        "  14.200000    --  INVALID: over range (>= about 5:1)",
        "  14.210000    --  INVALID: PO below threshold",
        "  14.220000  4.98  |" + "#" * 40,
        "  14.230000  1.00  |",
    ]


def test_the_scale_note_names_the_bench_procedure() -> None:
    root = next(p for p in Path(__file__).resolve().parents if (p / "docs" / "bench").is_dir())
    assert (root / "docs" / "bench" / "swr-scale.md").is_file()
    assert "docs/bench/swr-scale.md" in swr_scan.SCALE_NOTE


# --------------------------------------------------------------------------- keying path


def test_only_the_scan_keys_the_transmitter() -> None:
    package = Path(swr_scan.__file__).parent
    callers = sorted(
        path.name for path in package.glob("*.py") if ".key()" in path.read_text(encoding="utf-8")
    )
    assert callers == ["swr_scan.py"]


def test_scan_errors_are_cat_errors() -> None:
    assert issubclass(ScanRefusedError, CatError)
    assert issubclass(ScanAbortedError, CatError)
