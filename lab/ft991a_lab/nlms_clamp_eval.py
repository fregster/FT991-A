"""Evaluate a weight clamp and a weaker leak on ``nlms-refined`` (WS11 D11.12, lab step).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.nlms_clamp_eval --out <file>`` (the
committed output is ``lab/reports/d11.12-nlms-clamp-results.md``). ``--wav <dir>`` also
renders a listening set; give it a directory outside the repository. The interpretation,
and the gate frozen before the run, are in ``lab/reports/d11.12-nlms-clamp.md``.

It reuses, unchanged: D5.2's scenarios and scoring (:mod:`ft991a_lab.dnr_eval`), the D11.1
gate and its held-out grid (:mod:`ft991a_lab.nlms_eval`), D5.6's stress signals and burst
(:mod:`ft991a_lab.dnr_cp_eval`) and the Wiener NR model as stage B runs it
(:mod:`ft991a_lab.wiener_eval`). New here: three data-mode signals (RTTY, PSK31 and an
FT8-like 8-FSK), so that results can be reported per mode class (voice, CW, data); the
burst on each class's signal; and the weight census of the clamp model.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import astuple, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, metrics, nlms, signals
from ft991a_lab import dnr_cp_eval as cp
from ft991a_lab import dnr_eval as e
from ft991a_lab import dnr_lms as d
from ft991a_lab import listening as li
from ft991a_lab import nlms_clamp as nc
from ft991a_lab import nlms_eval as ne
from ft991a_lab import wiener_eval as we

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = SAMPLE_RATE_HZ


@dataclass(frozen=True)
class Model(ne.Model):
    """:class:`ft991a_lab.nlms_eval.Model` that also builds the clamp model."""

    def make(self) -> d.LmsDnr:
        """A fresh instance; :class:`ClampNlmsDnr` for a clamp variant."""
        v = self.variant
        if isinstance(v, nc.ClampNlmsVariant):
            return nc.ClampNlmsDnr(v)
        return super().make()


STAGE_A: Final = Model(d.STAGE_A)
PLAIN: Final = Model(nlms.NLMS_REFINED)
"""``nlms-refined`` as D11.2 specifies it (:class:`ft991a_lab.nlms.NlmsDnr`)."""
C1: Final = Model(nc.variant(1.0))
C05: Final = Model(nc.variant(0.5))
LEAK2_C1: Final = Model(nc.variant(1.0, 2.0))
LEAK4_C1: Final = Model(nc.variant(1.0, 4.0))
LEAK2: Final = Model(nc.variant(None, 2.0))
LEAK4: Final = Model(nc.variant(None, 4.0))
CENSUS: Final = Model(nc.variant())
"""``nlms-refined`` through the clamp model with no clamp: records the natural peak."""
WIENER: Final = "wiener (stage B, NORMAL 512)"


# ---------------------------------------------------------------- data-mode signals
def fsk(duration_s: float, tones_hz: Sequence[float], baud: float, seed: int) -> Signal:
    """Continuous-phase FSK: random symbols from ``tones_hz`` at ``baud``; unit RMS."""
    n = round(duration_s * FS)
    per = FS / baud
    count = int(np.ceil(n / per)) + 1
    rng = np.random.default_rng(seed)
    symbols = rng.integers(0, len(tones_hz), count)
    freq = np.asarray(tones_hz, dtype=np.float64)[symbols[(np.arange(n) / per).astype(int)]]
    phase = 2.0 * np.pi * np.cumsum(freq) / FS
    return signals.normalise_rms(np.sin(phase))


def rtty(duration_s: float, seed: int = 71) -> Signal:
    """45.45 Bd RTTY, 170 Hz shift on the usual AFSK tones (2125/2295 Hz)."""
    return fsk(duration_s, (2125.0, 2295.0), 45.45, seed)


def ft8_like(duration_s: float, seed: int = 72) -> Signal:
    """An FT8-like 8-FSK: 6.25 Bd, tones 6.25 Hz apart from 1500 Hz (no Gaussian shaping)."""
    return fsk(duration_s, tuple(1500.0 + 6.25 * k for k in range(8)), 6.25, seed)


def psk31(duration_s: float, seed: int = 73, freq_hz: float = 1000.0) -> Signal:
    """BPSK31: 31.25 Bd, random phase reversals with cosine-shaped amplitude; unit RMS."""
    n = round(duration_s * FS)
    per = FS / 31.25
    count = int(np.ceil(n / per)) + 2
    rng = np.random.default_rng(seed)
    flips = rng.integers(0, 2, count)
    levels = np.cumprod(np.where(flips == 1, -1.0, 1.0))
    t = np.arange(n) / per
    k = t.astype(int)
    frac = 0.5 - 0.5 * np.cos(np.pi * (t - k))
    base = levels[k] * (1.0 - frac) + levels[k + 1] * frac
    return signals.normalise_rms(base * signals.tone(duration_s, freq_hz)[:n])


def data_scenarios(duration_s: float) -> list[e.Scenario]:
    """The data class: RTTY, PSK31 and FT8-like 8-FSK in D5.2's white noise at 0 dB SNR."""
    white = signals.white_noise(duration_s, seed=32)
    return [
        e.Scenario("RTTY 170 Hz + white 0 dB", rtty(duration_s), white, 0.0),
        e.Scenario("PSK31 1 kHz + white 0 dB", psk31(duration_s), white, 0.0),
        e.Scenario("8-FSK 1.5 kHz + white 0 dB", ft8_like(duration_s), white, 0.0),
    ]


