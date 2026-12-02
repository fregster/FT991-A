"""The DNR model reproduces the behaviour documented in analysis/dsp and analysis/ftdx10 NOTES."""

from dataclasses import replace

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, metrics, signals
from ft991a_lab import dnr_lms as d

FS = 12_000


def run(variant: d.Variant, x: np.ndarray, level: int) -> tuple[np.ndarray, d.LmsDnr]:
    dnr = d.LmsDnr(variant, trace=True)
    return dnr.process(x, level).astype(np.float64), dnr


def test_tables_match_the_notes() -> None:
    # analysis/ftdx10/out/dnr_compare.txt as summarised in analysis/ftdx10/NOTES.md §3.1
    assert [round(float(a), 5) for a in d.STOCK_LEAK[1:9]] == [
        0.9971, 0.9971, 0.9971, 0.995, 0.996, 0.9965, 0.997, 0.9975,
    ]  # fmt: skip
    assert [round(float(b), 2) for b in d.FTDX10_STEP[1:5]] == [0.92, 0.87, 0.82, 0.77]
    ramp = np.diff(np.asarray(d.FTDX10_LEAK[1:9], dtype=np.float64))
    assert np.allclose(ramp, -5e-5, atol=2e-7)  # the linear -5e-5/level ramp
    assert d.FTDX10_LEAK[9:] == d.STOCK_LEAK[9:]
    assert d.FTDX10_STEP[5:] == d.STOCK_STEP[5:]
    # third-party = FTDX10 with level 2 (A and B) and level 6 (A) left at stock
    for level in range(17):
        leak_missed = level in {2, 6}
        assert d.THIRD_PARTY_LEAK[level] == (
            d.STOCK_LEAK[level] if leak_missed else d.FTDX10_LEAK[level]
        )
        assert d.THIRD_PARTY_STEP[level] == (
            d.STOCK_STEP[level] if level == 2 else d.FTDX10_STEP[level]
        )
    assert float(d.FADE_STEP_FTDX10) == pytest.approx(5e-5)
    assert float(d.STOCK.fade_step) == pytest.approx(1e-4)


def test_prefilter_is_an_elliptic_lowpass() -> None:
    dnr = d.LmsDnr(d.STOCK)
    impulse = np.zeros(86 * BLOCK_SIZE, dtype=np.float32)
    impulse[0] = 1.0
    h = np.concatenate([dnr.prefilter(b) for b in impulse.reshape(-1, BLOCK_SIZE)])
    f = np.fft.rfftfreq(len(h), 1 / FS)
    gain_db = 20 * np.log10(np.abs(np.fft.rfft(h.astype(np.float64))) + 1e-12)
    passband = gain_db[f <= 2800]
    assert passband.max() < 0.05
    assert passband.min() > -0.6
    assert gain_db[f >= 2950].max() < -40.0
    assert gain_db[f >= 3000].max() < -90.0


def test_desired_signal_is_delayed_by_31() -> None:
    dnr = d.LmsDnr(d.STOCK)
    ramp = np.arange(1, 97, dtype=np.float32)
    out = np.concatenate([dnr.delay(ramp[:48]), dnr.delay(ramp[48:])])
    assert np.array_equal(out[31:], ramp[:-31])
    assert np.all(out[:31] == 0.0)


@pytest.mark.parametrize("variant", d.VARIANTS, ids=lambda v: v.name)
def test_level_zero_is_bypass(variant: d.Variant) -> None:
    x = (0.1 * signals.white_noise(1.0, seed=1)).astype(np.float32)
    out = d.LmsDnr(variant).process(x, 0)
    assert np.array_equal(out, x[: len(out)])


