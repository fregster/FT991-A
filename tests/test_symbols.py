import hashlib
import json
from pathlib import Path

import pytest

from builders import make_dat
from ft991a import cli, known_files, symbols
from ft991a.dsp_fw import L2_START
from ft991a.errors import FormatError
from ft991a.symbols import Evidence, Symbol, SymbolKind, SymbolTable

DSP_BASE = "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5"
MAIN_BASE = "17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd"
DATA = bytes(range(16))
HASH = hashlib.sha256(DATA[4:8]).hexdigest()

TABLE = f"""
format = 1
target = "dsp"
base = "{DSP_BASE}"

[[symbol]]
name = "table_a"
address = 0x1004
size = 4
kind = "data"
sha256 = "{HASH}"
evidence = "verified"
note = "A table."

[[symbol]]
name = "level"
address = 0x2000
size = 2
kind = "variable"
evidence = "inferred"
note = "A RAM variable."
"""


def table(**replace: str) -> bytes:
    text = TABLE
    for old, new in replace.items():
        text = text.replace(old, new)
    return text.encode()


def read(address: int, length: int) -> bytes:
    if not 0x1000 <= address <= address + length <= 0x1010:
        msg = f"0x{address:X}+{length} is not mapped"
        raise ValueError(msg)
    return DATA[address - 0x1000 : address - 0x1000 + length]


def test_parses_every_field() -> None:
    parsed = SymbolTable.from_bytes(table())
    assert parsed.target is known_files.Kind.DSP
    assert parsed.base == DSP_BASE
    assert parsed.symbols == (
        Symbol("table_a", 0x1004, 4, SymbolKind.DATA, HASH, Evidence.VERIFIED, "A table."),
        Symbol("level", 0x2000, 2, SymbolKind.VARIABLE, None, Evidence.INFERRED, "A RAM variable."),
    )
    assert parsed.symbols[0].end == 0x1008


def test_main_target_and_empty_table() -> None:
    raw = f'format = 1\ntarget = "main"\nbase = "{MAIN_BASE}"\nsymbol = []\n'.encode()
    parsed = SymbolTable.from_bytes(raw)
    assert parsed.target is known_files.Kind.MAIN
    assert parsed.symbols == ()
    assert parsed.drift(read) == []


def test_drift_reports_only_mismatches() -> None:
    assert SymbolTable.from_bytes(table()).drift(read) == []
    wrong = SymbolTable.from_bytes(table(**{HASH: "0" * 64}))
    assert wrong.drift(read) == [
        f"table_a 0x1004+4: sha256 is {HASH}, table says {'0' * 64}",
    ]
    unmapped = SymbolTable.from_bytes(table(**{"0x1004": "0x100E"}))
    assert unmapped.drift(read) == ["table_a 0x100E+4: 0x100E+4 is not mapped"]


def test_drift_continues_after_a_problem() -> None:
    extra = (
        TABLE
        + f"""
[[symbol]]
name = "table_b"
address = 0x1008
size = 4
kind = "code"
sha256 = "{"1" * 64}"
evidence = "unverified"
note = "Another."
"""
    )
    two = SymbolTable.from_bytes(extra.replace("0x1004", "0x100E").encode())
    problems = two.drift(read)
    assert len(problems) == 2
    assert problems[1].startswith("table_b 0x1008+4: sha256 is ")


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        (b"\xff", "not valid UTF-8 TOML"),
        (b"format =", "not valid UTF-8 TOML"),
        (table(**{"format = 1": "format = 2"}), "format must be 1, not 2$"),
        (table(**{"format = 1": "format = true"}), "format must be 1, not True$"),
        (table(**{"format = 1": "format = 1\nx = 1"}), r"unknown key\(s\) x$"),
        (table(**{'target = "dsp"\n': ""}), r"missing key\(s\) target$"),
        (table(**{'"dsp"': '"display"'}), "target must be one of main, dsp, not 'display'$"),
        (table(**{'"dsp"': "1"}), "target must be a non-empty string$"),
        (table(**{f'"{DSP_BASE}"': "1"}), "base must be a non-empty string$"),
        (
            table(**{DSP_BASE: MAIN_BASE}),
            f"base {MAIN_BASE} is not a pinned Yaesu FT-991A dsp file$",
        ),
        (table(**{DSP_BASE: "a" * 64}), f"base {'a' * 64} is not a pinned Yaesu FT-991A dsp file$"),
        (
            table(**{DSP_BASE: "4d600ac2170b7104d1b1ff29d57c11fcd09fc8923377ef9405c3df28b1a58136"}),
            "base 4d600ac2[0-9a-f]{56} is not a pinned Yaesu FT-991A dsp file$",  # third-party file
        ),
        (
            table(**{DSP_BASE: "9475d929979c006dacea54e09d63800ccc66da85c46f67bc9d873c273a2de678"}),
            "base 9475d929[0-9a-f]{56} is not a pinned Yaesu FT-991A dsp file$",  # FTDX10 IFDSP
        ),
        (table(**{"[[symbol]]": "[[symbols]]"}), r"unknown key\(s\) symbols$"),
        (
            TABLE.split("[[symbol]]", maxsplit=1)[0].encode() + b'symbol = "x"\n',
            r"symbol must be an array of tables \(\[\[symbol\]\]\)$",
        ),
        (
            TABLE.split("[[symbol]]", maxsplit=1)[0].encode() + b"symbol = [1]\n",
            "symbol must be an array",
        ),
    ],
)
def test_refuses_malformed_files(raw: bytes, match: str) -> None:
    with pytest.raises(FormatError, match=rf"^s\.toml: {match}"):
        SymbolTable.from_bytes(raw, source="s.toml")


