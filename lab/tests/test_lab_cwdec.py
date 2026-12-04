import math

import numpy as np
import pytest

from ft991a_lab import SAMPLE_RATE_HZ, signals
from ft991a_lab import cw_metrics as m
from ft991a_lab import cw_signals as s
from ft991a_lab import cwdec as d

FS = SAMPLE_RATE_HZ


def clean(
    text: str, wpm: float = 20.0, offset_hz: float = 0.0, snr_db: float | None = None
) -> np.ndarray:
    keyed = s.key(text, s.Sending(wpm), seed=1)
    n = round((keyed.end_s + s.TAIL_S) * FS)
    audio = s.keyed_tone(
        s.envelope(keyed.marks, n), pitch_hz=700.0 + offset_hz, amplitude=s.CLEAN_AMPLITUDE
    )
    if snr_db is not None:
        audio = s.keyed_tone(
            s.envelope(keyed.marks, n),
            pitch_hz=700.0 + offset_hz,
            amplitude=s.amplitude_for_snr(snr_db),
        )
        audio = audio + s.NOISE_RMS * signals.white_noise(n / FS, seed=3)
    return audio


def text_of(emissions: list[d.Emission]) -> str:
    return "".join(e.token for e in emissions).strip()


# ---------------------------------------------------------------- filter design
def test_decimator_has_nulls_on_every_alias() -> None:
    h = d.decimator_taps()
    assert len(h) == d.TAPS == 34
    assert h.sum() == pytest.approx(1.0)
    k = np.arange(d.TAPS)
    for f in (1000.0, 2000.0, 3000.0):
        assert abs(np.sum(h * np.exp(-2j * np.pi * f * k / FS))) < 1e-12
    # Pass band within 2.8 dB at 250 Hz.
    at_250 = abs(np.sum(h * np.exp(-2j * np.pi * 250.0 * k / FS)))
    assert 20 * math.log10(at_250) > -2.8


def test_bandpass_selects_the_positive_pitch() -> None:
    c = d.bandpass_taps(700.0)
    k = np.arange(d.TAPS)
    assert abs(np.sum(c * np.exp(-2j * np.pi * 700.0 * k / FS))) == pytest.approx(1.0)
    assert abs(np.sum(c * np.exp(2j * np.pi * 700.0 * k / FS))) < 0.02


def test_equaliser_is_one_at_the_pitch_and_rises_outwards() -> None:
    w = d.afc_equaliser()
    assert w[0] == pytest.approx(1.0)
    assert w[8] > w[1] > 1.0
    assert w[1] == pytest.approx(w[-1])


@pytest.mark.parametrize("bw", d.BW_STEPS_HZ)
def test_channel_filter_is_butterworth(bw: float) -> None:
    def gain(f: float) -> float:
        z = np.exp(1j * 2 * np.pi * f / d.RATE_HZ)
        h = 1.0 + 0j
        for b0, b1, b2, a1, a2 in d.lowpass_sections(bw):
            h *= (b0 + b1 / z + b2 / z**2) / (1 + a1 / z + a2 / z**2)
        return float(abs(h))

    assert gain(0.0) == pytest.approx(1.0)
    assert gain(bw / 2) == pytest.approx(1 / math.sqrt(2), rel=1e-6)
    assert 20 * math.log10(gain(min(2 * bw, 450.0))) < -30.0


def test_bandwidth_must_be_a_menu_step() -> None:
    with pytest.raises(ValueError, match="bandwidth"):
        d.lowpass_sections(75.0)


# ---------------------------------------------------------------- clustering helpers
def test_median_and_two_means() -> None:
    assert d.median([3.0, 1.0, 2.0]) == 2.0
    assert d.median([4.0, 1.0, 2.0, 3.0]) == 2.5
    assert d.two_means([60.0, 62.0, 180.0, 178.0]) == pytest.approx((61.0, 179.0))
    assert d.two_means([5.0, 5.0]) == (5.0, 5.0)


def test_timing_two_clusters_and_single_clusters() -> None:
    t = d._Timing()  # noqa: SLF001
    for mark in (60.0, 180.0, 60.0, 180.0):
        t.learn_mark(mark)
    assert (t.dot, t.dash) == pytest.approx((60.0, 180.0))
    # Only dots: the dash follows at 1:3 when the old one is too close.
    t = d._Timing(dot=60.0, dash=100.0)  # noqa: SLF001
    t.learn_mark(60.0)
    assert t.dash == pytest.approx(180.0)
    t = d._Timing(dot=60.0, dash=200.0)  # noqa: SLF001
    t.learn_mark(60.0)
    assert t.dash == pytest.approx(200.0)
    # Only dashes: the dot follows at 1:3 when the old one is too close.
    t = d._Timing(dot=100.0, dash=180.0)  # noqa: SLF001
    t.learn_mark(180.0)
    assert t.dot == pytest.approx(60.0)
    t = d._Timing(dot=40.0, dash=180.0)  # noqa: SLF001
    t.learn_mark(180.0)
    assert t.dot == pytest.approx(40.0)


