"""Float32 models of the automatic notch (DNF): FT-991A stock and an FTX-1-style design.

**Stock** (:class:`StockDnf`) follows the FT-991A DSP V01.12 ``dnf`` 0x118072C0 and its
bank routine 0x11806F20, read statically (``lab/reports/d5.5-dnf.md`` §2 has the
addresses and the verified/inferred tag of every item). Per 48-sample block:

1. **Clip** the block in place to +-0.9 (strict comparisons). Any clipped sample marks
   the block as overloaded. The clip writes the chain buffer *before* the on/off test,
   so it applies even with the DNF off. [verified]
2. **Interpolate x2:** ``2x`` and a zero per input sample, then the same six-section
   elliptic low-pass as the DNR pre-filter (here at 24 kHz: passband to about 5.5 kHz).
   [verified; the rate is inferred]
3. **Two identical cancellers ("banks")** run on the same 96 samples. Each keeps a
   256-sample ring; the desired sample is ``u[n-255]`` and the 128 taps see
   ``u[n-128..n-1]``. The step is ``mu = 0.03`` for the first 20,000 blocks after the bank
   was reset and 0.003 after that; the update uses the previous sample's error with the
   current regressor, a fixed 0.3 on the regressor, and a leak of 0.99999952, or 0.1 in
   an overloaded block::

       a = e_prev * mu
       w[i] = leak * w[i] + a * (0.3 * r[i]);   y += w[i] * r[i]     (i = 0..127)
       e = d - y

   The bank's output is ``g * e`` (tones removed), with ``g`` stepped by ``delta`` after
   each sample and clamped to [0, 1]. [verified]
4. **Hand-over:** the banks take turns. A bank is reset, stays silent (``g = 0``) for
   1,250 blocks (5 s) while it adapts, then cross-fades in over 12,000 interpolated
   samples (0.5 s) as the other fades out; then the other bank is reset, and so on. Each
   bank is therefore reset about every 11 s, long before 20,000 blocks, so ``mu`` stays
   0.03 in practice. [verified control flow; timing inferred]
5. **Decimate** by taking every second sample (no filter) and sum the two banks. With
   the DNF on, this replaces the block; off, the clipped input passes. [verified]

Switching on (a change of the on/off setting to non-zero) resets everything, both banks
and the filter state; there is no dry/wet cross-fade. Switching off only latches.
[verified]

**FTX-1 style** (:class:`FtxDnf`) follows the structure of the FTX-1 DSP's ``0x21D6D0``
(``analysis/ftx1/NOTES.md`` §5.3 and ``lab/reports/d5.5-dnf.md`` §3), rebuilt around the
FT-991A's chain:

- the same x2 interpolation and elliptic low-pass (the FTX-1 uses the same coefficients:
  its bank entry 0 matches the FT-991A table word for word);
- **one** 128-tap normalised LMS predictor. The desired sample is the current one,
  ``u[n]``, and the taps see ``u[n-384..n-257]`` (a 257-sample decorrelation delay at
  24 kHz). The step is normalised by the regressor's energy::

      e = u[n] - sum(w[i] * r[i])
      w[i] = leak * w[i] + (mu * e / max(sum(r^2), 0.001)) * r[i]

  using this sample's error (no one-sample lag), and no fixed 0.3 factor. The output is
  ``e``, so the DNF adds no delay beyond the low-pass (about 2 samples at 12 kHz);
- a 1 s linear fade from the dry input to the DNF output when switched on (``g`` steps by
  1/12000 per output sample);
- no clip: the FTX-1 routine has none, and the FT-991A clip distorts the chain even with
  the DNF off.

``mu`` and ``leak`` are run-time parameters in the FTX-1 whose values were not recovered
(they appear to be set as ``n * 1e-6`` and ``1 - m * 1e-6`` from two settings), and its
energy floor is in an unknown scaling, so all three are design choices here
(:data:`FTX_MU`, :data:`FTX_LEAK`, :data:`FTX_POWER_FLOOR`), justified in the report.

The models use numpy float32 arithmetic in the firmware's operation order except for the
128-term dot products, which numpy sums pairwise. The firmware cannot be run, so these
are behavioural models, not bit-exact ones.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import dnr_lms as d

F32 = npt.NDArray[np.float32]
_ZERO: Final = np.float32(0.0)

STOCK_TAPS: Final = 128
STOCK_RING: Final = 256
INTERP: Final = 2
CLIP: Final = np.float32(0.9)  # 0x3F666666
REF_SCALE: Final = np.float32(0.3)  # 0x3E99999A
MU_FAST: Final = np.float32(0.03)  # 0x3CF5C28F
MU_SLOW: Final = np.float32(0.003)  # 0x3B449BA6
FAST_BLOCKS: Final = 20_000
LEAK: Final = d._f32(0x3F7FFFF8)  # noqa: SLF001 - shared float32 helper; 0.99999952
LEAK_OVERLOAD: Final = np.float32(0.1)  # 0x3DCCCCCD
RAMP_STEP: Final = np.float32(0.0008)  # 0x3A51B718: per block, 1,250 blocks to 1.0
FADE_STEP: Final = np.float32(1.0 / 12000.0)  # 0x38AEC33E: per interpolated sample


def biquad_cascade(x: F32, state: npt.NDArray[np.float32]) -> F32:
    """The six-section elliptic low-pass shared with the DNR (:data:`dnr_lms.PREFILTER_B`).

    ``state`` holds (s1, s2) per section and is updated in place.
    """
    for k, ((b0, b1, b2), (a1, a2)) in enumerate(zip(d.PREFILTER_B, d.PREFILTER_A, strict=True)):
        s1, s2 = state[k]
        out = np.empty_like(x)
        for n, xn in enumerate(x):
            yn = b0 * xn + s1
            s1 = b1 * xn - a1 * yn + s2
            s2 = b2 * xn - a2 * yn
            out[n] = yn
        state[k] = (s1, s2)
        x = out
    return x


@dataclass
class StockBank:
    """One canceller of the stock DNF (0x11806F20); fields as in the firmware's struct."""

    e_prev: np.float32 = _ZERO
    index: int = 0
    blocks: int = 0
    ring: F32 = field(default_factory=lambda: np.zeros(STOCK_RING, dtype=np.float32))
    weights: F32 = field(default_factory=lambda: np.zeros(STOCK_TAPS, dtype=np.float32))
    history: F32 = field(
        default_factory=lambda: np.zeros(STOCK_TAPS + INTERP * BLOCK_SIZE, dtype=np.float32)
    )
    gain: np.float32 = _ZERO
    delta: np.float32 = _ZERO

    def reset(self) -> None:
        """Zero the ring, weights, history, error and counter (not the gain or its step)."""
        self.e_prev = np.float32(0.0)
        self.blocks = 0
        self.ring[:] = 0.0
        self.weights[:] = 0.0
        self.history[:] = 0.0

    def process(self, u: F32, leak: np.float32, *, adapt: bool = True) -> F32:
        """96 interpolated samples in, ``g * e`` out (``adapt=False`` holds the weights at 0)."""
        count = len(u)
        self.history[STOCK_TAPS:] = u
        desired = np.empty(count, dtype=np.float32)
        for n in range(count):
            self.ring[self.index] = u[n]
            self.index = (self.index + 1) % STOCK_RING
            desired[n] = self.ring[self.index]
        if self.blocks < FAST_BLOCKS:
            mu = MU_FAST
            self.blocks += 1
        else:
            mu = MU_SLOW
        if not adapt:
            mu = np.float32(0.0)
        err = np.empty(count, dtype=np.float32)
        w = self.weights
        e_prev = self.e_prev
        for n in range(count):
            r = self.history[n : n + STOCK_TAPS]
            a = e_prev * mu
            w *= leak
            w += a * (REF_SCALE * r)
            y = np.float32(np.dot(w, r))
            e_prev = np.float32(desired[n] - y)
            err[n] = e_prev
        self.e_prev = e_prev
        self.history[:STOCK_TAPS] = self.history[count:]
        out = np.empty(count, dtype=np.float32)
        g = self.gain
        for n in range(count):
            out[n] = g * err[n]
            g = np.float32(g + self.delta)
            g = min(g, np.float32(1.0))
            g = max(g, np.float32(0.0))
        self.gain = g
        return out


