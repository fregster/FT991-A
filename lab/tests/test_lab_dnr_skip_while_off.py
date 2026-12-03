"""WS10 D10.4 output bound, on the host model: skipping ``lms()`` while DNR is off.

``patches/perf-lms/perf-lms-dnroff.toml`` skips the LMS whenever the latched level is 0.
``analysis/perf/NOTES.md`` section 3.3 derives what that changes: w and e_prev freeze while
DNR is off, the next OFF->ON block runs the LMS on the frozen state instead of the evolved
one, and the reset after that block makes both versions equal again. The output therefore
differs only in the 48 samples of that block, by at most ``g_k * |dy| <= (k * fade_step) * 20``
at sample k (y is clipped to +-10; the fade restarts at 0). Stage A multiplies the output by
3.1622777 after the fade, so its bound carries that factor.

The bound is tight: the stock level-0 step (B[0] = 0.5) drives the weights to |w| of 15 to 60
while DNR is off, so the evolved y sits on a clip rail, and the frozen y can sit on the
other one. Neither is a meaningful signal; both are stale state that the fade suppresses.

This checks the claim on :class:`ft991a_lab.dnr_lms.LmsDnr` for every variant built on
FT-991A code (stock tables, third-party, FTDX10 tables, stage A), over several on/off
patterns and levels, block by block.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pytest

from ft991a_lab import BLOCK_SIZE, signals
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

FS = 12_000
CLIP_SPAN = 20.0  # y and the frozen y both lie in [-10, 10]
FT991A_CODE = [v for v in d.VARIANTS if v.reset is d.Reset.OFF_TO_ON]


class SkipWhileOff(d.LmsDnr):
    """The model with D10.4 applied: no LMS while the latched level is 0."""

    _skip = False

    def process_block(self, block: npt.NDArray[np.float32], level: int) -> npt.NDArray[np.float32]:
        """As stock, except that the LMS is not run when ``level & 0xFFFF == 0``."""
        self._skip = level & 0xFFFF == 0
        return super().process_block(block, level)

    def _lms(
        self, desired: npt.NDArray[np.float32], leak: np.float32, beta: np.float32
    ) -> tuple[npt.NDArray[np.float32], npt.NDArray[np.float32]]:
        if self._skip:  # w and e_prev keep their values; y and e are not used at level 0
            unused = np.zeros(BLOCK_SIZE, dtype=np.float32)
            return unused, unused
        return super()._lms(desired, leak, beta)


def signal(blocks: int, seed: int) -> npt.NDArray[np.float32]:
    """A tone in noise: enough structure for the weights to move while DNR is off."""
    duration = blocks * BLOCK_SIZE / FS
    x = signals.tone(duration, 700.0, 0.5, fs=FS) + 0.3 * signals.white_noise(duration, seed, fs=FS)
    return np.asarray(x[: blocks * BLOCK_SIZE], dtype=np.float32)


# (level, blocks) runs: on, off, on again at another level, short off, ...
PATTERNS = [
    [(0, 40), (4, 60), (0, 80), (9, 50), (0, 3), (15, 20)],
    [(12, 30), (0, 1), (12, 10), (0, 120), (1, 30)],
    [(0, 10), (0x10000, 10), (7, 30), (0, 30), (8, 30)],  # 0x10000 latches as 0
]


def levels(pattern: list[tuple[int, int]]) -> list[int]:
    return [level for level, count in pattern for _ in range(count)]


@pytest.mark.parametrize("variant", FT991A_CODE, ids=lambda v: v.name)
@pytest.mark.parametrize("pattern", PATTERNS)
def test_only_the_first_block_after_off_to_on_differs_within_the_bound(
    variant: d.Variant, pattern: list[tuple[int, int]]
) -> None:
    schedule = levels(pattern)
    x = signal(len(schedule), seed=len(schedule))
    stock, skip = d.LmsDnr(variant), SkipWhileOff(variant)
    gain = float(d.OUTPUT_SCALE_FTDX10) if variant.wrapper_scaling else 1.0
    bound = np.arange(BLOCK_SIZE) * float(variant.fade_step) * CLIP_SPAN * gain
    previous, worst = 0, 0.0
    for k, level in enumerate(schedule):
        block = x[k * BLOCK_SIZE : (k + 1) * BLOCK_SIZE]
        a = stock.process_block(block, level).astype(np.float64)
        b = skip.process_block(block, level).astype(np.float64)
        latched = level & 0xFFFF
        if previous == 0 and latched != 0:  # the OFF->ON block (boot counts as off)
            # float32: g accumulates rounding over 48 additions; out is rounded twice
            slack = 4 * np.spacing(np.maximum(np.abs(a), np.abs(b)).astype(np.float32))
            assert np.all(np.abs(a - b) <= bound * (1 + 1e-4) + slack)
            worst = max(worst, float(np.max(np.abs(a - b))))
        else:
            assert np.array_equal(a, b), f"block {k} differs outside an OFF->ON block"
        previous = latched
    assert worst > 0.0  # the weights did move while off, so the bound was exercised


def test_the_bound_is_minus_47_db_at_most() -> None:
    gain = (BLOCK_SIZE - 1) * float(d.STOCK.fade_step)
    assert 20 * np.log10(gain) == pytest.approx(-46.6, abs=0.1)
    assert (BLOCK_SIZE - 1) * float(d.STAGE_A.fade_step) < gain
