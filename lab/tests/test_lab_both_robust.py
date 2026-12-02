import math
from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import both as b
from ft991a_lab import both_eval as be
from ft991a_lab import both_robust as br
from ft991a_lab import both_signals as bs
from ft991a_lab import dnr_eval as ev
from ft991a_lab import wiener as w

TWO = br.Config(peaks=(10.0, 12.0), taus=(0.25,), neighbours=(8,), levels=(5, 15), workers=1)


def _case(kind: bs.Kind, name: str = "c", **kw: float) -> bs.Case:
    scen = ev.Scenario(name, np.zeros(10), np.ones(10), 0.0)
    tones = () if kind in {bs.Kind.D53, bs.Kind.VOWELS} else (bs.Carrier(1000.0),)
    return bs.Case(scen, kind, tones, duration_s=10.0, **kw)


def test_config_grid_and_timing_levels() -> None:
    grid = br.FULL.grid()
    assert len(grid) == 45
    assert grid[0] == b.Detector(6.0, 0.1, 4)
    assert br.FULL.timing_levels == (8, 10, 12, 15)
    assert TWO.timing_levels == (15,)


def test_onset_time() -> None:
    t = np.arange(1, 11, dtype=np.float64)
    yes = np.ones((10, 1), dtype=bool)
    assert br.onset_time(t, yes, 3.0) == 0.0
    late = yes.copy()
    late[:6] = False
    assert br.onset_time(t, late, 3.0) == 4.0
    flicker = yes.copy()
    flicker[-1] = False
    assert br.onset_time(t, flicker, 3.0) == math.inf
    assert br.onset_time(t, yes, 20.0) == math.inf


def test_release_time() -> None:
    t = np.arange(1, 11, dtype=np.float64)
    hit = np.zeros((10, 2), dtype=bool)
    assert br.release_time(t, hit, 3.0) == 0.0
    hit[:5, 1] = True
    assert br.release_time(t, hit, 3.0) == 2.0
    hit[-1, 0] = True
    assert br.release_time(t, hit, 3.0) == math.inf
    assert br.release_time(t, hit, 20.0) == 0.0


def test_protected_fraction_and_track() -> None:
    case = _case(bs.Kind.TWO_CARRIERS, offset_s=8.0)
    t = br.frame_times(400)
    assert t[0] == w.HOP / ev.FS
    history = [np.zeros(w.BINS, dtype=bool) for _ in range(400)]
    k = round(1000.0 / (ev.FS / w.FRAME))
    for frame in history[::2]:
        frame[k] = True
    t, hit = br.carrier_track(case, history)
    assert hit.shape == (400, 1)
    assert br.protected_fraction(t, hit, case) == pytest.approx(0.5, abs=0.01)
    late = _case(bs.Kind.ONSET, onset_s=100.0)
    assert math.isnan(br.protected_fraction(t, hit, late))


def test_detector_stats() -> None:
    history = [np.ones(w.BINS, dtype=bool) for _ in range(400)]
    plain = br.detector_stats(_case(bs.Kind.VOWELS), history)
    assert plain == {"false_bins": float(w.BINS)}
    onset = br.detector_stats(_case(bs.Kind.ONSET, onset_s=5.0), history)
    assert onset["onset_s"] < 0.1
    assert onset["protected"] == 1.0
    offset = br.detector_stats(_case(bs.Kind.OFFSET, offset_s=5.0), history)
    assert offset["release_s"] == math.inf
    assert br.detector_stats(_case(bs.Kind.VOWELS), history[:10]) == {"false_bins": 0.0}


def _q(snr: float, kurt: float = 1.0) -> ev.Quality:
    return ev.Quality(snr, 0.0, 0.0, kurt, math.nan)


ROBUST = [
    _case(bs.Kind.ONSET, "on", onset_s=5.0),
    _case(bs.Kind.OFFSET, "off", offset_s=6.0),
    _case(bs.Kind.TWO_CARRIERS, "two"),
    _case(bs.Kind.CARRIERS_IN_VOICE, "three"),
    _case(bs.Kind.VOWELS, "vowels"),
    _case(bs.Kind.DRIFT, "drift"),
    _case(bs.Kind.D53, be.VOICE[0]),
]
NAMES = [*be.VOICE, be.IMPULSIVE, be.CW, be.CARRIER, *(c.name for c in ROBUST)]


def _found(cfg: br.Config, mine: br.Outcome) -> br.Found:
    parents = {
        br.W_NAME: br.Outcome(_q(5.0), 2.0),
        br.P_NAME: br.Outcome(_q(4.0, 3.0), 3.0),
    }
    found: br.Found = {}
    for name in NAMES:
        for k in cfg.levels:
            for proc, o in parents.items():
                found[name, proc, k] = o
            for d in cfg.grid():
                found[name, d.label, k] = mine
    return found


