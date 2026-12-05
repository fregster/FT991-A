import math

import numpy as np
import pytest

from ft991a_lab import SAMPLE_RATE_HZ, morse
from ft991a_lab import cw_signals as s

FS = SAMPLE_RATE_HZ


def test_text_sources_are_seeded_and_long_enough() -> None:
    for kind in s.TEXT_KINDS:
        a = s.text(kind, 30, seed=3)
        assert a == s.text(kind, 30, seed=3)
        assert a != s.text(kind, 30, seed=4)
        assert sum(t != " " for t in morse.tokens(a)) >= 30
    groups = s.text("groups", 10, seed=1).split()
    assert all(len(g) == 5 for g in groups)
    with pytest.raises(ValueError, match="unknown text kind"):
        s.text("poetry", 5, seed=1)


def test_call_signs_have_a_figure() -> None:
    rng = np.random.default_rng(0)
    for _ in range(50):
        call = s.call_sign(rng)
        assert any(c.isdigit() for c in call)


def test_machine_timing_is_paris() -> None:
    k = s.key("PARIS PARIS", s.Sending(20.0), seed=1, start_s=0.0)
    dot = 0.06
    # One PARIS is 43 dots of keying, then a 7-dot word gap before the second.
    assert k.chars[0][1] == 0.0
    assert k.chars[4][2] == pytest.approx(43 * dot)
    assert k.chars[5][1] == pytest.approx(50 * dot)
    assert k.end_s == pytest.approx(93 * dot)
    assert k.reference == tuple(morse.tokens("PARIS PARIS"))
    lengths = {round((e - b) / dot, 6) for b, e in k.marks}
    assert lengths == {1.0, 3.0}


def test_farnsworth_stretches_only_the_spacing() -> None:
    sending = s.Sending(25.0, farnsworth_wpm=12.0)
    k = s.key("PARIS PARIS", sending, seed=1, start_s=0.0)
    dot = morse.dot_seconds(25.0)
    # Overall speed 12 WPM: 50 units of PARIS last 5 s.
    assert k.chars[5][1] == pytest.approx(5.0)
    assert {round((e - b) / dot, 6) for b, e in k.marks} == {1.0, 3.0}
    assert s.Sending(20.0, farnsworth_wpm=25.0).spacing_dot_s() == morse.dot_seconds(20.0)


def test_hand_sending_jitters_and_stays_positive() -> None:
    k = s.key("THE QUICK BROWN FOX", s.HAND_POOR, seed=5)
    lengths = np.array([e - b for b, e in k.marks])
    assert np.all(lengths > 0.0)
    machine = s.key("THE QUICK BROWN FOX", s.Sending(), seed=5)
    assert len(set(np.round(lengths, 6))) > len({round(e - b, 6) for b, e in machine.marks})
    assert s.key("E", s.HAND, seed=1).marks == s.key("E", s.HAND, seed=1).marks


def test_envelope_edges_are_raised_cosine() -> None:
    env = s.envelope(((0.01, 0.05),), 1200, rise_ms=4.0)
    on = round(0.01 * FS)
    assert env[on - 1] == 0.0
    assert 0.0 < env[on + 10] < 1.0
    assert env[on + 60] == pytest.approx(1.0)
    assert env[round(0.05 * FS) + 60] == pytest.approx(0.0)
    assert np.all(np.diff(env[on : on + 48]) >= 0.0)


def test_snr_definition() -> None:
    a = s.amplitude_for_snr(0.0)
    noise_in_500 = s.NOISE_RMS**2 * 500.0 / 6000.0
    assert a**2 / 2.0 == pytest.approx(noise_in_500)
    assert s.amplitude_for_snr(10.0) == pytest.approx(a * math.sqrt(10.0))


