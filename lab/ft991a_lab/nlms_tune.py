"""Tune the NLMS energy pass on a separate tuning signal set (WS11 D11.1b).

Everything that decides the outcome is frozen here before the run, and committed on its
own first (the commit order is the record): the tuning signals, the search ranges, the
step bound and the objective. The gate is D11.1's, unchanged
(:func:`ft991a_lab.nlms_eval.verdict`). The held-out check is the gate section of
:mod:`ft991a_lab.nlms_eval` on D5.2's own scenarios, which this module never reads.

Only the energy pass is tuned (:mod:`ft991a_lab.nlms`, "D11.1b refinement"): the
smoothing time constant ``tau``, the cap ``C`` and ``P_ref`` per level. The per-sample
loop, the tables, the fast-start and the fade stay as D11.1.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.nlms_tune --out <file>`` (the committed
output is ``lab/reports/d11.1b-nlms-tuning.md``).

**Search.** Stage 1 picks ``(tau, C)`` at levels :data:`STAGE1_LEVELS`, each level taking
its best ``P_ref`` from :data:`STAGE1_REFS`. Stage 2 keeps that ``(tau, C)`` and picks
``P_ref`` for each level in :data:`STAGE2_LEVELS` from :data:`STAGE2_REFS`. Levels in
between get ``P_ref`` interpolated linearly in dB, then lowered if needed to the bound.

**Bound.** A candidate is admissible at a level only if ``mu · beta_max · K · C`` is at most
:data:`ft991a_lab.nlms.WORST_STEP` (fast-start ``beta`` included), and only if it does not
diverge on any of the four tuning stress signals at full scale.

**Objective** (per level, smaller is better): not admissible, then the number of gate
FAIL cells on the tuning set, then minus the smallest gain margin (candidate minus stage A,
dB) over the cells that are scored (not exempt, not n/a). Ties go to the earlier entry of
the search grid; in stage 2, to the ``P_ref`` nearest D11.1's -34 dB, then the lower one.
"""

from __future__ import annotations

import argparse
import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import dnr_eval as e
from ft991a_lab import metrics, nlms, signals
from ft991a_lab import nlms_eval as ev

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

# ---------------------------------------------------------------- frozen ranges
BASE: Final = nlms.NLMS_FTDX10
"""The D11.1 choice (maintainer, 2026-12-02); its tables and ``P_ref`` are the start."""
TUNE_SEED_OFFSET: Final = 100
"""Tuning signals use D5.2's seeds plus this offset, so they share no noise or voice."""
TUNE_S: Final = 8.0
TUNE_DBFS: Final = (-45.0, -35.0, -25.0, -15.0, -5.0)
"""Interleaved with the held-out gate's -50..-3 dBFS grid, never equal to it."""
TAUS: Final = (0.1, 0.25, 0.5)
CAPS: Final = (4, 8, 16)
STAGE1_LEVELS: Final = (3, 8, 12)
STAGE1_REFS: Final = (-46.0, -40.0, -34.0, -28.0, -22.0)
STAGE2_LEVELS: Final = (1, 3, 5, 8, 10, 12, 15)
STAGE2_REFS: Final = tuple(float(r) for r in range(-46, -15, 3))
"""-46 .. -16 dB in 3 dB steps."""
CW_PITCH_HZ: Final = 650.0
CW_TEXT: Final = "TEST DE 2"
CARRIER_HZ: Final = 1150.0
TONES: Final = ("CW 650 Hz + white 0 dB", "carrier 1150 Hz + white 0 dB")


def tuning_scenarios(duration_s: float) -> list[e.Scenario]:
    """D5.2's six scenario kinds with other seeds, another CW pitch, text and carrier."""
    o = TUNE_SEED_OFFSET
    voice = signals.voice_like(duration_s, seed=31 + o)
    white = signals.white_noise(duration_s, seed=32 + o)
    return [
        e.Scenario("voice + white 5 dB", voice, white, 5.0),
        e.Scenario("voice + pink 5 dB", voice, signals.pink_noise(duration_s, seed=33 + o), 5.0),
        e.Scenario(
            "fading voice + white 5 dB",
            voice * signals.fading_envelope(duration_s, seed=34 + o),
            white,
            5.0,
        ),
        e.Scenario(
            "voice + impulsive 5 dB",
            voice,
            signals.impulsive_noise(duration_s, seed=35 + o),
            5.0,
        ),
        e.Scenario(TONES[0], signals.cw(duration_s, CW_PITCH_HZ, text=CW_TEXT), white, 0.0),
        e.Scenario(
            TONES[1], signals.am_carrier(duration_s, CARRIER_HZ), white, 0.0, stationary=True
        ),
    ]


