import pytest

from ft991a.cat.catalogue import CATALOGUE, read_frames
from ft991a.cat.sim import DEFAULT_ANSWERS, SimulatedRadio, default_answer
from ft991a.cat.suite import validate_answer


def _ask(radio: SimulatedRadio, text: str) -> bytes:
    radio.write(text.encode("ascii"))
    return radio.read_frame(1.0)


@pytest.mark.parametrize(
    ("frame", "answer"),
    [
        ("AG0;", "AG0000;"),
        ("IS0;", "IS0+0000;"),
        ("EX001;", "EX0010000;"),
        ("EX087;", "EX0870;"),
        ("DT0;", "DT000000000;"),
        ("DT1;", "DT1000000;"),
        ("DT2;", "DT200000;"),
        ("KM2;", "KM20;"),
        ("IF;", "IF" + "0" * 25 + ";"),
        ("MR001;", "MR001" + "0" * 22 + ";"),
        ("FT;", "FT0;"),
        ("BP01;", "BP01000;"),
    ],
)
def test_default_answer(frame: str, answer: str) -> None:
    assert default_answer(CATALOGUE[frame[:2]], frame) == answer


def test_default_answer_without_an_answer_form() -> None:
    assert default_answer(CATALOGUE["AB"], "AB;") == "?;"


def test_every_default_answer_is_well_formed() -> None:
    radio = SimulatedRadio()
    for command in CATALOGUE.values():
        for frame in read_frames(command):
            assert validate_answer(frame, radio.state[frame]) is None, frame
    for frame, answer in DEFAULT_ANSWERS.items():
        assert radio.state[frame] == answer


def test_answers_override_defaults() -> None:
    radio = SimulatedRadio(answers={"FA;": "FA007074000;"})
    assert _ask(radio, "FA;") == b"FA007074000;"
    assert radio.received == [b"FA;"]


def test_rejects_what_it_does_not_accept() -> None:
    radio = SimulatedRadio()
    for text in ("SP;", "fa;", "FA0;", "EX154;"):
        assert _ask(radio, text) == b"?;"
    radio.write(b"\xff;")
    assert radio.read_frame(0.0) == b"?;"
    del radio.state["FA;"]
    assert _ask(radio, "FA;") == b"?;"


def test_set_without_a_read_form_is_silent() -> None:
    radio = SimulatedRadio()
    assert _ask(radio, "AB;") == b""


def test_set_updates_the_matching_read() -> None:
    radio = SimulatedRadio()
    assert _ask(radio, "EX0010120;") == b""
    assert _ask(radio, "EX001;") == b"EX0010120;"
    assert _ask(radio, "AG0123;") == b""
    assert _ask(radio, "AG0;") == b"AG0123;"


def test_set_for_an_unknown_selector_is_rejected() -> None:
    radio = SimulatedRadio()
    assert _ask(radio, "AG1123;") == b"?;"
    assert radio.state["AG0;"] == "AG0000;"


@pytest.mark.parametrize(("value", "answer"), [("2", "FT0;"), ("3", "FT1;"), ("1", "FT1;")])
def test_ft_set_and_answer_values_differ(value: str, answer: str) -> None:
    radio = SimulatedRadio()
    radio.write(f"FT{value};".encode("ascii"))
    assert radio.state["FT;"] == answer


def test_faults() -> None:
    radio = SimulatedRadio(faults={"FA;": b"", "FB;": b"FB1", "NB01;": b"?;"})
    assert _ask(radio, "FA;") == b""
    assert _ask(radio, "FB;") == b"FB1"
    assert _ask(radio, "NB01;") == b"?;"
    assert radio.state["NB0;"] == "NB00;"
    assert radio.received == [b"FA;", b"FB;", b"NB01;"]


def test_answers_queue_in_order() -> None:
    radio = SimulatedRadio()
    radio.write(b"FA;")
    radio.write(b"FB;")
    assert radio.read_frame(0.0) == b"FA014200000;"
    assert radio.read_frame(0.0) == b"FB007100000;"
    assert radio.read_frame(0.0) == b""


def test_close() -> None:
    radio = SimulatedRadio()
    assert radio.closed is False
    radio.close()
    assert radio.closed
