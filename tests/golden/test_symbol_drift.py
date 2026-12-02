"""Drift tests: every symbol's stock bytes still hash to what its table says (WS1 D1.4)."""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import known_files
from ft991a.dsp_fw import DspFirmware
from ft991a.main_fw import MainFirmware
from ft991a.symbols import SymbolTable

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]

HERE = Path(__file__).resolve().parent
# mutmut runs tests from a copy without re/, so look upwards for it.
REPO_ROOT = next((p for p in HERE.parents if (p / "re").is_dir()), HERE.parent.parent)
TABLES = sorted(
    [*(REPO_ROOT / "re" / "symbols").glob("*.toml"), *(HERE / "symbols").glob("*.toml")]
)


def stock_reader(table: SymbolTable, firmware_file: Loader) -> Callable[[int, int], bytes]:
    known = next(k for k in known_files.KNOWN_FILES if k.sha256 == table.base)
    raw = firmware_file(known.name, known.version)
    if table.target is known_files.Kind.MAIN:
        return MainFirmware.from_bytes(raw).read
    return DspFirmware.from_bytes(raw).read


@pytest.mark.parametrize(
    "path", TABLES, ids=lambda p: p.name if p.parent == HERE / "symbols" else str(p)
)
def test_symbols_match_stock(path: Path, firmware_file: Loader) -> None:
    table = SymbolTable.from_bytes(path.read_bytes(), source=str(path))
    assert table.drift(stock_reader(table, firmware_file)) == []


def test_a_deliberately_wrong_entry_is_caught(firmware_file: Loader) -> None:
    raw = (HERE / "symbols" / "dsp.toml").read_bytes()
    shifted = raw.replace(b"address = 0x1181E8F0", b"address = 0x1181E8F4")  # off by one word
    table = SymbolTable.from_bytes(shifted)
    (problem,) = table.drift(stock_reader(table, firmware_file))
    assert problem.startswith("dnr_step_table 0x1181E8F4+68: sha256 is ")


def test_reference_tables_are_found() -> None:
    assert {p.name for p in TABLES} >= {"dsp.toml", "main.toml"}