@pytest.mark.parametrize(
    ("replace", "match"),
    [
        (
            {'"table_a"': '"Table"'},
            "name 'Table' must be lower-case letters, digits and underscores$",
        ),
        ({'"table_a"': '"9x"'}, "name '9x' must be"),
        ({'"table_a"': "1"}, "name must be a non-empty string$"),
        ({'"A table."': "1"}, "note must be a non-empty string$"),
        ({'"data"': "1"}, "kind must be a non-empty string$"),
        ({"size = 4": "size = 4\nb = 1\na = 2"}, r"unknown key\(s\) a, b$"),
        ({'note = "A table."': "", 'kind = "data"\n': ""}, r"missing key\(s\) kind, note$"),
        ({"size = 4": "size = 4\ncolour = 1"}, r"unknown key\(s\) colour$"),
        ({'note = "A table."': ""}, r"missing key\(s\) note$"),
        ({"0x1004": "-4"}, r"-0x4\+4 is not a non-empty 32-bit address range$"),
        ({"size = 4": "size = 0"}, r"0x1004\+0 is not a non-empty"),
        ({"0x1004": "0xFFFFFFFE"}, r"0xfffffffe\+4 is not a non-empty"),
        ({"size = 4": 'size = "4"'}, "size must be an integer$"),
        ({"0x1004": "true"}, "address must be an integer$"),
        ({'"data"': '"function"'}, "kind must be one of code, data, variable, not 'function'$"),
        (
            {'"verified"': '"probably"'},
            "evidence must be one of verified, inferred, unverified, not",
        ),
        (
            {f'sha256 = "{HASH}"\n': ""},
            "a data needs sha256, the lower-case hex SHA-256 of its stock",
        ),
        ({HASH: HASH.upper()}, "a data needs sha256"),
        ({f'sha256 = "{HASH}"': "sha256 = 1"}, "a data needs sha256"),
        (
            {'kind = "variable"': f'kind = "variable"\nsha256 = "{HASH}"'},
            "a variable has no stock bytes",
        ),
    ],
)
def test_refuses_bad_symbols(replace: dict[str, str], match: str) -> None:
    with pytest.raises(FormatError, match=rf"^s\.toml: symbol\[\d\]: {match}"):
        SymbolTable.from_bytes(table(**replace), source="s.toml")


def test_accepts_the_edges_of_the_address_space() -> None:
    raw = table(**{"0x2000": "0xFFFFFFFE"})
    assert SymbolTable.from_bytes(raw).symbols[1].end == 1 << 32
    low = SymbolTable.from_bytes(table(**{"0x2000": "0", "size = 2": "size = 1"}))
    assert (low.symbols[1].address, low.symbols[1].size) == (0, 1)


@pytest.mark.parametrize(
    ("replace", "match"),
    [
        ({'"level"': '"table_a"'}, "symbol 'table_a' is defined twice$"),
        ({"0x2000": "0x1006"}, "symbols 'table_a' and 'level' overlap$"),
        ({"0x2000": "0x1003"}, "symbols 'level' and 'table_a' overlap$"),
    ],
)
def test_refuses_duplicates_and_overlaps(replace: dict[str, str], match: str) -> None:
    with pytest.raises(FormatError, match=rf"^s\.toml: {match}"):
        SymbolTable.from_bytes(table(**replace), source="s.toml")


def test_overlap_found_after_disjoint_symbols() -> None:
    third = '\n[[symbol]]\nname = "late"\naddress = 0x2001\nsize = 1\nkind = "variable"\n'
    raw = (TABLE + third + 'evidence = "verified"\nnote = "n"\n').encode()
    with pytest.raises(FormatError, match=r"symbols 'level' and 'late' overlap$"):
        SymbolTable.from_bytes(raw)


