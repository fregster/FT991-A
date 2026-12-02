import numpy as np
import pytest

from ft991a_lab import SAMPLE_RATE_HZ, signals

FS = SAMPLE_RATE_HZ


def band_power_fraction(x: np.ndarray, low: float, high: float) -> float:
    p = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / FS)
    return float(p[(f >= low) & (f <= high)].sum() / p.sum())


def psd_slope(x: np.ndarray, low: float, high: float) -> float:
    """Least-squares slope of log10(PSD) against log10(f) between low and high."""
    frames = x[: len(x) // 1024 * 1024].reshape(-1, 1024) * np.hanning(1024)
    p = np.mean(np.abs(np.fft.rfft(frames, axis=1)) ** 2, axis=0)
    f = np.fft.rfftfreq(1024, 1 / FS)
    sel = (f >= low) & (f <= high)
    return float(np.polyfit(np.log10(f[sel]), np.log10(p[sel]), 1)[0])


def test_rms_and_normalise() -> None:
    assert signals.rms(np.array([3.0, -3.0])) == 3.0
    x = signals.normalise_rms(np.array([1.0, 2.0, 3.0]), 2.0)
    assert signals.rms(x) == pytest.approx(2.0)
    silent = np.zeros(4)
    out = signals.normalise_rms(silent)
    assert np.array_equal(out, silent)
    assert out is not silent


def test_zero_duration_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one sample"):
        signals.white_noise(0.0, seed=1)


def test_white_noise_is_flat_and_reproducible() -> None:
    a = signals.white_noise(10.0, seed=7)
    assert len(a) == 10 * FS
    assert signals.rms(a) == pytest.approx(1.0, abs=0.01)
    assert abs(psd_slope(a, 100, 5000)) < 0.05
    assert np.array_equal(a, signals.white_noise(10.0, seed=7))
    assert not np.array_equal(a, signals.white_noise(10.0, seed=8))


def test_pink_noise_falls_3db_per_octave() -> None:
    x = signals.pink_noise(10.0, seed=3)
    assert signals.rms(x) == pytest.approx(1.0)
    assert psd_slope(x, 50, 5000) == pytest.approx(-1.0, abs=0.05)
    assert abs(float(np.mean(x))) < 1e-9  # DC removed


def test_impulsive_noise_is_sparse_and_peaky() -> None:
    x = signals.impulsive_noise(10.0, seed=5, rate_hz=20.0)
    assert signals.rms(x) == pytest.approx(1.0)
    assert np.max(np.abs(x)) / signals.rms(x) > 8.0  # crest factor far above Gaussian
    assert np.mean(np.abs(x) < 1e-6) > 0.5  # mostly silence between clicks


def test_tone_and_am_carrier() -> None:
    t = signals.tone(1.0, 1000.0, amplitude=0.5)
    assert np.max(np.abs(t)) == pytest.approx(0.5, abs=1e-6)
    c = signals.am_carrier(1.0)
    assert signals.rms(c) == pytest.approx(1.0)
    assert band_power_fraction(c, 990, 1010) > 0.999
    m = signals.am_carrier(1.0, carrier_hz=1000.0, mod_hz=100.0, mod_index=0.5)
    assert band_power_fraction(m, 895, 905) == pytest.approx(band_power_fraction(m, 1095, 1105))
    assert band_power_fraction(m, 895, 905) > 0.02


def test_keying_envelope_paris_timing() -> None:
    # "E" = one dot (1 unit on), then 1 + 2 + 4 = 7 units off: 8 units in all.
    env = signals.keying_envelope("E", wpm=20.0, rise_ms=5.0)
    dot = round(1.2 / 20.0 * FS)
    assert len(env) == 8 * dot
    assert float(np.sum(env)) == pytest.approx(dot, rel=0.01)  # symmetric edges conserve area
    assert env.min() >= 0.0
    assert env.max() == 1.0
    assert env[0] < 0.1  # soft rise
    assert np.all(env[2 * dot :] == 0.0)


def test_cw_repeats_text_and_has_silent_gaps() -> None:
    x = signals.cw(3.0, pitch_hz=700.0)
    assert len(x) == 3 * FS
    assert np.max(np.abs(x)) <= 1.0
    assert band_power_fraction(x, 650, 750) > 0.99
    assert np.mean(np.abs(x) == 0.0) > 0.3


def test_voice_like_is_band_limited_harmonic_and_bursty() -> None:
    x = signals.voice_like(6.0, seed=11, f0_hz=120.0)
    assert signals.rms(x) == pytest.approx(1.0)
    assert band_power_fraction(x, *signals.SSB_PASSBAND_HZ) > 0.999
    # talk-spurts: a sizeable fraction of 40 ms blocks are near silent
    blocks = np.mean(x[: len(x) // 480 * 480].reshape(-1, 480) ** 2, axis=1)
    assert np.mean(blocks < 1e-3 * blocks.max()) > 0.1
    # harmonic: the autocorrelation peaks near one pitch period (8.3 ms at 120 Hz)
    seg = x[: 2 * FS]
    ac = np.correlate(seg, seg, mode="full")[len(seg) - 1 :]
    lag = int(np.argmax(ac[60:200])) + 60
    assert 80 <= lag <= 120
    assert np.array_equal(x, signals.voice_like(6.0, seed=11, f0_hz=120.0))


def test_fading_envelope_unit_power_and_slow() -> None:
    env = signals.fading_envelope(60.0, seed=2, doppler_hz=0.5)
    assert float(np.mean(env**2)) == pytest.approx(1.0)
    assert env.min() >= 0.0
    # Rayleigh: deep fades exist; the envelope barely changes within 10 ms
    assert env.min() < 0.3
    assert np.max(np.abs(np.diff(env))) < 0.01


def test_mix_at_snr() -> None:
    clean = signals.tone(2.0, 500.0)
    noise = signals.white_noise(2.0, seed=1)
    noisy, scaled = signals.mix_at_snr(clean, noise, 10.0)
    assert 20 * np.log10(signals.rms(clean) / signals.rms(scaled)) == pytest.approx(10.0)
    assert np.allclose(noisy - scaled, clean)
    with pytest.raises(ValueError, match="lengths differ"):
        signals.mix_at_snr(clean, noise[:-1], 0.0)


def test_band_limit_removes_out_of_band() -> None:
    x = signals.tone(1.0, 100.0) + signals.tone(1.0, 1000.0)
    y = signals.band_limit(x, 500.0, 1500.0)
    assert band_power_fraction(y, 990, 1010) > 0.999