def test_timing_gaps_and_word_threshold() -> None:
    t = d._Timing()  # noqa: SLF001
    assert t.word_gap == 5 * d.INITIAL_DOT_MS
    for g in (60.0, 60.0, 60.0):
        t.learn_gap(g)
    assert t.element_gap == 60.0
    t.learn_gap(10_000.0)  # a pause: not learnt
    assert t.long_gaps == []
    for g in (180.0, 180.0, 180.0):
        t.learn_gap(g)
    assert t.word_gap == pytest.approx(300.0)  # one cluster: 5/3 of the character gap
    t.learn_gap(420.0)
    t.learn_gap(420.0)
    assert t.word_gap == pytest.approx(d.harmonic(180.0, 420.0))
    assert d.harmonic(1.0, 3.0) == pytest.approx(1.5)
    # Before warm-up a dash is a mark longer than two element gaps.
    assert t.is_dash(130.0)
    assert not t.is_dash(110.0)


# ---------------------------------------------------------------- decoding
def test_decodes_clean_machine_cw() -> None:
    text = "CQ CQ DE G0ABC G0ABC K"
    assert text_of(d.decode(clean(text))) == text


@pytest.mark.parametrize("wpm", [15.0, 30.0])
def test_decodes_other_speeds_and_estimates_wpm(wpm: float) -> None:
    text = "PARIS PARIS PARIS PARIS"
    dec = d.CwDecoder()
    out = dec.process(clean(text, wpm=wpm))
    assert text_of(out) == text
    assert dec.wpm == pytest.approx(wpm, rel=0.1)


def test_block_size_does_not_change_the_output() -> None:
    audio = clean("TEST DE AB1CD", snr_db=10.0)
    whole = d.decode(audio)
    assert d.decode(audio, block=48) == whole
    assert d.decode(audio, block=7) == whole
    assert text_of(whole) == "TEST DE AB1CD"


def test_afc_follows_an_off_pitch_signal() -> None:
    dec = d.CwDecoder()
    out = dec.process(clean("VVV VVV VVV TEST", offset_hz=100.0, snr_db=10.0))
    assert dec.afc_offset_hz == pytest.approx(100.0, abs=5.0)
    assert text_of(out) == "VVV VVV VVV TEST"
    off = d.CwDecoder(d.Config(afc=False))
    off.process(clean("VVV", offset_hz=100.0))
    assert off.afc_offset_hz == 0.0


def test_afc_does_not_lock_on_silence() -> None:
    dec = d.CwDecoder(d.Config(afc_margin_db=-100.0))
    assert dec.process(np.zeros(FS)) == []
    assert dec.afc_offset_hz == 0.0


def test_noise_and_a_carrier_print_nothing() -> None:
    noise = s.render(s.Scenario("n", "noise", 1, snr_db=0.0, duration_s=20.0))
    assert d.decode(noise.audio) == []
    carrier = s.render(s.Scenario("c", "carrier", 1, snr_db=20.0, duration_s=12.0))
    assert d.decode(carrier.audio) == []


def elements(pattern: str) -> list[bool]:
    return [e == "-" for e in pattern]


def test_split_decode() -> None:
    assert d.split_decode(elements("." * 8), [60.0] * 7) == ["<HH>"]
    # "0M" run together (seven dashes): split at the longest gap.
    gaps = [60.0, 60.0, 60.0, 60.0, 110.0, 60.0]
    assert d.split_decode(elements("-------"), gaps) == ["0", "M"]
    # Undefined, and a part is still undefined after the split.
    # Nine dashes split into "-----" (0) and "----" (undefined).
    assert d.split_decode(elements("-" * 9), [60.0] * 4 + [100.0] + [60.0] * 3) == []
    # Undefined, and no gaps to split at (the cold-start replay of a reset pattern).
    assert d.split_decode(elements("......"), []) == []
    assert d.split_decode(elements("." * 9), [60.0] * 8) == ["E", "<HH>"]


def test_unknown_and_overlong_patterns_are_dropped() -> None:
    dec = d.CwDecoder(d.Config(quality_min=0.0))
    dec._elements = elements("......")  # noqa: SLF001
    assert dec._emit_char() == []  # noqa: SLF001
    for _ in range(d.MAX_ELEMENTS + 1):
        dec._add_element(True)  # noqa: SLF001, FBT003
    assert len(dec._elements) == 1  # noqa: SLF001


