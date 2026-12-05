import pytest

from ft991a.cat.catalogue import CATALOGUE, read_frames
from ft991a.cat.sim import (
    DEFAULT_ANSWERS,
    SimulatedRadio,
    TxSimulatedRadio,
    VirtualClock,
    default_answer,
    dip_load,
)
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


def test_tx_radio_keys_and_unkeys() -> None:
    radio = TxSimulatedRadio()
    assert _ask(radio, "TX;") == b"TX0;"
    assert _ask(radio, "TX1;") == b""
    assert (radio.tx, radio.keys) == ("1", 1)
    assert _ask(radio, "TX;") == b"TX1;"
    assert _ask(radio, "TX0;") == b""
    assert _ask(radio, "TX;") == b"TX0;"
    radio.tx = "2"
    assert _ask(radio, "TX0;") == b""
    assert _ask(radio, "TX;") == b"TX2;"


def test_tx_radio_refuses_fa_in_transmit() -> None:
    radio = TxSimulatedRadio()
    radio.tx = "2"
    assert _ask(radio, "FA014100000;") == b"?;"
    assert _ask(radio, "FA;") == b"FA014200000;"
    radio.tx = "0"
    assert _ask(radio, "FA014100000;") == b""
    assert _ask(radio, "FA;") == b"FA014100000;"


def test_tx_radio_meters() -> None:
    loads: list[int] = []

    def load(hz: int) -> tuple[int, int, bool]:
        loads.append(hz)
        return 77, 255, True

    radio = TxSimulatedRadio(load=load, settle_reads=2)
    assert [_ask(radio, f) for f in ("RM5;", "RM6;", "RI0;")] == [b"RM5000;", b"RM6000;", b"RI00;"]
    _ask(radio, "TX1;")
    for _ in range(2):
        assert [_ask(radio, f) for f in ("RM5;", "RM6;", "RI0;")] == [
            b"RM5000;",
            b"RM6000;",
            b"RI00;",
        ]
    assert [_ask(radio, f) for f in ("RM5;", "RM6;", "RI0;")] == [b"RM5077;", b"RM6255;", b"RI01;"]
    assert loads == [14_200_000]  # one sample per RM5
    _ask(radio, "TX0;")
    assert [_ask(radio, f) for f in ("RM5;", "RM6;", "RI0;")] == [b"RM5000;", b"RM6000;", b"RI00;"]
    _ask(radio, "TX1;")
    assert _ask(radio, "RM6;") == b"RM6000;"  # a new key-up starts stale


def test_tx_radio_default_load_and_settle() -> None:
    radio = TxSimulatedRadio()
    _ask(radio, "TX1;")
    assert _ask(radio, "RM5;") == b"RM5000;"
    assert [_ask(radio, f) for f in ("RM5;", "RM6;", "RI0;")] == [b"RM5120;", b"RM6020;", b"RI00;"]


def test_tx_radio_info_follows_the_state() -> None:
    radio = TxSimulatedRadio(vfo_state="1", shift="2")
    assert _ask(radio, "IF;") == b"IF000014200000+0000002" + b"1" + b"000" + b"2;"
    for frame in ("FA007100000;", "MD05;", "RT1;", "XT1;"):
        _ask(radio, frame)
    assert _ask(radio, "IF;") == b"IF000007100000+000011510002;"
    assert validate_answer("IF;", _ask(radio, "IF;").decode()) is None


def test_tx_radio_power() -> None:
    radio = TxSimulatedRadio()
    assert _ask(radio, "PC;") == b"PC050;"
    _ask(radio, "PC100;")
    assert _ask(radio, "PC;") == b"PC100;"
    limited = TxSimulatedRadio(power_limit=25)
    _ask(limited, "PC100;")
    assert _ask(limited, "PC;") == b"PC025;"
    _ask(limited, "PC010;")
    assert _ask(limited, "PC;") == b"PC010;"


def test_tx_radio_on_key() -> None:
    calls: list[int] = []
    radio = TxSimulatedRadio(on_key=lambda r, n: calls.append(n + int(r.tx)))
    _ask(radio, "TX1;")
    _ask(radio, "TX0;")
    _ask(radio, "TX1;")
    assert calls == [2, 3]


def test_tx_radio_keeps_answers_and_faults() -> None:
    radio = TxSimulatedRadio(answers={"PC;": "PC010;", "AG0;": "AG0100;"}, faults={"ID;": b""})
    assert _ask(radio, "PC;") == b"PC010;"
    assert _ask(radio, "AG0;") == b"AG0100;"
    assert _ask(radio, "ID;") == b""


@pytest.mark.parametrize(
    ("freq", "answer"),
    [
        (14_150_000, (120, 10, False)),
        (14_175_000, (120, 71, False)),
        (14_200_000, (120, 255, True)),
    ],
)
def test_dip_load(freq: int, answer: tuple[int, int, bool]) -> None:
    assert dip_load(14_150_000, 50_000)(freq) == answer
    assert dip_load(14_150_000, 50_000, po=7)(freq)[0] == 7


def test_dip_load_clamps_at_full_scale() -> None:
    load = dip_load(14_150_000, 50_000)
    assert load(14_000_000) == (120, 255, True)
    assert load(14_199_000)[1:] == (245, False)


def test_virtual_clock() -> None:
    clock = VirtualClock()
    assert clock() == 0.0
    clock.sleep(0.5)
    clock.sleep(0.25)
    assert clock() == 0.75
    assert clock.now == 0.75
