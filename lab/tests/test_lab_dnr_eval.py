from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import dnr_eval as e
from ft991a_lab import dnr_lms as d
from ft991a_lab import signals

TINY = e.Config(
    variants=(d.STOCK, d.STAGE_A),
    levels=(1,),
    stability_s=0.5,
    quality_s=4.5,
    bisect_steps=1,
    sweep_levels=(1,),
    sweep_dbfs=(-30.0,),
    workers=1,
)


def test_at_dbfs() -> None:
    x = e.at_dbfs(signals.white_noise(1.0, seed=1), -20.0)
    assert signals.rms(x) == pytest.approx(0.1)


def test_signal_sets() -> None:
    stress = e.stability_signals(0.5)
    assert all(signals.rms(x) == pytest.approx(1.0, rel=0.05) for x in stress.values())
    full = e.full_scale_signals(0.5)
    assert all(float(np.max(np.abs(x))) == pytest.approx(1.0) for x in full.values())
    scen = e.scenarios(1.0)
    clean, noise, noisy = scen[0].mix(-30.0)
    assert signals.rms(noisy) == pytest.approx(10 ** (-30 / 20))
    assert np.allclose(clean + noise, noisy)


def test_headroom_endpoints_and_bisection() -> None:
    sine = e.stability_signals(1.0)["sine 1 kHz"]
    assert -30.0 < e.headroom_dbfs(d.STOCK, 1, sine, steps=3) < -10.0
    never = d.Variant("inert", d.STOCK_LEAK, tuple(np.float32(0.0) for _ in range(17)))
    assert e.headroom_dbfs(never, 1, sine, steps=3) == e.STABILITY_RANGE_DBFS[1]
    always = d.Variant("wild", d.STOCK_LEAK, tuple(np.float32(1e6) for _ in range(17)))
    assert e.headroom_dbfs(always, 1, sine, steps=3) == e.STABILITY_RANGE_DBFS[0]


def testfmt_headroom() -> None:
    assert e.fmt_headroom(-60.0) == "< -60"
    assert e.fmt_headroom(10.0) == "> 10"
    assert e.fmt_headroom(-12.34) == "-12.3"


def test_quality_reports_a_gain_for_a_tone_in_noise() -> None:
    scen = e.scenarios(6.0)[-1]  # carrier + white noise
    q = e.quality(d.STOCK, 5, scen, -30.0)
    assert q.snr_gain_db > 5.0
    assert q.kurtosis_ratio > 0.0
    assert 0.0 <= q.convergence_s <= 6.0


def test_map_runs_serial_and_parallel() -> None:
    assert e.parallel_map(abs, [-1, -2], 1) == [1, 2]
    assert e.parallel_map(abs, [-1, -2], 2) == [1, 2]


def test_main_writes_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "r.md"
    cfg = replace(TINY, quality_s=quick)
    assert e.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D5.2 leaky-LMS DNR: generated results")
    for heading in ("## Stability headroom", "## Full-scale input", "## Quality at the reference"):
        assert heading in text
    assert "| 1 |" in text


def test_fmt_seconds() -> None:
    assert e.fmt_seconds(float("nan")) == "-"
    assert e.fmt_seconds(1.25) == "1.2"
