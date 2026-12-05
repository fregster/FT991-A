"""Weight-clamped leaky-LMS DNR, WS5 D5.6: the stock DNR with a hard bound on every weight.

The stock FT-991A DNR (:mod:`ft991a_lab.dnr_lms`, matched to the disassembly) has no
bound on its weights: the leak is its only regulariser. This model adds one operation
after each weight update::

    w[i] = clamp(A·(w[i] + g1·(mu·x[i])), -C, +C)

and nothing else. With ``per_block`` the clamp runs once per 48-sample block, after the
block's last update (cheaper in a hook around the stock routine; the weights can exceed
``C`` within a block). Everything else is the stock code path (pre-filter, ring, 128 taps,
one-sample-delayed update, ±10 clips, fast-start, history copy, reset, fade).

Idea source (idea only; the code is our own, CLAUDE.md rule 5): the Icom IC-7300 DSP
clamps every weight of its two short leaky-LMS stages to ±0.999995 after each update
(``analysis/icom7300/NOTES.md`` §3.2: arithmetic verified, role inferred).

Two further knobs, for the experiments in ``lab/reports/d5.6-dnr-clamp-prestage.md``:

- ``leak_scale`` weakens the leak: ``A' = 1 - (1 - A)/leak_scale`` (computed in float64,
  stored as float32);
- ``step_scale`` multiplies the step table (a stress case for larger steps).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

IC7300_CLAMP: Final = np.float32(0.999995)
"""The idea source's bound (0x3F7FFFAC), as a float32."""


def weaker(leak: np.float32, factor: float) -> np.float32:
    """``1 - (1 - leak)/factor``: the leak with its shrinkage divided by ``factor``."""
    return np.float32(1.0 - (1.0 - float(leak)) / factor)


@dataclass(frozen=True)
class ClampVariant:
    """A base DNR's code path and tables with an optional weight clamp."""

    name: str
    base: d.Variant
    clamp: float | None = None
    """Bound ``C`` on every ``|w[i]|``; ``None`` is the stock (no clamp)."""
    leak_scale: float = 1.0
    step_scale: float = 1.0
    per_block: bool = False
    """Clamp once per 48-sample block, after the block's updates, instead of per update."""

    def tables(self) -> d.Variant:
        """``base`` with the leak and step tables transformed."""
        return replace(
            self.base,
            name=self.name,
            leak=tuple(weaker(a, self.leak_scale) for a in self.base.leak),
            step=tuple(np.float32(b * self.step_scale) for b in self.base.step),
        )


class ClampedDnr(d.LmsDnr):
    """The stock DNR state machine with the per-weight clamp.

    ``clamp_hits`` counts weight updates (tap x sample) that the clamp changed.
    """

    def __init__(self, variant: ClampVariant, *, trace: bool = False) -> None:
        """Boot state, as :class:`ft991a_lab.dnr_lms.LmsDnr`."""
        super().__init__(variant.tables(), trace=trace)
        self.clamp = None if variant.clamp is None else np.float32(variant.clamp)
        self.per_block = variant.per_block
        self.clamp_hits = 0

    def _lms(self, desired: F32, leak: np.float32, beta: np.float32) -> tuple[F32, F32]:
        c = self.clamp
        if c is None:
            return super()._lms(desired, leak, beta)
        if self.per_block:
            y, e = super()._lms(desired, leak, beta)
            self.clamp_hits += int(np.count_nonzero(np.abs(self.weights) > c))
            self.weights = np.clip(self.weights, -c, c)
            return y, e
        y_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        e_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        w = self.weights
        e_prev = self.error_prev
        for n in range(BLOCK_SIZE):
            g1 = np.float32(beta * e_prev)
            x = self.line[n : n + d.TAPS]
            w = leak * (w + g1 * (d.MU * x))
            self.clamp_hits += int(np.count_nonzero(np.abs(w) > c))
            w = np.clip(w, -c, c)
            y = np.clip(np.cumsum(w * x, dtype=np.float32)[-1], -d.CLIP, d.CLIP)
            e_prev = np.clip(np.float32(desired[n] - y), -d.CLIP, d.CLIP)
            y_out[n] = y
            e_out[n] = e_prev
        self.weights = w
        self.error_prev = e_prev
        return y_out, e_out
