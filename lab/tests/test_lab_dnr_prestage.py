import numpy as np
import pytest

from ft991a_lab import dnr_eval, signals
from ft991a_lab import dnr_lms as d
from ft991a_lab import dnr_prestage as p

F = p.Topology.FEED
C = p.Topology.CASCADE


def _noisy_tone(seconds: float = 0.5) -> np.ndarray:
    x = signals.tone(seconds, 1000.0) + 0.3 * signals.white_noise(seconds, seed=9)
    return dnr_eval.at_dbfs(x, -30.0)


def test_floor_and_bad_parameters() -> None:
    assert p.PreStage(taps=10).floor() == np.float32(10 * 1e-7)
    with pytest.raises(ValueError, match="must be >= 1"):
        p.ShortAle(p.PreStage(delay=0))


def test_ale_learns_a_tone_and_the_clamp_bounds_it() -> None:
    x = signals.tone(0.2, 1000.0).astype(np.float32)
    ale = p.ShortAle(p.PreStage(taps=16, step=0.2, clamp=None))
    _, es = ale.process(x)
    assert np.mean(es[-200:] ** 2) < 0.01 * np.mean(x**2)
    tight = p.ShortAle(p.PreStage(taps=16, step=0.2, clamp=0.01))
    tight.process(x)
    assert float(np.max(np.abs(tight.weights))) <= np.float32(0.01)
    tight.reset()
    assert not np.any(tight.weights)
    assert not np.any(tight.history)


def test_one_tap_predicts_from_the_previous_sample() -> None:
    ale = p.ShortAle(p.PreStage(taps=1, delay=1))
    ys, es = ale.process(np.ones(48, dtype=np.float32))
    assert len(ale.history) == 1
    assert ale.history[0] == 1.0
    assert ys[0] == 0.0
    assert 0.0 < ys[-1] < 1.0
    assert np.allclose(ys + es, 1.0)


def test_entry_cascade_with_a_frozen_stage_is_the_stock_dnr() -> None:
    x = _noisy_tone()
    v = p.PrestageVariant("x", d.STOCK, p.PreStage(step=0.0), C)
    m = p.make(v)
    assert isinstance(m, p.EntryPrestageDnr)
    assert np.array_equal(m.process(x, 5), d.LmsDnr(d.STOCK).process(x, 5))
    assert m.weights is m.dnr.weights


def test_entry_cascade_adds_the_prediction_back_after_the_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v = p.PrestageVariant("x", d.STOCK, p.PreStage(), C, addback_delay=5)
    m = p.make(v)
    assert isinstance(m, p.EntryPrestageDnr)
    monkeypatch.setattr(m.ale, "process", lambda b: (b, np.zeros_like(b)))
    x = np.arange(1.0, 97.0, dtype=np.float32)
    out = m.process(x, 5)
    assert np.array_equal(out[5:], x[:-5])
    assert not np.any(out[:5])


def test_entry_bypass_clears_the_stage() -> None:
    x = _noisy_tone()
    m = p.make(p.PrestageVariant("x", d.STOCK, p.PreStage(), F))
    assert isinstance(m, p.EntryPrestageDnr)
    m.process(x, 5)
    assert np.any(m.ale.weights)
    out = m.process(x[:96], 0)
    assert np.array_equal(out, x[:96].astype(np.float32))
    assert not np.any(m.ale.weights)


def test_feed_changes_the_output_and_adds_no_latency() -> None:
    x = _noisy_tone(1.0)
    stock = d.LmsDnr(d.STOCK).process(x, 5)
    for placement in p.Placement:
        v = p.PrestageVariant("x", d.STOCK, p.PreStage(), F, placement)
        out = p.make(v).process(x, 5)
        assert out.shape == stock.shape
        assert not np.array_equal(out, stock)


def test_inside_cascade_and_reset() -> None:
    x = _noisy_tone()
    v = p.PrestageVariant("x", d.STOCK, p.PreStage(), C, p.Placement.INSIDE)
    m = p.make(v)
    assert isinstance(m, p.PrestageDnr)
    out = m.process(x, 5)
    assert np.all(np.isfinite(out))
    assert np.any(m.tone_ring)
    m.process(x[:48], 0)
    m.process(x[:48], 5)  # OFF -> ON resets after this block's LMS
    assert not np.any(m.ale.weights)
    assert not np.any(m.tone_ring)
    assert m.tone_index == 0