def test_snr_holds_in_the_rendered_audio() -> None:
    sc = s.Scenario("t", "machine", 7, s.Sending(20.0), snr_db=10.0, n_chars=5)
    r = s.render(sc)
    assert r.keyed is not None
    x = r.audio
    spectrum = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / FS)
    noise_band = spectrum[(f > 2000) & (f < 2500)].sum()
    noise_total = spectrum[(f > 1500) & (f < 6000)].sum() * 6000 / 4500
    assert noise_band / noise_total == pytest.approx(500 / 6000, rel=0.1)


def test_render_kinds() -> None:
    noise = s.render(s.Scenario("n", "noise", 1, snr_db=0.0, duration_s=2.0))
    assert noise.keyed is None
    assert len(noise.audio) == 2 * FS
    assert np.std(noise.audio) == pytest.approx(s.NOISE_RMS, rel=0.05)
    carrier = s.render(s.Scenario("c", "carrier", 1, duration_s=12.0))
    assert np.max(np.abs(carrier.audio[: 4 * FS])) == 0.0
    assert np.max(np.abs(carrier.audio[6 * FS : 7 * FS])) == pytest.approx(s.CLEAN_AMPLITUDE)
    clean = s.render(s.Scenario("m", "machine", 1, n_chars=3))
    assert np.max(np.abs(clean.audio)) == pytest.approx(s.CLEAN_AMPLITUDE, rel=1e-3)
    assert np.max(np.abs(clean.audio[: FS // 2])) == 0.0
    loud = s.render(s.Scenario("m", "level", 1, n_chars=3, level_db=20.0))
    assert np.max(np.abs(loud.audio)) == pytest.approx(10 * s.CLEAN_AMPLITUDE, rel=1e-3)


def test_render_channel_effects() -> None:
    base = s.Scenario("x", "qsb", 2, n_chars=10)
    faded = s.render(s.Scenario("x", "qsb", 2, n_chars=10, fade_hz=0.5))
    plain = s.render(base)
    assert not np.allclose(faded.audio, plain.audio)
    shifted = s.render(s.Scenario("x", "offpitch", 2, n_chars=10, pitch_offset_hz=100.0))
    spectrum = np.abs(np.fft.rfft(shifted.audio))
    f = np.fft.rfftfreq(len(shifted.audio), 1 / FS)
    assert f[np.argmax(spectrum)] == pytest.approx(800.0, abs=5.0)
    qrm = s.render(s.Scenario("x", "qrm-carrier", 2, n_chars=10, qrm=s.Qrm(250.0)))
    spectrum = np.abs(np.fft.rfft(qrm.audio))
    assert f[np.argmax(spectrum)] == pytest.approx(950.0, abs=1.0)
    cw = s.render(s.Scenario("x", "qrm-cw", 2, n_chars=10, qrm=s.Qrm(-200.0, -6.0, 25.0)))
    spectrum = np.abs(np.fft.rfft(cw.audio))
    assert spectrum[np.abs(f - 500.0) < 5.0].max() > 0.1 * spectrum.max()
    drift = s.render(s.Scenario("x", "drift", 2, n_chars=10, drift_hz_per_s=5.0))
    assert not np.allclose(drift.audio, plain.audio)


def test_sets_share_cells_but_not_seeds() -> None:
    dev = s.development_set()
    held = s.heldout_set()
    assert {sc.cell for sc in dev} == {sc.cell for sc in held}
    assert not {sc.seed for sc in dev} & {sc.seed for sc in held}
    assert len({sc.seed for sc in dev}) == len(dev)
    assert max(sc.seed for sc in dev) < s.HELDOUT.seed_base
    assert len(dev) == len(s.build_set(s.DEVELOPMENT)) + len(s.build_set(s.SEEN_HELDOUT))
    assert min(sc.seed for sc in held) == s.HELDOUT.seed_base
    hand = [sc for sc in dev if sc.kind == "hand"]
    assert {sc.text_kind for sc in hand} == {"qso"}
    noise = [sc for sc in held if sc.kind == "noise"]
    assert len(noise) == 4 * s.HELDOUT.noise_seeds
