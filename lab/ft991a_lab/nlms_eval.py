"""Evaluate the NLMS DNR (WS11 D11.1) against stock and stage A on D5.2's tests.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.nlms_eval --out <file>`` (the committed
output is ``lab/reports/d11.1-nlms-results.md``). It reuses D5.2's signals, scenarios,
divergence test and scoring (:mod:`ft991a_lab.dnr_eval`) unchanged. The interpretation is
in ``lab/reports/d11.1-nlms-dnr.md``.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import dnr_eval as e
from ft991a_lab import dnr_lms as d
from ft991a_lab import metrics, nlms

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Model:
    """A DNR to evaluate: a stock-code variant or an NLMS variant."""

    variant: d.Variant | nlms.NlmsVariant

    @property
    def name(self) -> str:
        """The variant's name."""
        return self.variant.name

    def make(self) -> d.LmsDnr:
        """A fresh instance in its boot state."""
        v = self.variant
        return nlms.NlmsDnr(v) if isinstance(v, nlms.NlmsVariant) else d.LmsDnr(v)

    def clip(self) -> float:
        """Output level at which the LMS prediction sits at its clip."""
        v = self.variant
        return float(d.CLIP) if isinstance(v, nlms.NlmsVariant) else d.clip_level(v)

    def run(self, x: Signal, level: int) -> Signal:
        """Process ``x`` at a fixed DNR level with a fresh instance."""
        return self.make().process(x, level).astype(np.float64)


MODELS: Final = (
    Model(d.STOCK),
    Model(d.STAGE_A),
    Model(nlms.NLMS_STOCK),
    Model(nlms.NLMS_FTDX10),
    Model(nlms.NLMS_REFINED),
)
REFERENCE_SWEEP: Final = (-30.0, -27.0, -24.0, -20.0)


@dataclass(frozen=True)
class Config:
    """What to evaluate. :data:`FULL` is the report; tests use small configs."""

    models: tuple[Model, ...] = MODELS
    levels: tuple[int, ...] = tuple(range(1, 16))
    stability_s: float = 4.0
    quality_s: float = 10.0
    bisect_steps: int = 7
    quality_levels: tuple[int, ...] = (1, 3, 5, 8, 10, 12, 15)
    sweep_levels: tuple[int, ...] = (1, 5, 10, 15)
    sweep_dbfs: tuple[float, ...] = (-60.0, -50.0, -40.0, -30.0, -20.0, -10.0, -3.0)
    references: tuple[float, ...] = REFERENCE_SWEEP
    gate_levels: tuple[int, ...] = (1, 3, 5, 8, 10, 12, 15)
    gate_dbfs: tuple[float, ...] = (-50.0, -40.0, -30.0, -20.0, -10.0, -3.0)
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)


FULL: Final = Config()
GATE_BASELINE: Final = Model(d.STAGE_A)
GATE_CANDIDATE: Final = Model(nlms.NLMS_REFINED)
GATE_PREVIOUS: Final = Model(nlms.NLMS_FTDX10)
"""The D11.1 candidate; the gate section counts its failures too ("before", D11.1b)."""
GATE_GAIN_DB: Final = 1.0
GATE_KURTOSIS: Final = 1.10
TONE_SCENARIOS: Final = ("CW 700 Hz + white 0 dB", "carrier 1 kHz + white 0 dB")
TONE_EXEMPT_LEVELS: Final = (1, 2, 3)
BROKEN_DB: Final = -10.0
"""A baseline SNR gain below this means stage A has diverged or collapsed (D5.2 §4); the
cell is then not a comparison and is marked n/a (the candidate's own number is shown)."""


def gate_ok(candidate: e.Quality, baseline: e.Quality) -> bool:
    """D11.1 gate: gain >= baseline - 1 dB and kurtosis ratio <= baseline + 10 %."""
    return (
        candidate.snr_gain_db >= baseline.snr_gain_db - GATE_GAIN_DB
        and candidate.kurtosis_ratio <= baseline.kurtosis_ratio * GATE_KURTOSIS
    )


