"""Contour models (D5.5): the stock FT-991A contour and an FTX-1-style design.

Both are one peaking biquad at 12 kHz, run on 48-sample blocks.

:func:`stock_coeffs` follows the stock designer 0x11811C00 operation by operation in
float32 (WS5 reading, ``lab/reports/d5.5-contour.md`` §2). It is a Regalia-Mitra
peaking section, ``H = ((1 + K) + (1 - K) A(z)) / 2``, with ``A(z)`` a second-order
allpass. ``K`` is the dB table value ``10^(dB/20)`` used directly, and ``tan(x)`` is
approximated by ``x``. ``W`` (the width setting, 0 meaning 0.5) acts roughly as Q, and
for cuts the bandwidth term is divided by ``K``.

:func:`rbj_coeffs` is the FTX-1 form (``analysis/ftx1/NOTES.md`` §5.6): the RBJ cookbook
peaking EQ with ``A = 10^(dB/40)`` and ``alpha = sin(w0) / (2 Q)``. The FTX-1's width
table is only partly known, so the comparison uses ``Q = W``.

:class:`Contour` runs either design as the stock stage does: a direct-form-II transposed
section whose coefficients are replaced on a setting change, keeping its state.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable

    import numpy.typing as npt

F32 = np.float32
FS: Final = 12_000
TWO_PI: Final = F32(6.2831855)  # 0x40C90FDB
INV_FS: Final = F32(8.333333e-5)  # 0x38AEC33E
DB_TABLE: Final = np.array([10.0 ** (k / 20.0) for k in range(-40, 41)], dtype=np.float32)
"""0x118327D0: 10^(k/20) for k = -40..+40."""

Coeffs = tuple[float, float, float, float, float]
"""b0, b1, b2, a1, a2 (the section subtracts the a terms)."""


def stock_width(width: int) -> float:
    """The stock's W: 0 becomes 0.5, anything else is used as is (no clamp)."""
    return 0.5 if width == 0 else float(width)


def stock_coeffs(f_hz: float, db: int, width: int) -> Coeffs:
    """Coefficients as 0x11811C00 computes them (float32, in its order)."""
    g = DB_TABLE[min(max(db + 40, 0), 80)]
    w = F32(stock_width(width))
    w0 = F32(F32(TWO_PI * F32(f_hz)) * INV_FS)
    den = F32(w * F32(g + g)) if g < 1.0 else F32(w + w)
    q = F32(w0 / den)
    r = F32(F32(F32(1.0) - q) / F32(F32(1.0) + q))
    c = F32(math.cos(float(w0)))
    m = F32(F32(-0.5) * r)
    t = F32(F32(0.25) + F32(F32(0.5) * m))
    p = F32(c * F32(F32(0.5) - m))
    b0 = F32(F32(F32(F32(g - F32(1.0)) * t) + F32(0.5)) * F32(2.0))
    b2 = F32(F32(F32(t * F32(F32(1.0) - g)) - m) * F32(2.0))
    return (float(b0), float(F32(-2.0) * p), float(b2), float(F32(-2.0) * p), float(-2.0 * m))


def rbj_coeffs(f_hz: float, db: int, width: int) -> Coeffs:
    """RBJ cookbook peaking EQ with ``Q = W`` (the FTX-1 form)."""
    a = 10.0 ** (db / 40.0)
    w0 = 2.0 * math.pi * f_hz / FS
    alpha = math.sin(w0) / (2.0 * stock_width(width))
    a0 = 1.0 + alpha / a
    return (
        (1.0 + alpha * a) / a0,
        -2.0 * math.cos(w0) / a0,
        (1.0 - alpha * a) / a0,
        -2.0 * math.cos(w0) / a0,
        (1.0 - alpha / a) / a0,
    )


DESIGNS: Final[dict[str, Callable[[float, int, int], Coeffs]]] = {
    "stock": stock_coeffs,
    "ftx-1 style": rbj_coeffs,
}


def response_db(coeffs: Coeffs, freqs_hz: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Magnitude response in dB at ``freqs_hz``."""
    b0, b1, b2, a1, a2 = coeffs
    z = np.exp(-2j * np.pi * freqs_hz / FS)
    h = (b0 + b1 * z + b2 * z * z) / (1.0 + a1 * z + a2 * z * z)
    found: npt.NDArray[np.float64] = 20.0 * np.log10(np.abs(h))
    return found


class Contour:
    """One contour stage: a DF2T biquad; ``f_hz == 0`` is off (input passed through)."""

    def __init__(self, design: str = "stock") -> None:
        """Off, with zero state."""
        self.design = DESIGNS[design]
        self.state = np.zeros(2, dtype=np.float32)
        self.coeffs: Coeffs | None = None

    def set(self, f_hz: float, db: int, width: int) -> None:
        """A setting change: new coefficients, state kept (zeroed when switching on)."""
        if f_hz == 0.0:
            self.coeffs = None
            return
        if self.coeffs is None:
            self.state[:] = 0.0
        self.coeffs = self.design(f_hz, db, width)

    def process(self, x: npt.NDArray[np.floating]) -> npt.NDArray[np.float32]:
        """Filter ``x`` with the current setting (float32, DF2T)."""
        y = x.astype(np.float32)
        if self.coeffs is None:
            return y
        b0, b1, b2, a1, a2 = (F32(v) for v in self.coeffs)
        s1, s2 = self.state
        for n, xn in enumerate(y):
            yn = F32(b0 * xn + s1)
            s1 = F32(b1 * xn - a1 * yn + s2)
            s2 = F32(b2 * xn - a2 * yn)
            y[n] = yn
        self.state[:] = (s1, s2)
        return y
