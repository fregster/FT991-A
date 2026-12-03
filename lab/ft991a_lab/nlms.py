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
lane ``j`` sums the terms with ``i ≡ j (mod 4)`` in increasing ``i``, starting from +0.0
then ``(l0 + l1) + (l2 + l3)``. It is used for both the energy and the output sum ``y``.
Four lanes let a C674x loop issue one output accumulate per cycle instead of one per ADDSP
latency (WS10 D10.1 needs 4 cycles per tap for the stock's single accumulator).
``m[k]`` is exactly the stock's per-tap ``mu·x`` (same operands), computed once per block.
``g1 = e_prev·s[n]`` takes one multiply off the serial ``e -> g1`` chain; the stock
computes ``(beta·e_prev)`` and this model's first version multiplied that by ``r``.

A sliding energy sum is deliberately not used: in float32 it can cancel to near zero
after an impulse leaves the window and then give a far too large step.

**D11.1b refinement** (energy pass only; the per-sample loop above is unchanged). A variant
with ``smoothing_s`` set replaces ``energy(x_n)`` in ``s[n]`` by ``pe[n]``::

    p  = energy(x_n)
    ps = a·ps + b·p                     # t1 = a·ps; t2 = b·p; ps = t1 + t2
    pe = max(ps, p·cinv)                # cinv = 1/C, C a power of two
    s[n] = (beta · K[level]) · (1 / (pe + FLOOR))

``a = float32(exp(-1/(tau·12000)))`` and ``b = float32(1 - a)``. ``ps`` persists across
blocks and is zeroed with the weights on the full reset (the dispatcher's job on the
radio). ``K[level] = 128 · P_ref[level]`` is a per-level table, chosen by the dispatcher
and passed in with ``beta``. The cap keeps the step within ``C`` times the instantaneous
NLMS step, so ``mu · beta · K · C`` bounds it after a jump in level (:data:`WORST_STEP`).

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

from ft991a_lab import BLOCK_SIZE, SAMPLE_RATE_HZ
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

LANES: Final = 4
MAX_LEVEL: Final = 15
FLOOR_DBFS: Final = -70.0
"""Regressor power below which the step stops growing (about the FTX-style DNF's -68)."""
FLOOR: Final = np.float32(d.TAPS * 10.0 ** (FLOOR_DBFS / 10.0))
"""Energy floor added to the regressor energy: ``128 · 10^(-70/10)``."""


def lane_sum(terms: F32) -> np.float32:
    """Sum of ``terms`` in the four-lane order (``len(terms)`` a multiple of 4)."""
    rows = terms.astype(np.float32).reshape(-1, LANES)
    start = np.zeros((1, LANES), dtype=np.float32)  # each lane starts from +0.0
    lanes = np.cumsum(np.vstack((start, rows)), axis=0, dtype=np.float32)[-1]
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
    references: tuple[float, ...] = ()
    """D11.1b: ``P_ref`` per level 1..15 (15 entries); empty = ``reference_dbfs`` at every
    level. Level 0 always uses ``reference_dbfs``."""
    smoothing_s: float | None = None
    """D11.1b: time constant of the smoothed regressor power ``ps``; None = no smoothing
    (the D11.1 step ``1/(p + FLOOR)``)."""
    cap: int = 1
    """D11.1b: safety cap ``C`` (a power of two): the power used is ``max(ps, p/C)``, so
    the step is never more than ``C`` times the instantaneous NLMS step."""

    def __post_init__(self) -> None:
        """Check the D11.1b fields."""
        if self.references and len(self.references) != MAX_LEVEL:
            msg = f"references needs {MAX_LEVEL} entries (levels 1..{MAX_LEVEL})"
            raise ValueError(msg)
        if self.cap < 1 or self.cap & (self.cap - 1):
            msg = "cap must be a power of two"
            raise ValueError(msg)

    def reference_for(self, level: int) -> float:
        """``P_ref`` (dB) at DNR ``level`` (0..15)."""
        if self.references and level >= 1:
            return self.references[level - 1]
        return self.reference_dbfs

    def scale(self, level: int = 0) -> np.float32:
        """``K = 128 · P_ref(level)``, the factor applied to the stock code's ``beta``."""
        return np.float32(d.TAPS * 10.0 ** (self.reference_for(level) / 10.0))

    def smoothing(self) -> tuple[np.float32, np.float32]:
        """``(a, b)`` of ``ps = a·ps + b·p``: ``a = exp(-1/(tau·fs))``, ``b = 1 - a``."""
        if self.smoothing_s is None:
            return np.float32(0.0), np.float32(1.0)
        a = np.float32(np.exp(-1.0 / (self.smoothing_s * SAMPLE_RATE_HZ)))
        return a, np.float32(1.0 - a)

    def cap_inverse(self) -> np.float32:
        """``1/C``, exact in float32."""
        return np.float32(1.0 / self.cap)

    def tables(self) -> d.Variant:
        """``base`` unchanged except that the -10/+10 dB wrapper is off.

        The tables stay the base DNR's own, so stage A and the NLMS can share them on the
        radio; the NLMS kernel multiplies the ``beta`` it is passed by :meth:`scale`.
        """
        return replace(self.base, name=self.name, wrapper_scaling=False)

    def step_at(self, level: int) -> float:
        """Normalised step ``mu · beta_max · K`` at ``level`` (fast-start included)."""
        beta = self.base.step[level] * (1.0 if level >= 8 else float(d.STEADY_STEP_SCALE))  # noqa: PLR2004 - firmware constant
        return float(d.MU) * float(beta) * float(self.scale(level))

    def max_step(self) -> float:
        """Largest normalised step ``mu · beta_n · K`` over levels 1..15 (fast-start included).

        NLMS converges for a normalised step below 2; the one-sample-delayed update lowers
        that bound, so the variants below keep it under :data:`MAX_STEP`.
        """
        return max(self.step_at(level) for level in range(1, MAX_LEVEL + 1))

    def worst_step(self) -> float:
        """Largest step relative to the instantaneous regressor energy: ``max_step · C``.

        The power used is never below ``p/C``, so this bounds the step after a jump in
        input level (D11.1b keeps it at or below :data:`WORST_STEP`).
        """
        return self.max_step() * self.cap


MAX_STEP: Final = 0.5
WORST_STEP: Final = 1.0
"""D11.1b bound on :meth:`NlmsVariant.worst_step` (the classic NLMS optimum, half the
textbook stability limit of 2)."""
NLMS_STOCK: Final = NlmsVariant("nlms-stock", d.STOCK, -24.0)
"""Stock tables, matched at a regressor power of -24 dB (chosen in report §3; the stock's
own operating level is unverified)."""
NLMS_FTDX10: Final = NlmsVariant("nlms-ftdx10", d.FTDX10_TABLES_UNSCALED, -34.0)
"""FTDX10 tables, matched 10 dB lower: the FTDX10's -10 dB pre-scale folded into P_ref."""
NLMS_REFINED: Final = NlmsVariant(
    "nlms-refined",
    d.FTDX10_TABLES_UNSCALED,
    -34.0,
    references=(
        -37.0,
        -37.0,
        -37.0,
        -37.0,
        -37.0,
        -35.0,
        -33.0,
        -31.0,
        -29.5,
        -28.0,
        -29.5,
        -31.0,
        -28.0,
        -25.0,
        -22.0,
    ),
    smoothing_s=0.5,
    cap=4,
)
"""D11.1b: ``nlms-ftdx10`` with the smoothed, capped energy pass and per-level ``P_ref``,
as chosen on the tuning set (``lab/reports/d11.1b-nlms-tuning.md``)."""
NLMS_VARIANTS: Final = (NLMS_STOCK, NLMS_FTDX10, NLMS_REFINED)


class NlmsDnr(d.LmsDnr):
    """The stock DNR state machine with the normalised LMS loop."""

    def __init__(self, variant: NlmsVariant, *, trace: bool = False) -> None:
        """Boot state, as :class:`ft991a_lab.dnr_lms.LmsDnr`."""
        super().__init__(variant.tables(), trace=trace)
        self.nlms = variant
        self.floor = variant.floor
        self.scale = variant.scale()
        self.smoothed = variant.smoothing_s is not None
        self.a, self.b = variant.smoothing()
        self.cinv = variant.cap_inverse()
        self.power = np.float32(0.0)
        """``ps``, the smoothed regressor power (D11.1b), carried across blocks."""

    def reciprocals(self) -> F32:
        """``r[n] = 1/(pe[n] + floor)`` for the 48 regressors of this block.

        Without smoothing ``pe[n] = energy(x_n)``. With it (D11.1b), in this order::

            p  = energy(x_n)
            ps = a·ps + b·p          # t1 = a·ps; t2 = b·p; ps = t1 + t2
            pe = max(ps, p·(1/C))
        """
        r = np.empty(BLOCK_SIZE, dtype=np.float32)
        ps = self.power
        for n in range(BLOCK_SIZE):
            p = energy(self.line[n : n + d.TAPS])
            if self.smoothed:
                ps = np.float32(np.float32(self.a * ps) + np.float32(self.b * p))
                p = max(ps, np.float32(p * self.cinv))
            r[n] = np.float32(1.0) / np.float32(p + self.floor)
        self.power = ps
        return r

    def _full_reset(self) -> None:
        super()._full_reset()
        self.power = np.float32(0.0)

    def process_block(self, block: F32, level: int) -> F32:
        """As the stock code, with ``K`` taken for this block's level (D11.1b)."""
        self.scale = self.nlms.scale(min(level & 0xFFFF, MAX_LEVEL))
        return super().process_block(block, level)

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
