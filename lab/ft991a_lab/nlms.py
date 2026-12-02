"""Power-normalised leaky-LMS DNR ("stage A+"), WS11 D11.1: the specification for D11.2.

This is the stock FT-991A DNR of :mod:`ft991a_lab.dnr_lms`, unchanged except in one place:
the step is divided by the energy of the regressor. Everything else stays as in the stock
DNR: the pre-filter, the 32-entry delay ring, the 128 taps, the one-sample-delayed update,
the ±10 clips, the fast-start, the history copy, the OFF→ON reset and the fade.
:class:`NlmsDnr` reuses that code and overrides only the LMS loop.

Sources (ideas and parameter values only; the code is our own, CLAUDE.md rule 5):

- FTX-1 DNF 0x21D6D0: the step is normalised by the input energy with a floor
  (``analysis/ftx1/NOTES.md`` §5.3, inferred there). Its floor (0.001) is in the FTX-1's
  own scaling, so the floor here is a design choice (:data:`FLOOR`);
- FTDX10 IFDSP: -10 dB input scaling around the same LMS (``analysis/ftdx10/NOTES.md``
  §3.1). Here that scaling only sets the reference level at which the FTDX10 tables are
  matched (:data:`NLMS_FTDX10`).

**Per block** (all hoisted out of the per-sample path; ``xl`` is the 176-float line)::

    m[k] = mu · xl[k]                   # k = 0..174 (stock forms the same product per tap)
    b    = beta · K                     # K = 128·P_ref; beta as the stock code passes it
    s[n] = b · (1 / (energy(x_n) + FLOOR))      # n = 0..47, x_n = xl[n .. n+127]

**Per sample** ``n``::

    g1 = e_prev · s[n]
    for i in 0..127: w[i] = A·(w[i] + g1·m[n+i])
    y  = lanes(w[i] · x_n[i])           # same four-lane order as the energy
    y = clip(y, ±10);  e = clip(d[n] - y, ±10);  e_prev = e

**Lane order** (fixed, so the kernel can be proved against it): four partial sums, where
lane ``j`` sums the terms with ``i ≡ j (mod 4)`` in increasing ``i``, starting from +0.0;
then ``(l0 + l1) + (l2 + l3)``. It is used for both the energy and the output sum ``y``.
Four lanes let a C674x loop issue one output accumulate per cycle instead of one per ADDSP
latency (WS10 D10.1 needs 4 cycles per tap for the stock's single accumulator).
``m[k]`` is exactly the stock's per-tap ``mu·x`` (same operands), computed once per block.
``g1 = e_prev·s[n]`` takes one multiply off the serial ``e -> g1`` chain; the stock
computes ``(beta·e_prev)`` and this model's first version multiplied that by ``r``.

A sliding energy sum is deliberately not used: in float32 it can cancel to near zero
after an impulse leaves the window and then give a far too large step.

**Retuning.** With ``r`` in the loop, the stock leak threshold
``lambda = (1-A)/(A·mu·beta)`` becomes relative to the input power. The kernel multiplies
the ``beta`` that the stock code passes (``B[level]`` or ``0.2·B[level]``) by
``K = 128 · P_ref``, the regressor energy at a reference power ``P_ref``. At that power the
model takes the same steps as the table's own DNR; at any other power it behaves as that
DNR would at ``P_ref``. The tables, the fast-start and the fade are the base DNR's own and
unchanged, so on the radio they can be shared with stage A.

On the C674x ``r`` will be RCPSP plus Newton steps, not an IEEE divide. D11.2 treats the
reciprocal as one opaque operation; this model uses float32 division. As in
:mod:`ft991a_lab.dnr_lms`, the model does not flush denormals as the C67x does.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

LANES: Final = 4
FLOOR_DBFS: Final = -70.0
"""Regressor power below which the step stops growing (about the FTX-style DNF's -68)."""
FLOOR: Final = np.float32(d.TAPS * 10.0 ** (FLOOR_DBFS / 10.0))
"""Energy floor added to the regressor energy: ``128 · 10^(-70/10)``."""


def lane_sum(terms: F32) -> np.float32:
    """Sum of ``terms`` in the four-lane order (``len(terms)`` a multiple of 4)."""
    lanes = np.cumsum(terms.astype(np.float32).reshape(-1, LANES), axis=0, dtype=np.float32)[-1]
    return np.float32(np.float32(lanes[0] + lanes[1]) + np.float32(lanes[2] + lanes[3]))


def energy(x: F32) -> np.float32:
    """Sum of ``x[i]²`` in the lane order."""
    return lane_sum((x * x).astype(np.float32))


@dataclass(frozen=True)
class NlmsVariant:
    """An NLMS configuration: a base DNR's tables, matched at ``reference_dbfs``."""

    name: str
    base: d.Variant
    """Leak and step tables, fast-start, fade and reset logic (``wrapper_scaling`` False)."""
    reference_dbfs: float
    """Regressor power (dB re 1.0 per sample) at which the steps equal ``base``'s."""
    floor: np.float32 = FLOOR

    def scale(self) -> np.float32:
        """``K = 128 · P_ref``, the factor applied to the stock code's ``beta``."""
        return np.float32(d.TAPS * 10.0 ** (self.reference_dbfs / 10.0))

    def tables(self) -> d.Variant:
        """``base`` unchanged except that the -10/+10 dB wrapper is off.

        The tables stay the base DNR's own, so stage A and the NLMS can share them on the
        radio; the NLMS kernel multiplies the ``beta`` it is passed by :meth:`scale`.
        """
        return replace(self.base, name=self.name, wrapper_scaling=False)

    def max_step(self) -> float:
        """Largest normalised step ``mu · beta_n`` over levels 1..15 (fast-start included).

        NLMS converges for a normalised step below 2; the one-sample-delayed update lowers
        that bound, so the variants below keep it under :data:`MAX_STEP`.
        """
        betas = [
            self.base.step[level] * (1.0 if level >= 8 else float(d.STEADY_STEP_SCALE))  # noqa: PLR2004 - firmware constant
            for level in range(1, 16)
        ]
        return float(d.MU) * float(max(betas)) * float(self.scale())


MAX_STEP: Final = 0.5
NLMS_STOCK: Final = NlmsVariant("nlms-stock", d.STOCK, -24.0)
"""Stock tables, matched at a regressor power of -24 dB (chosen in report §3; the stock's
own operating level is unverified)."""
NLMS_FTDX10: Final = NlmsVariant("nlms-ftdx10", d.FTDX10_TABLES_UNSCALED, -34.0)
"""FTDX10 tables, matched 10 dB lower: the FTDX10's -10 dB pre-scale folded into P_ref."""
NLMS_VARIANTS: Final = (NLMS_STOCK, NLMS_FTDX10)


class NlmsDnr(d.LmsDnr):
    """The stock DNR state machine with the normalised LMS loop."""

    def __init__(self, variant: NlmsVariant, *, trace: bool = False) -> None:
        """Boot state, as :class:`ft991a_lab.dnr_lms.LmsDnr`."""
        super().__init__(variant.tables(), trace=trace)
        self.floor = variant.floor
        self.scale = variant.scale()

    def reciprocals(self) -> F32:
        """``r[n] = 1/(energy(x_n) + floor)`` for the 48 regressors of this block."""
        r = np.empty(BLOCK_SIZE, dtype=np.float32)
        for n in range(BLOCK_SIZE):
            p = energy(self.line[n : n + d.TAPS])
            r[n] = np.float32(1.0) / np.float32(p + self.floor)
        return r

    def _lms(self, desired: F32, leak: np.float32, beta: np.float32) -> tuple[F32, F32]:
        steps = (np.float32(beta * self.scale) * self.reciprocals()).astype(np.float32)
        mux = (d.MU * self.line).astype(np.float32)
        y_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        e_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        w = self.weights
        e_prev = self.error_prev
        for n in range(BLOCK_SIZE):
            g1 = np.float32(e_prev * steps[n])
            x = self.line[n : n + d.TAPS]
            w = leak * (w + g1 * mux[n : n + d.TAPS])
            y = np.clip(lane_sum(w * x), -d.CLIP, d.CLIP)
            e_prev = np.clip(np.float32(desired[n] - y), -d.CLIP, d.CLIP)
            y_out[n] = y
            e_out[n] = e_prev
        self.weights = w
        self.error_prev = e_prev
        return y_out, e_out
