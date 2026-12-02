"""C674x cycle and memory estimate for the C Wiener NR kernel (``dsp/kernels/``, D5.4).

State and tables are for the all-modes build (:data:`ft991a_lab.wiener.MODES`).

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
    # The gain step recomputes the power (3) and applies the gain in place (4).
    gain = bins * (2 * COSTS["div"] + 27 * COSTS["flop"])
    inverse = split + fft_cycles(half) + frame * COSTS["flop"]
    output = 8 * half * COSTS["flop"]  # includes the two window-table lookups
    return (fft_cycles(half) + split, noise, gain, inverse, output)


def frame_start_cycles(frame: int) -> int:
    """Windowing the completed frame into the work buffer and sliding the input."""
    return 4 * frame * COSTS["flop"] + frame // 2 * COSTS["flop"]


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
    """Both objects: ``wnr_state`` plus ``wnr_buffers``."""
    table_bytes: int

    @property
    def worst_fraction(self) -> float:
        """Worst block as a fraction of the 4 ms block budget."""
        return self.worst_block / BLOCK_BUDGET


FRAME_MAX: Final = 512
QUEUE_CAP: Final = max(lay.queue for lay in w.MODES) + BLOCK_SIZE
"""The output ring, sized for the mode with the longest queue (512: 240 + 48)."""
STATE_BUDGET: Final = 7020
"""Issue #95: region B (8,256 B) less ``dnf_state`` (1,232 B) and a 4-B flag."""
BUFFERS_BUDGET: Final = 2040
"""Issue #95: what region A has left after the 11,268 loaded bytes (8-byte aligned) of
WS6's dnr_v2b image built with this kernel."""


def state_bytes() -> int:
    """``sizeof(wnr_state)`` on the C674x (4-byte pointers): the core, sized for the largest mode.

    From the struct in ``include/wnr.h``. The power spectrum and the gains have no arrays
    of their own: the gain step recomputes the power from the spectrum and scales it in
    place. The work area is free between frames, so its second half collects the new input
    (the input frame needs only its older half, the history) and its first half keeps the
    overlap.
    """
    bins = FRAME_MAX // 2 + 1
    floats = (
        FRAME_MAX // 2  # history
        + FRAME_MAX
        + 2  # work
        + 3 * bins  # noise, spp, prev_g2_snr
    )
    words = 1 + 12 + 2  # buffers pointer; 12 unsigned (layout, counters, ring); 2 int (modes)
    return 4 * (floats + words)


def buffers_bytes() -> int:
    """``sizeof(wnr_buffers)``: the output ring."""
    return 4 * QUEUE_CAP


def table_bytes() -> int:
    """Read-only tables shared by every mode.

    Half a 512-point window (257; the 256-point window is every second entry), a
    quarter-wave twiddle table (129 complex, from which every twiddle of both frame sizes
    follows by symmetry), the two strength tables (15 each), and the mode table (2 x 2
    unsigned).
    """
    return 4 * (257 + 2 * 129 + 2 * 15 + 2 * 2)


@dataclass(frozen=True)
class Region:
    """Free L2 that the kernel may use (WS2, ``analysis/dsp/NOTES.md`` §7.3)."""

    name: str
    start: int
    end: int
    """One past the last byte."""

    @property
    def size(self) -> int:
        """Bytes."""
        return self.end - self.start


REGIONS: Final = (
    Region("A: 0x1181EC00-0x11821FFF (after WS4's v2a wrapper)", 0x1181EC00, 0x11822000),
    Region("B: 0x11835FC0-0x11837FFF", 0x11835FC0, 0x11838000),
)
"""WS2's verified-unreferenced L2, less 0x1181EB24-0x1181EBFF used by WS4's v2a wrapper."""
HOST_CODE_BYTES: Final = 3356
"""``.text`` of ``wnr.c`` plus ``wnr_fft.c`` built by clang 21 for armv7-a (hard float,
-O2, ``-ffp-contract=off``): 2,280 + 1,076 bytes. There is no C6000 compiler in the
toolchain yet, so this is the measured anchor for the code-size estimate."""
C674X_CODE_FACTOR: Final = (2.0, 2.5)
"""C674x code relative to the ARM build. The anchor is the stock DSP's own complex FFT
(0x118160E0-0x1181699F, 2,240 bytes) against our ARM FFT (1,076 bytes, which also holds
the real-FFT split steps), about 2.1x; 2.5x allows for SPLOOP prologues the TI compiler
adds to the per-bin loops."""
RTS_BYTES: Final = 600
"""``expf`` and single-precision division from a run-time library, if the firmware's own
divide (0x11816EC0) is not reused (allowance, not measured)."""


def code_bytes() -> tuple[int, int]:
    """Estimated C674x code size, (low, high)."""
    low, high = C674X_CODE_FACTOR
    return (round(HOST_CODE_BYTES * low) + RTS_BYTES, round(HOST_CODE_BYTES * high) + RTS_BYTES)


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
        state_bytes=state_bytes() + buffers_bytes(),
        table_bytes=table_bytes(),
    )