def verdict(
    scenario: str,
    level: int,
    candidate: e.Quality,
    baseline: e.Quality,
    *,
    tones: Sequence[str] = TONE_SCENARIOS,
) -> str:
    """Return exempt, n/a, ok or FAIL for one gate cell (``tones``: steady-tone scenarios)."""
    if exempt(scenario, level, tones):
        return "exempt"
    if baseline.snr_gain_db < BROKEN_DB:
        return "n/a"
    return "ok" if gate_ok(candidate, baseline) else "FAIL"


def exempt(scenario: str, level: int, tones: Sequence[str] = TONE_SCENARIOS) -> bool:
    """Steady tones at levels 1-3: the weaker tone enhancement the maintainer accepted."""
    return scenario in tones and level in TONE_EXEMPT_LEVELS


REGIONS: Final = (
    "voice <= -30 dBFS",
    "voice -20 dBFS",
    "voice >= -10 dBFS",
    "tones <= -30 dBFS",
    "tones >= -20 dBFS",
)
"""D11.1b reporting regions of the gate (frozen with the tuning ranges)."""


def region(scenario: str, dbfs: float, tones: Sequence[str] = TONE_SCENARIOS) -> str:
    """The :data:`REGIONS` entry of one gate cell."""
    kind = "tones" if scenario in tones else "voice"
    if dbfs <= -30.0:  # noqa: PLR2004 - region edge
        return f"{kind} <= -30 dBFS"
    if kind == "voice" and dbfs <= -20.0:  # noqa: PLR2004 - region edge
        return "voice -20 dBFS"
    return f"{kind} >= -{10 if kind == 'voice' else 20} dBFS"


def diverges(model: Model, level: int, x: Signal) -> metrics.Stability:
    """:func:`metrics.stability_check` for one run of ``model``."""
    out = model.run(x, level)
    return metrics.stability_check(x[: len(out)], out, model.clip())


def headroom_dbfs(model: Model, level: int, x: Signal, steps: int) -> float:
    """Highest stable RMS level of unit-RMS ``x``, as :func:`dnr_eval.headroom_dbfs`."""
    lo, hi = e.STABILITY_RANGE_DBFS
    if diverges(model, level, e.at_dbfs(x, lo)).diverged:
        return lo
    if not diverges(model, level, e.at_dbfs(x, hi)).diverged:
        return hi
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        if diverges(model, level, e.at_dbfs(x, mid)).diverged:
            hi = mid
        else:
            lo = mid
    return lo


def quality(model: Model, level: int, scenario: e.Scenario, dbfs: float) -> e.Quality:
    """D5.2's :func:`dnr_eval.score` for one model and level."""
    return e.score(scenario, dbfs, lambda x: model.run(x, level))


def _headroom_job(job: tuple[Model, int, str, Signal, int]) -> float:
    model, level, _, x, steps = job
    return headroom_dbfs(model, level, x, steps)


def _full_scale_job(job: tuple[Model, int, str, Signal]) -> bool:
    model, level, _, x = job
    return diverges(model, level, x).diverged


def _quality_job(job: tuple[Model, int, e.Scenario, float]) -> e.Quality:
    model, level, scenario, dbfs = job
    return quality(model, level, scenario, dbfs)


# ---------------------------------------------------------------- report
def stability_section(cfg: Config) -> list[str]:
    """Worst-signal headroom and the full-scale table."""
    stress = e.stability_signals(cfg.stability_s)
    jobs = [
        (m, level, name, x, cfg.bisect_steps)
        for m in cfg.models
        for level in cfg.levels
        for name, x in stress.items()
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in jobs),
            e.parallel_map(_headroom_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lo, hi = e.STABILITY_RANGE_DBFS
    header = ["level", *(m.name for m in cfg.models)]
    lines = [
        "## 1. Stability headroom",
        "",
        (
            "Highest input RMS (dBFS) at which the model does not diverge on the worst of "
            f"D5.2's four stress signals (bisection, {cfg.bisect_steps} steps over "
            f"{lo:.0f}..{hi:.0f} dBFS, {cfg.stability_s:.0f} s from switch-on)."
        ),
        "",
    ]
    lines += e.table(
        header,
        (
            [
                str(level),
                *(e.fmt_headroom(min(found[m.name, level, n] for n in stress)) for m in cfg.models),
            ]
            for level in cfg.levels
        ),
    )
    fs_signals = e.full_scale_signals(cfg.stability_s)
    fs_jobs = [
        (m, level, name, x)
        for m in cfg.models
        for level in cfg.levels
        for name, x in fs_signals.items()
    ]
    fs_found = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in fs_jobs),
            e.parallel_map(_full_scale_job, fs_jobs, cfg.workers),
            strict=True,
        )
    )
    lines += [
        "## 2. Full-scale input (the D5.2 failure)",
        "",
        (
            "Each stress signal scaled to a peak of 1.0. Cell: the signals on which the model "
            "diverged (S = sine, W = white noise, V = voice + noise, I = impulsive noise); "
            "- = stable on all four."
        ),
        "",
    ]
    lines += e.table(
        header,
        (
            [
                str(level),
                *(
                    "".join(n[0].upper() for n in fs_signals if fs_found[m.name, level, n]) or "-"
                    for m in cfg.models
                ),
            ]
            for level in cfg.levels
        ),
    )
    return lines


