import json
import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a.cat.errors import CatError
from ft991a.cat.regression import FORMAT, VOLATILE, Difference, Recording, diff, load, record
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.suite import CheckResult, Report, Status, run
from ft991a.cat.transport import CatClient


def _recording(answers: dict[str, tuple[str, str | None]], label: str = "x") -> Recording:
    return Recording(label, None, answers)


def test_record_and_load_round_trip() -> None:
    report = Report(
        [
            CheckResult("FA;", Status.PASS, "FA014250000;"),
            CheckResult("EX087;", Status.DENIED, None, "identity"),
            CheckResult("NB0; (set)", Status.PASS, "NB00;"),
        ],
        aborted="stopped",
    )
    text = record(report, "stock V02.07")
    document = json.loads(text)
    assert document["format"] == FORMAT == 1
    assert text.endswith("}\n")
    assert '\n  "format": 1,\n' in text
    assert load(text) == Recording(
        "stock V02.07",
        "stopped",
        {"FA;": ("pass", "FA014250000;"), "EX087;": ("denied", None)},
    )


def test_recording_of_a_simulated_run() -> None:
    recording = load(record(run(CatClient(SimulatedRadio())), "sim"))
    assert recording.answers["ID;"] == ("pass", "ID0670;")
    assert recording.aborted is None
    assert diff(recording, recording) == []


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("not json", "Expecting value"),
        ("[]", "expected an object with format 1"),
        ('{"format": 2, "label": "", "answers": {}}', "expected an object with format 1"),
        ('{"format": 1, "label": 3, "answers": {}}', "missing label or answers"),
        ('{"format": 1, "label": "", "answers": []}', "missing label or answers"),
        ('{"format": 1, "label": "", "answers": {}, "aborted": 1}', "aborted must be text or null"),
        ('{"format": 1, "label": "", "answers": {"FA;": 1}}', "bad entry for FA;"),
        ('{"format": 1, "label": "", "answers": {"FA;": {"answer": "x"}}}', "bad entry for FA;"),
        ('{"format": 1, "label": "", "answers": {"FA;": {"status": 1}}}', "bad entry for FA;"),
        (
            '{"format": 1, "label": "", "answers": {"FA;": {"status": "p", "answer": 2}}}',
            "bad entry for FA;",
        ),
    ],
)
def test_load_rejects(text: str, why: str) -> None:
    with pytest.raises(CatError, match=f"^not a CAT recording: {re.escape(why)}$"):
        load(text)


def test_load_minimal() -> None:
    text = '{"format": 1, "label": "", "answers": {"FA;": {"status": "fail"}}}'
    assert load(text) == Recording("", None, {"FA;": ("fail", None)})


def test_diff() -> None:
    old = _recording({"FA;": ("pass", "FA1;"), "FB;": ("pass", "FB1;"), "ID;": ("pass", "ID1;")})
    new = _recording({"FA;": ("pass", "FA2;"), "ID;": ("pass", "ID1;"), "MD0;": ("fail", None)})
    assert diff(old, new) == [
        Difference("FA;", ("pass", "FA1;"), ("pass", "FA2;")),
        Difference("FB;", ("pass", "FB1;"), None),
        Difference("MD0;", None, ("fail", None)),
    ]


def test_diff_status_only() -> None:
    old = _recording({"MR001;": ("empty", "?;")})
    new = _recording({"MR001;": ("fail", "?;")})
    assert len(diff(old, new)) == 1


def test_diff_ignores_volatile_answers_unless_asked() -> None:
    assert {"BY", "DT", "RI", "RM", "SM"} == VOLATILE
    old = _recording({f"{code}0;": ("pass", "1") for code in VOLATILE})
    new = _recording({f"{code}0;": ("pass", "2") for code in VOLATILE})
    assert diff(old, new) == []
    assert len(diff(old, new, include_volatile=True)) == len(VOLATILE)
    old.answers["FA;"] = ("pass", "FA1;")
    assert [d.frame for d in diff(old, new)] == ["FA;"]


ANSWERS = st.dictionaries(
    st.text(min_size=1, max_size=8),
    st.tuples(st.sampled_from([s.value for s in Status]), st.none() | st.text(max_size=12)),
    max_size=10,
)


@given(ANSWERS, st.text(max_size=10), st.none() | st.text(max_size=10))
def test_record_load_property(
    answers: dict[str, tuple[str, str | None]], label: str, aborted: str | None
) -> None:
    report = Report(
        [CheckResult(f, Status(s), a) for f, (s, a) in answers.items() if not f.endswith("(set)")],
        aborted,
    )
    recording = load(record(report, label))
    assert recording.label == label
    assert recording.aborted == aborted
    assert recording.answers == {f: v for f, v in answers.items() if not f.endswith("(set)")}
