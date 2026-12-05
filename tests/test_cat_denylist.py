import contextlib
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a.cat import denylist
from ft991a.cat.catalogue import Frame, classify
from ft991a.cat.denylist import DENIED_CODES, MAX_FRAME, RULES, check, is_allowed
from ft991a.cat.errors import (
    CatError,
    DeniedCommandError,
    MalformedFrameError,
    RefusedFrameError,
)
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "analysis/cat/NOTES.md").is_file())
STUBS = ["AN", "BG", "DP", "DS", "EM", "EN", "FK", "FR", "KC", "MK", "RF", "RO", "SF", "VF", "VS"]


def test_deny_list_covers_every_dangerous_code_in_the_analysis() -> None:
    notes = (ROOT / "analysis/cat/NOTES.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([A-Z0-9]{2}) \| 0x[0-9A-F]+ \|.*\| ([^|]+) \|$", notes, re.MULTILINE)
    dangerous = {code for code, risk in rows if "dangerous" in risk.lower()}
    assert dangerous == {"SP", "JP", "ZZ", "E0", "E8"}
    assert dangerous <= set(DENIED_CODES)


@pytest.mark.parametrize("code", sorted(DENIED_CODES))
@pytest.mark.parametrize("suffix", [";", "0;", "1234;", "ABCDEFGH;", "", "0;0;"])
def test_service_codes_are_denied_in_every_form(code: str, suffix: str) -> None:
    for variant in (code, code.lower(), code[0] + code[1].lower()):
        with pytest.raises(DeniedCommandError, match="deny-listed"):
            check(variant + suffix)


@pytest.mark.parametrize("code", ["PE", "VE", *STUBS, "YZ", "WA", "HZ"])
def test_undocumented_codes_are_denied(code: str) -> None:
    with pytest.raises(DeniedCommandError, match="not a documented command"):
        check(f"{code};")


@pytest.mark.parametrize(
    "text",
    ["FA", "FA;FA;", "FA0142;", "fa;", "Fa;", "FA\x00;", "FAé;", "", "F", "EX154;", "ID0;"],
)
def test_malformed_frames_are_refused(text: str) -> None:
    with pytest.raises(RefusedFrameError):
        check(text)


def test_malformed_is_not_denied() -> None:
    with pytest.raises(MalformedFrameError, match="not a well-formed read or set of FA"):
        check("FA0142;")


def test_frame_length_limit() -> None:
    longest = "KM1" + "A" * (MAX_FRAME - 4) + ";"
    assert len(longest) == MAX_FRAME
    assert check(longest).code == "KM"
    with pytest.raises(MalformedFrameError):
        check("KM1" + "A" * (MAX_FRAME - 3) + ";")


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("EX087;", "identity"),
        ("EX0870000;", "identity"),
        ("EX039;", "calibration"),
        ("EX039+05;", "calibration"),
        ("EX1491;", "transmit permission"),
        ("EX0313;", "CAT link"),
        ("EX0320;", "CAT link"),
        ("EX0331;", "CAT link"),
        ("TX1;", "keys the transmitter"),
        ("TX2;", "keys the transmitter"),
        ("MX1;", "MOX"),
        ("AC002;", "tuner"),
        ("KY1;", "CW message"),
        ("PB01;", "voice message"),
        ("PB05;", "voice message"),
        ("PS0;", "on or off"),
        ("PS1;", "on or off"),
    ],
)
def test_rules_deny(text: str, reason: str) -> None:
    with pytest.raises(DeniedCommandError, match=reason):
        check(text)


@pytest.mark.parametrize(
    "text",
    [
        "EX149;",
        "EX031;",
        "EX032;",
        "EX033;",
        "EX0301;",
        "EX0341;",
        "EX0381;",
        "EX148050;",
        "EX1501;",
        "TX;",
        "TX0;",
        "MX;",
        "MX0;",
        "AC;",
        "AC000;",
        "AC001;",
        "PB0;",
        "PB00;",
        "PS;",
        "ID;",
        "FA014250000;",
    ],
)
def test_rules_allow(text: str) -> None:
    frame = check(text)
    assert frame == classify(text)
    assert is_allowed(text)


def test_is_allowed() -> None:
    assert is_allowed("FA;")
    assert not is_allowed("SP;")
    assert not is_allowed("FA0;")


def test_rules_only_apply_to_their_code() -> None:
    # A rule's predicate must not fire for another command with similar parameters.
    assert check("RT1;") == Frame("RT", "1", is_read=False)
    assert check("SC2;") == Frame("SC", "2", is_read=False)
    assert {rule.code for rule in RULES} == {"EX", "TX", "MX", "AC", "KY", "PB", "PS"}


def test_messages_name_the_frame() -> None:
    with pytest.raises(DeniedCommandError, match=r"'SP;' refused: SP is deny-listed \(service"):
        check("SP;")
    with pytest.raises(DeniedCommandError, match=r"'TX1;' refused: keys the transmitter"):
        check("TX1;")


FRAMES = st.one_of(
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789;+- spjz", max_size=12),
    st.sampled_from(sorted(DENIED_CODES)).flatmap(
        lambda c: st.text(alphabet="0123456789;", max_size=8).map(lambda s: c + s)
    ),
)


@given(st.lists(FRAMES, max_size=20))
def test_no_refused_frame_ever_reaches_the_radio(frames: list[str]) -> None:
    radio = SimulatedRadio()
    client = CatClient(radio)
    for text in frames:
        for send in (client.read, client.set):
            with contextlib.suppress(CatError):
                send(text)
    for raw in radio.received:
        sent = raw.decode("ascii")
        assert sent[:2].upper() not in DENIED_CODES
        assert is_allowed(sent)


def test_deny_list_is_not_configurable() -> None:
    # (mutmut adds its own module-level names when it runs the tests on mutants.)
    public = {n for n in dir(denylist) if not n.startswith("_") and "mutmut" not in n}
    assert not {name for name in public if "allow" in name.lower() and name != "is_allowed"}
