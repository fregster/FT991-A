from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import apf as m
from ft991a_lab import apf_eval as e
from ft991a_lab import signals


@pytest.mark.parametrize("f", [400.0, 700.0, 1000.0, 2500.0])
def test_stock_peaks_at_the_set_frequency_with_plus_6_db(f: float) -> None:
    for design in ("stock", "stock, textbook b2"):
        r = e.centred(design, f)
        assert float(e.FREQS[int(np.argmax(r))]) == pytest.approx(f, abs=0.5)
    six = 20.0 * np.log10(float(m.OUT_GAIN))
    textbook = float(m.response_db("stock, textbook b2", f, np.array([f]))[0])
    assert textbook == pytest.approx(six, abs=1e-4)  # tan pre-warp: exactly unity x 2 at f
    as_read = float(m.response_db("stock", f, np.array([f]))[0])
    assert 0.0 < as_read - six < 0.25


def test_stock_width_is_about_f_over_30_and_b2_reading_barely_matters() -> None:
    for f in (400.0, 1000.0):
        assert e.width_hz("stock", f, 3.0) == pytest.approx(m.stock_width_hz(f), rel=0.07)
    as_read = m.stock_coeffs(700.0)
    textbook = m.stock_coeffs(700.0, textbook=True)
    assert as_read[:2] == textbook[:2]
    assert as_read[2] != textbook[2]
    assert as_read[3:] == textbook[3:]
    diff = m.response_db("stock", 700.0, e.FREQS) - m.response_db(
        "stock, textbook b2", 700.0, e.FREQS
    )
    band = (e.FREQS >= 300.0) & (e.FREQS <= 3000.0)
    assert float(np.max(np.abs(diff[band]))) < 0.1
    assert float(np.max(np.abs(diff))) > 1.0  # only far down the low skirt


@pytest.mark.parametrize(("f", "width"), [(400.0, 13.0), (700.0, 50.0), (1500.0, 120.0)])
def test_cascade_alpha_gives_the_requested_width(f: float, width: float) -> None:
    b0, b1, b2, _, _ = m.cascade_coeffs(f, width)
    assert b1 == 0.0
    assert b2 == -b0
    measured = e.width_hz("3x band-pass, 50 Hz", f, 3.0) if width == 50.0 else None
    alpha = m.cascade_alpha(f, width)
    assert alpha > 0.0
    if measured is not None:
        assert measured == pytest.approx(width, abs=0.5)
    assert m.response_db("3x band-pass, f/30", f, np.array([f]))[0] == pytest.approx(0.0, abs=1e-6)


def test_cascade_is_steeper_than_stock_at_the_same_width() -> None:
    assert e.width_hz("3x band-pass, f/30", 700.0, 3.0) == pytest.approx(
        e.width_hz("stock", 700.0, 3.0), abs=1.0
    )
    assert (
        e.rejection_db("3x band-pass, f/30", 700.0, 100.0)
        < e.rejection_db("stock", 700.0, 100.0) - 15.0
    )
    assert e.noise_bandwidth_hz("3x band-pass, f/30", 700.0) < e.noise_bandwidth_hz("stock", 700.0)


def test_stage_off_on_and_filtering_matches_the_response() -> None:
    stage = m.Apf()
    x = signals.tone(0.5, 700.0, 0.1)
    assert np.array_equal(stage.process(x), x.astype(np.float32))  # off at start
    stage.set(700.0)
    y = stage.process(x)
    assert float(np.max(np.abs(y[4000:]))) == pytest.approx(0.1 * float(m.OUT_GAIN), rel=1e-2)
    stage.state[:] = 5.0
    stage.set(800.0)  # every redesign clears the state
    assert np.all(stage.state == 0.0)
    stage.set(0.0)
    assert stage.coeffs is None
    cascade = m.Apf("3x band-pass, 50 Hz")
    cascade.set(700.0)
    assert cascade.state.shape == (3, 2)
    z = cascade.process(x)
    assert float(np.max(np.abs(z[4000:]))) == pytest.approx(0.1, rel=2e-3)


def test_keying_measures() -> None:
    peak_db, gap_db, ring_ms = e.keying("3x band-pass, 50 Hz", 700.0, 20.0)
    assert -0.5 < peak_db < 0.1
    assert gap_db < -30.0
    assert 10.0 < ring_ms < 60.0
    slow = e.keying("stock", 700.0, 20.0)
    fast = e.keying("stock", 700.0, 40.0)
    assert fast[1] > slow[1]  # gaps fill in more at speed


def test_envelope_is_a_trailing_peak() -> None:
    y = np.zeros(100)
    y[10] = -2.0
    env = e.envelope(y)
    assert env[9] == 0.0
    assert env[10] == 2.0
    assert env[10 + e.ENVELOPE_WINDOW - 1] == 2.0
    assert env[10 + e.ENVELOPE_WINDOW] == 0.0


def test_report_and_main(tmp_path: Path) -> None:
    out = tmp_path / "r.md"
    assert e.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "## Selectivity" in text
    assert "## CW keying at 700 Hz" in text
    assert len(e.selectivity_rows()) == len(m.DESIGNS) * len(e.CENTRES)
    assert len(e.keying_rows()) == len(m.DESIGNS) * 3
