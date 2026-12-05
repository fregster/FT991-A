"""Weight clamp and weaker leak on the ``nlms-refined`` DNR, WS11 D11.12 (lab step).

This is :class:`ft991a_lab.nlms.NlmsDnr` (the D11.2 specification, ``nlms-refined``) with
one extra operation in the per-sample loop, after each weight update::

    w[i] = clamp(A·(w[i] + g1·m[n+i]), -W, +W)       # then y = lanes(w[i] · x_n[i])

and, optionally, a weaker leak ``A' = 1 - (1 - A)/k`` (:func:`ft991a_lab.dnr_clamp.weaker`,
the same transform as D5.6). Everything else is the D11.2 specification: the energy pass,
the per-level ``K``, the lane order, the clips, the fast-start and the fade. With no clamp
and ``k = 1`` the output is bit-identical to :class:`ft991a_lab.nlms.NlmsDnr`.

The clamped weight is the one used for the output sum and the one stored, as in D5.6's
:class:`ft991a_lab.dnr_clamp.ClampedDnr`; the kernel must keep that order.

Idea source (idea only; the code is our own, CLAUDE.md rule 5): the Icom IC-7300 DSP
clamps every weight of its short leaky-LMS stages to ±0.999995 after each update
(``analysis/icom7300/NOTES.md`` §3.2: arithmetic verified, role inferred). WS5 D5.6
(``lab/reports/d5.6-dnr-clamp-prestage.md``) studied it on the un-normalised LMS.

The model records, per instance, the largest ``|w[i]|`` seen after any update and before
the clamp (:attr:`ClampNlmsDnr.peak`), and how many weight updates the clamp changed
(:attr:`ClampNlmsDnr.clamp_hits`).
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import TYPE_CHECKING

import numpy as np

from ft991a_lab import BLOCK_SIZE, nlms
from ft991a_lab import dnr_clamp as c
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]


@dataclass(frozen=True)
class ClampNlmsVariant(nlms.NlmsVariant):
    """An NLMS variant with an optional per-update weight clamp and a weaker leak."""

    clamp: float | None = None
    """Bound ``W`` on every ``|w[i]|`` after each update; ``None`` is no clamp."""
    leak_scale: float = 1.0
    """``k`` of ``A' = 1 - (1 - A)/k``; 1 keeps the base tables' leak."""

    def tables(self) -> d.Variant:
        """The NLMS tables, with the leak weakened by :attr:`leak_scale`."""
        base = super().tables()
        if self.leak_scale == 1.0:
            return base
        return replace(base, leak=tuple(c.weaker(a, self.leak_scale) for a in base.leak))


def variant(
    clamp: float | None = None,
    leak_scale: float = 1.0,
    base: nlms.NlmsVariant = nlms.NLMS_REFINED,
) -> ClampNlmsVariant:
    """``base`` with a clamp and a leak scale, named after all three."""
    name = base.name
    if leak_scale != 1.0:
        name += f" leak/{leak_scale:g}"
    name += f" C={'none' if clamp is None else f'{clamp:g}'}"
    kept = {f.name: getattr(base, f.name) for f in fields(base)}
    kept.update(name=name, clamp=clamp, leak_scale=leak_scale)
    return ClampNlmsVariant(**kept)


class ClampNlmsDnr(nlms.NlmsDnr):
    """:class:`ft991a_lab.nlms.NlmsDnr` with the per-update clamp."""

    def __init__(self, variant_: nlms.NlmsVariant, *, trace: bool = False) -> None:
        """Boot state, as :class:`ft991a_lab.nlms.NlmsDnr`."""
        super().__init__(variant_, trace=trace)
        bound = variant_.clamp if isinstance(variant_, ClampNlmsVariant) else None
        self.clamp = None if bound is None else np.float32(bound)
        self.clamp_hits = 0
        self.peak = 0.0
        """Largest ``|w[i]|`` after any update, before the clamp."""

    def _lms(self, desired: F32, leak: np.float32, beta: np.float32) -> tuple[F32, F32]:
        steps = (np.float32(beta * self.scale) * self.reciprocals()).astype(np.float32)
        mux = (d.MU * self.line).astype(np.float32)
        y_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        e_out = np.empty(BLOCK_SIZE, dtype=np.float32)
        w = self.weights
        e_prev = self.error_prev
        bound = self.clamp
        peak = self.peak
        for n in range(BLOCK_SIZE):
            g1 = np.float32(e_prev * steps[n])
            x = self.line[n : n + d.TAPS]
            w = leak * (w + g1 * mux[n : n + d.TAPS])
            top = float(np.max(np.abs(w)))
            peak = max(peak, top)
            if bound is not None and top > bound:
                self.clamp_hits += int(np.count_nonzero(np.abs(w) > bound))
                w = np.clip(w, -bound, bound)
            y = np.clip(nlms.lane_sum(w * x), -d.CLIP, d.CLIP)
            e_prev = np.clip(np.float32(desired[n] - y), -d.CLIP, d.CLIP)
            y_out[n] = y
            e_out[n] = e_prev
        self.weights = w
        self.error_prev = e_prev
        self.peak = peak
        return y_out, e_out
