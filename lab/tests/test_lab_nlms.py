from dataclasses import replace
from pathlib import Path

import lab_quick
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


def test_tables_are_the_base_tables_without_the_wrapper() -> None:
    v = nlms.NlmsVariant("t", d.STOCK, -30.0)
    t = v.tables()
    assert v.scale() == np.float32(d.TAPS * 1e-3)
    assert t.step == d.STOCK_STEP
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
    gate_levels=(1,),
    gate_dbfs=(-30.0,),
    workers=1,
)


# End-to-end report run with short signals (lab_quick): about 15 s on a
# machine at load 20. Its gate section always runs three models on six scenarios, so it
# keeps 300 s: 60 s would leave only a 4x margin for a slower CI runner.
@pytest.mark.timeout(300)
def test_main_writes_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quick = lab_quick.settle(monkeypatch)
    out = tmp_path / "r.md"
    cfg = replace(TINY, quality_s=quick)
    assert ev.main(["--out", str(out), "--workers", "1"], base=cfg) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.1 NLMS DNR: generated results")
    for heading in ("## 1. Stability", "## 2. Full-scale", "## 3. Choice", "## 6. D11.1"):
        assert heading in text
    assert "| 1 |" in text


def _reference_block(  # noqa: PLR0913, PLR0917 - the specification's inputs
    line: np.ndarray,
    w0: np.ndarray,
    e0: np.float32,
    desired: np.ndarray,
    a: np.float32,
    b: np.float32,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The documented per-block specification, written out with scalar float32 operations."""
    one = np.float32(1.0)
    w = w0.copy()
    e = e0
    ys, es = [], []
    mux = [np.float32(d.MU * v) for v in line]
    steps = []
    for n in range(48):
        lanes = [np.float32(0.0)] * 4
        for i in range(d.TAPS):
            v = line[n + i]
            lanes[i % 4] = np.float32(lanes[i % 4] + np.float32(v * v))
        p = np.float32(np.float32(lanes[0] + lanes[1]) + np.float32(lanes[2] + lanes[3]))
        steps.append(np.float32(b * np.float32(one / np.float32(p + nlms.FLOOR))))
    for n in range(48):
        g1 = np.float32(e * steps[n])
        lanes = [np.float32(0.0)] * 4
        for i in range(d.TAPS):
            t = np.float32(w[i] + np.float32(g1 * mux[n + i]))
            w[i] = np.float32(a * t)
            lanes[i % 4] = np.float32(lanes[i % 4] + np.float32(w[i] * line[n + i]))
        y = np.float32(np.float32(lanes[0] + lanes[1]) + np.float32(lanes[2] + lanes[3]))
        y = min(max(y, -d.CLIP), d.CLIP)
        e = min(max(np.float32(desired[n] - y), -d.CLIP), d.CLIP)
        ys.append(y)
        es.append(e)
    return np.array(ys, dtype=np.float32), np.array(es, dtype=np.float32), w


def test_lms_block_equals_the_written_specification() -> None:
    rng = np.random.default_rng(7)
    m = nlms.NlmsDnr(nlms.NLMS_FTDX10)
    m.line[:] = _f32(0.05 * rng.standard_normal(d.LINE))
    m.weights[:] = _f32(0.01 * rng.standard_normal(d.TAPS))
    m.error_prev = np.float32(0.003)
    desired = _f32(0.05 * rng.standard_normal(48))
    a, b = d.FTDX10_LEAK[5], np.float32(0.7)
    k = nlms.NLMS_FTDX10.scale()
    want_y, want_e, want_w = _reference_block(
        m.line, m.weights, m.error_prev, desired, a, np.float32(b * k)
    )
    y, e = m._lms(desired, a, b)  # noqa: SLF001 - the specification under test
    assert np.array_equal(y, want_y)
    assert np.array_equal(e, want_e)
    assert np.array_equal(m.weights, want_w)


def test_gate_rule() -> None:
    def q(gain: float, kurt: float) -> dnr_eval.Quality:
        return dnr_eval.Quality(gain, 0.0, 0.0, kurt, float("nan"))

    assert ev.gate_ok(q(3.0, 2.0), q(3.9, 1.9))
    assert not ev.gate_ok(q(2.8, 2.0), q(3.9, 2.0))
    assert not ev.gate_ok(q(5.0, 2.3), q(3.0, 2.0))
    assert ev.exempt("carrier 1 kHz + white 0 dB", 2)
    assert not ev.exempt("carrier 1 kHz + white 0 dB", 5)
    assert not ev.exempt("voice + white 5 dB", 1)
    assert ev.verdict("carrier 1 kHz + white 0 dB", 1, q(0.0, 9.0), q(9.0, 1.0)) == "exempt"
    assert ev.verdict("voice + white 5 dB", 1, q(0.0, 9.0), q(9.0, 1.0)) == "FAIL"
    assert ev.verdict("voice + white 5 dB", 1, q(9.0, 1.0), q(9.0, 1.0)) == "ok"
    assert ev.verdict("voice + white 5 dB", 1, q(4.0, 3.0), q(-35.0, 1.0)) == "n/a"


# ---------------------------------------------------------------- D11.1b
REFINED = nlms.NlmsVariant(
    "refined",
    d.FTDX10_TABLES_UNSCALED,
    -34.0,
    references=tuple(-40.0 + level for level in range(1, 16)),
    smoothing_s=0.25,
    cap=8,
)


def test_lane_sum_starts_each_lane_from_plus_zero() -> None:
    total = nlms.lane_sum(_f32(np.full(8, -0.0)))
    assert total == 0.0
    assert not np.signbit(total)


def test_refined_fields_are_checked() -> None:
    with pytest.raises(ValueError, match="15 entries"):
        nlms.NlmsVariant("bad", d.STOCK, -30.0, references=(-30.0,))
    with pytest.raises(ValueError, match="power of two"):
        nlms.NlmsVariant("bad", d.STOCK, -30.0, cap=6)
    with pytest.raises(ValueError, match="power of two"):
        nlms.NlmsVariant("bad", d.STOCK, -30.0, cap=0)


def test_per_level_reference_and_bounds() -> None:
    assert REFINED.reference_for(0) == -34.0
    assert REFINED.reference_for(1) == -39.0
    assert REFINED.reference_for(15) == -25.0
    assert REFINED.scale(15) == np.float32(d.TAPS * 10.0 ** (-25.0 / 10.0))
    assert nlms.NLMS_FTDX10.reference_for(7) == -34.0
    assert REFINED.worst_step() == REFINED.max_step() * 8
    assert REFINED.max_step() == max(REFINED.step_at(level) for level in range(1, 16))
    assert nlms.NLMS_FTDX10.worst_step() == nlms.NLMS_FTDX10.max_step()
    assert nlms.NLMS_FTDX10.smoothing() == (np.float32(0.0), np.float32(1.0))
    a, b = REFINED.smoothing()
    assert a == np.float32(np.exp(-1.0 / 3000.0))
    assert b == np.float32(1.0 - a)
    assert REFINED.cap_inverse() == np.float32(0.125)


def test_refined_reciprocals_follow_the_written_order() -> None:
    rng = np.random.default_rng(3)
    m = nlms.NlmsDnr(REFINED)
    m.line[:] = _f32(0.05 * rng.standard_normal(d.LINE))
    m.power = np.float32(0.4)
    a, b = REFINED.smoothing()
    ps = np.float32(0.4)
    want = []
    for n in range(48):
        p = nlms.energy(m.line[n : n + d.TAPS])
        ps = np.float32(np.float32(a * ps) + np.float32(b * p))
        pe = max(ps, np.float32(p * np.float32(0.125)))
        want.append(np.float32(np.float32(1.0) / np.float32(pe + nlms.FLOOR)))
    assert np.array_equal(m.reciprocals(), np.array(want, dtype=np.float32))
    assert m.power == ps


def test_refined_power_cap_after_a_jump() -> None:
    """From ps = 0 the cap gives at most C times the plain NLMS step."""
    m = nlms.NlmsDnr(REFINED)
    m.line[:] = 1.0
    p = np.float32(d.TAPS)
    assert m.reciprocals()[0] == np.float32(1.0) / np.float32(np.float32(p / 8) + nlms.FLOOR)


def test_refined_state_follows_level_and_reset() -> None:
    x = dnr_eval.at_dbfs(signals.white_noise(0.2, seed=8), -30.0)
    m = nlms.NlmsDnr(REFINED)
    m.process(x, 12)
    assert m.scale == REFINED.scale(12)
    assert m.power > 0.0
    m.process(x, 0)
    m.process_block(_f32(x[:48]), 3)  # OFF -> ON: full reset after the block
    assert m.power == 0.0
    assert m.scale == REFINED.scale(3)
    m.process_block(_f32(x[:48]), 0x1F)
    assert m.scale == REFINED.scale(15)


def test_refined_variant_keeps_the_worst_case_bound() -> None:
    v = nlms.NLMS_REFINED
    assert v.worst_step() <= nlms.WORST_STEP
    assert v.cap == 4
    assert v.smoothing_s == 0.5
    assert len(v.references) == nlms.MAX_LEVEL
    assert ev.GATE_CANDIDATE.variant is v
    assert ev.GATE_PREVIOUS.variant is nlms.NLMS_FTDX10
