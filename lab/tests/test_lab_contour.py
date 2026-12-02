from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import contour as m
from ft991a_lab import contour_eval as e
from ft991a_lab import signals


@pytest.mark.parametrize("design", list(m.DESIGNS))
@pytest.mark.parametrize(("f", "db", "w"), [(1000.0, 10, 1), (700.0, -15, 3), (2500.0, 6, 0)])
def test_centre_gain_is_exactly_the_setting(design: str, f: float, db: int, w: int) -> None:
    fp, gp = e.peak(design, f, db, w)
    assert gp == pytest.approx(db, abs=0.02)
    assert fp == pytest.approx(f, abs=1.0)


def test_stock_clamps_the_level_and_maps_width_zero() -> None:
    assert m.stock_coeffs(1000.0, 60, 1) == m.stock_coeffs(1000.0, 40, 1)
    assert m.stock_coeffs(1000.0, -60, 1) == m.stock_coeffs(1000.0, -40, 1)
    assert m.stock_width(0) == 0.5
    assert m.stock_width(7) == 7.0


def test_stock_zero_db_is_an_identity_and_a2_is_r() -> None:
    b0, b1, b2, a1, a2 = m.stock_coeffs(1000.0, 0, 3)
    assert (b0, b1, b2) == pytest.approx((1.0, a1, a2), abs=1e-6)  # numerator = denominator
    assert np.allclose(m.response_db((b0, b1, b2, a1, a2), e.FREQS), 0.0, atol=1e-4)


def test_stock_boost_and_cut_are_symmetric_and_widen_with_level() -> None:
    assert e.half_gain_bandwidth_hz("stock", 1000.0, 10, 1) == pytest.approx(
        e.half_gain_bandwidth_hz("stock", 1000.0, -10, 1)
    )
    assert e.half_gain_bandwidth_hz("stock", 1000.0, 20, 1) > 1.5 * e.half_gain_bandwidth_hz(
        "stock", 1000.0, 10, 1
    )
    rbj = [e.half_gain_bandwidth_hz("ftx-1 style", 1000.0, db, 1) for db in (-20, 10, 20)]
    assert max(rbj) - min(rbj) < 2.0


def test_stage_off_on_and_filtering_matches_the_response() -> None:
    stage = m.Contour()
    x = signals.tone(0.5, 1000.0, 0.1)
    assert np.array_equal(stage.process(x), x.astype(np.float32))  # off at start
    stage.set(1000.0, 10, 1)
    y = stage.process(x)
    assert float(np.max(np.abs(y[3000:]))) == pytest.approx(0.1 * 10**0.5, rel=1e-3)
    stage.state[:] = 5.0
    stage.set(0.0, 10, 1)
    assert stage.coeffs is None
    stage.set(1000.0, 10, 1)  # switching on clears the state
    assert np.all(stage.state == 0.0)
    stage.state[:] = 1.0
    stage.set(1200.0, 10, 1)  # a change while on keeps it
    assert np.all(stage.state == 1.0)


def test_report_and_main(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert e.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Half-gain bandwidth" in text
    assert len(e.bandwidth_rows()) == len(e.WIDTHS) * len(e.LEVELS_DB)
    assert abs(e.change_transient_db("stock")) < 3.0
