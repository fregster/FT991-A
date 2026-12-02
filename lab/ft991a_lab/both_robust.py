"""Robustness gate and detector sweep for tonal-bin protection (D11.6, second pass).

The maintainer chose on 2026-12-02 to pursue only tonal-bin protection, with the
``nlms-ftdx10`` parent, at frame 512. This module sweeps the detector's three parameters
over :data:`PEAK_DB` x :data:`TAU_S` x :data:`NEIGHBOURS` (45 points), picks an operating
point by the rule below, and judges it on the D5.3 scenarios plus the robustness cases of
:mod:`ft991a_lab.both_signals`, then again on a hold-out set built from other seeds.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.both_robust --out <file> --workers 2``
(the committed output is ``lab/reports/d11.6-both-robust-results.md``; about 40 minutes).

**Everything below was fixed and committed before the evaluation was run.**

Conventions, as in :mod:`ft991a_lab.both_eval`: input at -30 dBFS, metrics after 4 s, W is
the Wiener NR at 512, P is ``nlms-ftdx10`` alone, and SNR gain and kurtosis are taken at
each processor's best level per scenario (highest SNR gain) over :data:`LEVELS`. Detector
timings and protected fractions are taken as the **worst over the levels 8 to 15**
(:data:`TIMING_LEVELS`; gain floor -9 dB or deeper), because below level 8 the floor is
so shallow that protection hardly matters.

**Checks** (each must hold; thresholds are the constants named):

- G1-G5: as in :func:`ft991a_lab.both_eval.gate`, with the same margins.
- R1 onset: a carrier switching on is protected, for good, within :data:`ONSET_MAX_S`;
  SNR gain >= P - :data:`ft991a_lab.both_eval.CARRIER_MARGIN_DB`.
- R2 offset: after a carrier switches off, its bin is released within
  :data:`RELEASE_MAX_S`; SNR gain >= P - the carrier margin.
- R3 two carriers and R4 carriers in voice: each carrier is protected in at least
  :data:`PROTECTED_MIN` of the frames; SNR gain >= P - the carrier margin and
  >= W - :data:`ft991a_lab.both_eval.VOICE_SNR_MARGIN_DB`.
- R5 steady vowels (white and pink): SNR gain >= W - the voice margin, and the kurtosis
  ratio of the *residual* (output minus the aligned clean signal, against the input noise)
  <= :data:`VOWEL_KURTOSIS_FACTOR` x W's. The usual kurtosis ratio is measured on noise
  alone, where nothing can be falsely protected; the residual is where a vowel harmonic
  that was protected as a tone shows up.
- R6 drift: protected in at least :data:`PROTECTED_MIN` of the frames (at the drifting
  frequency's bin); SNR gain >= P - the carrier margin.

**Operating-point rule.** Among the sweep points that pass every check on the selection
set, take the one with the most passing grid neighbours (points one step away in exactly
one parameter): a point inside a passing plateau rather than an isolated best. Ties go to
the point nearest the first-pass detector (10 dB, 0.25 s, ±8) in grid steps, then to grid
order. If no point passes, there is no operating point and the verdict is "not worth
building".

**Verdict.** Proceed to D11.7 only if the chosen point also passes every check on the
hold-out set (all thirteen cases rebuilt with seeds offset by :data:`HOLDOUT_OFFSET`).
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import both as b
from ft991a_lab import both_eval as be
from ft991a_lab import both_signals as bs
from ft991a_lab import dnr_eval as ev
from ft991a_lab import metrics, nlms
from ft991a_lab import wiener as w

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = ev.Signal

PARENT: Final = nlms.NLMS_FTDX10
FRAME: Final = 512
LEVELS: Final = (1, 3, 5, 8, 10, 12, 15)
TIMING_FROM_LEVEL: Final = 8
PEAK_DB: Final = (6.0, 8.0, 10.0, 12.0, 15.0)
TAU_S: Final = (0.1, 0.25, 0.5)
NEIGHBOURS: Final = (4, 8, 16)
HOLDOUT_OFFSET: Final = 100
# ---- frozen thresholds (committed before the evaluation was run)
ONSET_MAX_S: Final = 1.0
"""Y: a carrier switching on must be protected for good within 1 s."""
RELEASE_MAX_S: Final = 1.0
"""A carrier that stops must leave no protected bin after 1 s."""
PROTECTED_MIN: Final = 0.9
"""Z: each steady carrier protected in at least 90 % of the frames after the settle time."""
VOWEL_KURTOSIS_FACTOR: Final = 1.25
"""X: residual kurtosis on steady vowels at most 1.25 x the Wiener's (as G2)."""

