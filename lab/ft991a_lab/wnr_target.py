"""WS10 D10.9 (a): the Wiener NR kernel with the DSP's arithmetic, against the model.

The DSP build divides by RCPSP plus two Newton steps (GCC's c6x port forces
``-freciprocal-math``), and TI specifies RCPSP only to 8 mantissa bits, so its exact output
is not known. :class:`ft991a_lab.wnr_c.TargetKernel` runs the kernel with that division
under several models of the RCPSP estimate, each inside TI's specification, optionally
with the refined reciprocal moved by k ulp, and with the DSP's own ``expf``. This module
checks every such variant against the accuracy rule for an optimised Wiener build (WS10
brief, D10.9):

- against the model, on the D5.4 agreement signals, levels 1, 8 and 15, every mode:
  max |target - model| <= 1e-4 of the model's peak and RMS(target - model) <= -90 dB
  (:data:`ft991a_lab.wnr_report.TOLERANCE_PEAK`, ``TOLERANCE_RMS_DB``);
- the D5.3 quality metrics move by no more than :data:`QUALITY_TOLERANCE` from the
  model's.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.wnr_target --out <file>`` (the committed
output is ``lab/reports/d10.9a-wiener-target-results.md``).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import dnr_eval as ev
from ft991a_lab import wiener as w
from ft991a_lab import wiener_eval as we
from ft991a_lab import wnr_c, wnr_report

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


@dataclass(frozen=True)
class Variant:
    """One model of the DSP's division: an RCPSP seed model and an extra ulp shift."""

    seed: int
    """Index into :data:`ft991a_lab.wnr_c.SEEDS`."""
    ulp: int = 0
    pow2_exact: bool = False
    """True assumes RCPSP of a power of two is exact (D10.9 (a)); since (a2) the kernel no
    longer depends on it, so the default model drops it."""

    @property
    def name(self) -> str:
        """For tables, e.g. ``hash -4 ulp``."""
        shift = f" {self.ulp:+d} ulp" if self.ulp else ""
        assumed = ", 2^k exact" if self.pow2_exact else ""
        return f"{wnr_c.SEEDS[self.seed]}{shift}{assumed}"


VARIANTS: Final = (
    *(Variant(s) for s in range(len(wnr_c.SEEDS))),
    *(Variant(4, k) for k in (1, -1, 2, -2)),
)
"""Gated: every seed model inside TI's specification (``max`` and ``min`` are the
adversarial ones, which move the refined reciprocal up to 2 ulp), then the pseudo-random
seed with the reciprocal moved a further +-1 and +-2 ulp: a margin beyond the
specification."""
PROBES: Final = (Variant(4, 4), Variant(4, -4))
"""Reported, not gated: +-4 ulp beyond the pseudo-random seed, to show where the rule
stops holding."""

QUALITY_TOLERANCE: Final = {
    "snr_gain_db": 0.02,
    "seg_snr_db": 0.02,
    "lsd_db": 0.04,
    "kurtosis_ratio": 0.02,
}
"""Largest allowed |target - model| per D5.3 metric: measurement noise.

The smallest standard deviation of each metric over 8 noise realisations (voice + white
5 dB, 10 s, frame 512, levels 1, 8, 15), rounded down: SNR gain 0.019-0.12 dB, segmental
SNR 0.025-0.10 dB, LSD 0.041-0.056 dB, kurtosis ratio 0.023-0.11. A change smaller than
these cannot be told from a different noise recording.
"""


@dataclass(frozen=True)
class Config:
    """What to run. Tests use a small config."""

    modes: tuple[int, ...] = wnr_report.MODES
    variants: tuple[Variant, ...] = VARIANTS
    probes: tuple[Variant, ...] = PROBES
    levels: tuple[int, ...] = (1, 8, 15)
    agree_s: float = 10.0
    quality_s: float = 10.0


FULL: Final = Config()


def compare(c: w.F32, model: w.F32, same_latency: bool) -> wnr_report.Agreement:  # noqa: FBT001
    """The D5.4 agreement of an output ``c`` with the model's output."""
    c64 = c.astype(np.float64)
    m64 = model.astype(np.float64)
    diff = c64 - m64
    rms = float(np.sqrt(np.mean(diff * diff)) / np.sqrt(np.mean(m64 * m64)))
    return wnr_report.Agreement(
        peak_ratio=float(np.max(np.abs(diff)) / np.max(np.abs(m64))),
        rms_db=20.0 * float(np.log10(max(rms, 1e-30))),
        same_latency=same_latency,
    )


def _all(cfg: Config) -> tuple[Variant, ...]:
    return (*cfg.variants, *cfg.probes)


