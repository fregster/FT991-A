from pathlib import Path

import pytest

from ft991a_lab import wnr_tables as t


@pytest.mark.parametrize("name", ["wnr_tables.h", "wnr_tables.c"])
def test_committed_tables_are_current(name: str) -> None:
    committed = (t.SRC_DIR / name).read_text(encoding="utf-8")
    assert committed == t.render()[name], (
        "run: PYTHONPATH=lab uv run python -m ft991a_lab.wnr_tables"
    )


def test_c_float_is_exact() -> None:
    assert t.c_float(0.0) == "0.0f"
    assert t.c_float(1.0) == "0x1.p+0f"
    assert t.c_float(-0.75) == "-0x1.8p-1f"
    literal = t.c_float(0.1)
    assert float.fromhex(literal[:-1]) == pytest.approx(0.1, rel=1e-7)


def test_c_array_wraps_lines() -> None:
    lines = t.c_array("x", [1.0] * 5)
    assert lines[0] == "const float x[5] = {"
    assert len(lines) == 4
    assert lines[-1] == "};"


def test_main_writes_both_files(tmp_path: Path) -> None:
    assert t.main(["--out-dir", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["wnr_tables.c", "wnr_tables.h"]