W_NAME: Final = be.wiener_name(FRAME)
P_NAME: Final = be.LMS


@dataclass(frozen=True)
class Config:
    """What to run. Tests use a small config."""

    peaks: tuple[float, ...] = PEAK_DB
    taus: tuple[float, ...] = TAU_S
    neighbours: tuple[int, ...] = NEIGHBOURS
    levels: tuple[int, ...] = LEVELS
    duration_s: float = 10.0
    holdout_offset: int = HOLDOUT_OFFSET
    workers: int = 2

    def grid(self) -> list[b.Detector]:
        """Every sweep point, in grid order (peak, then tau, then neighbours)."""
        return [
            b.Detector(p, t, n)
            for p, t, n in itertools.product(self.peaks, self.taus, self.neighbours)
        ]

    @property
    def timing_levels(self) -> tuple[int, ...]:
        """The levels over which detector timings and fractions are taken (worst case)."""
        return tuple(k for k in self.levels if k >= TIMING_FROM_LEVEL)


FULL: Final = Config()


@dataclass(frozen=True)
class Outcome:
    """Everything measured for one processor, level and case."""

    quality: ev.Quality
    residual_kurtosis: float
    onset_s: float = math.nan
    release_s: float = math.nan
    protected: float = math.nan
    """Lowest, over the case's carriers, fraction of frames with the carrier's bin protected."""
    false_bins: float = math.nan
    """Mean number of protected bins per frame after the settle time."""


type Found = dict[tuple[str, str, int], Outcome]
"""(case, processor, level) -> outcome. Processors: W, P and detector labels."""


# ---------------------------------------------------------------- detector timing
def frame_times(frames: int, lay: w.Layout = w.DEFAULT) -> Signal:
    """Time (s) at which each frame's detector decision is made: its last input sample."""
    t: Signal = (np.arange(frames) + 1) * lay.hop / ev.FS
    return t


def carrier_track(
    case: bs.Case, history: Sequence[npt.NDArray[np.bool_]], lay: w.Layout = w.DEFAULT
) -> tuple[Signal, npt.NDArray[np.bool_]]:
    """Frame times, and for each frame and carrier whether the carrier's bin is protected."""
    t = frame_times(len(history), lay)
    bin_hz = ev.FS / lay.frame
    masks = np.array(history, dtype=bool).reshape(len(history), lay.bins)
    hit = np.zeros((len(history), len(case.carriers)), dtype=bool)
    for j, c in enumerate(case.carriers):
        index = np.clip(np.rint(c.at(t, case.duration_s) / bin_hz).astype(int), 0, lay.bins - 1)
        hit[:, j] = masks[np.arange(len(history)), index]
    return t, hit


def onset_time(t: Signal, hit: npt.NDArray[np.bool_], onset_s: float) -> float:
    """Seconds from ``onset_s`` until every carrier stays protected to the end (inf: never)."""
    after = t >= onset_s
    ok = hit[after].all(axis=1)
    if len(ok) == 0 or not ok[-1]:
        return math.inf
    misses = np.flatnonzero(~ok)
    first = 0 if len(misses) == 0 else int(misses[-1]) + 1
    return float(t[after][first] - onset_s)


