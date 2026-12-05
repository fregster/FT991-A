import math
from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import dnf_eval as e
from ft991a_lab import signals

TINY = e.Config(
    variants=(e.STOCK, e.FTX_12K),
    levels=(-30.0,),
    voice_levels=(-30.0,),
    duration_s=6.0,
    steps=(1e-3,),
    workers=1,
)


def test_notch_time_and_suppression() -> None:
    x = signals.tone(1.0, 1000.0)
    assert math.isclose(e.suppression_db(x, 0.1 * x, 1000.0, 0, len(x)), -20.0, abs_tol=1e-9)
    assert e.notch_time_s(x, 0.01 * x, 1000.0) == 0.0
    assert math.isnan(e.notch_time_s(x, x, 1000.0))
    y = x.copy()
    y[6000:] *= 0.01
    assert e.notch_time_s(x, y, 1000.0) == 0.5


def test_costs() -> None:
    stock = e.cost(e.STOCK)
    assert stock.runs_when_off
    assert e.cost(e.FTX_12K).cycles < e.cost(e.FTX_24K).cycles < stock.cycles
    assert e.cost(e.FTX_12K).cycles_pipelined < e.cost(e.FTX_12K).cycles


def test_with_step_and_formatting() -> None:
    v = e.with_step(1e-3)
    assert v.params is not None
    assert v.params.leak == np.float32(1.0 - 1e-6)
    assert e._fmt(math.nan) == "never"  # noqa: SLF001
    assert e._fmt(1.25, " s") == "1.2 s"  # noqa: SLF001


def test_main_writes_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "r.md"
    cfg = replace(TINY, duration_s=quick)
    assert e.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D5.5 DNF")
    for heading in ("## Notch", "## Voice", "## Step size", "## Full scale", "## Cost"):
        assert heading in text
    assert "| voice alone | - |" in text
