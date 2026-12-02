"""Receive AGC models (D5.5): the stock FT-991A AGC and an FTX-1-style design.

Both run at the IF rate, 96 kHz (:data:`FS`), where the stock AGC runs: it is called from
the INT5 path on 32-sample blocks, after the level meter (``analysis/dsp/NOTES.md`` §10.3;
WS5 reading of 0x11807A48, ``lab/reports/d5.5-agc.md`` §2). Signals are real arrays at
96 kHz. The lab models the IF as baseband audio at that rate, which is what matters to an
RMS detector.

:class:`StockAgc` follows the stock routine's arithmetic block by block in float32:

- detector: RMS of the 32-sample block, averaged with the previous block's RMS;
- target gain ``REF / level``, capped at ``Gmax``; attack is instant;
- hang: 60 blocks (20 ms) after an attack;
- release: exponential in dB towards ``Gmax``. The gap shrinks by ``exp(-3.14 x)``, where
  ``x`` grows by ``32 / (96 * delay_ms)`` per block, so it is 4.3 % of its start after
  ``delay_ms``;
- quirk (verified control flow): an attack to a target above 60 dB skips the hang and
  resumes the previous release curve, which can undo the attack on the next block.

:class:`FtxAgc` is the FTX-1 law (``analysis/ftx1/NOTES.md`` §5.5): a 32-sample sliding RMS
per sample, instant attack, and a release linear in dB, 40 dB per ``delay_ms``, no hang.
It uses the stock reference level and ``Gmax``, so the two differ only in their dynamics.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

F32 = npt.NDArray[np.float32]
F64 = npt.NDArray[np.float64]

FS: Final = 96_000
BLOCK: Final = 32
"""Samples per stock AGC call (1/3 ms)."""
REF: Final = np.float32(0.0035355339)  # 0x3B67B46A
"""Stock target output RMS, about -49 dBFS."""
HANG_BLOCKS: Final = 60
"""Stock hang: the counter steps by 1/60 per block from 0 to 1 (20 ms)."""
DECAY_EXP: Final = np.float32(-3.14)  # 0xC048F5C3
GMAX_PER_E: Final = np.float32(0.09456265)  # 0x3DC1AA10
"""dB of maximum gain per count of E (DP+320, 0..1023)."""
ATTACK_HANG_LIMIT_DB: Final = np.float32(60.0)
"""Above this target gain an attack skips the hang (stock quirk)."""
FTX_DECAY_DB: Final = 40.0
"""FTX-1: the release recovers 40 dB per ``delay_ms``."""


@dataclass(frozen=True)
class Settings:
    """Settings shared by both models.

    ``e``, ``p1`` and ``p2`` are the stock inputs to the maximum gain (E from DP+320,
    P1 = +0x086, P2 = +0x088); their user meaning is not known. ``delay_ms`` is P3
    (+0x08C) for the stock and the FTX-1 "delay".
    """

    delay_ms: float = 500.0
    e: int = 1023
    p1: int = 255
    p2: int = 255
    on: bool = True

    @property
    def gmax_db(self) -> np.float32:
        """Maximum gain in dB, as the stock computes it."""
        e = np.float32(min(max(self.e, 0), 1023))
        return np.float32(
            GMAX_PER_E * e
            + np.float32(0.5) * np.float32(self.p1 - 255)
            + np.float32(0.5) * np.float32(255 - self.p2)
            - np.float32(40.0)
        )


def _exp10_db(db: np.float32) -> np.float32:
    return np.float32(10.0 ** (float(db) / 20.0))


class StockAgc:
    """The stock FT-991A AGC (0x11807A48), fed 32-sample blocks."""

    DECAY: Final = 0
    HANG: Final = 1

    def __init__(self, settings: Settings | None = None) -> None:
        """Start as the stock does after a reset: gain at ``Gmax``, releasing."""
        self.s = settings or Settings()
        gmax_db = self.s.gmax_db
        self.rms_prev = np.float32(0.0)
        self.cur_db = gmax_db
        self.cur = _exp10_db(gmax_db)
        self.mode = self.DECAY
        self.hang = np.float32(1.0)
        self.x = np.float32(0.0)
        self.span = np.float32(0.0)
        self.dec_db = gmax_db
        self.dec_lin = self.cur
        self.step = np.float32(32.0 / (96.0 * self.s.delay_ms))

    def gain_block(self, block: F32) -> np.float32:
        """Update the state for one block and return the gain applied to it."""
        gmax_db = self.s.gmax_db
        gmax = _exp10_db(gmax_db)
        rms = np.float32(math.sqrt(float(np.dot(block, block)) / BLOCK))
        level = np.float32(np.float32(0.5) * (rms + self.rms_prev))
        self.rms_prev = rms
        target = gmax if level == 0.0 else min(np.float32(REF / level), gmax)
        target_db = np.float32(20.0 * math.log10(float(target)))
        if target_db < self.cur_db:
            self.cur_db, self.cur = target_db, target
            if target_db > ATTACK_HANG_LIMIT_DB:
                self.hang, self.mode = np.float32(1.0), self.DECAY
            else:
                self.hang, self.mode = np.float32(0.0), self.HANG
        if self.mode == self.HANG:
            if self.hang < 1.0:
                self.hang = np.float32(self.hang + np.float32(1.0 / HANG_BLOCKS))
                return self._applied(gmax)
            self.x = np.float32(0.0)
            self.dec_db = self.cur_db
            self.span = np.float32(gmax_db - self.cur_db)
            self.mode = self.DECAY
        if self.dec_db < gmax_db:
            self.x = np.float32(self.x + self.step)
            gap = np.float32(self.span * np.float32(math.exp(float(DECAY_EXP * self.x))))
            self.dec_db = np.float32(gmax_db - gap)
            self.dec_lin = _exp10_db(self.dec_db)
        self.cur_db, self.cur = self.dec_db, self.dec_lin
        return self._applied(gmax)

    def _applied(self, gmax: np.float32) -> np.float32:
        return self.cur if self.s.on else gmax

    def process(self, signal: npt.NDArray[np.floating]) -> tuple[F32, F32]:
        """Output and per-sample applied gain; a tail shorter than a block is dropped."""
        count = len(signal) // BLOCK
        x = signal[: count * BLOCK].astype(np.float32).reshape(count, BLOCK)
        gains = np.array([self.gain_block(b) for b in x], dtype=np.float32)
        g = np.repeat(gains, BLOCK)
        return (x.reshape(-1) * g).astype(np.float32), g


class FtxAgc:
    """FTX-1-style AGC: sliding 32-sample RMS, instant attack, linear-in-dB release."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Settings as for :class:`StockAgc`; the gain starts at ``Gmax``."""
        self.s = settings or Settings()

    def gain_db(self, signal: npt.NDArray[np.floating]) -> F64:
        """Per-sample gain in dB for a whole signal (the release recursion in closed form).

        ``g[n] = min(target[n], g[n-1] + r, Gmax)`` with ``g[-1] = Gmax`` equals
        ``min(Gmax, min over k <= n of (target[k] + (n - k) r))``.
        """
        gmax_db = float(self.s.gmax_db)
        x = signal.astype(np.float64)
        csum = np.concatenate(([0.0], np.cumsum(x * x)))
        n = np.arange(len(x))
        window = csum[n + 1] - csum[np.maximum(n + 1 - BLOCK, 0)]
        rms = np.sqrt(np.maximum(window, 0.0) / BLOCK)
        with np.errstate(divide="ignore"):
            target = np.minimum(20.0 * np.log10(float(REF) / rms), gmax_db)
        if not self.s.on:
            return np.full(len(x), gmax_db)
        rate = FTX_DECAY_DB / (self.s.delay_ms * 1e-3 * FS)
        ramp = n * rate
        gain: F64 = np.minimum(np.minimum.accumulate(target - ramp) + ramp, gmax_db)
        return gain

    def process(self, signal: npt.NDArray[np.floating]) -> tuple[F32, F32]:
        """Output and per-sample applied gain (linear)."""
        g = (10.0 ** (self.gain_db(signal) / 20.0)).astype(np.float32)
        return (signal.astype(np.float32) * g).astype(np.float32), g
