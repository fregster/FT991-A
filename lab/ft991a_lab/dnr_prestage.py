"""A short, fast adaptive pre-stage ahead of the stock 128-tap DNR, WS5 D5.6.

The pre-stage is an adaptive line enhancer (ALE): a ``taps``-long normalised leaky-LMS
predictor of the pre-filtered signal ``f`` from its own past, ``delay`` samples back.
Per sample ``n`` (float32; ``r`` is ``f[n-delay-taps+1 .. n-delay]``)::

    ys  = w · r                         # prediction: the predictable (tonal) part of f[n]
    es  = f[n] - ys                     # the unpredictable part
    g   = step · es / (r · r + floor)   # normalised step; current error, not delayed
    w   = clamp(leak·w + g·r, ±clamp)

Its output is available at sample ``n`` from samples up to ``n-1``: the pre-stage adds
no latency. Two topologies:

- :attr:`Topology.FEED`: ``ys`` replaces the long stage's input. The long stage sees an
  already enhanced signal.
- :attr:`Topology.CASCADE`: the long stage works on ``es`` (what the short stage could not
  predict), and the short stage's prediction is added back to the long stage's output,
  delayed to line up with it. This is the shape of the idea source.

And two placements:

- :attr:`Placement.ENTRY` (:class:`EntryPrestageDnr`, the buildable one): the pre-stage runs
  on the DNR's input block *before* the stock DNR entry, so the stock routine, its
  pre-filter, ring and LMS loop are untouched. In CASCADE the add-back delay is a whole
  number of samples (:data:`ADDBACK_DELAY`, the stock DNR's measured delay); the stock
  pre-filter's group delay is not an integer, so the two paths are only approximately in
  step.
- :attr:`Placement.INSIDE` (:class:`PrestageDnr`, model only): between the stock pre-filter
  and the delay ring, where the CASCADE add-back can use a second 32-entry ring exactly in
  step with the desired signal. It needs code inside the stock routine, so it is a
  reference for what ENTRY loses, not a build proposal.

Idea source (ideas only; the code is our own, CLAUDE.md rule 5): the Icom IC-7300 DSP runs
two cascaded ~23-tap leaky-LMS stages, the second driven by the first's error, with a
very weak leak (0.999995, in double precision), steps 0.05 and 0.16/0.25/0.35, and a
±0.999995 clamp on every weight (``analysis/icom7300/NOTES.md`` §3.2: arithmetic verified,
roles inferred). The idea source's steps are un-normalised in an unknown input scaling, so
they do not carry over as numbers; this pre-stage normalises its step (as WS11's NLMS
does) so that the sweep in the report is level-independent.

The long stage is :class:`ft991a_lab.dnr_lms.LmsDnr` unchanged (any stock-code variant).
The pre-stage state is cleared with the long stage's on reset.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

FLOOR_DBFS: Final = -70.0
"""Regressor power below which the pre-stage step stops growing (as WS11's NLMS)."""


ADDBACK_DELAY: Final = 35
"""Samples by which the stock DNR's output lags its input (pre-filter plus 31-sample ring),
as found by :func:`ft991a_lab.metrics.align` on voice (D5.2 uses the same figure)."""


class Placement(Enum):
    """Where the pre-stage sits."""

    ENTRY = "entry"
    """On the input block, before the stock DNR entry."""
    INSIDE = "inside"
    """Between the stock pre-filter and the delay ring (model only)."""


class Topology(Enum):
    """Where the pre-stage's output goes."""

    FEED = "feed"
    """The long stage's input is the pre-stage prediction ``ys``."""
    CASCADE = "cascade"
    """The long stage's input is the pre-stage error ``es``; ``ys`` is added back after."""


@dataclass(frozen=True)
class PreStage:
    """Parameters of the short stage."""

    taps: int = 24
    delay: int = 1
    """Decorrelation delay: the newest regressor sample is ``f[n-delay]`` (>= 1)."""
    step: float = 0.05
    """Normalised step (NLMS converges for 0 < step < 2)."""
    leak: float = 0.999995
    clamp: float | None = 0.999995

    def floor(self) -> np.float32:
        """Energy floor ``taps · 10^(FLOOR_DBFS/10)``."""
        return np.float32(self.taps * 10.0 ** (FLOOR_DBFS / 10.0))


@dataclass(frozen=True)
class PrestageVariant:
    """A long-stage variant with a pre-stage in front of it."""

    name: str
    base: d.Variant
    stage: PreStage
    topology: Topology
    placement: Placement = Placement.ENTRY
    addback_delay: int = ADDBACK_DELAY
    """ENTRY + CASCADE only: samples by which ``ys`` is delayed before it is added back."""


class ShortAle:
    """The short normalised leaky-LMS line enhancer (state and per-block processing)."""

    def __init__(self, stage: PreStage) -> None:
        """Zero state."""
        if stage.delay < 1 or stage.taps < 1:
            msg = f"taps and delay must be >= 1, got {stage.taps} and {stage.delay}"
            raise ValueError(msg)
        self.stage = stage
        self.weights = np.zeros(stage.taps, dtype=np.float32)
        self.history = np.zeros(stage.taps + stage.delay - 1, dtype=np.float32)
        self.step = np.float32(stage.step)
        self.leak = np.float32(stage.leak)
        self.clamp = None if stage.clamp is None else np.float32(stage.clamp)
        self.floor = stage.floor()

    def reset(self) -> None:
        """Back to zero state."""
        self.weights[:] = 0.0
        self.history[:] = 0.0

    def process(self, f: F32) -> tuple[F32, F32]:
        """Return ``(ys, es)`` for one block of the pre-filtered signal."""
        taps = self.stage.taps
        ys = np.empty_like(f)
        es = np.empty_like(f)
        w = self.weights
        line = np.concatenate((self.history, f)).astype(np.float32)
        for n in range(len(f)):
            r = line[n : n + taps]
            y = np.float32(np.dot(w, r))
            e = np.float32(f[n] - y)
            g = np.float32(self.step * e) / np.float32(np.dot(r, r) + self.floor)
            w = (self.leak * w + np.float32(g) * r).astype(np.float32)
            if self.clamp is not None:
                w = np.clip(w, -self.clamp, self.clamp)
            ys[n] = y
            es[n] = e
        self.weights = w
        self.history = line[-len(self.history) :].copy()  # never empty: taps + delay >= 2
        return ys, es


class PrestageDnr(d.LmsDnr):
    """The stock DNR with :class:`ShortAle` between its pre-filter and its delay ring."""

    def __init__(self, variant: PrestageVariant, *, trace: bool = False) -> None:
        """Boot state."""
        super().__init__(variant.base, trace=trace)
        self.topology = variant.topology
        self.ale = ShortAle(variant.stage)
        self.tone_ring = np.zeros(d.RING, dtype=np.float32)
        self.tone_index = 0
        self.tone = np.zeros(BLOCK_SIZE, dtype=np.float32)

    def prefilter(self, block: F32) -> F32:
        """Stock pre-filter, then the short stage; returns the long stage's input."""
        f = super().prefilter(block)
        ys, es = self.ale.process(f)
        if self.topology is Topology.FEED:
            return ys
        for n, sample in enumerate(ys):
            self.tone_ring[self.tone_index] = sample
            self.tone_index = (self.tone_index + 1) % d.RING
            self.tone[n] = self.tone_ring[self.tone_index]
        return es

    def _lms(self, desired: F32, leak: np.float32, beta: np.float32) -> tuple[F32, F32]:
        y, e = super()._lms(desired, leak, beta)
        if self.topology is Topology.CASCADE:
            y = (y + self.tone).astype(np.float32)
        return y, e

    def _full_reset(self) -> None:
        super()._full_reset()
        self.ale.reset()
        self.tone_ring[:] = 0.0
        self.tone_index = 0


class EntryPrestageDnr:
    """:class:`ShortAle` on the input block, then the stock DNR (``Placement.ENTRY``).

    Level 0 bypasses both (the caller's block is returned) and keeps the short stage
    cleared, so a switch-on starts both stages from zero.
    """

    def __init__(self, variant: PrestageVariant, *, trace: bool = False) -> None:
        """Boot state."""
        self.topology = variant.topology
        self.dnr = d.LmsDnr(variant.base, trace=trace)
        self.ale = ShortAle(variant.stage)
        self.tone_line = np.zeros(variant.addback_delay + BLOCK_SIZE, dtype=np.float32)

    @property
    def weights(self) -> F32:
        """The long stage's weights."""
        return self.dnr.weights

    def process_block(self, block: F32, level: int) -> F32:
        """One 48-sample block at DNR ``level``."""
        x = block.astype(np.float32)
        if level & 0xFFFF == 0:
            self.ale.reset()
            self.tone_line[:] = 0.0
            return self.dnr.process_block(x, level)
        ys, es = self.ale.process(x)
        if self.topology is Topology.FEED:
            return self.dnr.process_block(ys, level)
        self.tone_line[-BLOCK_SIZE:] = ys
        tone = self.tone_line[:BLOCK_SIZE].copy()
        self.tone_line[:-BLOCK_SIZE] = self.tone_line[BLOCK_SIZE:]
        return (self.dnr.process_block(es, level) + tone).astype(np.float32)

    def process(self, signal: npt.NDArray[np.floating], level: int) -> F32:
        """As :meth:`ft991a_lab.dnr_lms.LmsDnr.process`."""
        count = len(signal) // BLOCK_SIZE
        blocks = np.asarray(signal[: count * BLOCK_SIZE], dtype=np.float32)
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_block(blocks[span], level)
        return out


def make(variant: PrestageVariant) -> EntryPrestageDnr | PrestageDnr:
    """A fresh instance in the variant's placement."""
    if variant.placement is Placement.ENTRY:
        return EntryPrestageDnr(variant)
    return PrestageDnr(variant)
