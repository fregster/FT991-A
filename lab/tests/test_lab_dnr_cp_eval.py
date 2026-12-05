from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import dnr_clamp as c
from ft991a_lab import dnr_cp_eval as ev
from ft991a_lab import dnr_eval, nlms, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import dnr_prestage as p

WILD = d.Variant("wild", d.STOCK_LEAK, tuple(np.float32(1e6) for _ in range(17)))


def test_model_dispatch() -> None:
    cl = ev.clamped(d.STAGE_A, 0.5, per_block=True)
    assert cl.name == "stage-a C=0.5/blk"
    assert isinstance(cl.make(), c.ClampedDnr)
    assert cl.clip() == d.clip_level(d.STAGE_A)
    assert ev.clamped(d.STOCK, None).name == "stock C=none"
    pre = ev.prestage(d.STOCK, p.Topology.FEED, 16, 0.1, 0.999)
    assert isinstance(pre.make(), p.EntryPrestageDnr)
    assert pre.clip() == float(d.CLIP)
    inside = ev.prestage(d.STOCK, p.Topology.CASCADE, 16, 0.1, 0.999, p.Placement.INSIDE)
    assert inside.name.endswith("(inside)")
    assert isinstance(inside.make(), p.PrestageDnr)
    nl = ev.Model(nlms.NLMS_FTDX10)
    assert isinstance(nl.make(), nlms.NlmsDnr)
    assert nl.clip() == float(d.CLIP)
    st = ev.Model(d.STAGE_A)
    assert type(st.make()) is d.LmsDnr
    assert st.clip() == d.clip_level(d.STAGE_A)
    agg = ev.aggressive(None)
    assert agg.name == "ftdx10-unscaled x2 step C=none"
    assert ev.aggressive(0.5, per_block=True).name.endswith("C=0.5/blk")
    assert isinstance(agg.variant, c.ClampVariant)
    assert agg.variant.tables().step[3] == np.float32(2.0 * d.FTDX10_STEP[3])


def test_signals() -> None:
    x, onset, jump = ev.tuning_signal(3.0, -30.0)
    assert signals.rms(x) == pytest.approx(10 ** (-30 / 20))
    assert (onset, jump) == (1.0, 2.0)
    amp = ev.tone_amplitude(signals.tone(0.1, 1000.0, amplitude=0.5), 1000.0)
    assert np.allclose(amp, 0.5)
    stress = ev.stress_signals(1.0)
    assert len(stress) == 6
    assert all(signals.rms(s) == pytest.approx(1.0, rel=0.05) for s in stress.values())
    step = ev.step_signal(1.0)
    assert signals.rms(step[:6000]) < 0.1 * signals.rms(step[6000:])
    assert float(np.max(np.abs(ev.overload_signal(0.1)))) < 1.5
    for kind in ("impulsive", "carrier"):
        burst, base = ev.burst_signal(4.0, kind)
        assert np.array_equal(burst[:36000], base[:36000])
        assert signals.rms(burst[36000:42000]) > 10 * signals.rms(base[36000:42000])
    scen = ev.tonal_interference(1.0)
    clean, noise, noisy = scen.mix()
    assert np.allclose(clean + noise, noisy)


def test_rise_time() -> None:
    ramp = np.array([0.0, 0.5, 0.95, 1.0, 1.0, 1.0, 1.0])
    assert ev.rise_time_s(ramp, 0, 7, block=120) == 2 * 120 / 12000
    never = np.array([1.0, 0.0, 1.0, 0.0, 1.0, 0.0])
    assert ev.rise_time_s(never, 0, 6, block=120) == 6 * 120 / 12000


def test_burst_recovery_both_ways() -> None:
    bypass = ev.burst_outcome(ev.Model(d.STOCK), 0, "carrier", 4.0)
    assert bypass.recovery_s == 0.0
    assert bypass.peak_gain_db == pytest.approx(0.0, abs=0.1)
    hit = ev.burst_outcome(ev.Model(d.STOCK), 1, "impulsive", 4.0)
    assert hit.recovery_s > 0.0


def test_headroom_endpoints() -> None:
    sine = ev.stress_signals(1.0)["sine 1 kHz"]
    lo, hi = dnr_eval.STABILITY_RANGE_DBFS
    assert ev.headroom_dbfs(ev.Model(WILD), 1, sine, 1) == lo
    assert ev.headroom_dbfs(ev.Model(nlms.NLMS_STOCK), 1, sine, 1) == hi
    assert lo < ev.headroom_dbfs(ev.Model(d.STOCK), 1, sine, 2) < hi


def test_tuning_and_latency() -> None:
    t = ev.tuning_outcome(ev.Model(d.STOCK), 5, -30.0, 4.5)
    assert 0.0 <= t.onset_s < 0.5
    assert 0.0 <= t.jump_s < 0.5
    assert 30 <= t.delay <= 40


TINY = replace(
    ev.FULL,
    census_models=(ev.Model(d.STOCK), ev.Model(WILD)),
    census_levels=(1,),
    census_dbfs=(-30.0, -20.0, 10.0),
    census_s=0.5,
    stress_models=(ev.clamped(d.STOCK, 1.0),),
    stress_levels=(1,),
    stability_s=0.3,
    bisect_steps=1,
    burst_models=(ev.clamped(d.STOCK, None),),
    burst_levels=(1,),
    burst_s=4.0,
    cost_models=(ev.clamped(d.STOCK, None),),
    cost_dbfs=(-30.0,),
    quality_levels=(1,),
    quality_s=4.2,
    quality_scenarios=2,
    picked_scenarios=(0,),
    leak_bases=(d.STOCK,),
    leak_settings=((2.0, 1.0, 1.0),),
    leak_stability_levels=(1,),
    sweep_taps=(4,),
    sweep_steps=(0.05,),
    sweep_leaks=(0.999,),
    sweep_levels=(1,),
    comparison=(ev.Model(d.STOCK),),
    tuning_dbfs=(-30.0,),
    tuning_s=4.5,
    wav_models=(ev.Model(d.STOCK),),
    wav_levels=(1,),
    wav_s=4.0,
    workers=1,
)


@pytest.mark.timeout(600)
def test_main_writes_report_and_wavs(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    wav = tmp_path / "wav"
    assert ev.main(["--out", str(out), "--wav", str(wav), "--workers", "1"], base=TINY) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D5.6 DNR weight clamp and pre-stage: generated results")
    for n in range(1, 9):
        assert f"## {n}." in text
    assert "all div" in text
    assert len(list(wav.glob("*.wav"))) == 6
    assert ev.main([], base=TINY) == 0