CLASSES: Final = ("voice", "CW", "data")


def class_scenarios(duration_s: float) -> dict[str, list[e.Scenario]]:
    """D5.2's scenarios split into the voice and CW classes, plus the data class.

    Voice is the four speech scenarios (SSB/AM speech); CW is the keyed 700 Hz tone and the
    steady carrier (a held key or a carrier while tuning).
    """
    base = e.scenarios(duration_s)
    return {"voice": base[:4], "CW": base[4:], "data": data_scenarios(duration_s)}


# ---------------------------------------------------------------- burst
def burst_pair(
    scen: e.Scenario, duration_s: float, kind: str, window: tuple[float, float] = cp.BURST_S
) -> tuple[Signal, Signal]:
    """``scen`` at -30 dBFS with and without a burst at -3 dBFS RMS in ``window`` (s).

    ``kind`` is ``"impulsive"`` or ``"carrier"`` (1.2 kHz). For D5.2's first scenario and
    the default window this is exactly :func:`ft991a_lab.dnr_cp_eval.burst_signal`.
    """
    _, _, ref = scen.mix(e.REFERENCE_DBFS)
    a, b = round(window[0] * FS), round(window[1] * FS)
    if kind == "impulsive":
        burst = signals.impulsive_noise(duration_s, seed=61)
    else:
        burst = signals.am_carrier(duration_s, 1200.0)
    burst = e.at_dbfs(burst, -3.0)
    out = ref.copy()
    out[a:b] += burst[a:b]
    return out, ref


@dataclass(frozen=True)
class Burst:
    """One burst run against the same model's run without the burst."""

    peak_gain_db: float
    recovery_s: float
    """From the burst's end until the output block power stays within 3 dB of the no-burst
    run (D5.6's measure)."""
    peak_w: float
    """Largest ``|w[i]|`` before the clamp (NaN for a model without the census)."""
    hits: int
    """Weight updates the clamp changed (0 for a model without a clamp)."""


