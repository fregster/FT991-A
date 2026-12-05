from dataclasses import replace
from pathlib import Path

import lab_quick
import numpy as np
import pytest

from ft991a_lab import dnr_cp_eval as cp
from ft991a_lab import dnr_eval, nlms, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import nlms_clamp as nc
from ft991a_lab import nlms_clamp_eval as ev

FS = ev.FS
WILD = ev.Model(nc.variant(None, base=nlms.NlmsVariant("wild", d.STOCK, 40.0)))
"""A step far beyond the NLMS bound: diverges at once."""


def _q(gain: float, kurt: float = 1.0) -> dnr_eval.Quality:
    return dnr_eval.Quality(gain, 0.0, 0.0, kurt, float("nan"))


def test_model_dispatch() -> None:
    assert type(ev.C1.make()) is nc.ClampNlmsDnr
    assert type(ev.PLAIN.make()) is nlms.NlmsDnr
    assert type(ev.STAGE_A.make()) is d.LmsDnr
    assert ev.C1.clip() == float(d.CLIP)
    assert ev.LEAK4_C1.name == "nlms-refined leak/4 C=1"


def _peak_hz(x: np.ndarray) -> float:
    spec = np.abs(np.fft.rfft(x))
    return float(np.fft.rfftfreq(len(x), 1.0 / FS)[int(np.argmax(spec))])


def test_data_signals() -> None:
    for x in (ev.rtty(1.0), ev.psk31(1.0), ev.ft8_like(1.0)):
        assert len(x) == FS
        assert signals.rms(x) == pytest.approx(1.0)
    peak = _peak_hz(ev.rtty(2.0))
    assert min(abs(peak - 2125.0), abs(peak - 2295.0)) < 20.0
    assert abs(_peak_hz(ev.psk31(2.0)) - 1000.0) < 40.0
    assert 1490.0 < _peak_hz(ev.ft8_like(2.0)) < 1560.0
    # a phase reversal passes through zero amplitude
    env = np.abs(ev.psk31(1.0))
    assert float(np.min(env)) < 0.01
    groups = ev.class_scenarios(1.0)
    assert tuple(groups) == ev.CLASSES
    assert [len(g) for g in groups.values()] == [4, 2, 3]
    assert groups["CW"][0].name.startswith("CW 700 Hz")
    assert groups["data"][0].name.startswith("RTTY")


def test_burst_matches_d56() -> None:
    scen = dnr_eval.scenarios(4.0)[0]
    for kind in ("impulsive", "carrier"):
        mine = ev.burst_pair(scen, 4.0, kind)
        theirs = cp.burst_signal(4.0, kind)
        assert np.array_equal(mine[0], theirs[0])
        assert np.array_equal(mine[1], theirs[1])
    ours = ev.recovery(ev.Model(d.STOCK), 1, scen, "carrier", 4.0)
    ref = cp.burst_outcome(cp.Model(d.STOCK), 1, "carrier", 4.0)
    assert ours.peak_gain_db == ref.peak_gain_db
    assert ours.recovery_s == ref.recovery_s > 0.0
    assert np.isnan(ours.peak_w)
    assert ours.hits == 0


def test_recovery_both_ways() -> None:
    scen = dnr_eval.scenarios(0.6)[0]
    window = (0.2, 0.3)
    quiet = ev.recovery(ev.C1, 1, scen, "impulsive", 0.6, window)
    assert quiet.hits == 0
    assert 0.0 < quiet.peak_w < 1.0
    clamped = ev.recovery(ev.Model(nc.variant(0.01)), 1, scen, "carrier", 0.6, window)
    assert clamped.hits > 0
    assert clamped.peak_w > 0.01


def test_job_helpers() -> None:
    with pytest.raises(TypeError, match="nlms-refined"):
        ev._census_job((ev.PLAIN, 1, dnr_eval.scenarios(0.3)[0], -30.0))  # noqa: SLF001
    x = signals.white_noise(0.3, seed=1)
    peak, hits, _ = ev._full_scale_job((ev.Model(nc.variant(0.01)), 1, x))  # noqa: SLF001
    assert hits > 0
    assert peak > 0.01
    peak, hits, _ = ev._full_scale_job((ev.STAGE_A, 1, x))  # noqa: SLF001
    assert np.isnan(peak)
    assert hits == 0


def test_same_quality() -> None:
    assert ev.same_quality(_q(1.0), _q(1.0))
    assert not ev.same_quality(_q(1.0), _q(1.5))


def test_competitive_rule() -> None:
    assert ev.competitive(_q(4.0, 1.1), _q(5.0, 1.0))
    assert not ev.competitive(_q(3.9, 1.0), _q(5.0, 1.0))
    assert not ev.competitive(_q(6.0, 1.2), _q(5.0, 1.0))


def _tiny(quick: float) -> ev.Config:
    return ev.Config(
        census_levels=(1,),
        census_dbfs=(-30.0,),
        census_s=quick,
        gate_candidates=(ev.C1,),
        gate_levels=(5,),
        gate_dbfs=(-30.0,),
        quality_s=quick,
        burst_models=(ev.PLAIN, ev.Model(nc.variant(0.01))),
        burst_references=(cp.Model(d.STAGE_A),),
        burst_levels=(1,),
        burst_s=quick,
        burst_window=(0.2, 0.3),
        class_models=(ev.PLAIN,),
        class_levels=(5,),
        class_dbfs=(-30.0,),
        headroom_models=(ev.C1,),
        headroom_levels=(1,),
        stability_s=0.3,
        bisect_steps=1,
        wiener_models=(ev.PLAIN,),
        wiener_levels=(1, 5),
        wav_models=(ev.PLAIN,),
        wav_levels=(5,),
        wav_s=quick,
        workers=1,
    )


# End-to-end report run with short signals (lab_quick).
@pytest.mark.timeout(600)
def test_main_writes_report_and_wavs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _tiny(lab_quick.settle(monkeypatch))
    out = tmp_path / "r.md"
    wav = tmp_path / "wav"
    assert ev.main(["--out", str(out), "--wav", str(wav), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.12 NLMS weight clamp and weaker leak: generated results")
    for n in range(1, 7):
        assert f"## {n}." in text
    assert "Largest natural |w| overall:" in text
    assert "For scale: references on the voice burst" in text
    names = sorted(p.name for p in wav.glob("*.wav"))
    assert len(names) == 7  # voice: input, model, Wiener; CW and burst: input, model
    assert all(" " not in n and "/" not in n for n in names)
    assert ev.main([], base=cfg) == 0


def test_sections_without_references_and_with_divergence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quick = lab_quick.settle(monkeypatch)
    cfg = replace(_tiny(quick), burst_references=(), census_model=WILD)
    lines, found = ev.burst_section(cfg)
    assert not any("For scale" in line for line in lines)
    assert len(found) == 2 * 3 * 2
    census = "\n".join(ev.census_section(cfg))
    assert "nan (9 div)" in census