def release_time(t: Signal, hit: npt.NDArray[np.bool_], offset_s: float) -> float:
    """Seconds from ``offset_s`` to the last frame with a carrier bin protected (inf: still)."""
    after = t >= offset_s
    any_hit = hit[after].any(axis=1)
    if len(any_hit) == 0 or not any_hit.any():
        return 0.0
    if any_hit[-1]:
        return math.inf
    return float(t[after][int(np.flatnonzero(any_hit)[-1])] - offset_s)


def protected_fraction(t: Signal, hit: npt.NDArray[np.bool_], case: bs.Case) -> float:
    """Lowest per-carrier fraction of protected frames while on, after the settle time."""
    on = (t >= ev.SETTLE_S) & (t >= case.onset_s) & (t < case.offset_s)
    if not on.any():
        return math.nan
    return float(hit[on].mean(axis=0).min())


def detector_stats(
    case: bs.Case, history: Sequence[npt.NDArray[np.bool_]], lay: w.Layout = w.DEFAULT
) -> dict[str, float]:
    """Onset and release times, protected fraction and false-protection count for a run."""
    t = frame_times(len(history), lay)
    settled = t >= ev.SETTLE_S
    masks = np.array(history, dtype=bool).reshape(len(history), lay.bins)
    stats = {"false_bins": float(masks[settled].sum(axis=1).mean()) if settled.any() else 0.0}
    if case.carriers:
        t, hit = carrier_track(case, history, lay)
        stats["protected"] = protected_fraction(t, hit, case)
        if case.kind is bs.Kind.ONSET:
            stats["onset_s"] = onset_time(t, hit, case.onset_s)
        if case.kind is bs.Kind.OFFSET:
            stats["release_s"] = release_time(t, hit, case.offset_s)
    return stats


# ---------------------------------------------------------------- running
def _key(x: Signal) -> str:
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


def measure(case: bs.Case, outputs: dict[str, Signal], **stats: float) -> Outcome:
    """Score precomputed outputs (keyed by input hash) with :func:`dnr_eval.score`."""

    def run(x: Signal) -> Signal:
        return outputs[_key(x)]

    q = ev.score(case.scenario, ev.REFERENCE_DBFS, run, be.MAX_DELAY)
    clean, noise, noisy = case.scenario.mix(ev.REFERENCE_DBFS)
    out = run(noisy)
    tail = slice(round(ev.SETTLE_S * ev.FS), len(out))
    ref, proc = clean[: len(out)][tail], out[tail]
    residual = metrics.apply_alignment(ref, proc, metrics.align(ref, proc, be.MAX_DELAY))
    kurt = metrics.kurtosis_ratio(noise[: len(out)][tail], residual)
    return Outcome(q, kurt, **stats)


def job(spec: tuple[bs.Case, int, tuple[b.Detector, ...], bool]) -> dict[str, Outcome]:
    """All processors for one case and level: W, P (when ``parents``) and each detector."""
    case, level, detectors, parents = spec
    _, noise, noisy = case.scenario.mix(ev.REFERENCE_DBFS)
    lms = {_key(x): b.make_lms(PARENT).process(x, level) for x in (noisy, noise)}
    lay = w.layout(FRAME)
    found: dict[str, Outcome] = {}
    if parents:
        wiener = {_key(x): w.WienerNr(lay).process(x, level) for x in (noisy, noise)}
        found[W_NAME] = measure(case, {k: v.astype(np.float64) for k, v in wiener.items()})
        found[P_NAME] = measure(case, {k: v.astype(np.float64) for k, v in lms.items()})
    for det in detectors:
        outputs = {}
        history: list[npt.NDArray[np.bool_]] = []
        for x in (noisy, noise):
            tw = b.TonalWiener(lay, det, record=x is noisy)
            outputs[_key(x)] = tw.process_signals(x, lms[_key(x)], level).astype(np.float64)
            history = tw.history if tw.history is not None else history
        found[det.label] = measure(case, outputs, **detector_stats(case, history, lay))
    return found


