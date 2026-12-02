from itertools import pairwise

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, metrics, signals
from ft991a_lab import wiener as w

FS = 12_000


class UnitGain(w.WienerNr):
    def _gain(self, power: np.ndarray, s: w.Strength) -> np.ndarray:  # noqa: ARG002
        return np.ones(w.BINS, dtype=np.float32)


def test_window_is_power_complementary_at_half_overlap() -> None:
    win = w.window().astype(np.float64)
    assert np.allclose(win[: w.HOP] ** 2 + win[w.HOP :] ** 2, 1.0)


def test_unit_gain_reconstructs_the_input_with_the_stated_latency() -> None:
    x = signals.white_noise(2.0, seed=1).astype(np.float32)
    y = UnitGain().process(x, 5).astype(np.float64)
    a = metrics.align(x.astype(np.float64), y, max_delay=1000)
    assert a.delay == w.LATENCY == 496
    assert a.gain == pytest.approx(1.0, abs=1e-6)
    residual = metrics.apply_alignment(x.astype(np.float64), y, a)[w.FRAME :]
    assert np.max(np.abs(residual)) < 1e-5


def test_strength_is_monotonic_and_bounded() -> None:
    floors = [float(w.strength(k).gain_floor) for k in range(1, 16)]
    overs = [float(w.strength(k).oversubtraction) for k in range(1, 16)]
    assert all(a > b for a, b in pairwise(floors))
    assert all(a < b for a, b in pairwise(overs))
    assert 20 * np.log10(floors[0]) == pytest.approx(-3.0)
    assert 20 * np.log10(floors[-1]) == pytest.approx(-15.0)
    assert overs[0] == 1.0
    assert overs[-1] == 1.5
    for bad in (0, 16):
        with pytest.raises(ValueError, match=r"1\.\.15"):
            w.strength(bad)


def test_level_zero_is_bypass_without_delay() -> None:
    x = signals.white_noise(0.1, seed=2).astype(np.float32)
    assert np.array_equal(w.WienerNr().process(x, 0), x[: len(x) // BLOCK_SIZE * BLOCK_SIZE])


def test_noise_attenuation_grows_with_level() -> None:
    noise = signals.white_noise(6.0, seed=3)
    tail = slice(2 * FS, None)
    out = [
        signals.rms(w.WienerNr().process(noise, k)[tail].astype(np.float64)) for k in (1, 5, 10, 15)
    ]
    assert all(a > b for a, b in pairwise(out))
    # the floor bounds the attenuation of pure noise
    assert 20 * np.log10(out[0] / signals.rms(noise[tail])) == pytest.approx(-3.0, abs=1.0)
    assert 20 * np.log10(out[-1] / signals.rms(noise[tail])) == pytest.approx(-15.0, abs=3.0)


def test_speech_in_noise_improves() -> None:
    clean = signals.voice_like(8.0, seed=4)
    noisy, _ = signals.mix_at_snr(clean, signals.white_noise(8.0, seed=5), 5.0)
    out = w.WienerNr().process(noisy, 10).astype(np.float64)
    tail = slice(2 * FS, len(out))
    a = metrics.align(clean[tail], out[tail], max_delay=1000)
    assert a.delay == w.LATENCY
    gain = metrics.snr_db(clean[tail], out[tail], a) - metrics.snr_db(
        clean[tail], noisy[tail], metrics.Alignment(0, 1.0)
    )
    assert gain > 5.0


@pytest.mark.parametrize("scale", [1e-4, 1.0, 1e3])
def test_scale_invariant_and_bounded(scale: float) -> None:
    clean = signals.voice_like(4.0, seed=6)
    noisy, _ = signals.mix_at_snr(clean, signals.white_noise(4.0, seed=7), 0.0)
    noisy = noisy / np.max(np.abs(noisy))
    ref = w.WienerNr().process(noisy, 15).astype(np.float64)
    out = w.WienerNr().process(scale * noisy, 15).astype(np.float64) / scale
    assert np.max(np.abs(out - ref)) < 1e-3
    assert np.all(np.isfinite(out))
    # each frame's spectrum only shrinks, so overlap-add of two frames stays within 2x peak
    assert np.max(np.abs(out)) <= 2.0


def test_full_scale_input_never_diverges() -> None:
    stress = (
        signals.am_carrier(3.0),
        signals.white_noise(3.0, seed=8),
        signals.impulsive_noise(3.0, seed=9),
    )
    for raw in stress:
        x = raw / np.max(np.abs(raw))
        out = w.WienerNr().process(x, 15).astype(np.float64)
        s = metrics.stability_check(x[: len(out)], out, clip_level=1e9)
        assert not s.diverged
        assert s.peak_gain_db < 10.0  # frame overlap smears clicks into quiet blocks


def test_gain_is_within_floor_and_one() -> None:
    nr = w.WienerNr()
    nr.process(signals.white_noise(1.0, seed=10), 15)
    g = nr.last_gain
    floor = w.strength(15).gain_floor
    assert np.all(g >= floor)
    assert np.all(g <= 1.0)


def test_cost_estimate_fits_the_budget() -> None:
    c = w.cost_estimate()
    assert c.cycles_per_frame == 2 * 3_400 + 2 * 512 + 60 * 257
    assert c.cycles_per_second == pytest.approx(c.cycles_per_frame * FS / 256, abs=1)
    assert c.worst_block_fraction < 0.02
    assert c.state_bytes < 20_000


def test_layouts_and_their_latency() -> None:
    assert w.min_queue(256, 0) == w.QUEUE == 240
    expected = {(512, 1): 688, (512, 2): 592, (512, 3): 544, (512, 5): 496, (256, 3): 288}
    for (frame, steps), latency in expected.items():
        assert w.layout(frame, steps).latency == latency
    for frame, steps in ((128, 5), (512, 0), (512, 6), (256, 2)):
        with pytest.raises(ValueError, match=r"frame|steps_per_block"):
            w.layout(frame, steps)


@pytest.mark.parametrize(("frame", "steps"), [(512, 1), (256, 3), (256, 5)])
def test_unit_gain_latency_for_each_layout(frame: int, steps: int) -> None:
    lay = w.layout(frame, steps)

    class Unit(w.WienerNr):
        def _gain(self, power: np.ndarray, s: w.Strength) -> np.ndarray:  # noqa: ARG002
            return np.ones(lay.bins, dtype=np.float32)

    x = signals.white_noise(1.0, seed=11).astype(np.float32)
    y = Unit(lay).process(x, 5).astype(np.float64)
    n = len(y) - lay.latency
    assert np.max(np.abs(y[lay.latency :] - x[:n])[frame:]) < 1e-5
    assert np.max(np.abs(y[: lay.latency])) < 1e-6  # FFT rounding of the zero history


def test_spreading_only_delays_the_output() -> None:
    x = signals.white_noise(2.0, seed=12)
    whole = w.WienerNr(w.layout(512, 5)).process(x, 10)
    spread = w.WienerNr(w.layout(512, 1)).process(x, 10)
    shift = w.layout(512, 1).latency - w.LATENCY
    assert shift == 4 * BLOCK_SIZE
    assert np.array_equal(spread[shift:], whole[:-shift])
