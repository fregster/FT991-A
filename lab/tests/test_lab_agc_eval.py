from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import agc, signals
from ft991a_lab import agc_eval as m


def test_first_within() -> None:
    assert m.first_within(np.array([5.0, 0.1, 0.2]), 0.0, 1.0) == 1
    assert m.first_within(np.array([0.1, 0.2]), 0.0, 1.0) == 0


def test_level_db_of_a_full_scale_square() -> None:
    lv = m.level_db(np.ones(m.WINDOW * 3 + 7))
    assert lv.shape == (3,)
    assert np.allclose(lv, 0.0)


def test_attack_and_recovery_are_plausible() -> None:
    s = agc.Settings(delay_ms=300.0)
    for model, _ in m.MODELS:
        a = m.attack(model, s)
        assert 0.0 < a.overshoot_db < 10.0
        assert a.settle_ms < 20.0
        assert 20.0 < m.recovery_ms(model, s) < 400.0


def test_default_signals() -> None:
    assert len(m.voice_signal(0.5)) == m.FS // 2
    assert len(m.cw_signal(0.5)) == m.FS // 2


def test_click_hole_is_zero_when_the_agc_is_off() -> None:
    assert m.click_hole_ms("stock", agc.Settings(on=False, delay_ms=100.0)) == 0.0
    assert m.click_hole_ms("stock", agc.Settings(delay_ms=100.0)) > 10.0


def test_pause_rise_is_larger_for_a_faster_release() -> None:
    cw = m.cw_signal(3.0)
    fast = m.pause_rise_db("ftx-1 style", agc.Settings(delay_ms=50.0), cw, -90.0)
    slow = m.pause_rise_db("ftx-1 style", agc.Settings(delay_ms=2000.0), cw, -90.0)
    assert fast > slow + 10.0


def test_report_and_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(m, "voice_signal", lambda: signals.voice_like(2.0, seed=44, fs=m.FS))
    monkeypatch.setattr(m, "cw_signal", lambda: signals.cw(2.0, fs=m.FS))
    out = tmp_path / "r.md"
    assert m.main(["--out", str(out), "--workers", "1"], delays=(300.0,)) == 0
    text = out.read_text(encoding="utf-8")
    assert "| stock | 300 ms |" in text
    assert text.count("| ftx-1 style |") == 2
    assert "## Static curve" in text