def evaluate(
    cfg: Config, cases: Sequence[bs.Case], detectors: Sequence[b.Detector], *, parents: bool = True
) -> Found:
    """Run every case at every level for ``detectors`` (and the parents)."""
    specs = [(c, k, tuple(detectors), parents) for c in cases for k in cfg.levels]
    found: Found = {}
    for (c, k, _, _), res in zip(specs, ev.parallel_map(job, specs, cfg.workers), strict=True):
        for name, outcome in res.items():
            found[c.name, name, k] = outcome
    return found


# ---------------------------------------------------------------- gate
def best(found: Found, cfg: Config, case: str, name: str) -> Outcome:
    """The outcome at the level with the highest SNR gain."""
    return max((found[case, name, k] for k in cfg.levels), key=lambda o: o.quality.snr_gain_db)


@dataclass(frozen=True)
class View:
    """One result set seen from one processor ``name``."""

    found: Found
    cfg: Config
    name: str

    def best(self, case: str, proc: str | None = None) -> Outcome:
        """:func:`best` for ``proc`` (default: this view's processor)."""
        return best(self.found, self.cfg, case, proc or self.name)

    def snr(self, case: str, proc: str | None = None) -> float:
        """SNR gain at the best level."""
        return self.best(case, proc).quality.snr_gain_db

    def worst(self, case: str, field: str, *, low: bool) -> float:
        """Worst ``field`` over :attr:`Config.timing_levels` (lowest or highest value)."""
        values = [
            float(getattr(self.found[case, self.name, k], field)) for k in self.cfg.timing_levels
        ]
        return min(values) if low else max(values)


@dataclass(frozen=True)
class Check:
    """One gate check: the measured value, the limit, and whether it passed."""

    value: float
    limit: float
    passed: bool


def _at_least(value: float, limit: float) -> Check:
    return Check(value, limit, value >= limit)


def _at_most(value: float, limit: float) -> Check:
    return Check(value, limit, value <= limit)


def d53_checks(v: View) -> dict[str, Check]:
    """G1-G5 (:func:`ft991a_lab.both_eval.gate`) on the D5.3 scenarios."""
    checks: dict[str, Check] = {}
    for s in be.VOICE:
        checks[f"G1 SNR {s}"] = _at_least(v.snr(s), v.snr(s, W_NAME) - be.VOICE_SNR_MARGIN_DB)
        mine, theirs = v.best(s).quality.kurtosis_ratio, v.best(s, W_NAME).quality.kurtosis_ratio
        checks[f"G2 kurtosis {s}"] = _at_most(mine, be.KURTOSIS_FACTOR * theirs)
    checks["G3 carrier"] = _at_least(
        v.snr(be.CARRIER), v.snr(be.CARRIER, P_NAME) - be.CARRIER_MARGIN_DB
    )
    for s, margin, tag in (
        (be.IMPULSIVE, be.IMPULSE_MARGIN_DB, "G4 impulsive"),
        (be.CW, be.CW_MARGIN_DB, "G5 CW"),
    ):
        checks[tag] = _at_least(v.snr(s), max(v.snr(s, W_NAME), v.snr(s, P_NAME)) - margin)
    return checks


CARRIER_TAGS: Final = {
    bs.Kind.TWO_CARRIERS: "R3",
    bs.Kind.CARRIERS_IN_VOICE: "R4",
    bs.Kind.DRIFT: "R6",
}