class StockDnf:
    """The FT-991A DNF, fed 48-sample blocks like the audio chain."""

    def __init__(self, *, adapt: bool = True) -> None:
        """Power-up state (0x11807240): everything zero, bank 2 on air.

        ``adapt=False`` holds the weights at zero, which leaves only the DNF's fixed path
        (clip, interpolation, low-pass, delay, decimation): the reference against which
        the evaluation measures what the adaptive part removes.
        """
        self.adapt = adapt
        self.banks = (StockBank(), StockBank(gain=np.float32(1.0)))
        self.filter_state = np.zeros((6, 2), dtype=np.float32)
        self.phase = 0
        self.toggle = 0
        self.ramp = np.float32(0.0)
        self.latch = 0
        self.leak = LEAK

    def full_reset(self) -> None:
        """0x11806B74: both banks, the filter state and the hand-over (not the fade steps)."""
        for bank in self.banks:
            bank.reset()
        self.banks[0].gain = np.float32(0.0)
        self.banks[1].gain = np.float32(1.0)
        self.filter_state[:] = 0.0
        self.phase = 0
        self.toggle = 0
        self.leak = LEAK

    def _hand_over(self) -> None:
        if self.phase > 3:  # noqa: PLR2004 - firmware state count
            self.phase = 0
        elif self.phase == 0:
            self.full_reset()
            self.phase = 1
        elif self.phase == 1:
            old = self.toggle
            self.toggle ^= 1
            self.banks[1 if old == 1 else 0].reset()
            self.ramp = np.float32(0.0)
            self.phase = 2
        elif self.phase == 2:  # noqa: PLR2004
            self.ramp = np.float32(self.ramp + RAMP_STEP)
            if not self.ramp < 1.0:
                up, down = (FADE_STEP, -FADE_STEP) if self.toggle else (-FADE_STEP, FADE_STEP)
                self.banks[0].delta, self.banks[1].delta = up, down
                self.phase = 3
        else:
            fading_in = self.banks[0] if self.toggle else self.banks[1]
            if not fading_in.gain < 1.0:
                self.phase = 1

    def process_block(self, block: npt.NDArray[np.floating], on: bool) -> F32:  # noqa: FBT001
        """One block; ``on`` is the DNF setting (+0x098 non-zero)."""
        setting = 1 if on else 0
        if setting != self.latch:
            self.latch = setting
            if setting:
                self.full_reset()
        self._hand_over()
        x = np.clip(block.astype(np.float32), -CLIP, CLIP)
        overloaded = bool(np.any(np.abs(block) > CLIP))
        self.leak = LEAK_OVERLOAD if overloaded else LEAK
        up = np.zeros(INTERP * BLOCK_SIZE, dtype=np.float32)
        up[::INTERP] = x + x
        u = biquad_cascade(up, self.filter_state)
        out = self.banks[0].process(u, self.leak, adapt=self.adapt)[::INTERP]
        out = out + self.banks[1].process(u.copy(), self.leak, adapt=self.adapt)[::INTERP]
        return out if self.latch else x

    def process(self, signal: npt.NDArray[np.floating], on: bool = True) -> F32:  # noqa: FBT001, FBT002
        """Process a signal with the DNF on (or off); a tail shorter than a block is dropped."""
        count = len(signal) // BLOCK_SIZE
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_block(signal[span], on)
        return out


