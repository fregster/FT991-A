"""Choose the D11.1c release mechanism on a separate tuning set (WS11 D11.1c).

Everything that decides the outcome is frozen here and committed before the run: the
candidates, the tuning signals, the admissibility test and the objective. The held-out
gate is :mod:`ft991a_lab.nlms_release_eval`, whose signals this module never builds.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.nlms_release_tune --out <file>`` (the
committed output is ``lab/reports/d11.1c-nlms-burst-recovery-tuning.md``).

**Candidates** (:data:`CANDIDATES`): ``nlms-refined`` with a fast release
(``release_s`` in :data:`RELEASES`) or with a ceiling (``U`` in :data:`CEILINGS`). Nothing
else is retuned: ``tau``, ``C``, ``K[level]`` and the tables stay D11.1b's.

**Tuning signals.** D11.1b's tuning set (:func:`ft991a_lab.nlms_tune.tuning_scenarios`:
D5.2's kinds with seeds +100, CW at 650 Hz, a carrier at 1150 Hz, 8 s, inputs -45 .. -5
dBFS) for quality, its four stress signals for full scale, and for the events its voice
scenario with an impulsive burst of seed 161 or a carrier burst at 1350 Hz (D5.6's are
seed 61 and 1200 Hz), and a 10 dB noise drop; event levels :data:`EVENT_LEVELS`.

**Admissible:** stable at full scale on the four tuning stress signals at all 15 levels;
every tuning burst cell passes :func:`nlms_release_eval.burst_ok` and every drop cell
:func:`nlms_release_eval.drop_ok`.

**Objective** (smaller is better): not admissible; then the number of tuning gate cells
that FAIL for the candidate but not for ``nlms-refined``; then the total FAIL count; then
the mean absolute SNR-gain change against ``nlms-refined`` over all tuning cells (the
least change in normal use); ties go to the earlier candidate.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import dnr_eval as e
from ft991a_lab import nlms_eval as ev
from ft991a_lab import nlms_release as nr
from ft991a_lab import nlms_release_eval as rel
from ft991a_lab import nlms_tune as nt

if TYPE_CHECKING:
    from collections.abc import Sequence

# ---------------------------------------------------------------- frozen
RELEASES: Final = (0.025, 0.05)
CEILINGS: Final = (2, 4, 8, 16)
CANDIDATES: Final = tuple(nr.refined(f"fr {t:g}", release_s=t) for t in RELEASES) + tuple(
    nr.refined(f"U {u}", ceiling=u) for u in CEILINGS
)
EVENT_LEVELS: Final = nt.STAGE1_LEVELS
IMPULSIVE_SEED: Final = 161
CARRIER_HZ: Final = 1350.0
DROP: Final = f"drop {rel.GATED_DROP_DB:g}"


def tuning_events(duration_s: float) -> rel.EventSet:
    """D11.1b's tuning voice scenario with this set's burst sources."""
    return rel.EventSet((nt.tuning_scenarios(duration_s)[0],), IMPULSIVE_SEED, CARRIER_HZ)


@dataclass(frozen=True)
class Config:
    """What to search. :data:`FULL` is the run; tests use small configs."""

    candidates: tuple[nr.ReleaseVariant, ...] = CANDIDATES
    tune_s: float = nt.TUNE_S
    event_s: float = 8.0
    stress_s: float = 4.0
    dbfs: tuple[float, ...] = nt.TUNE_DBFS
    levels: tuple[int, ...] = nt.STAGE2_LEVELS
    event_levels: tuple[int, ...] = EVENT_LEVELS
    stress_levels: tuple[int, ...] = tuple(range(1, 16))
    workers: int = field(default_factory=lambda: max(1, (os.cpu_count() or 2) // 2))


FULL: Final = Config()


@dataclass(frozen=True)
class Score:
    """How one candidate did on the tuning set."""

    stable: bool
    events_ok: bool
    worst_burst_s: float
    worst_drop_s: float
    new_fails: int
    fails: int
    change_db: float

    def key(self) -> tuple[bool, int, int, float]:
        """Sort key: smaller is better."""
        return (not (self.stable and self.events_ok), self.new_fails, self.fails, self.change_db)


def _quality_job(job: tuple[rel.Model, int, e.Scenario, float]) -> e.Quality:
    model, level, scen, dbfs = job
    return ev.quality(model, level, scen, dbfs)


def _stable_job(job: tuple[rel.Model, int, rel.Signal]) -> bool:
    model, level, x = job
    return not ev.diverges(model, level, x).diverged


def search(cfg: Config) -> tuple[dict[str, Score], dict[tuple[str, int, str, str], rel.Recovery]]:
    """Score every candidate; also return the event outcomes (for the report)."""
    cands = [rel.Model(v) for v in cfg.candidates]
    refs = [rel.STAGE_A, rel.REFINED]
    scen = nt.tuning_scenarios(cfg.tune_s)
    jobs = [
        (m, lv, sc, db) for m in refs + cands for lv in cfg.levels for sc in scen for db in cfg.dbfs
    ]
    q = {
        (j[0].name, j[1], j[2].name, j[3]): r
        for j, r in zip(jobs, e.parallel_map(_quality_job, jobs, cfg.workers), strict=True)
    }
    stress = list(nt.tuning_stress(cfg.stress_s).values())
    sjobs = [(m, lv, x) for m in cands for lv in cfg.stress_levels for x in stress]
    stable = e.parallel_map(_stable_job, sjobs, cfg.workers)
    sources = tuning_events(cfg.event_s)
    voice = sources.classes[0]
    cells = [(voice, k) for k in (*rel.BURSTS, DROP)]
    found = rel.events(refs + cands, cfg.event_levels, cells, sources, cfg.event_s, cfg.workers)
    n = len(cfg.stress_levels) * len(stress)
    scores = {}
    for k, m in enumerate(cands):
        new = fails = 0
        change = []
        for lv in cfg.levels:
            for sc in scen:
                for db in cfg.dbfs:
                    base = q[rel.STAGE_A.name, lv, sc.name, db]
                    now = ev.verdict(sc.name, lv, q[m.name, lv, sc.name, db], base, tones=nt.TONES)
                    was = ev.verdict(
                        sc.name, lv, q[rel.REFINED.name, lv, sc.name, db], base, tones=nt.TONES
                    )
                    fails += now == "FAIL"
                    new += now == "FAIL" and was != "FAIL"
                    change.append(
                        abs(
                            q[m.name, lv, sc.name, db].snr_gain_db
                            - q[rel.REFINED.name, lv, sc.name, db].snr_gain_db
                        )
                    )
        bursts = [
            (
                found[m.name, lv, voice.name, b],
                found[rel.STAGE_A.name, lv, voice.name, b],
                found[rel.REFINED.name, lv, voice.name, b],
            )
            for lv in cfg.event_levels
            for b in rel.BURSTS
        ]
        drops = [
            (found[m.name, lv, voice.name, DROP], found[rel.REFINED.name, lv, voice.name, DROP])
            for lv in cfg.event_levels
        ]
        scores[m.name] = Score(
            stable=all(stable[k * n : (k + 1) * n]),
            events_ok=all(rel.burst_ok(*c) for c in bursts) and all(rel.drop_ok(*c) for c in drops),
            worst_burst_s=max(c[0].recovery_s for c in bursts),
            worst_drop_s=max(c[0].recovery_s for c in drops),
            new_fails=new,
            fails=fails,
            change_db=float(np.mean(change)),
        )
    return scores, found


def report(cfg: Config) -> str:
    """Run the search and return the Markdown report."""
    scores, found = search(cfg)
    order = [v.name for v in cfg.candidates]
    winner = min(order, key=lambda name: (scores[name].key(), order.index(name)))
    chosen = next(v for v in cfg.candidates if v.name == winner)
    voice = tuning_events(cfg.event_s).classes[0].name
    lines = [
        "# D11.1c release mechanism: tuning results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.nlms_release_tune`; do "
            "not edit. Tuning set only (D11.1b's, seeds +100; burst seed "
            f"{IMPULSIVE_SEED}, carrier {CARRIER_HZ:g} Hz). The held-out gate is in "
            "`d11.1c-nlms-burst-recovery-results.md`."
        ),
        "",
        "## Candidates",
        "",
    ]
    lines += e.table(
        [
            "candidate",
            "full scale",
            "events",
            "worst burst (s)",
            "worst drop (s)",
            "new FAIL",
            "FAIL",
            "mean |change| (dB)",
        ],
        (
            [
                name,
                "stable" if s.stable else "DIVERGES",
                "ok" if s.events_ok else "fail",
                f"{s.worst_burst_s:.2f}",
                f"{s.worst_drop_s:.2f}",
                str(s.new_fails),
                str(s.fails),
                f"{s.change_db:.2f}",
            ]
            for name, s in scores.items()
        ),
    )
    kinds = (*rel.BURSTS, DROP)
    lines += [
        f"## Events on '{voice}'",
        "",
        "Cell: peak gain from the event's start (dB) / recovery time (s).",
        "",
    ]
    models = [rel.STAGE_A.name, rel.REFINED.name, *order]
    lines += e.table(
        ["model", *(f"L{lv} {k}" for lv in cfg.event_levels for k in kinds)],
        (
            [
                name,
                *(
                    rel.fmt_recovery(found[name, lv, voice, k])
                    for lv in cfg.event_levels
                    for k in kinds
                ),
            ]
            for name in models
        ),
    )
    lines += [
        "## Result",
        "",
        f"Chosen: `{winner}` (release_s = {chosen.release_s}, ceiling = {chosen.ceiling}).",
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