def _mean_gain(found: dict[tuple[str, int], e.Quality], name: str, levels: Sequence[int]) -> str:
    gains = [found[name, level].snr_gain_db for level in levels]
    kurt = [found[name, level].kurtosis_ratio for level in levels]
    return f"{np.mean(gains):+.1f} / {np.mean(kurt):.2f}"


def reference_section(cfg: Config) -> list[str]:
    """How the reference power of the stock-table NLMS was chosen."""
    scen = e.scenarios(cfg.quality_s)[0]
    candidates = [Model(nlms.NlmsVariant(f"ref {ref:.0f}", d.STOCK, ref)) for ref in cfg.references]
    jobs = [(m, level, scen, e.REFERENCE_DBFS) for m in candidates for level in cfg.sweep_levels]
    found = dict(
        zip(
            ((j[0].name, j[1]) for j in jobs),
            e.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lines = [
        "## 3. Choice of the reference power (stock tables)",
        "",
        (
            f"'{scen.name}' at {e.REFERENCE_DBFS:.0f} dBFS. Mean over levels "
            f"{', '.join(map(str, cfg.sweep_levels))}: SNR gain dB / kurtosis ratio. "
            f"Max step = largest mu·beta_n (NLMS needs < 2; this lab keeps < {nlms.MAX_STEP})."
        ),
        "",
    ]
    lines += e.table(
        ["reference (dB)", "gain / kurtosis", "max step"],
        (
            [
                f"{ref:.0f}",
                _mean_gain(found, m.name, cfg.sweep_levels),
                f"{nlms.NlmsVariant('x', d.STOCK, ref).max_step():.3f}",
            ]
            for ref, m in zip(cfg.references, candidates, strict=True)
        ),
    )
    return lines


def quality_section(cfg: Config) -> list[str]:
    """Quality at the D5.2 reference level, and the level sweep."""
    scen = e.scenarios(cfg.quality_s)
    jobs = [
        (m, level, s, e.REFERENCE_DBFS)
        for s in scen
        for m in cfg.models
        for level in cfg.quality_levels
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2].name) for j in jobs),
            e.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    header = ["level", *(m.name for m in cfg.models)]
    lines = [
        "## 4. Quality at the D5.2 reference level",
        "",
        (
            f"Noisy input at {e.REFERENCE_DBFS:.0f} dBFS RMS, {cfg.quality_s:.0f} s, scored "
            f"after {e.SETTLE_S:.0f} s. Cell: SNR gain dB / kurtosis ratio (noise only; "
            "1 = no added residual tones)."
        ),
        "",
    ]
    for s in scen:
        lines += [f"### {s.name}", ""]
        lines += e.table(
            header,
            (
                [
                    str(level),
                    *(
                        f"{found[m.name, level, s.name].snr_gain_db:+.1f} / "
                        f"{found[m.name, level, s.name].kurtosis_ratio:.2f}"
                        for m in cfg.models
                    ),
                ]
                for level in cfg.quality_levels
            ),
        )
    sweep = scen[0]
    sjobs = [
        (m, level, sweep, db)
        for m in cfg.models
        for level in cfg.sweep_levels
        for db in cfg.sweep_dbfs
    ]
    sfound = dict(
        zip(
            ((j[0].name, j[1], j[3]) for j in sjobs),
            e.parallel_map(_quality_job, sjobs, cfg.workers),
            strict=True,
        )
    )
    lines += [
        "## 5. Level sensitivity",
        "",
        f"SNR gain (dB) for '{sweep.name}' against input RMS.",
        "",
    ]
    lines += e.table(
        ["model", "level", *(f"{db:.0f} dBFS" for db in cfg.sweep_dbfs)],
        (
            [
                m.name,
                str(level),
                *(f"{sfound[m.name, level, db].snr_gain_db:+.1f}" for db in cfg.sweep_dbfs),
            ]
            for m in cfg.models
            for level in cfg.sweep_levels
        ),
    )
    return lines