def agreements(cfg: Config) -> dict[tuple[Variant, int], list[wnr_report.Agreement]]:
    """Every variant and mode on every agreement signal and level."""
    found: dict[tuple[Variant, int], list[wnr_report.Agreement]] = {}
    sigs = wnr_report.agreement_signals(cfg.agree_s)
    for mode in cfg.modes:
        lay = w.MODES[mode]
        for level in cfg.levels:
            for x in sigs.values():
                model = w.WienerNr(lay).process(x, level)
                for v in _all(cfg):
                    k = wnr_c.TargetKernel(mode, v.seed, v.ulp, pow2_exact=v.pow2_exact)
                    out = k.process(x, level)
                    entry = compare(out, model, k.latency() == lay.latency)
                    found.setdefault((v, mode), []).append(entry)
    return found


def run_target(variant: Variant, mode: int, level: int) -> Callable[[ev.Signal], ev.Signal]:
    """A fresh target-semantics kernel per call, as :func:`dnr_eval.score` expects."""

    def run(x: ev.Signal) -> ev.Signal:
        k = wnr_c.TargetKernel(mode, variant.seed, variant.ulp, pow2_exact=variant.pow2_exact)
        return k.process(x, level).astype(np.float64)

    return run


def quality_deltas(cfg: Config) -> dict[tuple[Variant, int], dict[str, float]]:
    """Largest |target - model| of each D5.3 metric over every scenario and level."""
    found: dict[tuple[Variant, int], dict[str, float]] = {}
    for mode in cfg.modes:
        frame = w.MODES[mode].frame
        for s in ev.scenarios(cfg.quality_s):
            for level in cfg.levels:
                ref = ev.score(s, ev.REFERENCE_DBFS, we.run_wiener(level, frame), we.MAX_DELAY)
                for v in _all(cfg):
                    q = ev.score(s, ev.REFERENCE_DBFS, run_target(v, mode, level), we.MAX_DELAY)
                    worst = found.setdefault((v, mode), dict.fromkeys(QUALITY_TOLERANCE, 0.0))
                    for name in QUALITY_TOLERANCE:
                        d = abs(getattr(q, name) - getattr(ref, name))
                        worst[name] = max(worst[name], d)
    return found


def quality_passes(deltas: dict[str, float]) -> bool:
    """Every metric within :data:`QUALITY_TOLERANCE`."""
    return all(deltas[n] <= t for n, t in QUALITY_TOLERANCE.items())


def report(cfg: Config) -> str:
    """The whole generated file."""
    agree = agreements(cfg)
    qual = quality_deltas(cfg)
    rows = []
    for (v, mode), found in agree.items():
        d = qual[v, mode]
        ok = all(a.passes for a in found) and quality_passes(d)
        verdict = "pass" if ok else "FAIL"
        rows.append(
            [
                v.name,
                w.MODE_NAMES[mode],
                f"{max(a.peak_ratio for a in found):.1e}",
                f"{max(a.rms_db for a in found):.0f}",
                *(f"{d[n]:.1e}" for n in QUALITY_TOLERANCE),
                verdict if v in cfg.variants else f"({verdict.lower()}, not gated)",
            ]
        )
    signals = len(wnr_report.agreement_signals(0.1))
    lines = [
        "# D10.9 (a) Wiener NR with the DSP's division: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.wnr_target`; do not "
            "edit. Interpretation: `analysis/perf/NOTES.md` §9.4."
        ),
        "",
        (
            "The kernel built with the C674x division (RCPSP estimate, two Newton steps, "
            "multiply; constant divisors as a multiply by the rounded reciprocal) and the "
            "DSP's `expf`, under each RCPSP seed model, against the Python model. Agreement: "
            f"{signals} signals, {cfg.agree_s:.0f} s, levels "
            f"{', '.join(map(str, cfg.levels))}; worst case. Gate: max error <= "
            f"{wnr_report.TOLERANCE_PEAK:.0e} of peak, RMS error <= "
            f"{wnr_report.TOLERANCE_RMS_DB:.0f} dB. Quality: the D5.3 scenarios at "
            f"{ev.REFERENCE_DBFS:.0f} dBFS, {cfg.quality_s:.0f} s, the same levels; largest "
            "|target - model| of each metric. Gate: "
            + ", ".join(f"{n} {t}" for n, t in QUALITY_TOLERANCE.items())
            + "."
        ),
        "",
        *ev.table(
            [
                "division model",
                "mode",
                "max error / peak",
                "RMS error dB",
                "d SNR gain dB",
                "d seg SNR dB",
                "d LSD dB",
                "d kurtosis ratio",
                "gate",
            ],
            rows,
        ),
    ]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the report for ``base`` to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.write_text(report(replace(base)), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
