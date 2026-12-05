import copy

import pytest

from ft991a.cat.catalogue import CATALOGUE, classify, read_frames
from ft991a.cat.denylist import is_allowed
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.suite import (
    EMPTY_OK,
    SET_SKIP,
    TOGGLES,
    CheckResult,
    Report,
    Status,
    read_check,
    run,
    set_check,
    validate_answer,
    vendor_check,
)
from ft991a.cat.transport import CatClient

ALL_READS = [f for c in CATALOGUE.values() for f in read_frames(c)]
VENDOR = ["YI;", "YL;", "YN;", "YS;", "YX;"]


def _sent(radio: SimulatedRadio) -> list[str]:
    return [raw.decode("ascii") for raw in radio.received]


def _is_set(text: str) -> bool:
    if text in VENDOR:
        return False
    frame = classify(text)
    assert frame is not None
    return not frame.is_read


def test_read_only_run_passes_on_the_simulated_radio() -> None:
    radio = SimulatedRadio()
    report = run(CatClient(radio))
    assert report.ok
    assert report.aborted is None
    assert [r.frame for r in report.results] == ALL_READS + VENDOR
    assert report.count(Status.DENIED) == 2
    assert {r.frame for r in report.results if r.status is Status.DENIED} == {"EX039;", "EX087;"}
    assert report.count(Status.PASS) == len(ALL_READS) - 2
    assert report.count(Status.FAIL) == 0
    assert report.results[-len(VENDOR) :] == [
        CheckResult(frame, Status.SKIPPED, "?;", "not in this build") for frame in VENDOR
    ]


def test_read_only_run_sends_only_allowed_reads() -> None:
    radio = SimulatedRadio()
    run(CatClient(radio))
    sent = _sent(radio)
    assert sent[:2] == ["TX;", "AI;"]
    assert sent[-len(VENDOR) :] == VENDOR
    for text in sent[: -len(VENDOR)]:
        frame = classify(text)
        assert frame is not None
        assert frame.is_read, text
        assert is_allowed(text)
    assert all(is_allowed(text) for text in VENDOR)
    assert sorted(sent[2 : -len(VENDOR)]) == sorted(
        f for f in ALL_READS if f not in {"EX039;", "EX087;"}
    )


@pytest.mark.parametrize(
    ("answers", "faults", "reason"),
    [
        ({"TX;": "TX1;"}, {}, "transmitting"),
        ({"TX;": "TX2;"}, {}, "transmitting"),
        ({"AI;": "AI1;"}, {}, "Auto Information is on"),
        ({}, {"TX;": b""}, "cannot read TX/AI state"),
        ({}, {"AI;": b"?;"}, "cannot read TX/AI state"),
    ],
)
def test_preconditions_stop_the_run(
    answers: dict[str, str], faults: dict[str, bytes], reason: str
) -> None:
    radio = SimulatedRadio(answers=answers, faults=faults)
    report = run(CatClient(radio), allow_set=True)
    assert report.aborted is not None
    assert reason in report.aborted
    assert report.results == []
    assert not report.ok
    assert len(radio.received) <= 2


def test_read_check_outcomes() -> None:
    radio = SimulatedRadio(
        answers={"AG0;": "AG1000;", "SM0;": "SM0;"},
        faults={"MR001;": b"?;", "FA;": b"?;", "FB;": b""},
    )
    client = CatClient(radio)
    assert read_check(client, "MR001;") == CheckResult(
        "MR001;", Status.EMPTY, "?;", "'MR001;': the radio answered ?;"
    )
    assert read_check(client, "FA;").status is Status.FAIL
    assert read_check(client, "FA;").answer == "?;"
    assert read_check(client, "FB;") == CheckResult(
        "FB;", Status.FAIL, None, "'FB;': no complete answer within 1.0 s"
    )
    assert read_check(client, "AG0;") == CheckResult(
        "AG0;", Status.FAIL, "AG1000;", "answer does not echo the selector '0'"
    )
    assert read_check(client, "SM0;").detail == "answer does not have the documented field widths"
    assert read_check(client, "ID;") == CheckResult("ID;", Status.PASS, "ID0670;", "")
    assert read_check(client, "EX087;") == CheckResult(
        "EX087;", Status.DENIED, None, "'EX087;' refused: menu 087 RADIO ID: identity"
    )
    assert b"EX087;" not in radio.received


def test_empty_is_only_for_memory_reads() -> None:
    assert {"MR", "MT"} == EMPTY_OK
    radio = SimulatedRadio(faults={"MT005;": b"?;", "KM1;": b"?;"})
    client = CatClient(radio)
    assert read_check(client, "MT005;").status is Status.EMPTY
    assert read_check(client, "KM1;").status is Status.FAIL


