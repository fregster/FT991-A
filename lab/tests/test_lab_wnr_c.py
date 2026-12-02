import ctypes
from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, signals, wnr_c, wnr_cost, wnr_report
from ft991a_lab import wiener as w


def test_build_is_cached(tmp_path: Path) -> None:
    first = wnr_c.build(cache_dir=tmp_path)
    stamp = first.stat().st_mtime_ns
    assert wnr_c.build(cache_dir=tmp_path) == first
    assert first.stat().st_mtime_ns == stamp


@pytest.mark.parametrize("mode", wnr_report.MODES)
def test_mode_layouts_and_state_size_match_the_model(mode: int) -> None:
    k = wnr_c.CKernel(mode)
    lay = w.MODES[mode]
    assert k.init_status == 0
    assert lay.steps_per_block == w.STEPS  # the kernel does a frame in one block
    assert k.mode_layout(mode) == (lay.frame, lay.queue)
    assert k.latency() == lay.latency
    # The host's pointer may be 8 bytes (4 on the C674x, which wnr_cost counts).
    pointer = ctypes.sizeof(ctypes.c_void_p)
    assert wnr_cost.state_bytes() <= k.state_size() <= wnr_cost.state_bytes() + 2 * pointer
    assert k.buffers_size() == wnr_cost.buffers_bytes()


def test_invalid_modes() -> None:
    k = wnr_c.CKernel(len(w.MODES))
    assert k.init_status == -1
    assert k.latency() == w.MODES[0].latency  # falls back to mode 0
    assert k.mode_layout(-1) == (0, 0)
    assert k.set_mode(len(w.MODES)) == -1


def test_bypass_and_bad_level() -> None:
    k = wnr_c.CKernel()
    x = signals.white_noise(0.004, seed=1)[:BLOCK_SIZE]
    status, y = k.process_block(x, 0)
    assert status == 0
    assert np.array_equal(y, x.astype(np.float32))
    status, y = k.process_block(x, 16)
    assert status == -1
    assert np.array_equal(y, x.astype(np.float32))


@pytest.mark.parametrize("mode", wnr_report.MODES)
def test_c_kernel_matches_the_model(mode: int) -> None:
    for name, x in wnr_report.agreement_signals(3.0).items():
        a = wnr_report.agree(mode, 15, x)
        assert a.passes, (name, a)


@pytest.mark.parametrize(("old", "new"), [(0, 1), (1, 0)])
def test_switch_is_finite_and_click_free(old: int, new: int) -> None:
    x = wnr_report.agreement_signals(3.0)["white noise, full scale"]
    m = wnr_report.measure_switch(old, new, x)
    assert m.finite
    assert m.largest_step <= m.bound
    assert m.gap_ms == pytest.approx(1000 * w.MODES[new].latency / 12000)


def test_switch_then_matches_a_fresh_kernel() -> None:
    x = signals.white_noise(3.0, seed=5) * 0.3
    k = wnr_c.CKernel(0)
    at = 20
    out = []
    for b in range(len(x) // BLOCK_SIZE):
        if b == at:
            assert k.set_mode(1) == 0
        out.append(k.process_block(x[b * BLOCK_SIZE : (b + 1) * BLOCK_SIZE], 8)[1])
    y = np.concatenate(out)[(at + 1) * BLOCK_SIZE :]
    fresh = w.WienerNr(w.MODES[1]).process(x[(at + 1) * BLOCK_SIZE :], 8)
    settled = w.MODES[1].latency + wnr_c.RAMP
    assert np.all(y[: w.MODES[1].latency] == 0.0)
    diff = np.abs(y[settled:] - fresh[settled : len(y)])
    assert float(np.max(diff)) <= wnr_report.TOLERANCE_PEAK * float(np.max(np.abs(fresh)))


def _same_bits(a: w.F32, b: w.F32) -> bool:
    return a.tobytes() == b.tobytes()


@pytest.mark.parametrize("mode", wnr_report.MODES)
def test_bit_identical_to_the_pre_split_kernel(mode: int) -> None:
    """Issue #95: splitting the state and dropping the spread mode changes no output bit."""
    for x in wnr_report.agreement_signals(3.0).values():
        for level in (1, 8, 15):
            new = wnr_c.CKernel(mode)
            ref = wnr_c.RefKernel(wnr_c.REF_MODES[mode])
            assert new.init_status == ref.init_status == 0
            assert new.latency() == ref.latency()
            assert _same_bits(new.process(x, level), ref.process(x, level))


def test_bit_identical_through_mode_changes_and_bypass() -> None:
    x = wnr_report.agreement_signals(3.0)["white noise, full scale"]
    new = wnr_c.CKernel(0)
    ref = wnr_c.RefKernel(wnr_c.REF_MODES[0])
    mode = 0
    for b in range(len(x) // BLOCK_SIZE):
        if b % 40 == 39:
            mode = 1 - mode
            assert new.set_mode(mode) == ref.set_mode(wnr_c.REF_MODES[mode]) == 0
        level = (0, 3, 15, 16, 9)[b % 5] if b % 90 > 60 else 12
        block = x[b * BLOCK_SIZE : (b + 1) * BLOCK_SIZE]
        status, y = new.process_block(block, level)
        ref_status, ref_y = ref.process_block(block, level)
        assert status == ref_status
        assert _same_bits(y, ref_y)
        assert new.latency() == ref.latency()
