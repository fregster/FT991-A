import math

import numpy as np
import pytest

from ft991a_lab import agc, signals

FS = agc.FS


def _tone(seconds: float, dbfs: float) -> np.ndarray:
    return signals.tone(seconds, 1000.0, math.sqrt(2.0) * 10.0 ** (dbfs / 20.0), fs=FS)


def test_gmax_follows_the_stock_formula() -> None:
    assert float(agc.Settings().gmax_db) == pytest.approx(0.09456265 * 1023 - 40.0, abs=1e-4)
    assert float(agc.Settings(e=5000).gmax_db) == float(agc.Settings(e=1023).gmax_db)
    assert float(agc.Settings(e=-3).gmax_db) == pytest.approx(-40.0)
    shifted = agc.Settings(p1=245, p2=235).gmax_db - agc.Settings().gmax_db
    assert float(shifted) == pytest.approx(-5.0 + 10.0)


@pytest.mark.parametrize("cls", [agc.StockAgc, agc.FtxAgc])
def test_steady_tone_settles_at_the_reference(cls: type) -> None:
    y, g = cls().process(_tone(0.5, -60.0))
    out_db = 20 * math.log10(float(np.sqrt(np.mean(y[-9600:].astype(np.float64) ** 2))))
    # a little under the reference: the gain follows the lowest recent target, and a
    # 32-sample window (1/3 ms) ripples on a 1 kHz tone (FTX-1 style: about 1.5 dB under)
    assert out_db == pytest.approx(20 * math.log10(float(agc.REF)), abs=2.0)
    assert len(y) == len(g)


@pytest.mark.parametrize("cls", [agc.StockAgc, agc.FtxAgc])
def test_weak_signal_is_capped_at_gmax_and_off_is_gmax(cls: type) -> None:
    gmax = 10 ** (float(agc.Settings().gmax_db) / 20)
    _, g = cls().process(_tone(0.2, -130.0))
    assert float(g[-1]) == pytest.approx(gmax, rel=1e-4)
    _, g = cls(agc.Settings(on=False)).process(_tone(0.2, -20.0))
    assert np.allclose(g, gmax, rtol=1e-4)


def test_stock_silence_holds_gmax_and_drops_a_partial_block() -> None:
    y, g = agc.StockAgc().process(np.zeros(agc.BLOCK * 10 + 5))
    assert len(y) == agc.BLOCK * 10
    assert np.all(y == 0.0)
    assert float(g[-1]) == pytest.approx(10 ** (float(agc.Settings().gmax_db) / 20), rel=1e-4)


def test_stock_hang_then_release_to_gmax() -> None:
    s = agc.Settings(delay_ms=20.0)
    x = np.concatenate([_tone(0.2, -30.0), np.zeros(FS)])
    _, g = agc.StockAgc(s).process(x)
    db = 20 * np.log10(g.astype(np.float64))
    end = round(0.2 * FS)
    # 20 ms of hang after the last attack at most, then the release starts
    assert db[end + 5] == pytest.approx(db[end - 100], abs=0.5)
    assert db[end + 60 * agc.BLOCK + 3000] > db[end - 100] + 20.0
    assert float(db[-1]) == pytest.approx(float(s.gmax_db), abs=1e-3)  # released fully


def test_stock_quirk_attack_above_60_db_is_undone_by_the_running_release() -> None:
    # Gmax 84 dB. After a strong signal and a long release, a weak signal whose target
    # gain is above 60 dB skips the hang; the release step in the same block puts the gain
    # straight back near Gmax, so the weak signal never pulls the gain down.
    s = agc.Settings(p2=200, delay_ms=50.0)
    stock = agc.StockAgc(s)
    stock.process(np.concatenate([_tone(0.05, -30.0), np.zeros(round(0.3 * FS))]))
    _, g = stock.process(_tone(0.2, -120.0))
    assert stock.mode == agc.StockAgc.DECAY
    assert float(np.min(20 * np.log10(g.astype(np.float64)))) > float(s.gmax_db) - 1.0
    ftx = agc.FtxAgc(s).gain_db(_tone(0.2, -120.0))
    assert float(ftx[-1]) == pytest.approx(71.0, abs=1.5)  # the target, about 71 dB


def test_ftx_release_is_linear_in_db() -> None:
    s = agc.Settings(delay_ms=100.0)
    x = np.concatenate([_tone(0.1, -30.0), _tone(0.5, -90.0)])
    g = agc.FtxAgc(s).gain_db(x)
    start = round(0.1 * FS) + 200
    slope = (g[start + 960] - g[start]) / 0.01
    assert slope == pytest.approx(40.0 / 0.1, rel=1e-3)  # 400 dB/s