def test_validate_answer() -> None:
    assert validate_answer("FA;", "FA014250000;") is None
    assert validate_answer("AB;", "AB;") == "the command has no documented answer"
    assert validate_answer("EX001;", "EX00100;") == (
        "answer does not have the documented field widths"
    )
    assert validate_answer("EX001;", "EX0020000;") == "answer does not echo the selector '001'"


def test_set_run_passes_and_restores_everything() -> None:
    radio = SimulatedRadio()
    before = copy.deepcopy(radio.state)
    report = run(CatClient(radio), allow_set=True)
    assert report.ok, [r for r in report.results if r.status is Status.FAIL]
    assert radio.state == before
    sets = [t for t in _sent(radio) if _is_set(t)]
    assert "NB01;" in sets
    assert "NB00;" in sets
    assert "FA014200000;" in sets
    for text in sets:
        assert text[:2] not in SET_SKIP
        assert is_allowed(text)


def test_set_run_reports_skips_and_denials() -> None:
    report = run(CatClient(SimulatedRadio()), allow_set=True)
    by_frame = {r.frame: r for r in report.results}
    for code in SET_SKIP:
        assert by_frame[f"{code} (set)"].status is Status.SKIPPED
        assert by_frame[f"{code} (set)"].detail == SET_SKIP[code]
    assert by_frame["AB (set)"].detail == "no read form to check or restore"
    assert "ID (set)" not in by_frame
    for frame in ("EX031; (set)", "EX149; (set)", "EX087; (set)", "EX039; (set)"):
        assert by_frame[frame].status is Status.DENIED
    assert by_frame["NB0; (set)"] == CheckResult("NB0; (set)", Status.PASS, "NB00;", "")


def test_toggles_are_plain_on_off_commands() -> None:
    for code in TOGGLES:
        command = CATALOGUE[code]
        assert command.set == command.answer
        assert command.set is not None
        assert command.set[-1].width == 1
        assert code not in SET_SKIP


def test_toggle_flips_and_restores() -> None:
    radio = SimulatedRadio(answers={"NB0;": "NB01;"})
    result = set_check(CatClient(radio), CATALOGUE["NB"], "NB0;")
    assert result.status is Status.PASS
    assert _sent(radio) == ["NB0;", "NB00;", "NB0;", "NB01;", "NB0;", "NB01;", "NB0;"]


def test_same_value_set_for_other_commands() -> None:
    radio = SimulatedRadio()
    result = set_check(CatClient(radio), CATALOGUE["AG"], "AG0;")
    assert result == CheckResult("AG0; (set)", Status.PASS, "AG0000;", "")
    assert _sent(radio) == ["AG0;", "AG0000;", "AG0;", "AG0000;", "AG0;"]


class IgnoresSets(SimulatedRadio):
    """A radio that silently ignores sets of some values."""

    def __init__(self, ignored: set[str]) -> None:
        super().__init__()
        self.ignored = ignored

    def write(self, data: bytes) -> None:
        if data.decode("ascii") in self.ignored:
            self.received.append(data)
            return
        super().write(data)


def test_set_that_does_not_take_fails_but_restores() -> None:
    radio = IgnoresSets({"NB01;"})
    result = set_check(CatClient(radio), CATALOGUE["NB"], "NB0;")
    assert result == CheckResult("NB0; (set)", Status.FAIL, "NB00;", "set NB01;, read back NB00;")
    assert radio.state["NB0;"] == "NB00;"


def test_rejected_set_fails_but_restores() -> None:
    radio = SimulatedRadio(faults={"NB01;": b"?;"})
    result = set_check(CatClient(radio), CATALOGUE["NB"], "NB0;")
    assert result.status is Status.FAIL
    assert result.detail == "'NB01;': the radio answered ?;"
    assert radio.state["NB0;"] == "NB00;"


def test_restore_rejected_aborts_the_run() -> None:
    radio = SimulatedRadio(faults={"NB00;": b"?;"})
    report = run(CatClient(radio), allow_set=True)
    assert report.aborted is not None
    assert report.aborted.startswith("could not restore NB00;")
    assert "Set it by hand" in report.aborted
    assert not report.ok


def test_restore_not_taking_aborts_the_run() -> None:
    radio = IgnoresSets({"NB00;"})
    report = run(CatClient(radio), allow_set=True)
    assert report.aborted == (
        "restoring NB00; read back NB01;. Set it by hand before using the radio."
    )
    assert any(r.status is Status.PASS for r in report.results)


