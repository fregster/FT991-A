"""Float32 model of the FT-991A / FTDX10 leaky-LMS DNR, matched to the disassembly.

Sources (static analysis only): FT-991A DSP V01.12 ``dnr_process`` 0x1180DA0C and ``lms``
0x1180D900 (``analysis/dsp/NOTES.md`` §3 and §8), FTDX10 IFDSP V01.20 0x1180A7CC
(``analysis/ftdx10/NOTES.md`` §3.1). Only parameter values and the algorithm are taken;
the code is our own. The derivation, with addresses, is in
``lab/reports/d5.2-dnr-lms-evaluation.md``.

Per 48-sample block (``level`` = DNR setting 0..15; 0 = off):

1. **Pre-filter.** Six cascaded biquads (a 12th-order elliptic low-pass, 0.5 dB ripple to
   2.8 kHz, about -96 dB from 2.95 kHz) turn the block into ``f``.
2. **Delay line.** ``f`` goes into a 32-entry ring; the desired signal is ``d[n] =
   f[n-31]``. ``f`` is also appended to a 176-float line ``xl`` (128 history + 48 new).
3. **Step.** For levels >= 8, while a counter is below the fast-start limit, ``beta =
   B[level]`` and the counter advances by 48; otherwise ``beta = 0.2·B[level]`` and the
   counter is set to the limit. The leak is ``A[level]``.
4. **Leaky LMS** (128 taps, ``mu = 4.0``), for each sample ``n``::

       g1 = beta·e_prev
       for i in 0..127: w[i] = A·(w[i] + g1·(mu·xl[n+i]));  y += w[i]·xl[n+i]
       y = clip(y, ±10);  e = clip(d[n] - y, ±10);  e_prev = e

   The regressor ``xl[n..n+127]`` is the 128 samples *before* the current one, and it
   contains ``d[n]`` itself (tap 97). Without leakage the optimum is therefore the
   identity at tap 97; the leak shrinks each eigen-component of the input by about
   ``P/(P+lambda)`` with ``lambda = (1-A)/(A·mu·beta)``. Strong (narrowband) components
   pass and weak (broadband) ones are attenuated, which is how it reduces noise. The
   gradient uses the previous sample's error with the current window (a one-sample
   delayed update).
5. **History shift.** ``xl[k] = xl[k+48]``. The FT-991A copies 127 floats, so ``xl[127]``
   is never rewritten after initialisation and stays 0. The FTDX10 copies 128.
6. **Reset.** FT-991A: on OFF→ON (after the LMS of that block) zero ``w``, ``e_prev``,
   the counter, the fade gain and the pre-filter state. FTDX10: whenever ``level == 0``
   and ``w[0] != 0`` zero everything, including the ring and ``xl``.
7. **Output.** Level 0 leaves the block untouched (the LMS still ran). Otherwise
   ``out = g·y + (1-g)·x`` per sample, with ``g`` raised by the fade step after use and
   capped at 1.0.

The FTDX10 also scales its input copy by 0.31622776 (-10 dB) before step 1 and its output
by 3.1622777 after step 7. The scaled copy is the dry term ``x``.

Arithmetic is IEEE float32 with the firmware's operation order (numpy float32 arrays; the
128-term dot product is accumulated sequentially). Known deviation: the C67x flushes
denormals to zero and numpy does not, which matters only below 1.2e-38.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

TAPS: Final = 128
RING: Final = 32
LINE: Final = TAPS + BLOCK_SIZE
CLIP: Final = np.float32(10.0)
MU: Final = np.float32(4.0)  # .cinit -> DP+404 (FT-991A), DP+400 (FTDX10)
STEADY_STEP_SCALE: Final = np.float32(0.2)  # 0x3E4CCCCD
INPUT_SCALE_FTDX10: Final = np.float32(0.31622776)  # 0x3EA1E89B
OUTPUT_SCALE_FTDX10: Final = np.float32(3.1622777)  # 0x404A62C2


def _f32(word: int) -> np.float32:
    """The float32 whose IEEE bit pattern is ``word``."""
    value: np.float32 = np.array([word], dtype=np.uint32).view(np.float32)[0]
    return value


def _table(words: tuple[int, ...]) -> tuple[np.float32, ...]:
    return tuple(_f32(w) for w in words)


# Pre-filter coefficients (.cinit -> 0x11833158 b[6][3], 0x118331A0 a[6][2]; FTDX10
# 0x11827A30 / 0x11827A78, byte-identical). Denominator is 1 + a1·z^-1 + a2·z^-2.
PREFILTER_B: Final = (
    _table((0x3B17F40D, 0x3B8D40A7, 0x3B17F40D)),
    _table((0x3F800000, 0x3F909544, 0x3F800000)),
    _table((0x3F800000, 0x3F074986, 0x3F800000)),
    _table((0x3F800000, 0x3E5358EA, 0x3F800000)),
    _table((0x3F800000, 0x3D606A0F, 0x3F800000)),
    _table((0x3F800000, 0xBB955BDD, 0x3F800000)),
)
PREFILTER_A: Final = (
    _table((0xBFA4542E, 0x3EF1E467)),
    _table((0xBF7420D3, 0x3F1F2681)),
    _table((0xBF1A3C27, 0x3F4802BF)),
    _table((0xBEBF49DD, 0x3F633EB4)),
    _table((0xBE81EF50, 0x3F72DD0C)),
    _table((0xBE524834, 0x3F7C3B14)),
)

# DNR tables, index = level 0..16 (16 is unreachable). Bank A = leak, bank B = step.
# fmt: off
STOCK_LEAK: Final = _table((
    0x3F7FF2E5, 0x3F7F41F2, 0x3F7F41F2, 0x3F7F41F2, 0x3F7EB852, 0x3F7EF9DB,
    0x3F7F1AA0, 0x3F7F3B64, 0x3F7F5C29, 0x3F7FD567, 0x3F7FD220, 0x3F7FCED9,
    0x3F7FCB92, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505,
))
STOCK_STEP: Final = _table((
    0x3F000000, 0x3F51EB85, 0x3F3D70A3, 0x3F28F5C2, 0x3F1EB851, 0x3EE147AE,
    0x3ED1EB85, 0x3EC28F5C, 0x3E75C28F, 0x3E23D70A, 0x3E0F5C29, 0x3DF5C290,
    0x3DCCCCCD, 0x3DA3D70A, 0x3D75C28F, 0x3D23D70A, 0x3CA3D70A,
))
THIRD_PARTY_LEAK: Final = _table((
    0x3F7FF2E5, 0x3F7FEF9E, 0x3F7F41F2, 0x3F7FE910, 0x3F7FE5C9, 0x3F7FE282,
    0x3F7F1AA0, 0x3F7FDBF5, 0x3F7FD8AE, 0x3F7FD567, 0x3F7FD220, 0x3F7FCED9,
    0x3F7FCB92, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505,
))
THIRD_PARTY_STEP: Final = _table((
    0x3F000000, 0x3F6B851F, 0x3F3D70A3, 0x3F51EB85, 0x3F451EB8, 0x3EE147AE,
    0x3ED1EB85, 0x3EC28F5C, 0x3E75C28F, 0x3E23D70A, 0x3E0F5C29, 0x3DF5C290,
    0x3DCCCCCD, 0x3DA3D70A, 0x3D75C28F, 0x3D23D70A, 0x3CA3D70A,
))
FTDX10_LEAK: Final = _table((
    0x3F7FF2E5, 0x3F7FEF9E, 0x3F7FEC57, 0x3F7FE910, 0x3F7FE5C9, 0x3F7FE282,
    0x3F7FDF3B, 0x3F7FDBF5, 0x3F7FD8AE, 0x3F7FD567, 0x3F7FD220, 0x3F7FCED9,
    0x3F7FCB92, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505, 0x3F7FC505,
))
FTDX10_STEP: Final = _table((
    0x3F000000, 0x3F6B851F, 0x3F5EB852, 0x3F51EB85, 0x3F451EB8, 0x3EE147AE,
    0x3ED1EB85, 0x3EC28F5C, 0x3E75C28F, 0x3E23D70A, 0x3E0F5C29, 0x3DF5C290,
    0x3DCCCCCD, 0x3DA3D70A, 0x3D75C28F, 0x3D23D70A, 0x3CA3D70A,
))
# fmt: on


class Reset(Enum):
    """Which state-reset logic the firmware uses."""

    OFF_TO_ON = "off_to_on"
    """FT-991A: on a 0 → non-zero level change, after that block's LMS."""
    WHILE_OFF = "while_off"
    """FTDX10: every block with level 0 and ``w[0] != 0``; also clears the ring and ``xl``."""