FTX_TAPS: Final = 128
FTX_DELAY: Final = 257
"""Samples (at 24 kHz) between the desired sample and the newest tap: 384 - 127."""
FTX1_POWER_FLOOR: Final = np.float32(0.001)  # FTX-1 0x203A68, in the FTX-1's own scaling
FTX_POWER_FLOOR: Final = np.float32(1e-5)
"""Regressor-energy floor: below about -68 dBFS RMS (64 taps) adaptation slows. The
FTX-1's 0.001 is for its own signal scaling, which is not known; at the FT-991A levels
used here it would stop the DNF notching tones below about -48 dBFS."""
FTX_MU: Final = np.float32(3e-4)
"""Normalised step: the trade-off between notch speed and voice loss (report §5)."""
FTX_LEAK: Final = np.float32(1.0 - 3e-7)
"""``1 - mu / 1000``: weak enough not to limit the notch depth at this step size."""
FTX_FADE_STEP: Final = np.float32(1.0 / 12000.0)  # FTX-1: 1/12000 per output sample


@dataclass(frozen=True)
class FtxParams:
    """Design parameters of the FTX-1-style DNF."""

    mu: np.float32 = FTX_MU
    leak: np.float32 = FTX_LEAK
    taps: int = FTX_TAPS
    delay: int = FTX_DELAY
    power_floor: np.float32 = FTX_POWER_FLOOR
    interpolate: bool = True
    """False runs the predictor at 12 kHz on the block itself (no interpolation, no
    low-pass); then 64 taps and a 128-sample delay span the same time as 128 and 257 at
    24 kHz, for a quarter of the work."""

    @property
    def factor(self) -> int:
        """Samples per input sample that the predictor runs on."""
        return INTERP if self.interpolate else 1


