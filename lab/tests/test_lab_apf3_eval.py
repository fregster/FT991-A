from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import apf as ws5
from ft991a_lab import apf3_eval as e
from ft991a_lab import apf_eval as ws5e

WS5_50 = "3x band-pass, 50 Hz"


def test_design_names() -> None:
    stock = e.Design("stock M", 700.0)
    assert stock.apf_type == 2
    assert e.label(stock) == "stock MEDIUM"
    matched = e.Design("3x =N", 700.0)
    assert matched.apf_type == 0
    assert matched.width == pytest.approx(e.stock_width_hz(1, 700.0))
    assert e.label(e.Design("3x 50 Hz", 700.0)) == "3x band-pass, 50.0 Hz"
    assert len(e.names()) == 7


def test_metrics_reproduce_ws5_for_its_50_hz_cascade() -> None:
    d = e.Design("3x 50 Hz", 700.0)
    assert np.allclose(d.response_db(e.FREQS), ws5.response_db(WS5_50, 700.0, e.FREQS))
    r = d.response_db(e.INBAND)
    for down in (3.0, 20.0, 40.0):
        assert e.lobe_width_hz(r, down) == pytest.approx(ws5e.width_hz(WS5_50, 700.0, down))
    for off in (10.0, 100.0, 300.0):
        assert e.rejection_db(d, off) == pytest.approx(ws5e.rejection_db(WS5_50, 700.0, off))
    assert e.noise_bandwidth_hz(d) == pytest.approx(ws5e.noise_bandwidth_hz(WS5_50, 700.0))
    ours = e.keying(d, 40.0, align=False)
    theirs = ws5e.keying(WS5_50, 700.0, 40.0)
    assert ours == pytest.approx(theirs, abs=0.1)


def test_lobe_width_at_the_grid_ends() -> None:
    flat = np.zeros(len(e.INBAND))
    assert e.lobe_width_hz(flat, 3.0) == pytest.approx(float(e.INBAND[-1] - e.INBAND[0]))
    falling = -np.arange(len(e.INBAND), dtype=np.float64)
    assert e.lobe_width_hz(falling, 3.0) == pytest.approx(float(e.INBAND[3] - e.INBAND[0]))


def test_stock_against_matched_cascade() -> None:
    stock = e.Design("stock N", 700.0)
    cascade = e.Design("3x =N", 700.0)
    assert e.lobe_width_hz(cascade.response_db(e.INBAND), 3.0) == pytest.approx(
        e.lobe_width_hz(stock.response_db(e.INBAND), 3.0), abs=1.0
    )
    assert e.rejection_db(stock, 100.0) < e.rejection_db(cascade, 100.0) - 25.0
    assert stock.delay_ms() > 4.0 * cascade.delay_ms()
    # the image just below Nyquist doubles the full-band noise bandwidth
    assert e.noise_bandwidth_hz(stock) == pytest.approx(
        2.0 * e.noise_bandwidth_hz(stock, e.IN_BAND_HZ), rel=0.01
    )


def test_stock_keying_is_clean_but_late() -> None:
    peak, gap, ring = e.keying(e.Design("stock W", 700.0), 40.0)
    assert peak == pytest.approx(0.0, abs=0.2)
    assert gap == e.GAP_FLOOR_DB
    assert ring > 19.0


def test_report_and_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(e, "CENTRES", (700.0,))
    monkeypatch.setattr(e, "WPMS", (40.0,))
    monkeypatch.setattr(e, "names", lambda: ["stock W", "3x =W"])
    out = tmp_path / "r.md"
    assert e.main(["--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# D11.5a APF")
    assert "| stock WIDE | 700 |" in text
    assert "| 3x band-pass, 146.8 Hz | 40 |" in text