def test_adjacent_symbols_and_far_apart_overlap_check() -> None:
    assert len(SymbolTable.from_bytes(table(**{"0x2000": "0x1008"})).symbols) == 2
    assert len(SymbolTable.from_bytes(table(**{"0x2000": "0x1002"})).symbols) == 2
    wide = table(**{"size = 4": "size = 0x2000", "0x2000": "0x2F00"})
    with pytest.raises(FormatError, match="'table_a' and 'level' overlap"):
        SymbolTable.from_bytes(wide)


def test_schema_matches_the_parser() -> None:
    root = next(p for p in Path(__file__).resolve().parents if (p / "re").is_dir())
    schema = json.loads((root / "re" / "schema" / "symbols.schema.json").read_text("utf-8"))
    item = schema["properties"]["symbol"]["items"]
    assert set(schema["required"]) == set(schema["properties"]) == symbols._TOP_KEYS  # noqa: SLF001
    assert set(item["required"]) == symbols._SYMBOL_KEYS  # noqa: SLF001
    assert set(item["properties"]) == symbols._SYMBOL_KEYS | {"sha256"}  # noqa: SLF001
    assert item["properties"]["kind"]["enum"] == list(SymbolKind)
    assert item["properties"]["evidence"]["enum"] == list(Evidence)
    assert schema["properties"]["format"]["const"] == symbols.FORMAT_VERSION


# --------------------------------------------------------------------------- CLI


@pytest.fixture
def pinned_dsp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    firmware = tmp_path / "dsp.dat"
    firmware.write_bytes(make_dat(L2_START, [(L2_START, DATA)]))
    digest = known_files.sha256(firmware.read_bytes())
    known = known_files.KnownFile(
        digest, known_files.Kind.DSP, known_files.Origin.YAESU, "X.dat", "V1", "t",
        provenance_verified=True,
    )  # fmt: skip
    monkeypatch.setattr(known_files, "KNOWN_FILES", (known,))
    path = tmp_path / "dsp.toml"
    code = (
        f'\n[[symbol]]\nname = "code"\naddress = {L2_START + 8:#x}\nsize = 8\nkind = "code"\n'
        f'sha256 = "{hashlib.sha256(DATA[8:]).hexdigest()}"\nevidence = "verified"\nnote = "c"\n'
    )
    raw = table(**{DSP_BASE: digest, "0x1004": hex(L2_START + 4)}) + code.encode()
    path.write_bytes(raw)
    return path, firmware


def test_cli_symbols_ok(pinned_dsp: tuple[Path, Path], capsys: pytest.CaptureFixture[str]) -> None:
    path, firmware = pinned_dsp
    assert cli.main(["symbols", str(path), str(firmware)]) == 0
    assert capsys.readouterr().out == f"{path}: 2/2 hashed symbols match\n"


def test_cli_symbols_reports_drift(
    pinned_dsp: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    path, firmware = pinned_dsp
    path.write_bytes(path.read_bytes().replace(HASH.encode(), b"0" * 64))
    assert cli.main(["symbols", str(path), str(firmware)]) == 1
    out = capsys.readouterr().out
    assert f"{path}: table_a 0x11800004+4: sha256 is {HASH}, table says {'0' * 64}\n" in out
    assert out.endswith(f"{path}: 1/2 hashed symbols match\n")


def test_cli_symbols_errors_name_the_table(
    pinned_dsp: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    path, firmware = pinned_dsp
    path.write_bytes(path.read_bytes().replace(b"format = 1", b"format = 7"))
    assert cli.main(["symbols", str(path), str(firmware)]) == 2
    assert f"error: {path}: format must be 1, not 7" in capsys.readouterr().err


def test_cli_symbols_main_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from builders import make_sfl  # noqa: PLC0415 - only this test needs it

    firmware = tmp_path / "main.sfl"
    firmware.write_bytes(make_sfl([(0x1000, DATA)]))
    digest = known_files.sha256(firmware.read_bytes())
    known = known_files.KnownFile(
        digest, known_files.Kind.MAIN, known_files.Origin.YAESU, "X.SFL", "V1", "t",
        provenance_verified=True,
    )  # fmt: skip
    monkeypatch.setattr(known_files, "KNOWN_FILES", (known,))
    path = tmp_path / "main.toml"
    path.write_bytes(table(**{DSP_BASE: digest, '"dsp"': '"main"'}))
    assert cli.main(["symbols", str(path), str(firmware)]) == 0


def test_cli_symbols_refuses_another_file(
    pinned_dsp: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, _ = pinned_dsp
    other = tmp_path / "other.dat"
    other.write_bytes(make_dat(L2_START, [(L2_START, b"\0" * 16)]))
    assert cli.main(["symbols", str(path), str(other)]) == 1
    assert "not the base this table describes" in capsys.readouterr().out