def recovery(  # noqa: PLR0913, PLR0917 - the burst's axes
    model: Model,
    level: int,
    scen: e.Scenario,
    kind: str,
    duration_s: float,
    window: tuple[float, float] = cp.BURST_S,
) -> Burst:
    """D5.6's burst outcome (:func:`ft991a_lab.dnr_cp_eval.burst_outcome`) on ``scen``."""
    x, ref = burst_pair(scen, duration_s, kind, window)
    dnr = model.make()
    out = dnr.process(x, level).astype(np.float64)
    out_ref = model.run(ref, level)
    block = metrics.STABILITY_BLOCK
    count = len(out) // block

    def power(s: Signal) -> Signal:
        p: Signal = np.mean(np.square(s[: count * block].reshape(count, block)), axis=1)
        return p

    pw, pr, pin = power(out), power(out_ref), power(x)
    peak = float(np.max(10.0 * np.log10((pw + 1e-20) / (pin + 1e-20))))
    end = -(-round(window[1] * FS) // block)
    dev = np.abs(10.0 * np.log10((pw[end:] + 1e-20) / (pr[end:] + 1e-20)))
    bad = np.nonzero(dev > 3.0)[0]  # noqa: PLR2004 - D5.6's tolerance
    rec = 0.0 if len(bad) == 0 else float(bad[-1] + 1) * block / FS
    if isinstance(dnr, nc.ClampNlmsDnr):
        return Burst(peak, rec, dnr.peak, dnr.clamp_hits)
    return Burst(peak, rec, float("nan"), 0)


RECOVERY_TOLERANCE_S: Final = metrics.STABILITY_BLOCK / FS
"""Frozen: recovery is "no worse" if it is at most one 40 ms block longer than plain."""


# ---------------------------------------------------------------- config
@dataclass(frozen=True)
class Config:
    """What to evaluate. :data:`FULL` is the report; tests use small configs."""

    census_levels: tuple[int, ...] = ne.FULL.gate_levels
    census_dbfs: tuple[float, ...] = ne.FULL.gate_dbfs
    census_s: float = 8.0
    census_model: Model = CENSUS
    gate_candidates: tuple[Model, ...] = (C1, C05)
    gate_levels: tuple[int, ...] = ne.FULL.gate_levels
    gate_dbfs: tuple[float, ...] = ne.FULL.gate_dbfs
    quality_s: float = 10.0
    burst_models: tuple[Model, ...] = (CENSUS, C1, C05, LEAK2, LEAK2_C1, LEAK4, LEAK4_C1)
    burst_references: tuple[cp.Model, ...] = (
        cp.Model(d.STAGE_A),
        cp.clamped(d.STAGE_A, 1.0),
        cp.Model(nlms.NLMS_FTDX10),
    )
    """For scale (voice class only): D5.6's stage A without and with W = 1, and the D11.1
    NLMS (``nlms-ftdx10``: no smoothed energy pass), through D5.6's own burst code."""
    burst_levels: tuple[int, ...] = (1, 5, 8, 10, 15)
    burst_s: float = 8.0
    burst_window: tuple[float, float] = cp.BURST_S
    burst_scenarios: tuple[int, int, int] = (0, 0, 0)
    """Index into each class's scenarios of the signal the burst lands on."""
    class_models: tuple[Model, ...] = (PLAIN, C1, LEAK2_C1, LEAK4_C1, LEAK4)
    class_levels: tuple[int, ...] = (1, 5, 10, 15)
    class_dbfs: tuple[float, ...] = (-30.0, -10.0)
    headroom_models: tuple[Model, ...] = (CENSUS, C1, LEAK2_C1, LEAK4_C1, LEAK4)
    headroom_levels: tuple[int, ...] = (1, 8, 15)
    stability_s: float = 4.0
    bisect_steps: int = 7
    wiener_models: tuple[Model, ...] = (PLAIN, LEAK2_C1, LEAK4_C1)
    wiener_levels: tuple[int, ...] = tuple(range(1, 16))
    wav_models: tuple[Model, ...] = (PLAIN, C1, LEAK2_C1, LEAK4_C1)
    wav_levels: tuple[int, ...] = (1, 10)
    wav_s: float = 9.0
    workers: int = field(default_factory=lambda: min(6, os.cpu_count() or 1))


FULL: Final = Config()

WIENER_GAIN_DB: Final = 1.0
WIENER_KURTOSIS: Final = 1.10
"""Frozen rule for question 3: NLMS is competitive with the Wiener NR in a cell if its SNR
gain >= Wiener - 1 dB and its kurtosis ratio <= Wiener x 1.10 (the D11.1 gate's rule,
with the Wiener NR as the baseline)."""


# ---------------------------------------------------------------- jobs
@dataclass(frozen=True)
class Census:
    """The natural weights of one run."""

    diverged: bool
    peak: float
    tap: int
    """Tap holding the largest ``|w[i]|`` at the end of the run."""


def _census_job(job: tuple[Model, int, e.Scenario, float]) -> Census:
    model, level, scen, dbfs = job
    _, _, noisy = scen.mix(dbfs)
    dnr = model.make()
    if not isinstance(dnr, nc.ClampNlmsDnr):
        raise TypeError(model.name)  # the census runs the clamp model only
    out = dnr.process(noisy, level).astype(np.float64)
    st = metrics.stability_check(noisy[: len(out)], out, model.clip())
    return Census(st.diverged, dnr.peak, int(np.argmax(np.abs(dnr.weights))))


def _quality_job(job: tuple[Model, int, e.Scenario, float]) -> e.Quality:
    return ne.quality(*job)


def _wiener_job(job: tuple[int, e.Scenario, float]) -> e.Quality:
    level, scen, dbfs = job
    return e.score(scen, dbfs, we.run_wiener(level), we.MAX_DELAY)


def _headroom_job(job: tuple[Model, int, Signal, int]) -> float:
    return ne.headroom_dbfs(*job)


def _full_scale_job(job: tuple[Model, int, Signal]) -> tuple[float, int, bool]:
    model, level, x = job
    dnr = model.make()
    x = x / float(np.max(np.abs(x)))
    out = dnr.process(x, level).astype(np.float64)
    diverged = metrics.stability_check(x[: len(out)], out, model.clip()).diverged
    if isinstance(dnr, nc.ClampNlmsDnr):
        return dnr.peak, dnr.clamp_hits, diverged
    return float("nan"), 0, diverged


def _burst_job(job: tuple[Model, int, e.Scenario, str, float, tuple[float, float]]) -> Burst:
    return recovery(*job)


def _cp_burst_job(job: tuple[cp.Model, int, str, float]) -> cp.Burst:
    return cp.burst_outcome(*job)


def _quality_map(
    jobs: Sequence[tuple[Model, int, e.Scenario, float]], workers: int
) -> dict[tuple[str, int, str, float], e.Quality]:
    return dict(
        zip(
            ((m.name, lv, s.name, db) for m, lv, s, db in jobs),
            e.parallel_map(_quality_job, jobs, workers),
            strict=True,
        )
    )


def same_quality(a: e.Quality, b: e.Quality) -> bool:
    """Every metric equal (NaN equal to NaN: the convergence time of a non-stationary signal)."""
    return bool(np.array_equal(np.asarray(astuple(a)), np.asarray(astuple(b)), equal_nan=True))


def _q(q: e.Quality) -> str:
    return f"{q.snr_gain_db:+.1f} / {q.lsd_db:.1f} / {q.kurtosis_ratio:.2f}"


# ---------------------------------------------------------------- sections
def census_section(cfg: Config) -> list[str]:
    """Q1: the largest natural |w| of plain ``nlms-refined`` per level and input level."""
    scen = [s for group in class_scenarios(cfg.census_s).values() for s in group]
    jobs = [
        (cfg.census_model, lv, s, db)
        for lv in cfg.census_levels
        for s in scen
        for db in cfg.census_dbfs
    ]
    found: dict[tuple[int, float], list[tuple[str, Census]]] = {}
    for (_, lv, s, db), r in zip(jobs, e.parallel_map(_census_job, jobs, cfg.workers), strict=True):
        found.setdefault((lv, db), []).append((s.name, r))
    lines = [
        f"## 1. Natural weight census (`{cfg.census_model.name}`)",
        "",
        (
            f"Largest |w[i]| after any update, over the {len(scen)} quality scenarios of all "
            f"three classes ({cfg.census_s:g} s from switch-on). Runs that diverged are left "
            "out and counted as (n div). The last column is the tap holding the largest "
            "weight at the end of the run with the overall largest peak, and its scenario."
        ),
        "",
    ]
    rows = []
    overall = 0.0
    for lv in cfg.census_levels:
        row = [str(lv)]
        best: tuple[float, str, int] = (0.0, "-", -1)
        for db in cfg.census_dbfs:
            runs = found[lv, db]
            ok = [(n, r) for n, r in runs if not r.diverged]
            div = len(runs) - len(ok)
            top = max((r.peak for _, r in ok), default=float("nan"))
            for n, r in ok:
                if r.peak > best[0]:
                    best = (r.peak, n, r.tap)
            row.append(f"{top:.3f}" + (f" ({div} div)" if div else ""))
        overall = max(overall, best[0])
        row.append(f"{best[2]} ({best[1]})")
        rows.append(row)
    lines += e.table(["level", *(f"{db:.0f} dBFS" for db in cfg.census_dbfs), "tap"], rows)
    lines += [f"Largest natural |w| overall: {overall:.3f}.", ""]
    return lines


def gate_section(cfg: Config) -> list[str]:
    """Q1: the D11.1 gate on the held-out grid, plain against each clamp candidate."""
    scen = e.scenarios(cfg.quality_s)
    models = (STAGE_A, PLAIN, *cfg.gate_candidates)
    jobs = [
        (m, lv, s, db)
        for m in models
        for s in scen
        for lv in cfg.gate_levels
        for db in cfg.gate_dbfs
    ]
    found = _quality_map(jobs, cfg.workers)
    base = STAGE_A.name
    lines = [
        "## 2. D11.1 gate with the clamp (held-out grid of D11.1b)",
        "",
        (
            f"Each model against `{base}`. Pass: SNR gain >= {base} - {ne.GATE_GAIN_DB:.0f} dB "
            f"and kurtosis ratio <= {base} x {ne.GATE_KURTOSIS:.2f}; steady tones exempt at "
            f"levels {', '.join(map(str, ne.TONE_EXEMPT_LEVELS))}; n/a where {base}'s gain is "
            f"below {ne.BROKEN_DB:.0f} dB. Scenarios: D5.2's six; levels "
            f"{', '.join(map(str, cfg.gate_levels))}; inputs "
            f"{', '.join(f'{db:.0f}' for db in cfg.gate_dbfs)} dBFS; {cfg.quality_s:.0f} s."
        ),
        "",
    ]
    verdicts: dict[str, dict[tuple[str, int, float], str]] = {}
    for m in models[1:]:
        verdicts[m.name] = {
            (s.name, lv, db): ne.verdict(
                s.name, lv, found[m.name, lv, s.name, db], found[base, lv, s.name, db]
            )
            for s in scen
            for lv in cfg.gate_levels
            for db in cfg.gate_dbfs
        }
    rows = []
    for m in models[1:]:
        v = verdicts[m.name]
        by_region = dict.fromkeys(ne.REGIONS, 0)
        for (sn, _, db), out in v.items():
            by_region[ne.region(sn, db)] += out == "FAIL"
        changed = sum(v[k] != verdicts[PLAIN.name][k] for k in v)
        same = sum(
            same_quality(found[m.name, lv, sn, db], found[PLAIN.name, lv, sn, db])
            for (sn, lv, db) in v
        )
        delta = max(
            abs(found[m.name, lv, sn, db].snr_gain_db - found[PLAIN.name, lv, sn, db].snr_gain_db)
            for (sn, lv, db) in v
        )
        rows.append(
            [
                m.name,
                *(str(by_region[r]) for r in ne.REGIONS),
                str(sum(by_region.values())),
                str(changed),
                f"{same}/{len(v)}",
                f"{delta:.2f}",
            ]
        )
    lines += e.table(
        [
            "model",
            *ne.REGIONS,
            "FAIL total",
            "verdicts changed vs plain",
            "scores identical to plain",
            "max |gain - plain| dB",
        ],
        rows,
    )
    lines += [f"### Cells of `{PLAIN.name}` (gain - {base} dB, verdict)", ""]
    for s in scen:
        lines += [f"#### {s.name}", ""]
        lines += e.table(
            ["level", *(f"{db:.0f} dBFS" for db in cfg.gate_dbfs)],
            (
                [
                    str(lv),
                    *(
                        f"{found[PLAIN.name, lv, s.name, db].snr_gain_db - found[base, lv, s.name, db].snr_gain_db:+.1f} "  # noqa: E501
                        f"{verdicts[PLAIN.name][s.name, lv, db]}"
                        for db in cfg.gate_dbfs
                    ),
                ]
                for lv in cfg.gate_levels
            ),
        )
    return lines


def burst_section(cfg: Config) -> tuple[list[str], dict[tuple[str, str, int, str], Burst]]:
    """Q1/Q2: burst recovery on each class's signal; returns the lines and the results."""
    kinds = ("impulsive", "carrier")
    groups = class_scenarios(cfg.burst_s)
    picked = {cl: groups[cl][i] for cl, i in zip(CLASSES, cfg.burst_scenarios, strict=True)}
    jobs = [
        (m, lv, picked[cl], k, cfg.burst_s, cfg.burst_window)
        for m in cfg.burst_models
        for cl in CLASSES
        for lv in cfg.burst_levels
        for k in kinds
    ]
    keys = [
        (m.name, cl, lv, k)
        for m in cfg.burst_models
        for cl in CLASSES
        for lv in cfg.burst_levels
        for k in kinds
    ]
    found = dict(zip(keys, e.parallel_map(_burst_job, jobs, cfg.workers), strict=True))
    lines = [
        "## 3. Burst recovery (D5.6's burst, on each class's signal)",
        "",
        (
            "The class's signal at -30 dBFS with a "
            f"{cfg.burst_window[1] - cfg.burst_window[0]:.1f} s burst at -3 dBFS RMS from "
            f"{cfg.burst_window[0]:.1f} s (impulsive noise, or a "
            "1.2 kHz carrier). Cell: peak 40 ms block gain over input (dB) / recovery (s) after "
            "the burst ends, until the output power stays within 3 dB of the same model "
            "without the burst / largest |w| before the clamp / clamp hits. Recovery that is "
            f"more than {RECOVERY_TOLERANCE_S:.2f} s longer than the first row's is marked *."
        ),
        "",
    ]
    for cl in CLASSES:
        lines += [f"### {cl}: {picked[cl].name}", ""]
        rows = []
        for m in cfg.burst_models:
            row = [m.name]
            for lv in cfg.burst_levels:
                for k in kinds:
                    b = found[m.name, cl, lv, k]
                    worse = (
                        b.recovery_s
                        > found[cfg.burst_models[0].name, cl, lv, k].recovery_s
                        + RECOVERY_TOLERANCE_S
                        + 1e-9
                    )
                    row.append(
                        f"{b.peak_gain_db:+.0f} / {b.recovery_s:.2f}{'*' if worse else ''} / "
                        f"{b.peak_w:.2f} / {b.hits}"
                    )
            rows.append(row)
        lines += e.table(["model", *(f"L{lv} {k}" for lv in cfg.burst_levels for k in kinds)], rows)
    if cfg.burst_references:
        rjobs = [
            (m, lv, k, cfg.burst_s)
            for m in cfg.burst_references
            for lv in cfg.burst_levels
            for k in kinds
        ]
        res = dict(
            zip(
                ((m.name, lv, k) for m, lv, k, _ in rjobs),
                e.parallel_map(_cp_burst_job, rjobs, cfg.workers),
                strict=True,
            )
        )
        lines += [
            "### For scale: references on the voice burst (peak gain dB / recovery s)",
            "",
        ]
        lines += e.table(
            ["model", *(f"L{lv} {k}" for lv in cfg.burst_levels for k in kinds)],
            (
                [
                    m.name,
                    *(
                        f"{res[m.name, lv, k].peak_gain_db:+.0f} / "
                        f"{res[m.name, lv, k].recovery_s:.2f}"
                        for lv in cfg.burst_levels
                        for k in kinds
                    ),
                ]
                for m in cfg.burst_references
            ),
        )
    return lines, found


def headroom_section(cfg: Config) -> list[str]:
    """Q1/Q2: worst-signal headroom and the weights at full scale."""
    stress = cp.stress_signals(cfg.stability_s)
    jobs = [
        (m, lv, x, cfg.bisect_steps)
        for m in cfg.headroom_models
        for lv in cfg.headroom_levels
        for x in stress.values()
    ]
    keys = [
        (m.name, lv, n) for m in cfg.headroom_models for lv in cfg.headroom_levels for n in stress
    ]
    head = dict(zip(keys, e.parallel_map(_headroom_job, jobs, cfg.workers), strict=True))
    fjobs = [
        (m, lv, x)
        for m in cfg.headroom_models
        for lv in cfg.headroom_levels
        for x in stress.values()
    ]
    full = dict(zip(keys, e.parallel_map(_full_scale_job, fjobs, cfg.workers), strict=True))
    lo, hi = e.STABILITY_RANGE_DBFS
    lines = [
        "## 4. Headroom and full scale",
        "",
        (
            f"Worst-signal headroom (dBFS RMS) over D5.6's six stress signals (bisection, "
            f"{cfg.bisect_steps} steps over {lo:.0f}..{hi:.0f} dBFS, {cfg.stability_s:.0f} s). "
            "Then, with each stress signal scaled to a peak of 1.0: the signals on which the "
            "model diverged (- = none) / the largest |w| before the clamp / clamp hits."
        ),
        "",
    ]
    rows = []
    for m in cfg.headroom_models:
        row = [m.name]
        for lv in cfg.headroom_levels:
            worst = min(head[m.name, lv, n] for n in stress)
            outs = [full[m.name, lv, n] for n in stress]
            div = "".join(n[0].upper() for n, o in zip(stress, outs, strict=True) if o[2]) or "-"
            peak = max(o[0] for o in outs)
            hits = sum(o[1] for o in outs)
            row.append(f"{e.fmt_headroom(worst)}; {div} / {peak:.2f} / {hits}")
        rows.append(row)
    lines += e.table(["model", *(f"level {lv}" for lv in cfg.headroom_levels)], rows)
    lines += [
        "Stress signals: " + ", ".join(f"{n[0].upper()} = {n}" for n in stress) + ".",
        "",
    ]
    return lines


def class_section(cfg: Config) -> tuple[list[str], dict[tuple[str, int, str, float], e.Quality]]:
    """Q2: quality per mode class; returns the lines and the results."""
    groups = class_scenarios(cfg.quality_s)
    jobs = [
        (m, lv, s, db)
        for m in cfg.class_models
        for group in groups.values()
        for s in group
        for lv in cfg.class_levels
        for db in cfg.class_dbfs
    ]
    found = _quality_map(jobs, cfg.workers)
    lines = [
        "## 5. Quality per mode class",
        "",
        (
            "Cell: SNR gain dB / log-spectral distance dB / kurtosis ratio (noise only; "
            f"1 = no added residual tones), {cfg.quality_s:.0f} s, scored after "
            f"{e.SETTLE_S:.0f} s. The class mean is over the class's scenarios."
        ),
        "",
    ]
    for db in cfg.class_dbfs:
        for cl in CLASSES:
            lines += [f"### {cl}, class mean, {db:.0f} dBFS", ""]
            lines += e.table(
                ["model", *(f"level {lv}" for lv in cfg.class_levels)],
                (
                    [
                        m.name,
                        *(
                            _mean_cell([found[m.name, lv, s.name, db] for s in groups[cl]])
                            for lv in cfg.class_levels
                        ),
                    ]
                    for m in cfg.class_models
                ),
            )
    for db in cfg.class_dbfs:
        for cl in CLASSES:
            for s in groups[cl]:
                lines += [f"### {cl}: {s.name}, {db:.0f} dBFS", ""]
                lines += e.table(
                    ["model", *(f"level {lv}" for lv in cfg.class_levels)],
                    (
                        [m.name, *(_q(found[m.name, lv, s.name, db]) for lv in cfg.class_levels)]
                        for m in cfg.class_models
                    ),
                )
    return lines, found


def _mean_cell(qs: Sequence[e.Quality]) -> str:
    return (
        f"{np.mean([q.snr_gain_db for q in qs]):+.1f} / {np.mean([q.lsd_db for q in qs]):.1f} / "
        f"{np.mean([q.kurtosis_ratio for q in qs]):.2f}"
    )


def competitive(candidate: e.Quality, wiener: e.Quality) -> bool:
    """The frozen question-3 rule: within 1 dB of the Wiener's gain, kurtosis within 10 %."""
    return (
        candidate.snr_gain_db >= wiener.snr_gain_db - WIENER_GAIN_DB
        and candidate.kurtosis_ratio <= wiener.kurtosis_ratio * WIENER_KURTOSIS
    )


def wiener_section(cfg: Config) -> list[str]:
    """Q3: the NLMS variants against stage B's Wiener NR on the voice scenarios."""
    voice = class_scenarios(cfg.quality_s)["voice"]
    db = e.REFERENCE_DBFS
    wjobs = [(lv, s, db) for s in voice for lv in cfg.wiener_levels]
    wien = dict(
        zip(
            ((lv, s.name) for lv, s, _ in wjobs),
            e.parallel_map(_wiener_job, wjobs, cfg.workers),
            strict=True,
        )
    )
    found = _quality_map(
        [(m, lv, s, db) for m in cfg.wiener_models for s in voice for lv in cfg.wiener_levels],
        cfg.workers,
    )
    lines = [
        "## 6. NLMS against the Wiener NR on voice",
        "",
        (
            f"Voice scenarios at {db:.0f} dBFS, {cfg.quality_s:.0f} s; the Wiener NR as "
            "stage B runs it (`wiener.WienerNr`, NORMAL 512-point layout, same DNR level). "
            "Cell: SNR gain / LSD / kurtosis ratio, then ok where the frozen rule holds (gain "
            f">= Wiener - {WIENER_GAIN_DB:.0f} dB and kurtosis <= Wiener x "
            f"{WIENER_KURTOSIS:.2f})."
        ),
        "",
    ]
    header = ["level", WIENER, *(m.name for m in cfg.wiener_models)]
    for s in voice:
        lines += [f"### {s.name}", ""]
        lines += e.table(
            header,
            (
                [
                    str(lv),
                    _q(wien[lv, s.name]),
                    *(
                        _q(found[m.name, lv, s.name, db])
                        + (
                            " ok"
                            if competitive(found[m.name, lv, s.name, db], wien[lv, s.name])
                            else ""
                        )
                        for m in cfg.wiener_models
                    ),
                ]
                for lv in cfg.wiener_levels
            ),
        )
    lines += ["### Summary", ""]
    rows = []
    for m in cfg.wiener_models:
        ok = sum(
            competitive(found[m.name, lv, s.name, db], wien[lv, s.name])
            for s in voice
            for lv in cfg.wiener_levels
        )
        bests = []
        for s in voice:
            wl = we.best_level(cfg.wiener_levels, [wien[lv, s.name] for lv in cfg.wiener_levels])
            ml = we.best_level(
                cfg.wiener_levels, [found[m.name, lv, s.name, db] for lv in cfg.wiener_levels]
            )
            bests.append(
                f"{found[m.name, ml, s.name, db].snr_gain_db - wien[wl, s.name].snr_gain_db:+.1f} "
                f"(L{ml} vs L{wl})"
            )
        rows.append([m.name, f"{ok}/{len(voice) * len(cfg.wiener_levels)}", *bests])
    lines += e.table(
        ["model", "cells ok", *(f"best gain - Wiener best: {s.name}" for s in voice)], rows
    )
    return lines


def report(cfg: Config) -> str:
    """The whole generated report as Markdown."""
    lines = [
        "# D11.12 NLMS weight clamp and weaker leak: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.nlms_clamp_eval`; do not "
            "edit. Interpretation and the frozen gate: `d11.12-nlms-clamp.md`."
        ),
        "",
    ]
    lines += census_section(cfg)
    lines += gate_section(cfg)
    lines += burst_section(cfg)[0]
    lines += headroom_section(cfg)
    lines += class_section(cfg)[0]
    lines += wiener_section(cfg)
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- listening
def _runner(model: Model, level: int) -> Callable[[Signal], Signal]:
    def run(x: Signal) -> Signal:
        return model.run(x, level)

    return run