def test_a_long_mark_resets_and_a_moderately_long_one_is_learnt() -> None:
    dec = d.CwDecoder()
    dash = dec.timing.dash
    assert dec._mark_ended(3.0 * dash) == []  # noqa: SLF001
    assert len(dec.timing.marks) == 1
    assert dec._mark_ended(20.0 * dash) == []  # noqa: SLF001
    assert len(dec.timing.marks) == 1
    assert dec._events[-1] == d.RESET  # noqa: SLF001


def test_a_full_buffer_forces_warm_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(d, "MAX_EVENTS", 3)
    dec = d.CwDecoder(d.Config(quality_min=0.0))
    dec._reset_pattern()  # noqa: SLF001
    assert dec._mark_ended(40.0) == []  # noqa: SLF001
    assert dec._gap_ended(150.0) == ["E"]  # noqa: SLF001
    assert dec._warm  # noqa: SLF001


def test_squelch_cut_mark_and_cool_down() -> None:
    dec = d.CwDecoder()
    dec._samples = d.SETTLE_MS  # noqa: SLF001
    dec._noise, dec._peak = 1.0, 10.0  # noqa: SLF001
    dec._warm, dec._open, dec._key = True, True, True  # noqa: SLF001
    dec._elements = elements("-.")  # noqa: SLF001
    dec.spectral_open = False
    assert dec._sample(10.0) == []  # noqa: SLF001
    assert (dec._key, dec._elements) == (False, [])  # noqa: SLF001
    for _ in range(d.COOL_MS + 1):
        dec._sample(1.0)  # noqa: SLF001
    assert not dec._warm  # noqa: SLF001


def test_word_spaces_are_emitted_once() -> None:
    out = d.decode(clean("AB CD EF GH IJ"))
    assert m.normalise([e.token for e in out]).count(" ") == 4


def test_fast_cw_after_acquisition() -> None:
    # Known limitation (lab/reports/cwdec-dev.md): at 40 WPM the first character can be
    # lost while the trackers settle; the rest must be exact.
    dec = d.CwDecoder()
    out = text_of(dec.process(clean("PARIS PARIS PARIS PARIS", wpm=40.0)))
    assert out.endswith("ARIS PARIS PARIS PARIS")
    assert dec.wpm == pytest.approx(40.0, rel=0.1)


def test_one_short_gap_does_not_lock_the_element_gap() -> None:
    # A noise dropout of 24 ms at the start must not lock 60 ms element gaps out.
    t = d._Timing()  # noqa: SLF001
    for mark in (60.0, 180.0, 60.0, 180.0):
        t.learn_mark(mark)
    for gap in (24.0, 60.0, 60.0, 60.0, 60.0):
        t.learn_gap(gap)
    assert t.element_gap == 60.0
    assert t.char_gap == 120.0


def test_an_overlong_mark_is_clipped_once_warm() -> None:
    t = d._Timing()  # noqa: SLF001
    for mark in (60.0, 180.0) * 4:
        t.learn_mark(mark)
    t.learn_mark(400.0)
    assert t.marks[-1] == pytest.approx(d.MARK_STEP * 180.0)


def test_speed_is_free_of_a_threshold_bias() -> None:
    dec = d.CwDecoder()
    # 20 WPM (60 ms units) seen through a threshold that adds 10 ms to every mark.
    dec.timing.dot, dec.timing.dash, dec.timing.element_gap = 70.0, 190.0, 50.0
    assert dec.wpm == pytest.approx(20.0)


def test_noise_that_fits_no_cluster_prints_nothing() -> None:
    dec = d.CwDecoder()
    dec._warm = True  # noqa: SLF001
    for mark in (60.0, 180.0) * 4:
        dec.timing.learn_mark(mark)
    for mark in (120.0, 40.0, 500.0, 10.0) * 3:
        dec._mark_ended(mark)  # noqa: SLF001
        dec._gap_ended(25.0)  # noqa: SLF001
    assert dec.quality < dec.config.quality_min
    dec._elements = elements(".-")  # noqa: SLF001
    assert dec._emit_char() == []  # noqa: SLF001
    assert d.CwDecoder().quality == d.QUALITY_START


def test_an_onset_is_dated_from_the_usual_level() -> None:
    dec = d.CwDecoder()
    dec._crossed = 4  # noqa: SLF001
    assert dec._onset_shift() == 4.0  # noqa: SLF001
    dec._crossed = -1  # noqa: SLF001
    dec._peak, dec._noise = 0.0, 0.0  # noqa: SLF001
    assert dec._onset_shift() == 0.0  # noqa: SLF001
    dec._peak, dec._noise, dec._onset, dec._smooth_ms = 1.0, 0.0, 0.25, 10  # noqa: SLF001
    usual = dec.config.threshold + 0.5 * dec.config.hysteresis
    assert dec._onset_shift() == pytest.approx((usual - 0.25) * 10.0)  # noqa: SLF001
