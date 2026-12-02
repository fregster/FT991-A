from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import dnr_eval, nlms, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import nlms_eval as ev


def _f32(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=np.float32)


def test_energy_follows_the_lane_order() -> None:
    rng = np.random.default_rng(1)
    x = _f32(rng.standard_normal(d.TAPS))
    lanes = [np.float32(0.0)] * 4
    for i, v in enumerate(x):
        lanes[i % 4] = np.float32(lanes[i % 4] + np.float32(v * v))
    want = np.float32(np.float32(lanes[0] + lanes[1]) + np.float32(lanes[2] + lanes[3]))
    assert nlms.energy(x) == want
    assert nlms.energy(_f32(np.zeros(8))) == 0.0


def test_tables_scale_the_step_only() -> None:
    v = nlms.NlmsVariant("t", d.STOCK, -30.0)
    t = v.tables()
    scale = np.float32(d.TAPS * 1e-3)
    assert t.step[5] == np.float32(d.STOCK_STEP[5] * scale)
    assert t.leak == d.STOCK_LEAK
    assert t.name == "t"
    assert not t.wrapper_scaling
    staged = nlms.NlmsVariant("s", d.STAGE_A, -30.0).tables()
    assert not staged.wrapper_scaling
    assert staged.kick_samples == d.STAGE_A.kick_samples


def test_shipped_variants_keep_the_step_bound() -> None:
    for v in nlms.NLMS_VARIANTS:
        assert 0.0 < v.max_step() < nlms.MAX_STEP
    assert nlms.NlmsVariant("big", d.STOCK, -15.0).max_step() > nlms.MAX_STEP


def test_reciprocals_use_the_floor() -> None:
    m = nlms.NlmsDnr(nlms.NLMS_STOCK)
    r = m.reciprocals()
    assert np.all(r == np.float32(1.0) / nlms.FLOOR)
    m.line[:] = 1.0
    assert m.reciprocals()[0] == np.float32(1.0) / np.float32(np.float32(d.TAPS) + nlms.FLOOR)


def test_scale_equivariance() -> None:
    """Input x4 with the floor x16 gives exactly x4 output: the step is level-independent."""
    v = nlms.NlmsVariant("quiet", d.STOCK, -24.0)
    v16 = nlms.NlmsVariant("loud", d.STOCK, -24.0, floor=np.float32(16.0 * nlms.FLOOR))
    x = dnr_eval.at_dbfs(signals.white_noise(0.5, seed=5), -30.0)
    base = nlms.NlmsDnr(v).process(x, 5)
    loud = nlms.NlmsDnr(v16).process(4.0 * x, 5)
    assert np.array_equal(loud, np.float32(4.0) * base)
    stock_base = d.LmsDnr(d.STOCK).process(x, 5)
    stock_loud = d.LmsDnr(d.STOCK).process(4.0 * x, 5)
    assert not np.array_equal(stock_loud, np.float32(4.0) * stock_base)


def test_off_is_bypass_and_trace_records() -> None:
    x = dnr_eval.at_dbfs(signals.white_noise(0.2, seed=6), -30.0)
    m = nlms.NlmsDnr(nlms.NLMS_FTDX10, trace=True)
    assert np.array_equal(m.process(x, 0), _f32(x[: len(m.process(x, 0))]))
    m.process(x, 3)
    assert m.trace is not None
    assert len(m.trace.beta) > 0


def test_stable_at_full_scale_where_stock_is_not() -> None:
    sine = dnr_eval.full_scale_signals(2.0)["sine 1 kHz"]
    assert not ev.diverges(ev.Model(nlms.NLMS_STOCK), 1, sine).diverged
    assert ev.diverges(ev.Model(d.STOCK), 1, sine).diverged


def test_model_wrapper() -> None:
    stock, nl = ev.Model(d.STAGE_A), ev.Model(nlms.NLMS_STOCK)
    assert stock.name == "stage-a"
    assert isinstance(nl.make(), nlms.NlmsDnr)
    assert type(stock.make()) is d.LmsDnr
    assert stock.clip() == d.clip_level(d.STAGE_A)
    assert nl.clip() == float(d.CLIP)


def test_headroom_endpoints_and_bisection() -> None:
    sine = dnr_eval.stability_signals(1.0)["sine 1 kHz"]
    lo, hi = dnr_eval.STABILITY_RANGE_DBFS
    assert lo < ev.headroom_dbfs(ev.Model(d.STOCK), 1, sine, steps=2) < hi
    assert ev.headroom_dbfs(ev.Model(nlms.NLMS_STOCK), 1, sine, steps=2) == hi
    wild = d.Variant("wild", d.STOCK_LEAK, tuple(np.float32(1e6) for _ in range(17)))
    assert ev.headroom_dbfs(ev.Model(wild), 1, sine, steps=2) == lo


TINY = ev.Config(
    models=(ev.Model(d.STOCK), ev.Model(nlms.NLMS_STOCK)),
    levels=(1,),
    stability_s=0.5,
    quality_s=4.5,
    bisect_steps=1,
    quality_levels=(1,),
    sweep_levels=(1,),
    sweep_dbfs=(-30.0,),
    references=(-24.0,),
    workers=1,
)


@pytest.mark.timeout(300)
def test_main_writes_the_report(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert ev.main(["--out", str(out), "--workers", "1"], base=TINY) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.1 NLMS DNR: generated results")
    for heading in ("## 1. Stability", "## 2. Full-scale", "## 3. Choice", "## 4. Quality"):
        assert heading in text
    assert "| 1 |" in text
