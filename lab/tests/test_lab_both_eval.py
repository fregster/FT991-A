from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import both as b
from ft991a_lab import both_eval as be
from ft991a_lab import dnr_eval as ev
from ft991a_lab import dnr_lms as d
from ft991a_lab import signals

TINY = be.Config(
    parents=(d.STAGE_A,),
    frames=(256,),
    weights=(0.5,),
    levels=(1, 15),
    quality_s=4.5,
    workers=1,
)


def test_designs_and_processor_names() -> None:
    names = be.processors(TINY, d.STAGE_A)
    assert names == [
        "wiener/256",
        "lms",
        "lms>wiener/256",
        "wiener>lms/256",
        "parallel(0.5)/256",
        "tonal/256",
    ]
    assert len(be.designs(be.FULL, d.STAGE_A)) == 12


def test_lms_cache_runs_once_per_signal() -> None:
    cache = be.LmsCache(d.STAGE_A, 5)
    x = signals.white_noise(0.1, seed=1)
    first = cache(x)
    assert cache(x.copy()) is first
    assert len(cache.outputs) == 1
    assert np.array_equal(first, d.LmsDnr(d.STAGE_A).process(x, 5))


def test_runner_dispatch() -> None:
    x = signals.white_noise(0.2, seed=2) * 0.03
    cache = be.LmsCache(d.STAGE_A, 5)
    for name in be.processors(TINY, d.STAGE_A):
        y = be.runner(name, TINY, d.STAGE_A, 5, cache)(x)
        assert y.dtype == np.float64
        assert len(y) == len(x) // 48 * 48


def _q(snr: float, kurt: float = 1.0) -> ev.Quality:
    return ev.Quality(snr, 0.0, 0.0, kurt, float("nan"))


def test_gate_checks() -> None:
    design = b.Design(b.Topology.TONAL, d.STAGE_A, 256)
    cfg = be.Config(levels=(1,))
    scen = [*be.VOICE, be.IMPULSIVE, be.CW, be.CARRIER]
    base = {
        "wiener/256": dict.fromkeys(scen, _q(5.0)) | {be.CARRIER: _q(0.0)},
        "lms": dict.fromkeys(scen, _q(1.0, 3.0)) | {be.CARRIER: _q(16.0)},
    }

    def found(mine: dict[str, ev.Quality]) -> be.Found:
        table = base | {design.name: mine}
        return {("stage-a", n, 1, s): q for n, row in table.items() for s, q in row.items()}

    good = dict.fromkeys(scen, _q(4.5, 1.2)) | {be.CARRIER: _q(13.5)}
    verdict = be.gate(found(good), cfg, "stage-a", design)
    assert verdict.passed
    bad = dict.fromkeys(scen, _q(3.0, 2.0)) | {be.CARRIER: _q(12.0)}
    verdict = be.gate(found(bad), cfg, "stage-a", design)
    assert not any(verdict.checks.values())
    assert not verdict.passed


def test_best_picks_the_highest_gain() -> None:
    cfg = be.Config(levels=(1, 2))
    found = {("p", "x", 1, "s"): _q(1.0), ("p", "x", 2, "s"): _q(2.0)}
    assert be.best(found, cfg, "p", "x", "s")[0] == 2


def test_main_writes_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "r.md"
    cfg = replace(TINY, quality_s=quick)
    assert be.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Gate" in text
    assert "### stage-a: carrier 1 kHz + white 0 dB" in text
    assert "tonal/256" in text
    assert "today (GCC build): over W" in text
