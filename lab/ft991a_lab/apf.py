"""APF models (D5.5): the stock FT-991A type-0 band-pass and a three-section candidate.

Both run at 12 kHz on 48-sample blocks, centred on the set frequency.

:func:`stock_coeffs` follows the stock designer 0x11806570 operation by operation in
float32 (WS5 reading, ``lab/reports/d5.5-apf.md`` §2). It designs a bilinear peaking
section with ``t = tan(pi f / 12000)`` (0x11813D40 is ``tanf``), a numerator term of
33.333 t and a denominator term of t / 30, so a pole Q of 30 and +60 dB at ``f``. It then
scales the numerator by 0.001: unity gain at ``f``, falling to -60 dB only towards DC and
Nyquist (the numerator's own Q of about 0.95 keeps the skirts near -40 dB). The stage
multiplies the output by 1.99526 (+6 dB). As read, the last numerator term is
``1 - (t^2 + 33.333 t)``, where the textbook form has ``1 - 33.333 t + t^2``; the
``textbook`` flag gives the latter so the difference can be measured.

:func:`cascade_coeffs` is a WS5 candidate, not a port. The FTX-1 APF is not located
(0x221288, which ``analysis/ftx1/NOTES.md`` §5.6 lists as its APF, designs a notch; see the
report). It is ``SECTIONS`` identical RBJ band-pass sections with 0 dB peak gain,
``b = (alpha, 0, -alpha) / (1 + alpha)``, with ``alpha`` set so that the cascade's -3 dB
width is ``width_hz``.

:class:`Apf` runs a design as the stock stage does: direct-form-II transposed sections,
redesigned on a setting change, with the state cleared at every redesign.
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
PI: Final = F32(3.1415927)  # 0x40490FDB
INV_FS: Final = F32(8.333333e-5)  # 0x38AEC33E
NUM_K: Final = F32(33.333332)  # 0x42055555
DEN_K: Final = F32(0.033333335)  # 0x3D088889
SCALE: Final = F32(0.001)  # 0x3A83126F
OUT_GAIN: Final = F32(1.9952623)  # 0x3FFF64C1, +6 dB
SECTIONS: Final = 3

Coeffs = tuple[float, float, float, float, float]
"""b0, b1, b2, a1, a2 (the section subtracts the a terms)."""


def stock_coeffs(f_hz: float, *, textbook: bool = False) -> Coeffs:
    """Coefficients as 0x11806570 computes them (float32, in its order)."""
    x = F32(F32(F32(f_hz) * PI) * INV_FS)
    t = F32(math.tan(float(x)))
    kt = F32(NUM_K * t)
    t2 = F32(t * t)
    one = F32(1.0)
    a0 = F32(F32(one + F32(DEN_K * t)) + t2)
    b0 = F32(F32(t2 + F32(kt + one)) / a0)
    b1 = F32(F32(F32(t2 - one) + F32(t2 - one)) / a0)
    b2n = F32(F32(one - kt) + t2) if textbook else F32(one - F32(t2 + kt))
    b2 = F32(b2n / a0)
    a2 = F32(F32(t2 + F32(one - F32(DEN_K * t))) / a0)
    return (
        float(F32(SCALE * b0)),
        float(F32(SCALE * b1)),
        float(F32(SCALE * b2)),
        float(b1),
        float(a2),
    )


def _edges(w0: float, alpha: float, level: float) -> tuple[float, float]:
    """Angles where one section is down to ``1 / sqrt(1 + level^2)``.

    One section is ``|H|^2 = 1 / (1 + v^2)`` with ``v = (cos w0 - cos w) / (alpha sin w)``;
    the edges solve ``cos w0 - cos w = +-level alpha sin w`` by bisection.
    """

    def g(sign: float, w: float) -> float:
        return math.cos(w0) - math.cos(w) - sign * level * alpha * math.sin(w)

    def solve(sign: float, lo: float, hi: float) -> float:
        low_positive = g(sign, lo) > 0.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if (g(sign, mid) > 0.0) == low_positive else (lo, mid)
        return 0.5 * (lo + hi)

    return solve(-1.0, 1e-9, w0), solve(1.0, w0, math.pi - 1e-9)


def cascade_alpha(f_hz: float, width_hz: float, sections: int = SECTIONS) -> float:
    """``alpha`` of each section so the cascade is ``width_hz`` wide at -3 dB."""
    w0 = 2.0 * math.pi * f_hz / FS
    level = math.sqrt(2.0 ** (1.0 / sections) - 1.0)
    target = 2.0 * math.pi * width_hz / FS
    lo, hi = 1e-9, 10.0
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        w1, w2 = _edges(w0, mid, level)
        lo, hi = (mid, hi) if w2 - w1 < target else (lo, mid)
    return math.sqrt(lo * hi)


def cascade_coeffs(f_hz: float, width_hz: float) -> Coeffs:
    """One RBJ band-pass section (0 dB peak) of the candidate cascade."""
    w0 = 2.0 * math.pi * f_hz / FS
    alpha = cascade_alpha(f_hz, width_hz)
    a0 = 1.0 + alpha
    return (alpha / a0, 0.0, -alpha / a0, -2.0 * math.cos(w0) / a0, (1.0 - alpha) / a0)


Design = tuple[float, int, "Callable[[float], Coeffs]"]
"""Output gain, number of identical sections, and the per-section designer."""


def stock_width_hz(f_hz: float) -> float:
    """The stock's -3 dB width, about ``f / 30`` (the pole Q)."""
    return f_hz / 30.0


