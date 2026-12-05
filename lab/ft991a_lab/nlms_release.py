"""Faster burst recovery for the ``nlms-refined`` energy pass (WS11 D11.1c).

After a strong burst, ``nlms-refined`` (:data:`ft991a_lab.nlms.NLMS_REFINED`) suppresses
its output for about 3 s. The cause is the smoothed regressor power ``ps`` of D11.1b: the
burst lifts it by 20 to 25 dB, and it falls back with ``tau = 0.5 s``, so the step stays
far too small until it has (``lab/reports/d11.1c-nlms-burst-recovery.md`` §2).

This module adds one of two release mechanisms to the D11.1b energy pass. Everything
else is ``nlms-refined`` unchanged: the attack (``tau``), the cap ``C``, ``K[level]``, the
tables and the per-sample tap loop of D11.2. :class:`ReleaseDnr` overrides only
:meth:`ft991a_lab.nlms.NlmsDnr.reciprocals`.

- **Fast release** (``release_s``): an asymmetric smoother. When ``p < ps`` the smoother
  uses a shorter time constant, so ``ps`` falls fast and still rises with ``tau``.
- **Ceiling** (``ceiling = U``, a power of two): ``ps`` may not sit more than ``U`` times
  above the current regressor energy. Together with D11.1b's floor ``p/C`` this bounds the
  step on both sides: ``p/C <= pe <= U·p`` (for ``U >= 1/C``).

**Energy pass, per regressor** ``n = 0..47`` (float32; ``ps`` carried across blocks)::

    p  = energy(x_n)                         # lane order, as D11.1
    if release_s and p < ps:                 # strict compare; NaN goes to the attack
        t1 = ar·ps;  t2 = br·p;  ps = t1 + t2
    else:
        t1 = a·ps;   t2 = b·p;   ps = t1 + t2
    if U:
        u = p·U                              # exact: U is a power of two
        ps = u if u < ps else ps             # min(ps, u); ps kept on a tie or NaN
    q  = p·cinv                              # cinv = 1/C, exact
    pe = q if q > ps else ps                 # max(ps, q), as D11.1b
    s[n] = (beta·K[level]) · (1 / (pe + FLOOR))

``a = float32(exp(-1/(tau·12000)))`` and ``b = float32(1 - a)`` are D11.1b's;
``ar`` and ``br`` are formed the same way from ``release_s``. The ``ps`` that is stored and
carried to the next regressor is the one after the ceiling.

Sources: ideas only, our own code (CLAUDE.md rule 5). The fast-release smoother is the
usual attack/release envelope follower; the ceiling mirrors D11.1b's own floor ``p/C``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, SAMPLE_RATE_HZ, nlms
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    F32 = nlms.F32


def _power_of_two(value: int) -> bool:
    return value >= 1 and not value & (value - 1)


@dataclass(frozen=True)
class ReleaseVariant(nlms.NlmsVariant):
    """An :class:`ft991a_lab.nlms.NlmsVariant` with a release mechanism on ``ps``."""

    release_s: float | None = None
    """Time constant used while ``p < ps`` (fast release); None = D11.1b's symmetric one."""
    ceiling: int = 0
    """``U``: ``ps`` is kept at or below ``U·p`` (a power of two); 0 = no ceiling."""

    def __post_init__(self) -> None:
        """Check the D11.1c fields (on top of D11.1b's)."""
        super().__post_init__()
        if self.smoothing_s is None and (self.release_s is not None or self.ceiling):
            msg = "a release mechanism needs smoothing_s"
            raise ValueError(msg)
        if self.ceiling and not _power_of_two(self.ceiling):
            msg = "ceiling must be 0 or a power of two"
            raise ValueError(msg)

    def release(self) -> tuple[np.float32, np.float32]:
        """``(ar, br)`` of the release branch; D11.1b's ``(a, b)`` when there is none."""
        if self.release_s is None:
            return self.smoothing()
        ar = np.float32(np.exp(-1.0 / (self.release_s * SAMPLE_RATE_HZ)))
        return ar, np.float32(1.0 - ar)


def refined(name: str, *, release_s: float | None = None, ceiling: int = 0) -> ReleaseVariant:
    """``nlms-refined`` with a release mechanism, all its D11.1b values unchanged."""
    r = nlms.NLMS_REFINED
    return ReleaseVariant(
        name,
        r.base,
        r.reference_dbfs,
        floor=r.floor,
        references=r.references,
        smoothing_s=r.smoothing_s,
        cap=r.cap,
        release_s=release_s,
        ceiling=ceiling,
    )


class ReleaseDnr(nlms.NlmsDnr):
    """:class:`ft991a_lab.nlms.NlmsDnr` with the D11.1c energy pass."""

    def __init__(self, variant: ReleaseVariant, *, trace: bool = False) -> None:
        """Boot state, as :class:`ft991a_lab.nlms.NlmsDnr`."""
        super().__init__(variant, trace=trace)
        self.fast = variant.release_s is not None
        self.ar, self.br = variant.release()
        self.ceiling = np.float32(variant.ceiling)

    def reciprocals(self) -> F32:
        """``r[n] = 1/(pe[n] + floor)`` with the D11.1c energy pass (module docstring)."""
        if not self.smoothed:
            return super().reciprocals()
        r = np.empty(BLOCK_SIZE, dtype=np.float32)
        ps = self.power
        for n in range(BLOCK_SIZE):
            p = nlms.energy(self.line[n : n + d.TAPS])
            if self.fast and p < ps:
                ps = np.float32(np.float32(self.ar * ps) + np.float32(self.br * p))
            else:
                ps = np.float32(np.float32(self.a * ps) + np.float32(self.b * p))
            if self.ceiling:
                u = np.float32(p * self.ceiling)
                ps = min(ps, u)  # Python: u if u < ps else ps
            q = np.float32(p * self.cinv)
            pe = max(ps, q)  # Python: q if q > ps else ps
            r[n] = np.float32(1.0) / np.float32(pe + self.floor)
        self.power = ps
        return r


NLMS_REFINED_CEIL: Final = refined("nlms-refined-ceil", ceiling=8)
"""D11.1c: ``nlms-refined`` with the ceiling ``ps <= 8·p``, chosen on the tuning set
(``lab/reports/d11.1c-nlms-burst-recovery-tuning.md``)."""