GOOD = br.Outcome(_q(5.0, 1.1), 2.2, onset_s=0.5, release_s=0.5, protected=0.95, false_bins=3.0)
BAD = br.Outcome(_q(0.0, 3.0), 9.0, onset_s=2.0, release_s=math.inf, protected=0.5)


def test_gate_passes_and_fails_every_check() -> None:
    cfg = br.Config(peaks=(10.0,), taus=(0.25,), neighbours=(8,), levels=(8,))
    label = b.DEFAULT_DETECTOR.label
    good = br.gate(_found(cfg, GOOD), cfg, ROBUST, label)
    assert br.passes(good)
    assert "R6 SNR vs W drift" not in good
    assert len(good) == 23
    bad = br.gate(_found(cfg, BAD), cfg, ROBUST, label)
    assert not any(c.passed for c in bad.values())
    assert not br.passes(bad)


def test_choose_prefers_a_plateau_then_the_first_pass_detector() -> None:
    cfg = br.Config(peaks=(6.0, 8.0, 10.0, 12.0), taus=(0.25,), neighbours=(8,))
    grid = cfg.grid()
    assert br.choose(cfg, dict.fromkeys(grid, False)) is None
    lone = {d: d.peak_db == 6.0 for d in grid}
    assert br.choose(cfg, lone) == grid[0]
    plateau = {d: d.peak_db != 12.0 for d in grid}
    assert br.choose(cfg, plateau) == grid[1]
    assert br.neighbours_passing(cfg, plateau, grid[1]) == 2
    tie = {d: d.peak_db >= 10.0 for d in grid}
    assert br.choose(cfg, tie) == grid[2]
    assert br.grid_index(br.Config(peaks=(1.0, 2.0, 3.0)), b.DEFAULT_DETECTOR)[0] == 1


def test_job_and_evaluate_on_a_real_case() -> None:
    cfg = br.Config(levels=(15,), workers=1)
    case = bs.robust_cases(4.5)[0]
    found = br.evaluate(cfg, [case], [b.DEFAULT_DETECTOR])
    names = {k[1] for k in found}
    assert names == {br.W_NAME, br.P_NAME, b.DEFAULT_DETECTOR.label}
    mine = found[case.name, b.DEFAULT_DETECTOR.label, 15]
    assert not math.isnan(mine.onset_s)
    assert math.isnan(found[case.name, br.W_NAME, 15].onset_s)
    only = br.job((case, 15, (b.Detector(8.0, 0.1, 4),), False))
    assert set(only) == {"8dB,0.1s,±4"}


def _all_found(cfg: br.Config, mine: br.Outcome, duration: float) -> br.Found:
    found: br.Found = {}
    for case in bs.all_cases(duration):
        for k in cfg.levels:
            found[case.name, br.W_NAME, k] = br.Outcome(_q(5.0), 2.0)
            found[case.name, br.P_NAME, k] = br.Outcome(_q(4.0, 3.0), 3.0)
            for d in cfg.grid():
                found[case.name, d.label, k] = mine
    return found


def test_report_with_and_without_an_operating_point(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = br.Config(peaks=(10.0, 12.0), taus=(0.25,), neighbours=(8,), levels=(8,), duration_s=4.2)
    good = _all_found(cfg, GOOD, 4.2)
    text = br.report(cfg, good, good)
    assert "Chosen: **10dB,0.25s,±8**" in text
    assert "**Proceed to D11.7.**" in text
    assert "hold-out set (seeds +100)" in text
    held = _all_found(cfg, BAD, 4.2)
    assert "**Not worth building.**" in br.report(cfg, good, held)
    bad = _all_found(cfg, BAD, 4.2)
    text = br.report(cfg, bad)
    assert "no operating point" in text
    assert "never" in text
    assert "**Not worth building.**" in text
    calls: list[int] = []

    def fake(_cfg: br.Config, _cases: list[bs.Case], dets: list[b.Detector]) -> br.Found:
        calls.append(len(dets))
        return good

    monkeypatch.setattr(br, "evaluate", fake)
    assert "Proceed" in br.report(cfg)
    assert calls == [2, 1]


def test_main_writes_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    def fake(cfg: br.Config) -> str:
        seen.append(cfg.workers)
        return "report\n"

    monkeypatch.setattr(br, "report", fake)
    out = tmp_path / "r.md"
    assert br.main(["--out", str(out), "--workers", "1"]) == 0
    assert out.read_text(encoding="utf-8") == "report\n"
    assert seen == [1]