def test_level_is_clamped_like_the_firmware() -> None:
    x = 0.05 * signals.white_noise(0.5, seed=2)
    a, _ = run(d.STOCK, x, 15)
    b, _ = run(d.STOCK, x, 99)  # >= 16 uses level 15's tables
    assert np.array_equal(a, b)
    c, _ = run(d.STOCK, x, 0x10000)  # a 16-bit parameter: wraps to 0 = off
    assert np.array_equal(c, x[: len(c)].astype(np.float32))


def test_fade_in_rate_after_off_to_on() -> None:
    x = 0.01 * signals.white_noise(2.0, seed=3)
    _, stock = run(d.STOCK, x, 5)
    fade = np.asarray(stock.trace.fade if stock.trace else [])
    # first block: the OFF->ON reset zeroes g after that block's LMS, so the ramp starts
    # in block 0 from 0; 1e-4/sample reaches 1.0 after 10000 samples (0.83 s)
    assert fade[0] == 0.0
    assert fade[1] == pytest.approx(48e-4, rel=1e-3)
    assert int(np.argmax(fade >= 1.0)) == pytest.approx(10_000 / 48 + 1, abs=1)
    _, ftdx = run(d.FTDX10_TABLES_UNSCALED, x, 5)
    fade = np.asarray(ftdx.trace.fade if ftdx.trace else [])
    assert int(np.argmax(fade >= 1.0)) == pytest.approx(20_000 / 48 + 1, abs=1)