FTX_12K: Final = FtxParams(taps=64, delay=128, interpolate=False)


class FtxDnf:
    """The FTX-1-style DNF for the FT-991A chain, fed 48-sample blocks."""

    def __init__(self, params: FtxParams | None = None) -> None:
        """Switched off, with empty state."""
        self.params = params or FtxParams()
        p = self.params
        self.filter_state = np.zeros((6, 2), dtype=np.float32)
        self.weights = np.zeros(p.taps, dtype=np.float32)
        self.line = np.zeros(p.delay + p.taps - 1 + p.factor * BLOCK_SIZE, dtype=np.float32)
        """Predictor input, oldest first; the last block's worth of entries is current."""
        self.gain = np.float32(0.0)
        self.on = False

    def reset(self) -> None:
        """Switch-on: zero the weights, history and filter state; start the fade from dry."""
        self.filter_state[:] = 0.0
        self.weights[:] = 0.0
        self.line[:] = 0.0
        self.gain = np.float32(0.0)

    def process_block(self, block: npt.NDArray[np.floating], on: bool) -> F32:  # noqa: FBT001
        """One block; ``on`` is the DNF setting."""
        x = block.astype(np.float32)
        if on and not self.on:
            self.reset()
        self.on = on
        if not on:
            return x
        p = self.params
        count = p.factor * BLOCK_SIZE
        if p.interpolate:
            up = np.zeros(count, dtype=np.float32)
            up[::INTERP] = x + x
            u = biquad_cascade(up, self.filter_state)
        else:
            u = x
        line = self.line
        line[: len(line) - count] = line[count:]
        line[len(line) - count :] = u
        base = len(line) - count
        err = np.empty(count, dtype=np.float32)
        w = self.weights
        for n in range(count):
            r = line[base + n - p.delay - p.taps + 1 : base + n - p.delay + 1]
            e = np.float32(line[base + n] - np.float32(np.dot(w, r)))
            power = max(np.float32(np.dot(r, r)), p.power_floor)
            step = np.float32(p.mu * e / power)
            w *= p.leak
            w += step * r
            err[n] = e
        wet = err[:: p.factor]
        out = np.empty(BLOCK_SIZE, dtype=np.float32)
        g = self.gain
        for n in range(BLOCK_SIZE):
            out[n] = x[n] * (np.float32(1.0) - g) + wet[n] * g
            if g < 1.0:
                g = min(np.float32(g + FTX_FADE_STEP), np.float32(1.0))
        self.gain = g
        return out

    def process(self, signal: npt.NDArray[np.floating], on: bool = True) -> F32:  # noqa: FBT001, FBT002
        """Process a signal with the DNF on (or off); a tail shorter than a block is dropped."""
        count = len(signal) // BLOCK_SIZE
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_block(signal[span], on)
        return out