def gate_section(cfg: Config) -> list[str]:
    """The D11.1 quality gate: the chosen NLMS against stage A, every scenario and level."""
    scen = e.scenarios(cfg.quality_s)
    models = list(dict.fromkeys((GATE_BASELINE, GATE_PREVIOUS, GATE_CANDIDATE)))
    jobs = [
        (m, level, sc, db)
        for m in models
        for sc in scen
        for level in cfg.gate_levels
        for db in cfg.gate_dbfs
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2].name, j[3]) for j in jobs),
            e.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    base, cand = GATE_BASELINE.name, GATE_CANDIDATE.name
    lines = [
        "## 6. D11.1 quality gate",
        "",
        (
            f"`{cand}` against `{base}`. Pass: SNR gain >= {base} - {GATE_GAIN_DB:.0f} dB and "
            f"kurtosis ratio <= {base} x {GATE_KURTOSIS:.2f}. Steady-tone scenarios at levels "
            f"{', '.join(map(str, TONE_EXEMPT_LEVELS))} are exempt (maintainer, 2026-12-02). "
            "Cell: gain difference dB, then ok / FAIL / exempt, or n/a where stage A's own "
            f"gain is below {BROKEN_DB:.0f} dB (it has diverged or collapsed)."
        ),
        "",
    ]
    prev = GATE_PREVIOUS.name
    failures = 0
    before = dict.fromkeys(REGIONS, 0)
    after = dict.fromkeys(REGIONS, 0)
    for sc in scen:
        rows = []
        for level in cfg.gate_levels:
            row = [str(level)]
            for db in cfg.gate_dbfs:
                c, b = found[cand, level, sc.name, db], found[base, level, sc.name, db]
                outcome = verdict(sc.name, level, c, b)
                failures += outcome == "FAIL"
                after[region(sc.name, db)] += outcome == "FAIL"
                was = verdict(sc.name, level, found[prev, level, sc.name, db], b)
                before[region(sc.name, db)] += was == "FAIL"
                row.append(f"{c.snr_gain_db - b.snr_gain_db:+.1f} {outcome}")
            rows.append(row)
        lines += [f"### {sc.name}", ""]
        lines += e.table(["level", *(f"{db:.0f} dBFS" for db in cfg.gate_dbfs)], rows)
    lines += [f"Gate failures: {failures}.", ""]
    lines += [f"### Failures by region: `{prev}` (before) and `{cand}` (after)", ""]
    lines += e.table(
        ["region", "before", "after"],
        [[r, str(before[r]), str(after[r])] for r in REGIONS]
        + [["total", str(sum(before.values())), str(failures)]],
    )
    return lines


def report(cfg: Config) -> str:
    """The whole generated report as Markdown."""
    lines = [
        "# D11.1 NLMS DNR: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.nlms_eval`; do not edit. "
            "Interpretation: `d11.1-nlms-dnr.md`."
        ),
        "",
        "Models: " + ", ".join(f"`{m.name}`" for m in cfg.models) + ".",
        "",
    ]
    lines += stability_section(cfg)
    lines += reference_section(cfg)
    lines += quality_section(cfg)
    lines += gate_section(cfg)
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the report for ``base`` (the full evaluation by default) to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=base.workers)
    args = parser.parse_args(argv)
    cfg = replace(base, workers=args.workers)
    args.out.write_text(report(cfg), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
