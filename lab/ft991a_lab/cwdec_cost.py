"""C674x cycle and memory estimate for the CW decoder model (WS5 D5.6, gates G15, G16).

The decoder has not been written in C yet (that is C2). These are operation counts of
:mod:`ft991a_lab.cwdec`, priced in the same way as :mod:`ft991a_lab.wnr_cost` and with
WS10's finding on serial float code (``analysis/perf/NOTES.md``, D10.1: a dependent chain
of single-precision adds and multiplies pays the 4-cycle ``ADDSP``/``MPYSP`` latency on
every step, which is what made the stock ``lms()`` tap cost 28 cycles):

- ``mac``: one multiply-accumulate in an FIR loop with one accumulator per output (I and
  Q interleave, so two chains share the latency): 2 cycles nominal, 4 serial.
- ``flop``: any other float operation or array access in per-sample control code. Nominal
  2 (some parallelism between independent trackers), serial 7 (WS10's ``lms()``
  measurement: 28 cycles for about 4 dependent operations).
- ``sqrt`` and ``div``: ``RSQRSP``/``RCPSP`` plus two Newton steps (about 10 cycles),
  priced at 30 as in ``wnr_cost``.
- ``butterfly``: a radix-2 complex butterfly, 4 cycles (as ``wnr_cost``), 8 serial.
- ``call``: function entry, exit and loop set-up, 20 cycles per call (40 serial).

The worst block is the one where everything coincides: the AFC frame completes (every 8th
block), a key transition re-clusters a 12-entry history, a character is emitted (with the
split of an undefined run), and a slice of the cold-start replay runs. A 4 ms block cannot
hold two key transitions, because the debounce is at least 5 ms.

The model replays its cold-start buffer (up to :data:`ft991a_lab.cwdec.MAX_EVENTS`
events, graded once and then decoded) in one go. A C version replays
:data:`REPLAY_PER_BLOCK` events per block instead (twice: once to grade, once to
decode), so the buffer is done within 24 blocks (96 ms); the text is the same and only its
emission is up to 96 ms later.

The budget is WS2's: 1,474,560 cycles per block (``analysis/dsp/NOTES.md`` §11).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from ft991a_lab import BLOCK_SIZE, morse
from ft991a_lab import cwdec as d

NOMINAL: Final = {"mac": 2, "flop": 2, "sqrt": 30, "div": 30, "butterfly": 4, "call": 20}
SERIAL: Final = {"mac": 4, "flop": 7, "sqrt": 30, "div": 30, "butterfly": 8, "call": 40}
BLOCK_BUDGET: Final = 1_474_560
FLOAT_BYTES: Final = 4
OUTPUTS_PER_BLOCK: Final = BLOCK_SIZE // d.DECIMATION
REPLAY_PER_BLOCK: Final = 4
"""Cold-start events a C version replays per block (each is graded, then decoded)."""
GRADE_FLOPS: Final = 8
"""Quality grade of one mark or gap: two bounds, two compares, one smoothing step."""
TEXT_RING: Final = 64
"""Characters of decoded text the DSP holds for MAIN to collect (plan C3)."""


@dataclass(frozen=True)
class Stage:
    """One stage's operation counts per block (or per event)."""

    name: str
    mac: int = 0
    flop: int = 0
    sqrt: int = 0
    div: int = 0
    butterfly: int = 0
    calls: int = 0

    def cycles(self, costs: dict[str, int]) -> int:
        """Cycles with the given unit costs."""
        return (
            self.mac * costs["mac"]
            + self.flop * costs["flop"]
            + self.sqrt * costs["sqrt"]
            + self.div * costs["div"]
            + self.butterfly * costs["butterfly"]
            + self.calls * costs["call"]
        )


def _two_means_flops() -> int:
    """Three iterations over a full history: compare and add per entry, two divides."""
    return 3 * d.HISTORY * 3