def tuning_stress(duration_s: float) -> dict[str, Signal]:
    """D5.2's four stress signals with other seeds, scaled to a peak of 1.0."""
    o = TUNE_SEED_OFFSET
    voice = signals.voice_like(duration_s, seed=21 + o)
    noisy, _ = signals.mix_at_snr(voice, signals.white_noise(duration_s, seed=22 + o), 5.0)
    unit = {
        "sine": signals.am_carrier(duration_s, CARRIER_HZ),
        "white noise": signals.white_noise(duration_s, seed=23 + o),
        "voice + noise": noisy,
        "impulsive noise": signals.impulsive_noise(duration_s, seed=24 + o),
    }
    return {name: x / float(np.max(np.abs(x))) for name, x in unit.items()}


# ---------------------------------------------------------------- candidates
@dataclass(frozen=True)
class Candidate:
    """One point of the search: the same ``P_ref`` at every level."""

    tau: float
    cap: int
    ref: float

    def variant(self) -> nlms.NlmsVariant:
        """The NLMS variant for this point."""
        return nlms.NlmsVariant(
            f"tau {self.tau:g} C {self.cap} ref {self.ref:g}",
            BASE.base,
            self.ref,
            smoothing_s=self.tau,
            cap=self.cap,
        )

    def within_bound(self, level: int) -> bool:
        """``mu · beta_max · K · C <= WORST_STEP`` at ``level``."""
        return self.variant().step_at(level) * self.cap <= nlms.WORST_STEP


def max_reference(level: int, cap: int) -> float:
    """Highest ``P_ref`` (dB) that keeps ``mu · beta_max · K · C`` within the bound."""
    unit = nlms.NlmsVariant("unit", BASE.base, 0.0).step_at(level)
    return 10.0 * math.log10(nlms.WORST_STEP / (unit * cap))


@dataclass(frozen=True)
class Outcome:
    """How one candidate did at one level on the tuning set."""

    stable: bool
    fails: int
    margin: float
    """Smallest candidate-minus-stage-A gain (dB) over the scored cells (+inf if none)."""

    def key(self) -> tuple[bool, int, float]:
        """Sort key: smaller is better."""
        return (not self.stable, self.fails, -self.margin)


def outcome(
    cells: Sequence[tuple[str, e.Quality, e.Quality]],
    level: int,
    *,
    stable: bool,
) -> Outcome:
    """Score ``(scenario, candidate, stage A)`` cells with the D11.1 gate."""
    fails = 0
    margin = math.inf
    for name, cand, base in cells:
        verdict = ev.verdict(name, level, cand, base, tones=TONES)
        if verdict in {"ok", "FAIL"}:
            fails += verdict == "FAIL"
            margin = min(margin, cand.snr_gain_db - base.snr_gain_db)
    return Outcome(stable=stable, fails=fails, margin=margin)


# ---------------------------------------------------------------- jobs
@dataclass(frozen=True)
class Config:
    """What to search. :data:`FULL` is the run; tests use small configs."""

    tune_s: float = TUNE_S
    stress_s: float = 4.0
    dbfs: tuple[float, ...] = TUNE_DBFS
    taus: tuple[float, ...] = TAUS
    caps: tuple[int, ...] = CAPS
    stage1_levels: tuple[int, ...] = STAGE1_LEVELS
    stage1_refs: tuple[float, ...] = STAGE1_REFS
    stage2_levels: tuple[int, ...] = STAGE2_LEVELS
    stage2_refs: tuple[float, ...] = STAGE2_REFS
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)


FULL: Final = Config()


def _quality_job(job: tuple[ev.Model, int, e.Scenario, float]) -> e.Quality:
    model, level, scenario, dbfs = job
    return ev.quality(model, level, scenario, dbfs)


def _stable_job(job: tuple[ev.Model, int, Signal]) -> bool:
    model, level, x = job
    out = model.run(x, level)
    return not metrics.stability_check(x[: len(out)], out, model.clip()).diverged