def case_checks(v: View, case: bs.Case) -> dict[str, Check]:
    """R1-R6 for one robustness case (none for a D5.3 case)."""
    s = case.name
    p_floor = v.snr(s, P_NAME) - be.CARRIER_MARGIN_DB
    w_floor = v.snr(s, W_NAME) - be.VOICE_SNR_MARGIN_DB
    if case.kind is bs.Kind.ONSET:
        return {
            "R1 onset time": _at_most(v.worst(s, "onset_s", low=False), ONSET_MAX_S),
            "R1 onset SNR": _at_least(v.snr(s), p_floor),
        }
    if case.kind is bs.Kind.OFFSET:
        return {
            "R2 release time": _at_most(v.worst(s, "release_s", low=False), RELEASE_MAX_S),
            "R2 offset SNR": _at_least(v.snr(s), p_floor),
        }
    if case.kind in CARRIER_TAGS:
        tag = CARRIER_TAGS[case.kind]
        checks = {
            f"{tag} protected {s}": _at_least(v.worst(s, "protected", low=True), PROTECTED_MIN),
            f"{tag} SNR vs P {s}": _at_least(v.snr(s), p_floor),
        }
        if case.kind is not bs.Kind.DRIFT:
            checks[f"{tag} SNR vs W {s}"] = _at_least(v.snr(s), w_floor)
        return checks
    if case.kind is bs.Kind.VOWELS:
        mine, theirs = v.best(s).residual_kurtosis, v.best(s, W_NAME).residual_kurtosis
        return {
            f"R5 SNR {s}": _at_least(v.snr(s), w_floor),
            f"R5 residual kurtosis {s}": _at_most(mine, VOWEL_KURTOSIS_FACTOR * theirs),
        }
    return {}


def gate(found: Found, cfg: Config, cases: Sequence[bs.Case], name: str) -> dict[str, Check]:
    """Every check of the module docstring for processor ``name``."""
    v = View(found, cfg, name)
    checks = d53_checks(v)
    for case in cases:
        checks |= case_checks(v, case)
    return checks


def passes(checks: dict[str, Check]) -> bool:
    """All checks hold."""
    return all(c.passed for c in checks.values())