@dataclass(frozen=True)
class Variant:
    """One firmware configuration of the DNR."""

    name: str
    leak: tuple[np.float32, ...]
    step: tuple[np.float32, ...]
    kick_samples: int = 24_000
    fade_step: np.float32 = field(default_factory=lambda: _f32(0x38D1B717))  # 1e-4
    history_copy: int = TAPS - 1
    reset: Reset = Reset.OFF_TO_ON
    native_scaling: bool = False
    """FTDX10 code: scale a copy by -10 dB in; that copy is the dry term; +10 dB out."""
    wrapper_scaling: bool = False
    """WS4 stage A hook (NOTES §8.4): scale the buffer in place around stock code; off at 0."""


FADE_STEP_FTDX10: Final = _f32(0x3851B717)  # 5e-5

STOCK: Final = Variant("stock", STOCK_LEAK, STOCK_STEP)
THIRD_PARTY: Final = Variant("third-party", THIRD_PARTY_LEAK, THIRD_PARTY_STEP)
FTDX10_TABLES_UNSCALED: Final = Variant(
    "ftdx10-tables-unscaled",
    FTDX10_LEAK,
    FTDX10_STEP,
    kick_samples=15_000,
    fade_step=FADE_STEP_FTDX10,
)
"""FTDX10 tables, fast-start and fade on FT-991A code, without the -10/+10 dB hook."""
STAGE_A: Final = replace(FTDX10_TABLES_UNSCALED, name="stage-a", wrapper_scaling=True)
"""What WS4 builds: :data:`FTDX10_TABLES_UNSCALED` plus the NOTES §8.4 wrapper."""
FTDX10_NATIVE: Final = Variant(
    "ftdx10-native",
    FTDX10_LEAK,
    FTDX10_STEP,
    kick_samples=15_000,
    fade_step=FADE_STEP_FTDX10,
    history_copy=TAPS,
    reset=Reset.WHILE_OFF,
    native_scaling=True,
)
"""The FTDX10 radio's own DNR (for reference; not buildable on the FT-991A as is)."""

