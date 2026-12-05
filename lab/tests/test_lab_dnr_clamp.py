import numpy as np
import pytest

from ft991a_lab import dnr_clamp as c
from ft991a_lab import dnr_eval, signals
from ft991a_lab import dnr_lms as d


def _noise(seconds: float = 0.3, dbfs: float = -30.0) -> np.ndarray:
    return dnr_eval.at_dbfs(signals.white_noise(seconds, seed=3), dbfs)


def test_weaker_divides_the_shrinkage() -> None:
    assert c.weaker(np.float32(0.999), 10.0) == np.float32(0.9999)
    assert c.weaker(np.float32(0.9998), 1.0) == np.float32(0.9998)


def test_tables_transform_leak_and_step() -> None:
    v = c.ClampVariant("t", d.STOCK, 1.0, leak_scale=2.0, step_scale=0.5)
    t = v.tables()
    assert t.name == "t"
    assert t.leak[5] == c.weaker(d.STOCK_LEAK[5], 2.0)
    assert t.step[5] == np.float32(d.STOCK_STEP[5] * 0.5)
    assert t.kick_samples == d.STOCK.kick_samples


@pytest.mark.parametrize("per_block", [False, True])
def test_no_clamp_or_a_loose_clamp_is_the_stock_model(*, per_block: bool) -> None:
    x = _noise()
    stock = d.LmsDnr(d.STOCK).process(x, 5)
    for clamp in (None, 10.0):
        m = c.ClampedDnr(c.ClampVariant("x", d.STOCK, clamp, per_block=per_block))
        assert np.array_equal(m.process(x, 5), stock)
        assert m.clamp_hits == 0


@pytest.mark.parametrize("per_block", [False, True])
def test_a_tight_clamp_bounds_every_weight(*, per_block: bool) -> None:
    m = c.ClampedDnr(c.ClampVariant("x", d.STOCK, 0.01, per_block=per_block), trace=True)
    m.process(_noise(0.5, -20.0), 1)
    assert m.clamp_hits > 0
    assert m.trace is not None
    assert max(m.trace.max_abs_weight) <= np.float32(0.01)


def test_per_update_clamp_matches_a_written_loop() -> None:
    rng = np.random.default_rng(4)
    m = c.ClampedDnr(c.ClampVariant("x", d.STOCK, 0.02))
    m.line[:] = (0.3 * rng.standard_normal(d.LINE)).astype(np.float32)
    m.weights[:] = (0.01 * rng.standard_normal(d.TAPS)).astype(np.float32)
    m.error_prev = np.float32(0.05)
    desired = (0.3 * rng.standard_normal(48)).astype(np.float32)
    a, b = d.STOCK_LEAK[1], d.STOCK_STEP[1]
    w, e = m.weights.copy(), m.error_prev
    want = []
    for n in range(48):
        x = m.line[n : n + d.TAPS]
        w = np.clip(a * (w + np.float32(b * e) * (d.MU * x)), -0.02, 0.02).astype(np.float32)
        y = np.clip(np.cumsum(w * x, dtype=np.float32)[-1], -d.CLIP, d.CLIP)
        e = np.clip(np.float32(desired[n] - y), -d.CLIP, d.CLIP)
        want.append(y)
    y_out, _ = m._lms(desired, a, b)  # noqa: SLF001 - the specification under test
    assert np.array_equal(y_out, np.array(want, dtype=np.float32))
    assert np.array_equal(m.weights, w)
