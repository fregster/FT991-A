import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a.cat import _catalogue_data as data
from ft991a.cat.catalogue import (
    CATALOGUE,
    MENU_DIGITS,
    READ_SELECTORS,
    Field,
    Frame,
    classify,
    fixed_width,
    matches,
    parse_template,
    pattern,
    read_frames,
    variable_width,
)
from ft991a.cat.errors import CatalogueError

# The nearest ancestor holding the catalogue (mutmut runs the tests from a copy in mutants/).
ROOT = next(
    p for p in Path(__file__).resolve().parents if (p / "analysis/cat/commands.yaml").is_file()
)
INFO = tuple(Field(name, width) for name, width in data.INFO_RECORD)


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen", ROOT / "tools/gen_cat_catalogue.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_module_matches_the_yaml() -> None:
    gen = _generator()
    info, commands, menu = gen.project(gen.load_yaml(ROOT / "analysis/cat/commands.yaml"))
    assert tuple(info) == data.INFO_RECORD
    assert tuple(commands) == data.COMMANDS
    assert tuple(menu) == data.MENU_ITEMS
    namespace: dict[str, object] = {}
    exec(gen.render(info, commands, menu), namespace)  # noqa: S102 (our own generated source)
    assert namespace["COMMANDS"] == data.COMMANDS


def test_catalogue_size() -> None:
    assert len(CATALOGUE) == 91
    assert len(MENU_DIGITS) == 153
    assert MENU_DIGITS["068"] == 2
    assert MENU_DIGITS["069"] == 1
    assert MENU_DIGITS["087"] is None


def test_every_template_parses() -> None:
    for command in CATALOGUE.values():
        for form in (command.set, command.read, command.answer):
            assert form is None or all(isinstance(f, Field) for f in form)
    assert fixed_width(CATALOGUE["IF"].answer or ()) == 25
    assert fixed_width(CATALOGUE["MT"].answer or ()) == 38


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("AB;", ()),
        ("AG P1 P2P2P2;", (Field("P1", 1), Field("P2", 3))),
        ("FA P1x9;", (Field("P1", 9),)),
        ("IS P1 +/- P2P2P2P2;", (Field("P1", 1), Field("sign", 1, sign=True), Field("P2", 4))),
        ("EX P1P1P1 P2...;", (Field("P1", 3), Field("P2", None))),
        ("MT P0P0P0;", (Field("P0", 3),)),
        ("XX P11 P12x12;", (Field("P11", 1), Field("P12", 12))),
        ("MW <info_record>;", INFO),
        ("XXP1;", (Field("P1", 1),)),
    ],
)
def test_parse_template(template: str, expected: tuple[Field, ...]) -> None:
    fields = parse_template(template, INFO)
    assert fields == expected
    assert all(f.width is None or type(f.width) is int for f in fields)


@pytest.mark.parametrize("template", ["AB", "A;", "AG P1 Q2;", "AG P1P2;", "AG p1;", "AG P;"])
def test_parse_template_rejects(template: str) -> None:
    with pytest.raises(CatalogueError, match="template"):
        parse_template(template, INFO)


def test_shortest_template() -> None:
    assert parse_template("AB;", INFO) == ()
    with pytest.raises(CatalogueError):
        parse_template("B;", INFO)


def test_variable_width() -> None:
    assert variable_width("EX", "001") == 4
    assert variable_width("EX", "0011234") == 4
    assert variable_width("EX", "999") is None
    assert variable_width("DT", "0") == 8
    assert variable_width("DT", "1") == 6
    assert variable_width("DT", "2+0100") == 5
    assert variable_width("DT", "3") is None
    assert variable_width("KM", "1") is None


def test_fixed_width() -> None:
    assert fixed_width(()) == 0
    assert fixed_width((Field("P1", 3), Field("P2", None), Field("s", 1, sign=True))) == 4


def test_pattern() -> None:
    assert pattern("IS", CATALOGUE["IS"].set or (), "").pattern == (
        r"[\x20-\x3a\x3c-\x7e]{1}[+-][\x20-\x3a\x3c-\x7e]{4}"
    )
    assert pattern("KM", CATALOGUE["KM"].set or (), "1x").pattern.endswith("*")
    assert pattern("EX", CATALOGUE["EX"].set or (), "0011234").pattern.endswith("{4}")


