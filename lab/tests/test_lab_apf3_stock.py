import numpy as np
import pytest

from ft991a_lab import apf3_stock as s


def tone_through(apf_type: int, f: float, fin: float, n: int = 9600) -> np.ndarray:
    stage = s.StockApf3()
    stage.set(s.word(apf_type, f))
    x = np.sin(2.0 * np.pi * fin * np.arange(n) / s.FS)
    return np.concatenate([stage.process(x[k : k + 48]) for k in range(0, n, 48)])


def test_word_matches_main() -> None:
    assert s.word(1, 700.0) == 0x1000 | 70
    assert s.word(3, 1300.0) == 0x3000 | 130


@pytest.mark.parametrize("spec", [*(p for pair in s.TYPE_FIRS.values() for p in pair), s.FIR_C])
def test_tables_have_the_designed_magnitude_and_are_minimum_phase(spec: s.FirSpec) -> None:
    table = s.stored_table(spec).astype(np.float64)
    assert len(table) == spec.taps
    lin = np.abs(np.fft.rfft(s.linear_phase(spec), 4096))
    got = np.abs(np.fft.rfft(table, 4096))
    assert float(np.max(np.abs(got - lin))) < 2e-3
    energy = np.cumsum(table**2) / np.sum(table**2)
    assert int(np.searchsorted(energy, 0.5)) < 12  # energy at the start of the stored table
    assert (table[0] < 0.0) == spec.highpass  # stored high-pass tables start negative
    assert np.array_equal(s.impulse_response(spec), table[::-1])


def test_fir_edges_are_3000_minus_and_1500_plus_d() -> None:
    for d, (a, b) in zip((40.0, 75.0, 100.0), s.TYPE_FIRS.values(), strict=True):
        assert a.cutoff_hz == s.CENTRE_HZ - d
        assert b.cutoff_hz == s.CENTRE_HZ / 2.0 + d
        edge = np.array([a.cutoff_hz, b.cutoff_hz])
        mags = [abs(s.fir_response(spec, edge[i : i + 1])[0]) for i, spec in enumerate((a, b))]
        assert mags == pytest.approx([0.5, 0.5], abs=0.01)  # windowed-sinc cutoff is -6 dB


def test_fold_and_oscillators() -> None:
    assert s.fold(np.array([7000.0, -100.0, 6000.0, 12100.0])).tolist() == [
        5000.0,
        100.0,
        6000.0,
        100.0,
    ]
    assert s.osc_hz(700.0) == (2284.0, 1500.0, 792.0)
    assert s.osc_hz(1300.0) == (1684.0, 1500.0, 192.0)


@pytest.mark.parametrize("apf_type", [1, 2, 3])
def test_passband_is_centred_16_hz_above_f(apf_type: int) -> None:
    fin = np.arange(500.0, 900.0, 0.5)
    r = s.response_db(apf_type, 700.0, fin)
    assert float(fin[int(np.argmax(r))]) == pytest.approx(716.0, abs=1.0)
    peak = float(np.max(r))
    assert peak == pytest.approx(20.0 * np.log10(s.TYPE_GAIN[apf_type]), abs=0.5)
    main = s.response_db(apf_type, 700.0, fin, main_only=True)
    assert float(np.max(np.abs(main - r)[np.abs(fin - 716.0) < 20.0])) < 1e-3


@pytest.mark.parametrize(("apf_type", "fin"), [(1, 700.0), (1, 650.0), (2, 760.0), (3, 600.0)])
def test_time_domain_matches_the_path_model_and_shifts_down_8_hz(apf_type: int, fin: float) -> None:
    y = tone_through(apf_type, 700.0, fin)[4800:].astype(np.float64)
    power_db = 10.0 * np.log10(np.mean(y**2) / 0.5)
    expected = float(s.response_db(apf_type, 700.0, np.array([fin]))[0])
    assert power_db == pytest.approx(expected, abs=0.05)
    if expected > -10.0:
        spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        freqs = np.fft.rfftfreq(len(y), 1.0 / s.FS)
        assert float(freqs[int(np.argmax(spectrum))]) == pytest.approx(fin - 8.0, abs=2.5)


def test_group_delay_is_long_because_the_tables_run_reversed() -> None:
    at = np.array([700.0])
    ms = [float(s.group_delay_samples(t, 700.0, at)[0]) / 12.0 for t in (1, 2, 3)]
    assert ms == pytest.approx([44.3, 31.6, 19.4], abs=0.3)
    taps = [a.taps + b.taps + s.FIR_C.taps - 3 for a, b in s.TYPE_FIRS.values()]
    assert all(m > t / 2.0 / 12.0 for m, t in zip(ms, taps, strict=True))  # beyond linear phase


def test_setting_changes() -> None:
    stage = s.StockApf3()
    x = np.ones(48)
    assert np.array_equal(stage.process(x), x)  # inactive after init
    stage.set(s.word(1, 700.0))
    assert stage.apf_type == 1
    stage.process(x)
    phases = list(stage.phase)
    stage.set(s.word(1, 700.0))  # same word: nothing restarts
    assert stage.phase == phases
    line = stage.fir_a[1].line.copy()
    stage.set(s.word(2, 700.0))  # new word: phases restart, delay lines kept
    assert stage.phase == [0.0, 0.0, 0.0]
    assert np.array_equal(stage.fir_a[2].line, line)
    stage.set(0)
    assert stage.apf_type == 0
    assert np.array_equal(stage.process(x), x)
    stage.set(0x4000 | 70)  # an unknown type is inactive too
    assert stage.apf_type == 0
    with pytest.raises(ValueError, match="type 0"):
        stage.set(70)


def test_phase_wraps_at_two_pi() -> None:
    stage = s.StockApf3()
    stage.set(s.word(3, 50.0))
    stage.process(np.zeros(480))
    assert all(0.0 <= float(p) <= float(s.TWO_PI) for p in stage.phase)