@pytest.mark.parametrize(
    ("variant", "kick_blocks"),
    [(d.STOCK, 1 + 24_000 // 48), (d.FTDX10_TABLES_UNSCALED, 1 + 15_000 // 48 + 1)],
    ids=["stock", "ftdx10"],
)
def test_fast_start_kick(variant: d.Variant, kick_blocks: int) -> None:
    x = 0.01 * signals.white_noise(3.5, seed=4)
    _, dnr = run(variant, x, 10)
    beta = np.asarray(dnr.trace.beta if dnr.trace else [])
    full = float(variant.step[10])
    steady = float(np.float32(d.STEADY_STEP_SCALE * variant.step[10]))
    # boot counter is 0 (one kick block), then the OFF->ON reset restarts the count
    assert np.sum(beta == full) == kick_blocks
    assert np.all(beta[kick_blocks:] == steady)
    _, low = run(variant, x[:4800], 7)  # levels below 8 never kick
    assert set(low.trace.beta if low.trace else []) == {float(np.float32(0.2 * variant.step[7]))}


def test_regressor_contains_the_desired_sample() -> None:
    # Without leakage the predictor heads for a (band-limited) identity at tap 97: it
    # reproduces d = f[n-31] from the window, so the error falls far below the signal.
    # With the stock leak at this low level the weights are shrunk almost to zero and the
    # error is about the whole of d.
    def tail_error(variant: d.Variant) -> tuple[float, d.LmsDnr]:
        _, dnr = run(variant, 0.01 * signals.white_noise(6.0, seed=5), 5)
        err = np.concatenate(dnr.trace.error[-50:] if dnr.trace else [])
        return signals.rms(err.astype(np.float64)), dnr

    no_leak = replace(d.STOCK, leak=tuple(np.float32(1.0) for _ in range(17)))
    err_identity, dnr = tail_error(no_leak)
    err_leaky, _ = tail_error(d.STOCK)
    assert err_identity < 0.4 * err_leaky
    assert int(np.argmax(np.abs(dnr.weights))) in {96, 97, 98}
    assert float(np.sum(dnr.weights)) == pytest.approx(1.0, abs=0.2)  # DC gain


def test_ale_passes_a_tone_and_reduces_broadband_noise() -> None:
    clean = 0.03 * signals.am_carrier(8.0, 700.0)
    noisy, _ = signals.mix_at_snr(clean, signals.white_noise(8.0, seed=6), 0.0)
    out, _ = run(d.STOCK, noisy, 5)
    tail = slice(3 * FS, len(out))
    gain = metrics.snr_db(clean[tail], out[tail]) - metrics.snr_db(
        clean[tail], noisy[tail], metrics.Alignment(0, 1.0)
    )
    assert gain > 10.0
    delay = metrics.align(clean[tail], out[tail]).delay
    assert delay % round(FS / 700) == 35 % round(FS / 700)  # 31 + 4 (pre-filter), modulo a period


def test_output_is_bounded_by_the_clip() -> None:
    x = 30.0 * signals.white_noise(2.5, seed=7)
    for variant in (d.STOCK, d.STAGE_A):
        out, dnr = run(variant, x, 1)
        tail = out[2 * FS :]  # after the fade-in the output is the clipped prediction
        assert np.max(np.abs(tail)) <= d.clip_level(variant) * (1 + 1e-6)
        assert max(dnr.trace.max_abs_weight if dnr.trace else []) > 1.0  # it diverged


def test_clip_level() -> None:
    assert d.clip_level(d.STOCK) == 10.0
    assert d.clip_level(d.STAGE_A) == pytest.approx(31.622777)
    assert d.clip_level(d.FTDX10_NATIVE) == pytest.approx(31.622777)


def test_stage_a_wrapper_matches_the_ftdx10() -> None:
    clean = 0.02 * signals.voice_like(6.0, seed=8)
    noisy, _ = signals.mix_at_snr(clean, signals.white_noise(6.0, seed=9), 5.0)
    a, _ = run(d.STAGE_A, noisy, 4)
    b, _ = run(d.FTDX10_NATIVE, noisy, 4)
    tail = slice(3 * FS, len(a))
    # differences: FT-991A copies 127 history samples (FTDX10 128) and resets differently
    assert metrics.snr_db(b[tail], a[tail], metrics.Alignment(0, 1.0)) > 20.0


def test_ftdx10_resets_while_off() -> None:
    x = (0.01 * signals.white_noise(0.2, seed=10)).astype(np.float32)
    dnr = d.LmsDnr(d.FTDX10_NATIVE)
    dnr.process(x, 3)
    assert dnr.weights[0] != 0.0
    dnr.fade = np.float32(0.5)
    dnr.process_block(x[:48], 0)
    assert np.all(dnr.weights == 0.0)
    assert np.all(dnr.line == 0.0)
    assert dnr.fade == 0.0
    assert dnr.counter == 0
    dnr.process_block(x[:48], 0)  # w[0] stays 0 right after a reset: no second reset
    assert dnr.counter == 15_000


def test_stock_resets_only_off_to_on() -> None:
    x = (0.01 * signals.white_noise(0.2, seed=11)).astype(np.float32)
    dnr = d.LmsDnr(d.STOCK)
    dnr.process(x, 3)
    before = dnr.weights.copy()
    dnr.process_block(x[:48], 5)  # level change between two on-levels: no reset
    assert not np.array_equal(dnr.weights, np.zeros_like(before))
    dnr.process_block(x[:48], 0)
    assert dnr.previous_level == 0
    line = dnr.line.copy()
    dnr.process_block(x[48:96], 5)  # OFF -> ON
    assert np.all(dnr.weights == 0.0)
    assert dnr.fade > 0.0  # reset to 0, then raised by this block's cross-fade
    assert not np.array_equal(dnr.line, np.zeros_like(line))  # history is kept


def test_history_copy_leaves_a_zero_in_the_ft991a_line() -> None:
    x = 0.1 * signals.white_noise(0.1, seed=12)
    _, stock = run(d.STOCK, x, 3)
    _, ftdx = run(d.FTDX10_NATIVE, x, 3)
    assert stock.line[127] == 0.0
    assert ftdx.line[127] != 0.0


def test_process_handles_partial_and_empty_input() -> None:
    dnr = d.LmsDnr(d.STOCK)
    assert len(dnr.process(np.zeros(100), 3)) == 96
    assert len(dnr.process(np.zeros(10), 3)) == 0
    assert d.LmsDnr(d.STOCK).trace is None
