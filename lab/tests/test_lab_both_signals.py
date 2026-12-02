import numpy as np

from ft991a_lab import both_signals as bs
from ft991a_lab import dnr_eval as ev
from ft991a_lab import signals


def test_vowel_is_a_steady_harmonic_tone_with_soft_ends() -> None:
    x = bs.vowel(6000, 150.0, bs.VOWELS[0])
    assert abs(signals.rms(x) - 1.0) < 1e-9
    assert abs(x[0]) < 0.05 * np.max(np.abs(x))
    spectrum = np.abs(np.fft.rfft(x[1500:4500] * np.hanning(3000)))
    hz = np.fft.rfftfreq(3000, 1.0 / bs.FS)
    peak = hz[np.argmax(spectrum[hz < 2000])]
    assert abs(peak / 150.0 - round(peak / 150.0)) < 0.05
    short = bs.vowel(10, 150.0, bs.VOWELS[1])
    assert len(short) == 10


def test_steady_vowels_have_gaps_and_unit_rms() -> None:
    x = bs.steady_vowels(4.0, seed=1)
    assert len(x) == 4 * bs.FS
    assert abs(signals.rms(x) - 1.0) < 1e-9
    envelope = np.convolve(np.abs(x), np.ones(240) / 240, mode="same")
    assert np.mean(envelope < 0.05 * envelope.max()) > 0.1
    assert not np.array_equal(x, bs.steady_vowels(4.0, seed=2))


def test_carrier_track_and_gating() -> None:
    c = bs.Carrier(1000.0, 5.0)
    t = np.array([0.0, 2.0, 5.0, 8.0, 10.0])
    assert c.at(t, 10.0).tolist() == [1000.0, 1010.0, 1025.0, 1010.0, 1000.0]
    assert bs.Carrier(700.0).at(t, 10.0).tolist() == [700.0] * 5
    x = bs.carriers(2.0, (bs.Carrier(700.0), bs.Carrier(1500.0)), onset_s=0.5, offset_s=1.5)
    fs = bs.FS
    assert np.all(x[: int(0.49 * fs)] == 0.0)
    assert np.all(x[int(1.51 * fs) :] == 0.0)
    on = x[int(0.6 * fs) : int(1.4 * fs)]
    assert abs(signals.rms(on) - 1.0) < 0.02
    always = bs.carriers(1.0, (bs.Carrier(1000.0),))
    assert abs(signals.rms(always[100:]) - 1.0) < 0.01


def test_d53_cases_are_the_ws5_scenarios_at_offset_zero() -> None:
    mine = bs.d53_cases(4.5)
    theirs = ev.scenarios(4.5)
    assert [c.name for c in mine] == [s.name for s in theirs]
    for c, s in zip(mine, theirs, strict=True):
        assert np.array_equal(c.scenario.clean, s.clean)
        assert np.array_equal(c.scenario.noise, s.noise)
        assert c.kind is bs.Kind.D53
    assert mine[-1].carriers == (bs.Carrier(1000.0),)
    held = bs.d53_cases(4.5, seed_offset=100)
    assert [c.name for c in held] == [s.name for s in theirs]
    assert not np.array_equal(held[0].scenario.clean, mine[0].scenario.clean)
    assert held[-1].scenario.stationary


def test_robust_cases() -> None:
    cases = bs.robust_cases(4.0)
    kinds = [c.kind for c in cases]
    assert kinds == [
        bs.Kind.ONSET,
        bs.Kind.OFFSET,
        bs.Kind.TWO_CARRIERS,
        bs.Kind.CARRIERS_IN_VOICE,
        bs.Kind.VOWELS,
        bs.Kind.VOWELS,
        bs.Kind.DRIFT,
    ]
    assert cases[0].onset_s == 2.0
    assert cases[1].offset_s == 2.4
    assert len(cases[3].carriers) == 3
    assert cases[6].carriers[0].drift_hz_per_s == bs.DRIFT_HZ_PER_S
    assert all(c.duration_s == 4.0 for c in cases)
    assert len({c.name for c in bs.all_cases(4.0)}) == 13
    other = bs.robust_cases(4.0, seed_offset=100)
    assert not np.array_equal(other[4].scenario.clean, cases[4].scenario.clean)