@pytest.mark.parametrize(
    ("code", "params", "ok"),
    [
        ("IS", "0+0100", True),
        ("IS", "0 0100", False),
        ("IS", "0+010", False),
        ("IS", "0+01000", False),
        ("EX", "0011234", True),
        ("EX", "001123", False),
        ("EX", "00112345", False),
        ("KM", "1", True),
        ("KM", "1CQ CQ", True),
        ("AG", "0;12", False),
        ("AG", "0\x0012", False),
        ("AG", "0~12", True),
    ],
)
def test_matches_set_forms(code: str, params: str, *, ok: bool) -> None:
    assert matches(code, CATALOGUE[code].set or (), params) is ok


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("FA;", Frame("FA", "", is_read=True)),
        ("FA014250000;", Frame("FA", "014250000", is_read=False)),
        ("AB;", Frame("AB", "", is_read=False)),
        ("ID;", Frame("ID", "", is_read=True)),
        ("EX001;", Frame("EX", "001", is_read=True)),
        ("EX0010020;", Frame("EX", "0010020", is_read=False)),
        ("EX0011;", None),
        ("EX00100201;", None),
        ("DT01;", None),
        ("DT1123456;", Frame("DT", "1123456", is_read=False)),
        ("E0;", None),
        ("fa;", None),
        ("Fa;", None),
        ("FA", None),
        ("FA;FA;", None),
        (" FA;", None),
        ("FA01425000;", None),
        ("ID0670;", None),
        ("AB1;", None),
        ("EX000;", None),
        ("EX154;", None),
        ("EX;", None),
        ("YS;", None),
        ("PE;", None),
    ],
)
def test_classify(text: str, expected: Frame | None) -> None:
    assert classify(text) == expected


def test_frame_text() -> None:
    assert Frame("FA", "014250000", is_read=False).text == "FA014250000;"


def test_read_selectors_cover_every_read_with_parameters() -> None:
    needing = {c.code for c in CATALOGUE.values() if c.read}
    assert set(READ_SELECTORS) == needing
    for code, selectors in READ_SELECTORS.items():
        assert selectors
        for selector in selectors:
            assert classify(f"{code}{selector};") == Frame(code, selector, is_read=True)


def test_read_frames() -> None:
    assert read_frames(CATALOGUE["AB"]) == ()
    assert read_frames(CATALOGUE["FA"]) == ("FA;",)
    assert read_frames(CATALOGUE["ML"]) == ("ML0;", "ML1;")
    assert read_frames(CATALOGUE["RM"]) == tuple(f"RM{n};" for n in range(9))
    assert read_frames(CATALOGUE["KM"]) == ("KM1;", "KM2;", "KM3;", "KM4;", "KM5;")
    mr = read_frames(CATALOGUE["MR"])
    assert (mr[0], mr[-1], len(mr)) == ("MR001;", "MR117;", 117)
    assert len(read_frames(CATALOGUE["EX"])) == 153


_DIGITS = st.text(alphabet="0123456789", min_size=1, max_size=1)


@st.composite
def set_frames(draw: st.DrawFn) -> str:
    """A well-formed set frame of a random documented command."""
    command = draw(st.sampled_from([c for c in CATALOGUE.values() if c.set is not None]))
    if command.code == "EX":
        item = draw(st.sampled_from([n for n, d in MENU_DIGITS.items() if d is not None]))
        width = MENU_DIGITS[item] or 0
        value = draw(st.text(alphabet="0123456789", min_size=width, max_size=width))
        return f"EX{item}{value};"
    if command.code == "DT":
        selector = draw(st.sampled_from("012"))
        return f"DT{selector}{'0' * (variable_width('DT', selector) or 0)};"
    params = ""
    for field in command.set or ():
        if field.sign:
            params += draw(st.sampled_from("+-"))
        elif field.width is not None:
            params += "".join(draw(_DIGITS) for _ in range(field.width))
        else:
            params += draw(st.text(alphabet="ABC 123", min_size=1, max_size=50))
    return f"{command.code}{params};"


@given(set_frames())
def test_generated_set_frames_classify_as_sets(text: str) -> None:
    frame = classify(text)
    assert frame is not None
    assert frame.is_read is False
    assert frame.text == text