def render_wavs(out_dir: Path, cfg: Config) -> list[str]:
    """Write a listening set (16-bit, 12 kHz) to ``out_dir``; returns the file names.

    Voice (``voice-*``), CW (``cw-*``) and voice-burst (``burst-*``) items at
    ``cfg.wav_levels`` for ``cfg.wav_models``, with the input as item 0 and, for voice, the
    Wiener NR last. Files of one item share a scale.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    groups = class_scenarios(cfg.wav_s)
    burst, _ = burst_pair(groups["voice"][0], cfg.wav_s, "impulsive", cfg.burst_window)
    _, _, voice = groups["voice"][0].mix(e.REFERENCE_DBFS)
    _, _, cw = groups["CW"][0].mix(e.REFERENCE_DBFS)
    names = []
    items: tuple[tuple[str, Signal, bool], ...] = (
        ("voice", voice, True),
        ("cw", cw, False),
        ("burst", burst, False),
    )
    for item, x, with_wiener in items:
        for lv in cfg.wav_levels:
            runs: dict[str, Callable[[Signal], Signal]] = {
                m.name: _runner(m, lv) for m in cfg.wav_models
            }
            if with_wiener:
                runs[WIENER] = we.run_wiener(lv)
            outs = {"input": x, **{k: f(x) for k, f in runs.items()}}
            scale = li.PEAK / max(float(np.max(np.abs(o))) for o in outs.values())
            for k, (label, o) in enumerate(outs.items()):
                safe = "".join(ch if ch.isalnum() or ch in "-." else "_" for ch in label)
                name = f"{item}-L{lv:02d}-{k}-{safe}.wav"
                li.write_wav(out_dir / name, o, scale)
                names.append(name)
    return names


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the report to ``--out`` (and the listening set to ``--wav`` if given)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--wav", type=Path)
    parser.add_argument("--workers", type=int, default=base.workers)
    args = parser.parse_args(argv)
    cfg = replace(base, workers=args.workers)
    if args.out is not None:
        args.out.write_text(report(cfg), encoding="utf-8")
    if args.wav is not None:
        render_wavs(args.wav, cfg)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
