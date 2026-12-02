import ctypes
from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, dnf_c, signals
from ft991a_lab import dnf as m

DURATION_S = 6.0  # past the 5 s retune in the hop signal


def test_build_is_cached(tmp_path: Path) -> None:
    first = dnf_c.build(cache_dir=tmp_path)
    stamp = first.stat().st_mtime_ns
    assert dnf_c.build(cache_dir=tmp_path) == first
    assert first.stat().st_mtime_ns == stamp


def test_layout_and_power_up_state() -> None:
    k = dnf_c.CDnf()
    assert k.state_size() == ctypes.sizeof(dnf_c.State)
    assert k.state.on == 0
    assert k.state.gain == 0.0
    assert k.state.speed == dnf_c.SPEED_INDEX["normal"]


@pytest.mark.parametrize("speed", list(dnf_c.SPEEDS))
def test_speed_constants_equal_the_model(speed: str) -> None:
    k = dnf_c.CDnf(speed)
    p = dnf_c.params(speed)
    assert np.float32(k.state.mu) == p.mu
    assert np.float32(k.state.leak) == p.leak


def test_normal_speed_is_the_model_default() -> None:
    p = dnf_c.params("normal")
    assert (p.mu, p.leak) == (m.FTX_MU, m.FTX_LEAK)
    assert (p.taps, p.delay, p.power_floor) == (64, 128, m.FTX_POWER_FLOOR)
    assert not p.interpolate


def test_bad_speed_and_bad_setting() -> None:
    k = dnf_c.CDnf()
    assert k.set_speed(3) == -1
    assert k.state.speed == dnf_c.SPEED_INDEX["normal"]
    x = signals.white_noise(0.004, seed=1)[:BLOCK_SIZE]
    for on in (2, -1):
        status, y = k.process_block(x, on)
        assert status == -1
        assert np.array_equal(y, x.astype(np.float32))
    status, y = k.process_block(x, 0)
    assert status == 0
    assert np.array_equal(y, x.astype(np.float32))


@pytest.mark.parametrize("speed", list(dnf_c.SPEEDS))
def test_c_kernel_matches_the_model(speed: str) -> None:
    for name, x in dnf_c.agreement_signals(DURATION_S).items():
        a = dnf_c.agree(x, speed)
        assert a.passes, (speed, name, a)


def test_switching_on_off_and_speed_mid_stream_matches_the_model() -> None:
    x = dnf_c.agreement_signals(DURATION_S)["voice + 1 kHz at -30 dBFS"]
    blocks = len(x) // BLOCK_SIZE
    # block index -> (on, speed): on, speed changes, off, on again (restart), fast
    schedule = {0: (1, "normal"), 300: (1, "slow"), 500: (0, "slow"), 520: (1, "slow")}
    schedule[900] = (1, "fast")
    model = m.FtxDnf(dnf_c.params("normal"))
    kernel = dnf_c.CDnf("normal")
    ref = np.zeros(blocks * BLOCK_SIZE, dtype=np.float32)
    out = np.zeros_like(ref)
    on, speed = schedule[0]
    for b in range(blocks):
        on, speed = schedule.get(b, (on, speed))
        model.params = dnf_c.params(speed)
        assert kernel.set_speed(dnf_c.SPEED_INDEX[speed]) == 0
        span = slice(b * BLOCK_SIZE, (b + 1) * BLOCK_SIZE)
        ref[span] = model.process_block(x[span], bool(on))
        _, out[span] = kernel.process_block(x[span], on)
    assert dnf_c.compare(ref, out).passes
    off = slice(500 * BLOCK_SIZE, 520 * BLOCK_SIZE)
    assert np.array_equal(out[off], x[off].astype(np.float32))  # off is a copy
    assert out[520 * BLOCK_SIZE] == np.float32(x[520 * BLOCK_SIZE])  # restart fades from dry


def test_compare_flags_a_difference() -> None:
    ref = np.sin(np.arange(480) / 10.0)
    assert dnf_c.compare(ref, ref).passes
    worse = dnf_c.compare(ref, ref * (1.0 + 1e-3))
    assert not worse.passes
    assert worse.rms_error_db == pytest.approx(-60.0, abs=0.1)
