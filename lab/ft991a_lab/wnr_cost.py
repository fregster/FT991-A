"""C674x cycle and memory estimate for the C Wiener NR kernel (``dsp/kernels/``, D5.4).

The kernel has not run on a C674x; these are estimates from operation counts of the C
source, with deliberately pessimistic costs for the operations that a portable build
turns into library calls. Assumptions (cycles), per :data:`COSTS`:

- ``butterfly``: one radix-2 complex butterfly, software-pipelined (4 multiplies and
  6 adds/subtracts fit the two .M and four .L/.S units in 2 cycles; 5 64-bit loads and
  stores on the two .D units need about 3), rounded up to 4.
- ``inner_loop``: set-up and drain of one pipelined inner loop. The FFT's early stages
  have very short inner loops, so this is charged per inner loop, ``M - 1`` times.
- ``bitrev``: one step of the bit-reversal permutation (a branchy loop, not pipelined).
- ``split``: one iteration of the real-FFT split step (about 16 flops, 8 accesses).
- ``div`` and ``exp``: a call to the run-time support division and ``expf``. The C674x
  has no divide instruction; an inlined ``RCPSP`` plus two Newton steps would be about
  8 cycles and TI's ``expsp`` about 20, so 30 and 60 are pessimistic.
- ``flop``: any other float operation or array access in the per-bin loops, not
  pipelined (pessimistic).

The budget is WS2's: 1,474,560 cycles per 4 ms block at 368.64 MHz
(``analysis/dsp/NOTES.md`` §11), of which about 575k are used in SSB.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import wiener as w

COSTS: Final = {
    "butterfly": 4,
    "inner_loop": 10,
    "bitrev": 6,
    "split": 12,
    "div": 30,
    "exp": 60,
    "flop": 1,
}
BLOCK_BUDGET: Final = 1_474_560
SSB_USED: Final = 575_000
STEP_NAMES: Final = ("forward FFT", "noise update", "gain", "inverse FFT", "overlap-add")


def fft_cycles(points: int) -> int:
    """One complex radix-2 FFT of ``points`` points, with bit reversal."""
    butterflies = points // 2 * int(math.log2(points))
    return (
        COSTS["butterfly"] * butterflies
        + COSTS["inner_loop"] * (points - 1)
        + COSTS["bitrev"] * points
    )


def step_cycles(frame: int) -> tuple[int, ...]:
    """Estimated cycles of each of the five work steps for one frame."""
    half = frame // 2
    bins = half + 1
    split = COSTS["split"] * (half // 2)
    noise = bins * (2 * COSTS["div"] + COSTS["exp"] + 20 * COSTS["flop"])
    gain = bins * (2 * COSTS["div"] + 20 * COSTS["flop"])
    inverse = 4 * bins * COSTS["flop"] + split + fft_cycles(half) + frame * COSTS["flop"]
    output = 6 * half * COSTS["flop"]
    return (fft_cycles(half) + split, noise, gain, inverse, output)


def frame_start_cycles(frame: int) -> int:
    """Windowing the completed frame into the work buffer and sliding the input."""
    return 3 * frame * COSTS["flop"] + frame // 2 * COSTS["flop"]


def block_io_cycles() -> int:
    """Copying a block in and out of the kernel's buffers, and call overhead."""
    return 4 * BLOCK_SIZE * COSTS["flop"] + 50


@dataclass(frozen=True)
class Estimate:
    """Cost of one configuration."""

    layout: w.Layout
    steps: tuple[int, ...]
    frame_cycles: int
    """All the work for one frame (start, five steps, and the blocks' I/O over a hop)."""
    worst_block: int
    """Most expensive single 48-sample block over a full schedule period."""
    mean_block: float
    state_bytes: int
    table_bytes: int

    @property
    def worst_fraction(self) -> float:
        """Worst block as a fraction of the 4 ms block budget."""
        return self.worst_block / BLOCK_BUDGET


def state_bytes(lay: w.Layout) -> int:
    """``sizeof(wnr_state)`` for this layout, from the struct in ``include/wnr.h``."""
    floats = (
        lay.frame  # frame
        + lay.frame
        + 2  # work
        + 5 * lay.bins  # power, gain, noise, spp, prev_g2_snr
        + lay.hop  # overlap
        + lay.queue
        + BLOCK_SIZE  # queue ring
        + 2  # floor, oversub
    )
    ints = 6  # fill, frames_seen, q_head, q_tail, q_count, step
    return 4 * (floats + ints)


def table_bytes(frame: int) -> int:
    """Read-only tables: window, FFT and split twiddles, and the two strength tables."""
    return 4 * (frame + frame // 2 + frame // 2 + 2 + 2 * 15)


def estimate(lay: w.Layout) -> Estimate:
    """Simulate the block schedule over two periods and cost every block."""
    steps = step_cycles(lay.frame)
    start = frame_start_cycles(lay.frame)
    period = math.lcm(lay.hop, BLOCK_SIZE) // BLOCK_SIZE
    pending = 0  # steps left of the frame in work
    costs = []
    for block in range(2 * period):
        cost = block_io_cycles()
        completed = (block + 1) * BLOCK_SIZE // lay.hop - block * BLOCK_SIZE // lay.hop
        if completed:
            cost += start
            pending = w.STEPS
        for _ in range(min(lay.steps_per_block, pending)):
            cost += steps[w.STEPS - pending]
            pending -= 1
        costs.append(cost)
    blocks_per_hop = lay.hop / BLOCK_SIZE
    return Estimate(
        layout=lay,
        steps=steps,
        frame_cycles=start + sum(steps) + round(blocks_per_hop * block_io_cycles()),
        worst_block=max(costs),
        mean_block=sum(costs) / len(costs),
        state_bytes=state_bytes(lay),
        table_bytes=table_bytes(lay.frame),
    )