def test_set_check_when_the_current_value_cannot_be_read() -> None:
    radio = SimulatedRadio(faults={"NB0;": b""})
    result = set_check(CatClient(radio), CATALOGUE["NB"], "NB0;")
    assert result == CheckResult(
        "NB0; (set)",
        Status.SKIPPED,
        None,
        "cannot read current value: 'NB0;': no complete answer within 1.0 s",
    )
    assert _sent(radio) == ["NB0;"]


def test_set_check_never_sends_a_denied_set() -> None:
    radio = SimulatedRadio()
    result = set_check(CatClient(radio), CATALOGUE["EX"], "EX033;")
    assert result == CheckResult(
        "EX033; (set)", Status.DENIED, "EX0330;", "'EX0330;' refused: menus 031-033: the CAT link"
    )
    assert _sent(radio) == ["EX033;"]
    result = set_check(CatClient(radio), CATALOGUE["EX"], "EX087;")
    assert result == CheckResult(
        "EX087; (set)", Status.DENIED, None, "'EX087;' refused: menu 087 RADIO ID: identity"
    )
    assert _sent(radio) == ["EX033;"]


class InvertsTwice(SimulatedRadio):
    """Stores the opposite of the first two NB sets, then behaves."""

    def __init__(self) -> None:
        super().__init__()
        self.inversions = 2

    def write(self, data: bytes) -> None:
        text = data.decode("ascii")
        if text.startswith("NB0") and len(text) == 5 and self.inversions:
            self.inversions -= 1
            data = (text[:3] + ("1" if text[3] == "0" else "0") + ";").encode("ascii")
        super().write(data)


def test_every_problem_is_reported() -> None:
    result = set_check(CatClient(InvertsTwice()), CATALOGUE["NB"], "NB0;")
    assert result == CheckResult(
        "NB0; (set)",
        Status.FAIL,
        "NB00;",
        "set NB01;, read back NB00;; set NB00;, read back NB01;",
    )


def test_report() -> None:
    assert Report().ok
    failed = Report([CheckResult("FA;", Status.FAIL)])
    assert not failed.ok
    assert failed.count(Status.FAIL) == 1
    assert failed.count(Status.PASS) == 0
    assert Report([CheckResult("FA;", Status.SKIPPED)]).ok
    assert not Report([CheckResult("FA;", Status.PASS)], aborted="stopped").ok


def test_vendor_reads_on_a_project_build() -> None:
    answers = {
        "YI;": "YI01CATID001;",
        "YL;": "YL08;",
        "YN;": "YN0;",
        "YS;": "YS1048142;",
        "YX;": "YX1;",
    }
    report = run(CatClient(SimulatedRadio(answers=answers)))
    assert report.ok
    assert report.results[-len(VENDOR) :] == [
        CheckResult(frame, Status.PASS, answer) for frame, answer in answers.items()
    ]


def test_each_vendor_read_is_probed_on_its_own() -> None:
    report = run(CatClient(SimulatedRadio(answers={"YX;": "YX0;"})))
    assert report.results[-len(VENDOR) :] == [
        CheckResult("YI;", Status.SKIPPED, "?;", "not in this build"),
        CheckResult("YL;", Status.SKIPPED, "?;", "not in this build"),
        CheckResult("YN;", Status.SKIPPED, "?;", "not in this build"),
        CheckResult("YS;", Status.SKIPPED, "?;", "not in this build"),
        CheckResult("YX;", Status.PASS, "YX0;"),
    ]


@pytest.mark.parametrize(
    ("answers", "faults", "expected"),
    [
        (
            {"YI;": "YI1CATID001;"},
            {},
            CheckResult("YI;", Status.FAIL, "YI1CATID001;", "answer does not match the registry"),
        ),
        (
            {"YI;": "YI01catid001;"},
            {},
            CheckResult("YI;", Status.FAIL, "YI01catid001;", "answer does not match the registry"),
        ),
        (
            {"YI;": "YI01CATID0011;"},
            {},
            CheckResult("YI;", Status.FAIL, "YI01CATID0011;", "answer does not match the registry"),
        ),
        ({"YI;": "YI01CATID-01;"}, {}, CheckResult("YI;", Status.PASS, "YI01CATID-01;")),
        (
            {"YX;": "YX2;"},
            {},
            CheckResult("YX;", Status.FAIL, "YX2;", "answer does not match the registry"),
        ),
        (
            {},
            {"YI;": b""},
            CheckResult("YI;", Status.FAIL, detail="'YI;': no complete answer within 1.0 s"),
        ),
    ],
)
def test_vendor_check_outcomes(
    answers: dict[str, str], faults: dict[str, bytes], expected: CheckResult
) -> None:
    client = CatClient(SimulatedRadio(answers=answers, faults=faults))
    assert vendor_check(client, expected.frame[:2]) == expected
