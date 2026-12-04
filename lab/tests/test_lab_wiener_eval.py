from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import dnr_eval as ev
from ft991a_lab import dnr_lms as d
from ft991a_lab import signals
from ft991a_lab import wiener_eval as we

TINY = we.Config(
    lms=(d.STAGE_A,),
    levels=(1, 15),
    quality_s=4.5,
    sweep_levels=(15,),
    sweep_dbfs=(-30.0,),
    workers=1,
)


def test_runners_return_float64_of_whole_blocks() -> None:
    x = signals.white_noise(0.1, seed=1)
    for run in (we.run_wiener(5), we.run_lms(d.STAGE_A, 5)):
        y = run(x)
        assert y.dtype == np.float64
        assert len(y) == len(x) // 48 * 48


def test_job_dispatches_by_name() -> None:
    scen = ev.scenarios(4.5)[0]
    wq = we.job((we.WIENER, 10, scen, -30.0))
    lq = we.job((d.STAGE_A.name, 10, scen, -30.0))
    assert wq.snr_gain_db > lq.snr_gain_db


def test_best_level_picks_highest_gain() -> None:
    scen = ev.scenarios(4.5)[0]
    qs = [we.job((we.WIENER, k, scen, -30.0)) for k in (1, 15)]
    best = we.best_level((1, 15), qs)
    assert best == (1 if qs[0].snr_gain_db > qs[1].snr_gain_db else 15)


def test_main_writes_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "r.md"
    cfg = replace(TINY, quality_s=quick)
    assert we.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D5.3 Wiener NR vs leaky-LMS")
    assert "## Cost estimate" in text
    assert "| carrier 1 kHz + white 0 dB |" in text
    assert "## Level sensitivity" in text
    assert f"| {we.WIENER} | 15 |" in text