def grid_index(cfg: Config, d: b.Detector) -> tuple[int, int, int]:
    """Position of ``d`` on the sweep grid (an off-grid value counts as the middle)."""
    axes = (cfg.peaks, cfg.taus, cfg.neighbours)
    values = (d.peak_db, d.tau_s, d.neighbours)
    i = [a.index(v) if v in a else len(a) // 2 for a, v in zip(axes, values, strict=True)]
    return (i[0], i[1], i[2])


def neighbours_passing(cfg: Config, passed: dict[b.Detector, bool], d: b.Detector) -> int:
    """How many grid neighbours of ``d`` (one step in exactly one parameter) pass."""
    mine = grid_index(cfg, d)
    count = 0
    for other in cfg.grid():
        steps = sorted(abs(a - c) for a, c in zip(mine, grid_index(cfg, other), strict=True))
        count += int(steps == [0, 0, 1] and passed[other])
    return count


def choose(cfg: Config, passed: dict[b.Detector, bool]) -> b.Detector | None:
    """The operating-point rule of the module docstring."""
    grid = cfg.grid()
    home = grid_index(cfg, b.DEFAULT_DETECTOR)
    candidates = [d for d in grid if passed[d]]
    if not candidates:
        return None

    def rank(d: b.Detector) -> tuple[int, int, int]:
        distance = sum(abs(a - h) for a, h in zip(grid_index(cfg, d), home, strict=True))
        return (-neighbours_passing(cfg, passed, d), distance, grid.index(d))

    return min(candidates, key=rank)


# ---------------------------------------------------------------- report
def _fmt(x: float) -> str:
    if math.isnan(x):
        return "-"
    if math.isinf(x):
        return "never"
    return f"{x:.2f}"


def _check_rows(checks: dict[str, Check]) -> list[list[str]]:
    return [
        [n, _fmt(c.value), _fmt(c.limit), "pass" if c.passed else "**FAIL**"]
        for n, c in checks.items()
    ]


def _detail(found: Found, cfg: Config, cases: Sequence[bs.Case], name: str) -> list[str]:
    v = View(found, cfg, name)
    rows = []
    for case in cases:
        s = case.name
        mine = v.best(s)
        rows.append(
            [
                s,
                f"{v.snr(s, W_NAME):+.1f}",
                f"{v.snr(s, P_NAME):+.1f}",
                f"{mine.quality.snr_gain_db:+.1f}",
                f"{mine.quality.kurtosis_ratio:.2f}",
                f"{v.best(s, W_NAME).residual_kurtosis:.2f}",
                f"{mine.residual_kurtosis:.2f}",
                _fmt(v.worst(s, "onset_s", low=False)),
                _fmt(v.worst(s, "release_s", low=False)),
                _fmt(v.worst(s, "protected", low=True)),
                _fmt(v.worst(s, "false_bins", low=False)),
            ]
        )
    return ev.table(
        [
            "case",
            "W SNR",
            "P SNR",
            "tonal SNR",
            "tonal kurtosis",
            "W residual kurtosis",
            "tonal residual kurtosis",
            "onset s (worst 8-15)",
            "release s (worst 8-15)",
            "protected (worst 8-15)",
            "protected bins/frame (worst 8-15)",
        ],
        rows,
    )


def report(cfg: Config, selection: Found | None = None, holdout: Found | None = None) -> str:
    """The generated sweep and gate as Markdown (results may be passed in precomputed)."""
    cases = bs.all_cases(cfg.duration_s)
    grid = cfg.grid()
    if selection is None:
        selection = evaluate(cfg, cases, grid)
    verdicts = {d: gate(selection, cfg, cases, d.label) for d in grid}
    passed = {d: passes(v) for d, v in verdicts.items()}
    chosen = choose(cfg, passed)
    hold_cases = bs.all_cases(cfg.duration_s, cfg.holdout_offset)
    if chosen is not None and holdout is None:
        holdout = evaluate(cfg, hold_cases, [chosen])
    lines = [
        "# D11.6 tonal protection: robustness sweep and gate (generated)",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.both_robust`; do not "
            "edit. Interpretation: `d11.6-both.md` §7. The gate, thresholds and the "
            "operating-point rule are in the `both_robust` module docstring."
        ),
        "",
        (
            f"Parent `{PARENT.name}`, frame {FRAME}, input {ev.REFERENCE_DBFS:.0f} dBFS, "
            f"{cfg.duration_s:g} s per case, levels {', '.join(map(str, cfg.levels))}. "
            f"Thresholds: onset <= {ONSET_MAX_S:g} s, release <= {RELEASE_MAX_S:g} s, "
            f"protected >= {PROTECTED_MIN:g}, vowel residual kurtosis <= "
            f"{VOWEL_KURTOSIS_FACTOR:g} x W; G1-G5 margins as in `both_eval`."
        ),
        "",
        "## Sweep (selection set)",
        "",
        "Failed checks per point, and how many grid neighbours pass every check.",
        "",
    ]
    lines += ev.table(
        ["detector", "failed checks", "passing neighbours"],
        (
            [
                d.label,
                ", ".join(n for n, c in verdicts[d].items() if not c.passed) or "none",
                str(neighbours_passing(cfg, passed, d)),
            ]
            for d in grid
        ),
    )
    shown = chosen if chosen is not None else b.DEFAULT_DETECTOR
    lines += [
        "## Operating point",
        "",
        (
            f"Chosen: **{chosen.label}** ({neighbours_passing(cfg, passed, chosen)} passing "
            "neighbours)."
            if chosen is not None
            else "No sweep point passes every check: **no operating point**."
        ),
        "",
    ]
    if chosen is None:
        lines += [f"The tables below show the first-pass detector ({shown.label}).", ""]
    lines += [f"## Gate at {shown.label}: selection set", ""]
    lines += ev.table(["check", "value", "limit", "result"], _check_rows(verdicts[shown]))
    lines += _detail(selection, cfg, cases, shown.label)
    if chosen is not None and holdout is not None:
        hold = gate(holdout, cfg, hold_cases, chosen.label)
        lines += [
            f"## Gate at {chosen.label}: hold-out set (seeds +{cfg.holdout_offset})",
            "",
        ]
        lines += ev.table(["check", "value", "limit", "result"], _check_rows(hold))
        lines += _detail(holdout, cfg, hold_cases, chosen.label)
        verdict = passes(hold)
    else:
        verdict = False
    lines += [
        "## Verdict",
        "",
        "**Proceed to D11.7.**" if verdict else "**Not worth building.**",
    ]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the report for ``base`` to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=base.workers)
    args = parser.parse_args(argv)
    args.out.write_text(report(replace(base, workers=args.workers)), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