VARIANTS: Final = (STOCK, THIRD_PARTY, FTDX10_TABLES_UNSCALED, STAGE_A, FTDX10_NATIVE)


@dataclass
class Trace:
    """Per-block internals, recorded when :class:`LmsDnr` is created with ``trace=True``."""

    beta: list[float] = field(default_factory=list)
    leak: list[float] = field(default_factory=list)
    fade: list[float] = field(default_factory=list)
    max_abs_weight: list[float] = field(default_factory=list)
    error: list[F32] = field(default_factory=list)


class LmsDnr:
    """Block-by-block state machine of one DNR instance (initial state as after boot)."""

    def __init__(self, variant: Variant, *, trace: bool = False) -> None:
        """Create the DNR in its boot state (0x1180D800: everything zero, level unknown)."""
        self.variant = variant
        self.biquad_state = np.zeros((len(PREFILTER_B), 2), dtype=np.float32)
        self.ring = np.zeros(RING, dtype=np.float32)
        self.ring_index = 0
        self.line = np.zeros(LINE, dtype=np.float32)
        self.weights = np.zeros(TAPS, dtype=np.float32)
        self.error_prev = np.float32(0.0)
        self.fade = np.float32(0.0)
        self.counter = 0
        self.previous_level = 0
        self.trace: Trace | None = Trace() if trace else None

    # ------------------------------------------------------------------ stages
    def prefilter(self, block: F32) -> F32:
        """Six direct-form-II-transposed sections (helper 0x11811AA8; rounding order inferred)."""
        x = block.copy()
        for k, ((b0, b1, b2), (a1, a2)) in enumerate(zip(PREFILTER_B, PREFILTER_A, strict=True)):
            s1, s2 = self.biquad_state[k]
            out = np.empty_like(x)
            for n, xn in enumerate(x):
                yn = b0 * xn + s1
                s1 = b1 * xn - a1 * yn + s2
                s2 = b2 * xn - a2 * yn
                out[n] = yn
            self.biquad_state[k] = (s1, s2)
            x = out
        return x

    def delay(self, filtered: F32) -> F32:
        """Push ``filtered`` through the 32-entry ring; return ``d[n] = filtered[n-31]``."""
        desired = np.empty_like(filtered)
        for n, sample in enumerate(filtered):
            self.ring[self.ring_index] = sample
            self.ring_index = (self.ring_index + 1) % RING
            desired[n] = self.ring[self.ring_index]
        return desired

    def _step(self, level: int) -> tuple[np.float32, np.float32]:
        v = self.variant
        if level >= 8 and self.counter < v.kick_samples:  # noqa: PLR2004 - firmware constant
            beta = v.step[level]
            self.counter += BLOCK_SIZE
        else:
            beta = np.float32(STEADY_STEP_SCALE * v.step[level])
            self.counter = v.kick_samples
        return v.leak[level], beta

    def _lms(self, desired: F32, leak: np.float32, beta: np.float32) -> tuple[F32, F32]:
        y_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        e_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        w = self.weights
        e_prev = self.error_prev
        for n in range(BLOCK_SIZE):
            g1 = np.float32(beta * e_prev)
            x = self.line[n : n + TAPS]
            w = leak * (w + g1 * (MU * x))
            y = np.clip(np.cumsum(w * x, dtype=np.float32)[-1], -CLIP, CLIP)
            e_prev = np.clip(np.float32(desired[n] - y), -CLIP, CLIP)
            y_out[n] = y
            e_out[n] = e_prev
        self.weights = w
        self.error_prev = e_prev
        return y_out, e_out

    def _full_reset(self) -> None:
        self.weights[:] = 0.0
        self.error_prev = np.float32(0.0)
        self.counter = 0
        self.fade = np.float32(0.0)
        self.biquad_state[:] = 0.0
        if self.variant.reset is Reset.WHILE_OFF:
            self.ring[:] = 0.0
            self.ring_index = 0
            self.line[:] = 0.0

    def _crossfade(self, y: F32, dry: F32) -> F32:
        one = np.float32(1.0)
        g = self.fade
        out = np.empty(BLOCK_SIZE, dtype=np.float32)
        for n in range(BLOCK_SIZE):
            out[n] = y[n] * g + (one - g) * dry[n]
            g = min(np.float32(g + self.variant.fade_step), one)
        self.fade = g
        return out

    # ------------------------------------------------------------------ public
    def process_block(self, block: F32, level: int) -> F32:
        """Process one 48-sample float32 block at DNR ``level`` (a 16-bit parameter value)."""
        v = self.variant
        level &= 0xFFFF
        clamped = min(level, 15)
        x = block.astype(np.float32)
        if v.wrapper_scaling and level != 0:
            x = INPUT_SCALE_FTDX10 * x
        if v.native_scaling:
            x = INPUT_SCALE_FTDX10 * x

        filtered = self.prefilter(x)
        desired = self.delay(filtered)
        self.line[TAPS:] = filtered
        leak, beta = self._step(clamped)
        y, e = self._lms(desired, leak, beta)
        copy = v.history_copy
        self.line[:copy] = self.line[BLOCK_SIZE : BLOCK_SIZE + copy]

        if v.reset is Reset.OFF_TO_ON:
            if level != self.previous_level and self.previous_level == 0:
                self._full_reset()
            self.previous_level = level
        elif level == 0 and self.weights[0] != 0.0:
            self._full_reset()

        if self.trace is not None:
            self.trace.beta.append(float(beta))
            self.trace.leak.append(float(leak))
            self.trace.fade.append(float(self.fade))
            self.trace.max_abs_weight.append(float(np.max(np.abs(self.weights))))
            self.trace.error.append(e)

        if level == 0:  # bypass: the caller's buffer is left as it was
            return block.astype(np.float32)
        out = self._crossfade(y, x)
        if v.wrapper_scaling or v.native_scaling:
            out = OUTPUT_SCALE_FTDX10 * out
        return out

    def process(self, signal: npt.NDArray[np.floating], level: int) -> F32:
        """Process a signal at a fixed level; a tail shorter than one block is dropped."""
        count = len(signal) // BLOCK_SIZE
        blocks = np.asarray(signal[: count * BLOCK_SIZE], dtype=np.float32)
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_block(blocks[span], level)
        return out


def clip_level(variant: Variant) -> float:
    """Output level at which the LMS prediction is pinned by its ±10 clip, in input units."""
    scaled = variant.native_scaling or variant.wrapper_scaling
    return float(CLIP * OUTPUT_SCALE_FTDX10) if scaled else float(CLIP)