def stages() -> tuple[Stage, ...]:
    """Every block, then the AFC frame, a key transition and a character."""
    n = OUTPUTS_PER_BLOCK
    fft_points = d.AFC_FFT
    return (
        Stage(
            "keep the block's last 33 samples as the next block's history",
            flop=2 * (d.TAPS - 1),
            calls=1,
        ),
        Stage("decimating band-pass (34 complex taps, 4 outputs)", mac=n * 2 * d.TAPS, calls=1),
        Stage("rotation to 0 Hz and AFC rotation (phasors)", flop=n * 2 * 6 + 8),
        Stage("channel filter (2 biquads on I and Q)", mac=n * 2 * 2 * 5),
        Stage("coherent one-pole on I and Q, envelope |z|, moving average", flop=n * 12, sqrt=n),
        Stage("trackers, gated noise, onset threshold and dating, squelch, debounce", flop=n * 32),
        Stage(
            "AFC frame (every 8th block): window, 32-point FFT, power, equalise, average",
            flop=fft_points * 2 + fft_points * 6 + fft_points * 2,
            butterfly=fft_points // 2 * int(math.log2(fft_points)),
            calls=2,
        ),
        Stage("AFC peak search, parabola, squelch decision", flop=2 * d.AFC_FFT + 40, div=2),
        Stage(
            "key transition: onset dating, history update, two-means (or median) re-cluster,"
            " coherent coefficient",
            flop=_two_means_flops() + d.HISTORY * d.HISTORY // 4 + GRADE_FLOPS + 8,
            div=8,
            sqrt=2,
            calls=2,
        ),
        Stage(
            "character: tree lookup, split of an undefined run, text ring push",
            flop=12 + d.MAX_PATTERN + (d.MAX_ELEMENTS - 1) + d.MAX_ELEMENTS,
            calls=1,
        ),
        Stage(
            "cold-start replay slice (4 events: grade, then classify and decode)",
            flop=REPLAY_PER_BLOCK * (GRADE_FLOPS + 4),
            calls=1,
        ),
    )


EVERY_BLOCK: Final = 6
"""The first six stages run in every block."""


def block_cycles(costs: dict[str, int]) -> tuple[int, int]:
    """``(typical, worst)`` cycles per 48-sample block."""
    st = stages()
    typical = sum(s.cycles(costs) for s in st[:EVERY_BLOCK])
    return typical, typical + sum(s.cycles(costs) for s in st[EVERY_BLOCK:])


def setting_change_cycles() -> int:
    """Cycles to re-design the filters on a pitch or bandwidth change (once, not per block).

    34 sine/cosine pairs (about 60 cycles each) and two biquads (one tan, a few divides).
    """
    return d.TAPS * 2 * 60 + 2 * (60 + 4 * 30 + 20)


@dataclass(frozen=True)
class Item:
    """One state or constant item: what it holds and its size in bytes."""

    name: str
    size: int


def state_layout() -> tuple[Item, ...]:
    """Run-time state of a C version of the model."""
    f = FLOAT_BYTES
    return (
        Item("decimator input history (33 samples)", (d.TAPS - 1) * f),
        Item("band-pass taps at the pitch (34 complex)", 2 * d.TAPS * f),
        Item("two rotation phasors", 4 * f),
        Item("channel biquads: 2 x 5 coefficients, 2 x 2 complex states", (10 + 8) * f),
        Item("AFC frame buffer (32 complex)", 2 * d.AFC_FFT * f),
        Item("AFC averaged spectrum (32)", d.AFC_FFT * f),
        Item("AFC offset, frame count, squelch flag", 3 * f),
        Item("envelope moving average (40) and its sum", (d.AVERAGE_MAX + 1) * f),
        Item("noise, mark level, key, pending, run, open", 6 * f),
        Item("timing: dot, dash, element gap, word gap", 4 * f),
        Item("mark, short-gap and long-gap histories (12 x uint16 each)", 3 * d.HISTORY * 2),
        Item("history indices and counts", 6 * 2),
        Item("character: elements (16 bits), count, flags", 4),
        Item("character: element gaps (15 x uint16)", (d.MAX_ELEMENTS - 1) * 2),
        Item("cold-start event buffer (48 x int16)", d.MAX_EVENTS * 2),
        Item("decode quality", f),
        Item("coherent one-pole state (complex) and its coefficient", 3 * f),
        Item("onset level, usual threshold, smoothed value, average length", 4 * f),
        Item("onset and noise-guard counters, onset crossing, held gap", 4 * f),
        Item("decoded text ring and its indices (plan C3)", TEXT_RING + 4),
        Item("settings: pitch, bandwidth, AFC, squelch", 4 * f),
    )


def constant_layout() -> tuple[Item, ...]:
    """Read-only data a C version needs besides code."""
    f = FLOAT_BYTES
    return (
        Item("Morse tree table (128 characters)", morse.TABLE_SIZE),
        Item("procedure-sign tokens (6 strings)", 6 * 4),
        Item("decimator prototype (34, symmetric: 17 stored)", 17 * f),
        Item("AFC Hann window (32, symmetric: 16 stored)", 16 * f),
        Item("AFC equaliser (32, symmetric: 17 stored)", 17 * f),
        Item("FFT twiddles (16 complex)", 2 * 16 * f),
    )


def state_bytes() -> int:
    """Total state."""
    return sum(i.size for i in state_layout())


def constant_bytes() -> int:
    """Total constants."""
    return sum(i.size for i in constant_layout())
