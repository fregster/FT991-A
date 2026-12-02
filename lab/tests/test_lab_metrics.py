import numpy as np
import pytest

from ft991a_lab import metrics, signals


def delayed(x: np.ndarray, d: int) -> np.ndarray:
    return np.concatenate((np.zeros(d), x[: len(x) - d]))


@pytest.fixture
def clean() -> np.ndarray:
    return signals.voice_like(4.0, seed=1)


@pytest.fixture
def noise() -> np.ndarray:
    return signals.white_noise(4.0, seed=2)


def test_align_finds_delay_and_gain(clean: np.ndarray) -> None:
    a = metrics.align(clean, 0.5 * delayed(clean, 31))
    assert a.delay == 31
    assert a.gain == pytest.approx(0.5)
    b = metrics.align(clean, clean, max_delay=0)
    assert b.delay == 0
    assert b.gain == pytest.approx(1.0)
    with pytest.raises(ValueError, match="lengths differ"):
        metrics.align(clean, clean[:-1])


def test_apply_alignment_leaves_zero_residual(clean: np.ndarray) -> None:
    p = 2.0 * delayed(clean, 10)
    r = metrics.apply_alignment(clean, p, metrics.Alignment(10, 2.0))
    assert len(r) == len(clean) - 10
    assert np.max(np.abs(r)) < 1e-12


@pytest.mark.parametrize("snr", [-5.0, 0.0, 10.0, 20.0])
def test_snr_known_answer(clean: np.ndarray, noise: np.ndarray, snr: float) -> None:
    noisy, _ = signals.mix_at_snr(clean, noise, snr)
    assert metrics.snr_db(clean, noisy, metrics.Alignment(0, 1.0)) == pytest.approx(snr, abs=0.3)
    # a processor that delays and halves its input changes nothing that matters
    assert metrics.snr_db(clean, 0.5 * delayed(noisy, 31)) == pytest.approx(snr, abs=0.3)


def test_snr_gain_known_answer(clean: np.ndarray, noise: np.ndarray) -> None:
    noisy, scaled = signals.mix_at_snr(clean, noise, 0.0)
    better = clean + 0.1 * scaled  # noise reduced by 20 dB, signal untouched
    assert metrics.snr_gain_db(clean, noisy, better) == pytest.approx(20.0, abs=0.3)
    assert metrics.snr_gain_db(clean, noisy, noisy) == pytest.approx(0.0, abs=0.05)


def test_segmental_snr_equals_snr_for_stationary_case() -> None:
    clean = signals.tone(4.0, 700.0)
    noisy, _ = signals.mix_at_snr(clean, signals.white_noise(4.0, seed=3), 10.0)
    seg = metrics.segmental_snr_db(clean, noisy, metrics.Alignment(0, 1.0))
    assert seg == pytest.approx(10.0, abs=0.5)
    assert metrics.segmental_snr_db(clean, clean) == pytest.approx(35.0)  # ceiling
    assert metrics.segmental_snr_db(clean, noisy) == pytest.approx(seg, abs=0.5)


def test_segmental_snr_ignores_silent_frames() -> None:
    on = signals.tone(1.0, 700.0)
    clean = np.concatenate((on, np.zeros(len(on))))
    noise = 0.1 * signals.white_noise(2.0, seed=4)
    # per active frame the SNR is 20 log10(0.707/0.1) = 17 dB; silent frames are skipped
    seg = metrics.segmental_snr_db(clean, clean + noise, metrics.Alignment(0, 1.0))
    assert seg == pytest.approx(17.0, abs=0.5)


def test_frames_too_short() -> None:
    with pytest.raises(ValueError, match="shorter than one frame"):
        metrics.power_spectrogram(np.zeros(10))


def test_log_spectral_distance_known_answers(clean: np.ndarray, noise: np.ndarray) -> None:
    assert metrics.log_spectral_distance_db(clean, clean) == pytest.approx(0.0, abs=1e-6)
    # gain is compensated, so pure scaling costs nothing
    assert metrics.log_spectral_distance_db(clean, 3.0 * clean) == pytest.approx(0.0, abs=1e-6)
    # a 6.02 dB tilt in one half of the band: a known per-frame RMS distance
    lowered = signals.band_limit(clean, 0, 1500) + 0.5 * signals.band_limit(clean, 1500, 6000)
    lsd = metrics.log_spectral_distance_db(clean, lowered, metrics.Alignment(0, 1.0))
    assert 2.0 < lsd < 6.1
    noisy, _ = signals.mix_at_snr(clean, noise, 0.0)
    assert metrics.log_spectral_distance_db(clean, noisy) > lsd


