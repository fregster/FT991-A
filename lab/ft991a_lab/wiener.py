"""FFT Wiener noise reduction for the FT-991A (DNR v2 stage B), float32 reference model.

The structure follows the FTX-1 DNR (``analysis/ftx1/NOTES.md`` §5.2): 512-point frames,
50 % overlap at 12 kHz, a per-bin Wiener gain driven by a decision-directed a-priori SNR
with smoothing 0.98. The FTX-1's window, gain floor and noise tracker were not fully
recovered, so those are our own choices (WS5 brief, "Risks"):

- **Analysis/synthesis:** periodic square-root Hann window on both sides. At a hop of
  N/2 the squared windows sum to one (Princen and Bradley, 1986), so with unit gains the
  output is the input delayed by :data:`LATENCY` samples, to float32 rounding.
- **Noise PSD:** the speech-presence-probability (SPP) estimator of Gerkmann and Hendriks,
  "Unbiased MMSE-based noise power estimation with low complexity and low tracking
  delay", IEEE TASLP 20(4), 2012. It does not freeze during speech the way a plain
  recursive average (the FTX-1's ``N = 0.99·N + 0.01·|X|²``) inflates.
- **A-priori SNR:** decision-directed (Ephraim and Malah, IEEE TASSP 32(6), 1984), with
  ``alpha = 0.98`` as in the FTX-1 and a floor ``xi_min`` that limits musical noise
  (Cappé, IEEE TSAP 2(2), 1994).
- **Gain:** Wiener, ``G = xi/(1+xi)`` (Scalart and Vieira Filho, ICASSP 1996), limited
  below by a level-dependent floor ``G_min``.
- **Strength:** the DNR setting 1..15 maps monotonically to the gain floor (-3 dB to
  -15 dB) and to a noise over-estimation factor (1.0 to 1.5). Level 0 is bypass. The
  top end was capped where the residual-tone indicator started to rise on pink noise
  (``lab/reports/d5.3-wiener-nr.md``).

**No divergence by construction:** every per-bin gain is in ``[G_min, 1]``, so each
output frame's spectrum is no larger than its input's, and overlap-add of two bounded
frames is bounded. There is no adaptive filter to run away, and the gain depends only on
ratios of powers, so the behaviour does not depend on the absolute input level (unlike
the leaky LMS).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, SAMPLE_RATE_HZ

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

FRAME: Final = 512
HOP: Final = FRAME // 2
BINS: Final = FRAME // 2 + 1
QUEUE: Final = HOP - math.gcd(HOP, BLOCK_SIZE)
"""Pre-filled output queue: the least that never runs dry with 48-sample blocks (240)."""
LATENCY: Final = QUEUE + HOP
"""Output delay in samples: one hop of framing plus :data:`QUEUE` (496 = 41.3 ms)."""
ALPHA_DD: Final = np.float32(0.98)
XI_MIN: Final = np.float32(10.0 ** (-25.0 / 10.0))
# Gerkmann-Hendriks SPP estimator constants (their recommended values).
XI_H1: Final = np.float32(10.0 ** (15.0 / 10.0))
SPP_SMOOTH: Final = np.float32(0.9)
SPP_CAP: Final = np.float32(0.99)
NOISE_SMOOTH: Final = np.float32(0.8)
INIT_FRAMES: Final = 8
"""Frames averaged to initialise the noise PSD (171 ms): assumes the first moments are noise-led."""


def window() -> F32:
    """Periodic square-root Hann window of :data:`FRAME` points."""
    n = np.arange(FRAME)
    return np.sqrt(0.5 - 0.5 * np.cos(2.0 * np.pi * n / FRAME)).astype(np.float32)


@dataclass(frozen=True)
class Strength:
    """The two parameters the DNR level sets."""

    gain_floor: np.float32
    """Lowest per-bin gain (linear amplitude)."""
    oversubtraction: np.float32
    """Factor applied to the noise PSD in the SNR estimates."""


def strength(level: int) -> Strength:
    """Map DNR level 1..15 to a strength; both parameters are monotonic in the level.

    Floor: -3 dB at level 1 to -15 dB at level 15 (6/7 dB per step). Over-subtraction:
    1.0 to 1.5 in equal steps.
    """
    if not 1 <= level <= 15:  # noqa: PLR2004 - the radio's DNR range
        msg = f"DNR level must be 1..15, got {level}"
        raise ValueError(msg)
    floor_db = -3.0 - 12.0 * (level - 1) / 14.0
    return Strength(
        gain_floor=np.float32(10.0 ** (floor_db / 20.0)),
        oversubtraction=np.float32(1.0 + 0.5 * (level - 1) / 14.0),
    )


class WienerNr:
    """Streaming Wiener noise reducer, fed 48-sample blocks like the FT-991A audio chain."""

    def __init__(self) -> None:
        """Start with empty buffers and an uninitialised noise estimate."""
        self.window = window()
        self.frame = np.zeros(FRAME, dtype=np.float32)
        self.pending = np.zeros(0, dtype=np.float32)
        self.overlap = np.zeros(HOP, dtype=np.float32)
        self.ready = np.zeros(QUEUE, dtype=np.float32)
        self.noise = np.zeros(BINS, dtype=np.float32)
        self.spp = np.zeros(BINS, dtype=np.float32)
        self.prev_gain2_snr = np.zeros(BINS, dtype=np.float32)
        self.frames_seen = 0
        self.last_gain = np.ones(BINS, dtype=np.float32)

    def _update_noise(self, power: F32) -> None:
        if self.frames_seen < INIT_FRAMES:
            k = np.float32(self.frames_seen)
            self.noise = (self.noise * k + power) / (k + np.float32(1.0))
            return
        snr = power / np.maximum(self.noise, np.float32(1e-30))
        ratio = XI_H1 / (np.float32(1.0) + XI_H1)
        presence = np.float32(1.0) / (
            np.float32(1.0) + (np.float32(1.0) + XI_H1) * np.exp(-snr * ratio)
        )
        self.spp = SPP_SMOOTH * self.spp + (np.float32(1.0) - SPP_SMOOTH) * presence
        presence = np.where(self.spp > SPP_CAP, np.minimum(presence, SPP_CAP), presence)
        expected = (np.float32(1.0) - presence) * power + presence * self.noise
        smoothed = NOISE_SMOOTH * self.noise + (np.float32(1.0) - NOISE_SMOOTH) * expected
        self.noise = smoothed.astype(np.float32)

    def _gain(self, power: F32, s: Strength) -> F32:
        noise = np.maximum(s.oversubtraction * self.noise, np.float32(1e-30))
        gamma = power / noise
        ml = np.maximum(gamma - np.float32(1.0), np.float32(0.0))
        xi = ALPHA_DD * self.prev_gain2_snr + (np.float32(1.0) - ALPHA_DD) * ml
        xi = np.maximum(xi, XI_MIN)
        gain = np.maximum(xi / (np.float32(1.0) + xi), s.gain_floor)
        self.prev_gain2_snr = gain * gain * gamma
        result: F32 = gain.astype(np.float32)
        return result

    def _process_frame(self, s: Strength) -> F32:
        spectrum = np.fft.rfft(self.frame * self.window)
        power = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float32)
        self._update_noise(power)
        gain = self._gain(power, s)
        self.frames_seen += 1
        self.last_gain = gain
        out = np.fft.irfft(spectrum * gain, n=FRAME).astype(np.float32) * self.window
        hop_out = self.overlap + out[:HOP]
        self.overlap = out[HOP:].copy()
        return hop_out

    def process_block(self, block: F32, level: int) -> F32:
        """Process one 48-sample block. Output is delayed by :data:`LATENCY` samples.

        Level 0 returns the block unchanged (no delay); switching to and from 0 mid-stream
        is left to the integration (WS6), which must cross-fade with a delayed dry path.
        """
        x = block.astype(np.float32)
        if level == 0:
            return x
        s = strength(level)
        self.pending = np.concatenate((self.pending, x))
        while len(self.pending) >= HOP:
            self.frame = np.concatenate((self.frame[HOP:], self.pending[:HOP]))
            self.pending = self.pending[HOP:]
            self.ready = np.concatenate((self.ready, self._process_frame(s)))
        out = self.ready[:BLOCK_SIZE]
        self.ready = self.ready[BLOCK_SIZE:]
        return out

    def process(self, signal: npt.NDArray[np.floating], level: int) -> F32:
        """Process a signal at a fixed level; a tail shorter than one block is dropped."""
        count = len(signal) // BLOCK_SIZE
        x = np.asarray(signal[: count * BLOCK_SIZE], dtype=np.float32)
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_block(x[span], level)
        return out


@dataclass(frozen=True)
class Cost:
    """Static resource estimate for the C674x kernel (D5.4 refines it)."""

    cycles_per_frame: int
    cycles_per_second: int
    worst_block_fraction: float
    """Worst single 4 ms block (the one that completes a frame) as a fraction of its budget."""
    state_bytes: int


def cost_estimate(cpu_hz: float = 368.64e6) -> Cost:
    """Cycle and memory estimate for the C674x (``analysis/dsp/NOTES.md`` §11 budget).

    Per frame: a 512-point real FFT and inverse done as 256-point complex FFTs plus a split
    step (TI DSPLIB ``DSPF_sp_fftSPxSP`` is about 2.4k cycles for 256 points; split about
    1k), windowing 2 x 512 multiplies, and per-bin work for 257 bins of about 60 cycles
    (one ``exp`` approximation, two reciprocals with ``rcpsp`` plus Newton steps, about 20
    multiply-adds). State: frame, overlap, window, five per-bin arrays, FFT work area and
    twiddles, all float32.
    """
    fft_pair = 2 * (2_400 + 1_000)
    windowing = 2 * FRAME
    per_bin = 60 * BINS
    cycles = fft_pair + windowing + per_bin
    frames_per_second = SAMPLE_RATE_HZ / HOP
    block_budget = cpu_hz * BLOCK_SIZE / SAMPLE_RATE_HZ
    floats = FRAME + HOP + FRAME + 5 * BINS + 2 * FRAME + FRAME + QUEUE + HOP
    return Cost(
        cycles_per_frame=cycles,
        cycles_per_second=round(cycles * frames_per_second),
        worst_block_fraction=cycles / block_budget,
        state_bytes=4 * floats,
    )
