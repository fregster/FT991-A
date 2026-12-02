import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, metrics, signals
from ft991a_lab import dnf as m

FS = 12_000


def _tone_db(y: np.ndarray, freq: float, start: int) -> float:
    t = np.arange(start, len(y)) / FS
    basis = np.stack([np.sin(2 * np.pi * freq * t), np.cos(2 * np.pi * freq * t)], 1)
    coef, *_ = np.linalg.lstsq(basis, y[start:].astype(np.float64), rcond=None)
    return float(20 * np.log10(np.hypot(*coef)))


def test_interpolation_filter_is_the_dnr_low_pass_at_24_khz() -> None:
    state = np.zeros((6, 2), dtype=np.float32)
    t = np.arange(4800) / 24_000
    for freq, low, high in ((1000.0, -0.6, 0.1), (5000.0, -0.6, 0.1), (7000.0, -200.0, -90.0)):
        state[:] = 0.0
        y = m.biquad_cascade(np.sin(2 * np.pi * freq * t).astype(np.float32), state)
        level = 20 * np.log10(np.max(np.abs(y[2400:])))
        assert low < level < high, (freq, level)


def test_stock_fixed_path_is_a_delay() -> None:
    x = 0.1 * signals.band_limit(signals.white_noise(1.0, seed=5), 100.0, 2500.0)
    y = m.StockDnf(adapt=False).process(x)
    # 255 samples at 24 kHz plus the low-pass: about 129 at 12 kHz, gain about -0.5 dB
    a = metrics.align(x, y.astype(np.float64), 256)
    assert a.delay in range(126, 132)
    assert 0.85 < a.gain < 1.0


def test_stock_notches_a_loud_tone_and_keeps_bank_gains_complementary() -> None:
    x = signals.tone(3.0, 1000.0, 0.1) + 0.001 * signals.white_noise(3.0, seed=1)
    dnf = m.StockDnf()
    y = dnf.process(x)
    assert _tone_db(y, 1000.0, 2 * FS) < _tone_db(x, 1000.0, 2 * FS) - 40
    assert dnf.banks[0].gain + dnf.banks[1].gain == pytest.approx(1.0)


def test_stock_hand_over_cycles_through_its_states() -> None:
    dnf = m.StockDnf(adapt=False)
    block = np.zeros(BLOCK_SIZE)
    seen = []
    for _ in range(1400):
        dnf.process_block(block, True)  # noqa: FBT003
        seen.append(dnf.phase)
    assert seen[:3] == [1, 2, 2]
    assert 3 in seen
    assert seen[-1] == 2  # back round to adapting the other bank
    assert dnf.toggle == 0
    assert dnf.banks[0].gain == 1.0
    assert dnf.banks[1].gain == 0.0
    dnf.phase = 4
    dnf.process_block(block, True)  # noqa: FBT003
    assert dnf.phase == 0


def test_stock_on_off_and_clip() -> None:
    dnf = m.StockDnf()
    x = np.full(BLOCK_SIZE, 0.95)
    off = dnf.process_block(x, False)  # noqa: FBT003
    assert np.all(off == np.float32(0.9))  # clipped even when off
    assert dnf.leak == m.LEAK_OVERLOAD
    dnf.banks[0].weights[:] = 1.0
    dnf.process_block(np.zeros(BLOCK_SIZE), True)  # noqa: FBT003 - switching on resets
    assert not np.any(dnf.banks[0].weights)
    assert dnf.leak == m.LEAK
    dnf.process_block(np.zeros(BLOCK_SIZE), False)  # noqa: FBT003
    assert dnf.latch == 0


def test_stock_bank_slow_step_and_gain_clamps() -> None:
    bank = m.StockBank(blocks=m.FAST_BLOCKS, gain=np.float32(0.99), delta=np.float32(0.1))
    u = np.full(96, 0.01, dtype=np.float32)
    bank.process(u, m.LEAK)
    assert bank.blocks == m.FAST_BLOCKS
    assert bank.gain == 1.0
    bank.delta = np.float32(-0.1)
    bank.process(u, m.LEAK)
    assert bank.gain == 0.0


@pytest.mark.parametrize("params", [m.FtxParams(), m.FTX_12K])
def test_ftx_notches_and_fades_in_from_dry(params: m.FtxParams) -> None:
    x = signals.tone(4.0, 1000.0, 0.03) + 0.001 * signals.white_noise(4.0, seed=2)
    dnf = m.FtxDnf(params)
    y = dnf.process(x)
    assert y[0] == np.float32(x[0])  # the fade starts from the dry input
    assert dnf.gain == 1.0
    assert _tone_db(y, 1000.0, 3 * FS) < _tone_db(x, 1000.0, 3 * FS) - 30


def test_ftx_off_passes_and_on_resets() -> None:
    dnf = m.FtxDnf()
    x = signals.white_noise(0.004, seed=3)[:BLOCK_SIZE]
    assert np.array_equal(dnf.process_block(x, False), x.astype(np.float32))  # noqa: FBT003
    dnf.process(signals.white_noise(0.1, seed=4))
    assert dnf.gain > 0.0
    dnf.process_block(x, False)  # noqa: FBT003
    dnf.process_block(x, True)  # noqa: FBT003
    assert dnf.gain == pytest.approx(BLOCK_SIZE * m.FTX_FADE_STEP)