DESIGNS: Final[dict[str, Design]] = {
    "stock": (float(OUT_GAIN), 1, stock_coeffs),
    "stock, textbook b2": (
        float(OUT_GAIN),
        1,
        lambda f: stock_coeffs(f, textbook=True),
    ),
    "3x band-pass, f/30": (1.0, SECTIONS, lambda f: cascade_coeffs(f, stock_width_hz(f))),
    "3x band-pass, 50 Hz": (1.0, SECTIONS, lambda f: cascade_coeffs(f, 50.0)),
}


def response_db(
    design: str, f_hz: float, freqs_hz: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """Magnitude response in dB at ``freqs_hz``, output gain included."""
    gain, sections, designer = DESIGNS[design]
    b0, b1, b2, a1, a2 = designer(f_hz)
    z = np.exp(-2j * np.pi * freqs_hz / FS)
    h = (b0 + b1 * z + b2 * z * z) / (1.0 + a1 * z + a2 * z * z)
    found: npt.NDArray[np.float64] = 20.0 * np.log10(gain * np.abs(h) ** sections)
    return found


def _section(c: Coeffs, x: npt.NDArray[np.float32], state: npt.NDArray[np.float32]) -> None:
    """One DF2T section in place on ``x`` (float32), as 0x11811AA8."""
    b0, b1, b2, a1, a2 = (F32(v) for v in c)
    s1, s2 = state
    for n, xn in enumerate(x):
        yn = F32(b0 * xn + s1)
        s1 = F32(F32(b1 * xn) - F32(a1 * yn) + s2)
        s2 = F32(F32(b2 * xn) - F32(a2 * yn))
        x[n] = yn
    state[:] = (s1, s2)


class Apf:
    """One APF stage; ``f_hz == 0`` is off (input passed through)."""

    def __init__(self, design: str = "stock") -> None:
        """Off, with zero state."""
        self.gain, self.sections, self.designer = DESIGNS[design]
        self.state = np.zeros((self.sections, 2), dtype=np.float32)
        self.coeffs: Coeffs | None = None

    def set(self, f_hz: float) -> None:
        """A setting change: new coefficients and a cleared state, as the stock does."""
        self.state[:] = 0.0
        self.coeffs = None if f_hz == 0.0 else self.designer(f_hz)

    def process(self, x: npt.NDArray[np.floating]) -> npt.NDArray[np.float32]:
        """Filter ``x`` with the current setting (float32)."""
        y = x.astype(np.float32)
        if self.coeffs is None:
            return y
        for k in range(self.sections):
            _section(self.coeffs, y, self.state[k])
        return (y * F32(self.gain)).astype(np.float32)