class Search:
    """Runs and caches the tuning-set evaluations."""

    def __init__(self, cfg: Config) -> None:
        """Build the tuning signals and score stage A on them."""
        self.cfg = cfg
        self.scenarios = tuning_scenarios(cfg.tune_s)
        self.stress = list(tuning_stress(cfg.stress_s).values())
        levels = sorted(set(cfg.stage1_levels) | set(cfg.stage2_levels))
        self.baseline = self._qualities(ev.GATE_BASELINE, levels)

    def _qualities(
        self, model: ev.Model, levels: Sequence[int]
    ) -> dict[tuple[int, str, float], e.Quality]:
        return self._many([(model, levels)])[model.name]

    def _many(
        self, runs: Sequence[tuple[ev.Model, Sequence[int]]]
    ) -> dict[str, dict[tuple[int, str, float], e.Quality]]:
        jobs = [
            (m, level, sc, db)
            for m, levels in runs
            for level in levels
            for sc in self.scenarios
            for db in self.cfg.dbfs
        ]
        found = e.parallel_map(_quality_job, jobs, self.cfg.workers)
        out: dict[str, dict[tuple[int, str, float], e.Quality]] = {m.name: {} for m, _ in runs}
        for (m, level, sc, db), q in zip(jobs, found, strict=True):
            out[m.name][level, sc.name, db] = q
        return out

    def evaluate(
        self, points: Sequence[tuple[Candidate, int]]
    ) -> dict[tuple[Candidate, int], Outcome]:
        """Outcome of each admissible ``(candidate, level)``; others are left out."""
        admissible = [(c, level) for c, level in points if c.within_bound(level)]
        sjobs = [(ev.Model(c.variant()), level, x) for c, level in admissible for x in self.stress]
        stable_runs = e.parallel_map(_stable_job, sjobs, self.cfg.workers)
        n = len(self.stress)
        stable = {
            point: all(stable_runs[k * n : (k + 1) * n]) for k, point in enumerate(admissible)
        }
        runs = [(ev.Model(c.variant()), [level]) for c, level in admissible]
        found = self._many(runs)
        result = {}
        for c, level in admissible:
            q = found[c.variant().name]
            cells = [
                (sc.name, q[level, sc.name, db], self.baseline[level, sc.name, db])
                for sc in self.scenarios
                for db in self.cfg.dbfs
            ]
            result[c, level] = outcome(cells, level, stable=stable[c, level])
        return result


# ---------------------------------------------------------------- selection
def _best(
    found: dict[tuple[Candidate, int], Outcome], options: Sequence[Candidate], level: int
) -> tuple[Candidate, Outcome] | None:
    scored = [(c, found[c, level]) for c in options if (c, level) in found]
    if not scored:
        return None
    return min(
        scored,
        key=lambda item: (*item[1].key(), abs(item[0].ref - BASE.reference_dbfs), item[0].ref),
    )


@dataclass(frozen=True)
class Stage1Row:
    """One ``(tau, C)`` of stage 1: the best ``P_ref`` and outcome at each level."""

    tau: float
    cap: int
    best: tuple[tuple[Candidate, Outcome] | None, ...]

    def key(self) -> tuple[int, int, float]:
        """Sort key over the levels: missing or unstable levels, fails, minus sum of margins."""
        bad = sum(b is None or not b[1].stable for b in self.best)
        fails = sum(b[1].fails for b in self.best if b is not None)
        margin = sum(b[1].margin for b in self.best if b is not None and math.isfinite(b[1].margin))
        return (bad, fails, -margin)


def stage1(search: Search) -> list[Stage1Row]:
    """Every ``(tau, C)`` with its best ``P_ref`` per stage-1 level."""
    cfg = search.cfg
    grid = [(tau, cap) for tau in cfg.taus for cap in cfg.caps]
    points = [
        (Candidate(tau, cap, ref), level)
        for tau, cap in grid
        for ref in cfg.stage1_refs
        for level in cfg.stage1_levels
    ]
    found = search.evaluate(points)
    return [
        Stage1Row(
            tau,
            cap,
            tuple(
                _best(found, [Candidate(tau, cap, r) for r in cfg.stage1_refs], level)
                for level in cfg.stage1_levels
            ),
        )
        for tau, cap in grid
    ]