def test_log_spectral_distance_ignores_silent_reference_frames() -> None:
    on = signals.tone(1.0, 700.0)
    clean = np.concatenate((on, np.zeros(len(on))))
    noisy = clean + 1e-3 * signals.white_noise(2.0, seed=5)
    full = metrics.log_spectral_distance_db(clean, noisy, metrics.Alignment(0, 1.0))
    half = metrics.log_spectral_distance_db(on, noisy[: len(on)], metrics.Alignment(0, 1.0))
    assert full == pytest.approx(half, rel=0.05)


def test_convergence_time_known_exponential() -> None:
    fs = 12_000
    tau = 0.5
    t = np.arange(10 * fs) / fs
    floor = 1e-3
    rng = np.random.default_rng(0)
    error = np.sqrt(np.exp(-t / tau) + floor) * rng.choice((-1.0, 1.0), len(t))
    # power is within 3 dB of the floor once exp(-t/tau) < floor * (10**0.3 - 1)
    expected = tau * np.log(1.0 / (floor * (10**0.3 - 1.0)))
    assert metrics.convergence_time_s(error) == pytest.approx(expected, abs=0.05)
    assert metrics.convergence_time_s(np.ones(4800)) == 0.0
    with pytest.raises(ValueError, match="two blocks"):
        metrics.convergence_time_s(np.ones(100))


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_tf_kurtosis_of_gaussian_noise_is_nine(seed: int) -> None:
    # the sample kurtosis of exponential values converges slowly: use 20 s of noise
    assert metrics.tf_kurtosis(signals.white_noise(20.0, seed=seed)) == pytest.approx(9.0, rel=0.1)


def test_tf_kurtosis_ignores_steady_colouring() -> None:
    white = signals.white_noise(20.0, seed=4)
    pink = signals.pink_noise(20.0, seed=4)
    assert metrics.tf_kurtosis(pink) == pytest.approx(metrics.tf_kurtosis(white), rel=0.1)
    shaped = signals.band_limit(white, 50.0, 4000.0)  # a fixed filter is not musical noise
    assert metrics.kurtosis_ratio(white, shaped) < 1.3


def test_tf_kurtosis_ignores_out_of_band_bursts() -> None:
    noise = signals.white_noise(20.0, seed=6)
    rumble = np.zeros_like(noise)
    rumble[100_000:100_600] = 3.0 * signals.tone(0.05, 30.0)
    assert metrics.tf_kurtosis(noise + rumble) == pytest.approx(
        metrics.tf_kurtosis(noise), rel=0.05
    )


def test_kurtosis_ratio_flags_residual_tones(noise: np.ndarray) -> None:
    assert metrics.kurtosis_ratio(noise, noise) == pytest.approx(1.0)
    assert metrics.kurtosis_ratio(noise, 0.1 * noise) == pytest.approx(1.0)
    # "watery" output: noise gated into short random tone bursts
    rng = np.random.default_rng(1)
    t = np.arange(len(noise)) / 12_000
    bursts = np.zeros_like(noise)
    for start in rng.integers(0, len(noise) - 600, 80):
        f = rng.uniform(300, 2500)
        bursts[start : start + 600] += np.sin(2 * np.pi * f * t[start : start + 600])
    assert metrics.kurtosis_ratio(noise, 0.05 * noise + bursts) > 3.0


def test_stability_check_passes_a_stable_processor(noise: np.ndarray) -> None:
    s = metrics.stability_check(noise, 0.5 * noise, clip_level=10.0)
    assert s.finite
    assert s.peak_gain_db == pytest.approx(-6.02, abs=0.3)
    assert s.clip_fraction == 0.0
    assert not s.diverged


def test_stability_check_flags_gain_clip_and_nan(noise: np.ndarray) -> None:
    loud = metrics.stability_check(noise, 30.0 * noise, clip_level=1e9)
    assert loud.diverged
    assert loud.peak_gain_db == pytest.approx(29.5, abs=0.3)
    pinned = metrics.stability_check(noise, np.clip(3.0 * noise, -1.0, 1.0), clip_level=1.0)
    assert pinned.diverged
    assert pinned.clip_fraction > 0.5
    broken = noise.copy()
    broken[5] = np.nan
    bad = metrics.stability_check(noise, broken, clip_level=10.0)
    assert bad == metrics.Stability(
        finite=False, peak_gain_db=np.inf, clip_fraction=1.0, diverged=True
    )


def test_stability_check_skips_silent_input_blocks() -> None:
    x = np.concatenate((np.ones(4800), np.zeros(4800)))
    y = np.concatenate((np.ones(4800), 1e-3 * np.ones(4800)))  # output where input is silent
    s = metrics.stability_check(x, y, clip_level=10.0)
    assert s.peak_gain_db == pytest.approx(0.0)
    assert not s.diverged
    short = metrics.stability_check(np.ones(100), 2.0 * np.ones(100), clip_level=10.0)
    assert short.peak_gain_db == pytest.approx(6.02, abs=0.01)
