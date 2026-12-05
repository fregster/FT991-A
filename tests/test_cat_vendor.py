"""Vendor reads (issue #51): only the plain reads of registered, implemented vendor codes."""

import re
from pathlib import Path

import pytest

from ft991a.cat.catalogue import CATALOGUE, Frame
from ft991a.cat.denylist import check, is_allowed
from ft991a.cat.errors import DeniedCommandError
from ft991a.cat.regression import Recording, diff
from ft991a.cat.sim import SimulatedRadio
from ft991a.cat.transport import CatClient
from ft991a.cat.vendor import VENDOR_READS, read_frame

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs/cat").is_dir())
REGISTRY = (ROOT / "docs/cat/vendor-commands.md").read_text(encoding="utf-8")


def _registry() -> list[tuple[str, str, str]]:
    part = REGISTRY.split("## Registry", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| `([A-Z]{2})` \| [^|]+ \| ([^|]+) \| ([^|]+) \|", part, re.MULTILINE)
    return [(code, forms.strip(), status.strip()) for code, forms, status in rows]


def test_vendor_reads_match_the_registry() -> None:
    rows = _registry()
    assert len(rows) >= 5
    implemented = {
        code
        for code, forms, status in rows
        if "read" in forms and status.split()[0] in {"proposed", "released"}
    }
    assert set(VENDOR_READS) == implemented


def test_vendor_codes_are_not_documented_stock_codes() -> None:
    assert not set(VENDOR_READS) & set(CATALOGUE)


@pytest.mark.parametrize("code", sorted(VENDOR_READS))
def test_the_plain_read_is_allowed(code: str) -> None:
    assert read_frame(code) == f"{code};"
    assert check(f"{code};") == Frame(code, "", is_read=True)
    assert is_allowed(f"{code};")


@pytest.mark.parametrize("code", sorted(VENDOR_READS))
@pytest.mark.parametrize(
    "variant", ["{c}0;", "{c}1;", "{c}01CATID001;", "{l};", "{m};", "{c}", "{c};;"]
)
def test_every_other_form_is_refused(code: str, variant: str) -> None:
    text = variant.format(c=code, l=code.lower(), m=code[0] + code[1].lower())
    with pytest.raises(DeniedCommandError) as caught:
        check(text)
    assert str(caught.value) == (f"{text!r} refused: vendor code {code} is sent only as {code};")


@pytest.mark.parametrize("code", ["YP", "YZ", "WA"])
def test_reserved_and_unregistered_codes_stay_refused(code: str) -> None:
    with pytest.raises(DeniedCommandError, match="not a documented command"):
        check(f"{code};")


def test_the_client_sends_a_vendor_read_and_never_a_set() -> None:
    radio = SimulatedRadio(answers={"YI;": "YI01CATID001;"})
    client = CatClient(radio)
    assert client.read("YI;") == "YI01CATID001;"
    with pytest.raises(DeniedCommandError):
        client.set("YI0;")
    assert radio.received == [b"YI;"]


@pytest.mark.parametrize(
    ("answer", "valid"),
    [
        ("YI01CATID001;", True),
        ("YI99A-B-C-D-;", True),
        ("YI1CATID001;", False),
        ("YI01CATID00;", False),
        ("YI01catid001;", False),
        ("YIAACATID001;", False),
        ("YI01CATID001", False),
    ],
)
def test_yi_answer_grammar(answer: str, valid: bool) -> None:  # noqa: FBT001
    assert (VENDOR_READS["YI"].fullmatch(answer) is not None) is valid


@pytest.mark.parametrize(
    ("answer", "valid"), [("YX0;", True), ("YX1;", True), ("YX2;", False), ("YX;", False)]
)
def test_yx_answer_grammar(answer: str, valid: bool) -> None:  # noqa: FBT001
    assert (VENDOR_READS["YX"].fullmatch(answer) is not None) is valid


@pytest.mark.parametrize(
    ("answer", "valid"),
    [
        *[(f"YN{d};", True) for d in "0123"],
        *[(a, False) for a in ("YN4;", "YN;", "YN00;", "YNA;")],
    ],
)
def test_yn_answer_grammar(answer: str, valid: bool) -> None:  # noqa: FBT001
    assert (VENDOR_READS["YN"].fullmatch(answer) is not None) is valid


@pytest.mark.parametrize(
    ("answer", "valid"),
    [
        *[(f"YL{n};", True) for n in ("00", "01", "09", "10", "15")],
        *[(a, False) for a in ("YL16;", "YL20;", "YL1;", "YL001;", "YL;")],
    ],
)
def test_yl_answer_grammar(answer: str, valid: bool) -> None:  # noqa: FBT001
    assert (VENDOR_READS["YL"].fullmatch(answer) is not None) is valid


@pytest.mark.parametrize(
    ("answer", "valid"),
    [
        *[(a, True) for a in ("YS1100000;", "YS1050142;", "YS0100200;", "YS1099299;")],
        *[(a, False) for a in ("YS2100000;", "YS1101000;", "YS1100300;", "YS110000;")],
        *[(a, False) for a in ("YS11000000;", "YS;", "YS1A00000;")],
    ],
)
def test_ys_answer_grammar(answer: str, valid: bool) -> None:  # noqa: FBT001
    assert (VENDOR_READS["YS"].fullmatch(answer) is not None) is valid


def test_a_stock_simulated_radio_answers_vendor_reads_with_a_rejection() -> None:
    radio = SimulatedRadio()
    radio.write(b"YI;")
    assert radio.read_frame(0.0) == b"?;"


def test_diff_leaves_vendor_reads_out_unless_asked() -> None:
    old = Recording("S", None, {"YI;": ("skipped", "?;"), "FA;": ("pass", "FA1;")})
    new = Recording("B", None, {"YI;": ("pass", "YI01CATID001;"), "FA;": ("pass", "FA1;")})
    assert diff(old, new) == []
    assert [d.frame for d in diff(old, new, include_vendor=True)] == ["YI;"]
