from pathlib import Path

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, signals, wnr_c, wnr_cost, wnr_report
from ft991a_lab import wiener as w


def test_build_is_cached(tmp_path: Path) -> None:
    first = wnr_c.build(256, 5, cache_dir=tmp_path)
    stamp = first.stat().st_mtime_ns
    assert wnr_c.build(256, 5, cache_dir=tmp_path) == first
    assert first.stat().st_mtime_ns == stamp


@pytest.mark.parametrize(("frame", "steps"), wnr_report.CONFIGS)
def test_layout_and_state_size_match_the_model(frame: int, steps: int) -> None:
    k = wnr_c.CKernel(frame, steps)
    lay = w.layout(frame, steps)
    assert k.info("wnr_frame") == frame
    assert k.info("wnr_steps_per_block") == steps
    assert k.info("wnr_queue") == lay.queue
    assert k.info("wnr_latency") == lay.latency
    assert k.info("wnr_state_size") == wnr_cost.state_bytes(lay)


def test_bypass_and_bad_level() -> None:
    k = wnr_c.CKernel()
    x = signals.white_noise(0.004, seed=1)[:BLOCK_SIZE]
    status, y = k.process_block(x, 0)
    assert status == 0
    assert np.array_equal(y, x.astype(np.float32))
    status, y = k.process_block(x, 16)
    assert status == -1
    assert np.array_equal(y, x.astype(np.float32))


@pytest.mark.parametrize(("frame", "steps"), [(512, 1), (256, 3)])
def test_c_kernel_matches_the_model(frame: int, steps: int) -> None:
    for name, x in wnr_report.agreement_signals(3.0).items():
        a = wnr_report.agree(frame, steps, 15, x)
        assert a.passes, (name, a)