def stage2(
    search: Search, tau: float, cap: int
) -> tuple[dict[tuple[Candidate, int], Outcome], dict[int, tuple[Candidate, Outcome] | None]]:
    """All outcomes and the chosen ``P_ref`` per stage-2 level, for ``(tau, C)``."""
    cfg = search.cfg
    options = [Candidate(tau, cap, r) for r in cfg.stage2_refs]
    found = search.evaluate([(c, level) for c in options for level in cfg.stage2_levels])
    return found, {level: _best(found, options, level) for level in cfg.stage2_levels}


def reference_table(chosen: dict[int, float], cap: int) -> tuple[float, ...]:
    """``P_ref`` for levels 1..15 from the tuned levels.

    Linear in dB between tuned levels and held flat beyond them, then lowered where
    needed to the step bound.
    """
    levels = sorted(chosen)
    table = np.interp(range(1, nlms.MAX_LEVEL + 1), levels, [chosen[k] for k in levels])
    return tuple(
        min(round(float(ref), 2), math.floor(max_reference(level, cap) * 100.0) / 100.0)
        for level, ref in enumerate(table, start=1)
    )


# ---------------------------------------------------------------- report
def _fmt(best: tuple[Candidate, Outcome] | None) -> str:
    if best is None:
        return "none admissible"
    c, o = best
    tag = "" if o.stable else " UNSTABLE"
    return f"{c.ref:g} dB: {o.fails} fail, {o.margin:+.1f} dB{tag}"


def report(cfg: Config) -> str:
    """Run both stages and return the Markdown report."""
    search = Search(cfg)
    rows = stage1(search)
    winner = min(rows, key=Stage1Row.key)
    found, picks = stage2(search, winner.tau, winner.cap)
    chosen = {level: best[0].ref for level, best in picks.items() if best is not None}
    refs = reference_table(chosen or {1: BASE.reference_dbfs}, winner.cap)
    lines = [
        "# D11.1b NLMS energy-pass tuning: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.nlms_tune`; do not edit. "
            "Tuning set only (seeds +"
            f"{TUNE_SEED_OFFSET}, {cfg.tune_s:g} s, inputs "
            f"{', '.join(f'{db:g}' for db in cfg.dbfs)} dBFS); the held-out gate is in "
            "`d11.1-nlms-results.md`. Cell: chosen P_ref, gate FAIL cells against stage A, "
            "smallest gain margin over the scored cells."
        ),
        "",
        "## Stage 1: smoothing time constant and cap",
        "",
    ]
    lines += e.table(
        ["tau (s)", "C", *(f"level {level}" for level in cfg.stage1_levels)],
        ([f"{r.tau:g}", str(r.cap), *(_fmt(b) for b in r.best)] for r in rows),
    )
    lines += [
        f"Chosen: tau = {winner.tau:g} s, C = {winner.cap}.",
        "",
        "## Stage 2: P_ref per level",
        "",
    ]
    lines += e.table(
        ["P_ref (dB)", *(f"level {level}" for level in cfg.stage2_levels)],
        (
            [
                f"{ref:g}",
                *(
                    (
                        f"{o.fails} / {o.margin:+.1f}{'' if o.stable else ' U'}"
                        if (o := found.get((Candidate(winner.tau, winner.cap, ref), level)))
                        else "bound"
                    )
                    for level in cfg.stage2_levels
                ),
            ]
            for ref in cfg.stage2_refs
        ),
    )
    lines += [
        (
            "Cell: gate FAIL cells / smallest margin dB (U = diverged on a tuning stress "
            "signal; bound = over the step bound)."
        ),
        "",
        "Chosen per tuned level: "
        + ", ".join(f"{level}: {_fmt(best)}" for level, best in picks.items())
        + ".",
        "",
        "## Result",
        "",
        "```python",
        "NlmsVariant(",
        f'    "nlms-refined", d.FTDX10_TABLES_UNSCALED, {BASE.reference_dbfs},',
        f"    references={refs!r},",
        f"    smoothing_s={winner.tau!r},",
        f"    cap={winner.cap},",
        ")",
        "```",
        "",
    ]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the tuning report for ``base`` (the full search by default) to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=base.workers)
    args = parser.parse_args(argv)
    args.out.write_text(report(replace(base, workers=args.workers)), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
