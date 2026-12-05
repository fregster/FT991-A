"""Held-out gate for the D11.1c release fix of ``nlms-refined`` (WS11 D11.1c).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.nlms_release_eval --out <file>`` (the
committed output is ``lab/reports/d11.1c-nlms-burst-recovery-results.md``). The gate is
frozen in ``lab/reports/d11.1c-nlms-burst-recovery.md`` §3, and its thresholds are the
constants below. The candidate comes from :mod:`ft991a_lab.nlms_release_tune`, which
never reads these signals.

Reused unchanged: D5.2's scenarios, stress signals, divergence test and scoring
(:mod:`ft991a_lab.dnr_eval`); D11.1's gate rule and regions (:mod:`ft991a_lab.nlms_eval`);
D5.6's burst (voice + white 5 dB at -30 dBFS, 0.5 s at -3 dBFS RMS from 3.0 s, impulsive
seed 61 or a 1.2 kHz carrier) and its recovery measure. New here: the same burst on CW
and on a data signal (:func:`rtty`), and a sudden drop of the noise level.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, SAMPLE_RATE_HZ, metrics, nlms, signals
from ft991a_lab import dnr_eval as e
from ft991a_lab import dnr_lms as d
from ft991a_lab import listening as li
from ft991a_lab import nlms_eval as ev
from ft991a_lab import nlms_release as nr

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = SAMPLE_RATE_HZ


@dataclass(frozen=True)
class Model(ev.Model):
    """:class:`ft991a_lab.nlms_eval.Model` that also builds :class:`nlms_release.ReleaseDnr`."""

    def make(self) -> d.LmsDnr:
        """A fresh instance in its boot state."""
        v = self.variant
        return nr.ReleaseDnr(v) if isinstance(v, nr.ReleaseVariant) else super().make()


STAGE_A: Final = Model(d.STAGE_A)
FTDX10: Final = Model(nlms.NLMS_FTDX10)
REFINED: Final = Model(nlms.NLMS_REFINED)

# ---------------------------------------------------------------- frozen gate
EVENT_S: Final = (3.0, 3.5)
"""Burst start and end (s), D5.6's; a noise drop happens at the end time."""
EVENT_DBFS: Final = -30.0
BURST_DBFS: Final = -3.0
RECOVERY_DB: Final = 3.0
"""D5.6: recovered once the output block power stays within 3 dB of the no-event run."""
MAX_RECOVERY_S: Final = 0.5
PEAK_TOLERANCE_DB: Final = 0.5
"""Peak gain may exceed ``nlms-refined``'s by less than this: "0 dB" at the 1 dB
resolution at which D5.6 and D11.12 report peak gain."""
BURSTS: Final = ("impulsive", "carrier")
DROPS_DB: Final = (-10.0, -20.0)
GATED_DROP_DB: Final = -10.0
DROP_SLACK_S: Final = metrics.STABILITY_BLOCK / FS
"""A noise drop may take one 40 ms block longer than ``nlms-refined``."""
GATE_LEVELS: Final = (1, 8, 15)
HEADROOM_DBFS: Final = 7.3
LEVEL_SPREAD_DB: Final = 1.0
LEVEL_DBFS: Final = (-50.0, -40.0, -30.0, -20.0, -10.0, -3.0)
REFINED_FAILS: Final = 32
"""``nlms-refined``'s held-out D11.1 gate failures (D11.1b)."""

# ---------------------------------------------------------------- signals
RTTY_BAUD: Final = 45.45
RTTY_HZ: Final = (2125.0, 2295.0)
DATA_SEED: Final = 41


def rtty(duration_s: float, seed: int, baud: float = RTTY_BAUD) -> Signal:
    """Continuous-phase FSK at ``baud`` between :data:`RTTY_HZ`, random bits, unit RMS."""
    n = round(duration_s * FS)
    bits = np.random.default_rng(seed).integers(0, 2, size=int(n * baud / FS) + 1)
    freq = np.asarray(RTTY_HZ)[bits[(np.arange(n) * baud / FS).astype(int)]]
    return signals.normalise_rms(np.sin(2.0 * np.pi * np.cumsum(freq) / FS))


@dataclass(frozen=True)
class EventSet:
    """The clean signals and noise of one set (held-out or tuning), and its burst sources."""

    classes: tuple[e.Scenario, ...]
    """Voice first; one scenario per signal class."""
    impulsive_seed: int
    carrier_hz: float


def held_out(duration_s: float) -> EventSet:
    """D5.6's burst sources on D5.2's voice and CW scenarios, plus the RTTY data signal."""
    scen = e.scenarios(duration_s)
    white = signals.white_noise(duration_s, seed=32)
    data = e.Scenario("RTTY + white 0 dB", rtty(duration_s, DATA_SEED), white, 0.0)
    return EventSet((scen[0], scen[4], data), 61, 1200.0)


def event_pair(
    scen: e.Scenario, event: str, sources: EventSet, duration_s: float
) -> tuple[Signal, Signal]:
    """``(with_event, without)`` at :data:`EVENT_DBFS`; ``event`` a burst or ``"drop <dB>"``.

    A burst adds :data:`BURST_DBFS` RMS of impulsive noise or a carrier over
    :data:`EVENT_S`. A drop lowers the noise by that many dB from the end of
    :data:`EVENT_S`; the reference has the lower noise throughout.
    """
    a, b = round(EVENT_S[0] * FS), round(EVENT_S[1] * FS)
    if event in BURSTS:
        _, _, base = scen.mix(EVENT_DBFS)
        if event == "impulsive":
            burst = signals.impulsive_noise(duration_s, seed=sources.impulsive_seed)
        else:
            burst = signals.am_carrier(duration_s, sources.carrier_hz)
        burst = e.at_dbfs(burst, BURST_DBFS)
        out = base.copy()
        out[a:b] += burst[a:b]
        return out, base
    drop = 10.0 ** (float(event.split()[1]) / 20.0)
    clean, noise, _ = scen.mix(EVENT_DBFS)
    gain = np.ones_like(noise)
    gain[b:] = drop
    return clean + noise * gain, clean + noise * drop


@dataclass(frozen=True)
class Recovery:
    """Outcome of one event run against the same model without the event."""

    peak_gain_db: float
    """Largest 40 ms block gain over the input from the event's start to the end."""
    recovery_s: float
    """From the event's end until the output stays within 3 dB of the no-event output."""


def recovery(out: Signal, out_ref: Signal, x: Signal) -> Recovery:
    """D5.6's measure (``dnr_cp_eval.burst_outcome``) on any pair of runs."""
    block = metrics.STABILITY_BLOCK
    count = len(out) // block

    def power(s: Signal) -> Signal:
        return np.mean(np.square(s[: count * block].reshape(count, block)), axis=1)

    pw, pr, pin = power(out), power(out_ref), power(x)
    gain = 10.0 * np.log10((pw + 1e-20) / (pin + 1e-20))
    start = round(EVENT_S[0] * FS) // block
    end = -(-round(EVENT_S[1] * FS) // block)  # first block wholly after the event
    dev = np.abs(10.0 * np.log10((pw[end:] + 1e-20) / (pr[end:] + 1e-20)))
    bad = np.nonzero(dev > RECOVERY_DB)[0]
    rec = 0.0 if len(bad) == 0 else float(bad[-1] + 1) * block / FS
    return Recovery(float(np.max(gain[start:])), rec)


def event_outcome(  # noqa: PLR0913, PLR0917 - one event cell
    model: Model, level: int, scen: e.Scenario, event: str, sources: EventSet, duration_s: float
) -> Recovery:
    """Run ``model`` with and without ``event`` and measure the recovery."""
    x, ref = event_pair(scen, event, sources, duration_s)
    return recovery(model.run(x, level), model.run(ref, level), x)


def _event_job(job: tuple[Model, int, e.Scenario, str, EventSet, float]) -> Recovery:
    return event_outcome(*job)


def events(  # noqa: PLR0913, PLR0917 - the grid axes
    models: Sequence[Model],
    levels: Sequence[int],
    cells: Sequence[tuple[e.Scenario, str]],
    sources: EventSet,
    duration_s: float,
    workers: int,
) -> dict[tuple[str, int, str, str], Recovery]:
    """Every model at every level on every ``(scenario, event)``, keyed by names."""
    jobs = [
        (m, level, scen, event, sources, duration_s)
        for m in models
        for level in levels
        for scen, event in cells
    ]
    found = e.parallel_map(_event_job, jobs, workers)
    return {(j[0].name, j[1], j[2].name, j[3]): r for j, r in zip(jobs, found, strict=True)}


def burst_ok(cand: Recovery, stage_a: Recovery, refined: Recovery) -> bool:
    """Gate 1 cell: at most 0.5 s, no slower than stage A, no peak-gain regression."""
    return (
        cand.recovery_s <= MAX_RECOVERY_S
        and cand.recovery_s <= stage_a.recovery_s
        and cand.peak_gain_db - refined.peak_gain_db < PEAK_TOLERANCE_DB
    )


def drop_ok(cand: Recovery, refined: Recovery) -> bool:
    """Gate 5 cell: at most 0.5 s and at most one block slower than ``nlms-refined``."""
    return cand.recovery_s <= MAX_RECOVERY_S and cand.recovery_s <= (
        refined.recovery_s + DROP_SLACK_S + 1e-9
    )


# ---------------------------------------------------------------- cause
NO_SMOOTHING: Final = replace(nlms.NLMS_REFINED, name="refined, no smoothing", smoothing_s=None)
"""``nlms-refined`` with D11.1's instantaneous energy but its own ``K[level]`` and tables."""
ORACLE_DELAY_BLOCKS: Final = 3
"""Blocks after the burst's end before the oracle swaps ``ps``: by then the 128-tap
regressor holds no burst sample (3 x 48 >= 128)."""


@dataclass(frozen=True)
class Cause:
    """Diagnostics of ``nlms-refined`` after one burst (the cause experiment)."""

    plain_s: float
    no_smoothing_s: float
    oracle_s: float
    """Recovery when ``ps`` alone is replaced by the no-burst run's value."""
    excess_db: float
    """``ps`` over the no-burst run's ``ps`` at the burst's end (dB)."""
    ps_settle_s: float
    """From the burst's end until ``ps`` stays within 3 dB of the no-burst run's."""


def ps_run(x: Signal, level: int, swap: tuple[int, Signal] | None = None) -> tuple[Signal, Signal]:
    """``nlms-refined`` on ``x`` block by block; ``ps`` after each block.

    With ``swap = (k, ps_ref)``, ``ps`` is set to ``ps_ref[k - 1]`` before block ``k``.
    """
    m = nlms.NlmsDnr(nlms.NLMS_REFINED)
    count = len(x) // BLOCK_SIZE
    xs = np.asarray(x[: count * BLOCK_SIZE], dtype=np.float32)
    out = np.zeros(count * BLOCK_SIZE)
    ps = np.zeros(count)
    for k in range(count):
        if swap is not None and k == swap[0]:
            m.power = np.float32(swap[1][k - 1])
        span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
        out[span] = m.process_block(xs[span], level)
        ps[k] = m.power
    return out, ps


def cause(level: int, kind: str, duration_s: float) -> Cause:
    """Recovery of ``nlms-refined``, without smoothing and with an oracle ``ps``."""
    sources = held_out(duration_s)
    voice = sources.classes[0]
    x, ref = event_pair(voice, kind, sources, duration_s)
    out_ref, ps_ref = ps_run(ref, level)
    out, ps = ps_run(x, level)
    end = -(-round(EVENT_S[1] * FS) // BLOCK_SIZE)
    oracle, _ = ps_run(x, level, (end + ORACLE_DELAY_BLOCKS, ps_ref))
    plain = Model(NO_SMOOTHING)
    ratio = 10.0 * np.log10(ps[end - 1 :] / ps_ref[end - 1 :])
    high = np.nonzero(ratio > RECOVERY_DB)[0]
    return Cause(
        plain_s=recovery(out, out_ref, x).recovery_s,
        no_smoothing_s=recovery(plain.run(x, level), plain.run(ref, level), x).recovery_s,
        oracle_s=recovery(oracle, out_ref, x).recovery_s,
        excess_db=float(ratio[0]),
        ps_settle_s=0.0 if len(high) == 0 else float(high[-1]) * BLOCK_SIZE / FS,
    )


def _cause_job(job: tuple[int, str, float]) -> Cause:
    return cause(*job)


def cause_section(cfg: Config) -> list[str]:
    """The cause experiment on D5.6's voice burst (diagnostic, not a gate)."""
    jobs = [(lv, k, cfg.event_s) for lv in cfg.event_levels for k in BURSTS]
    found = e.parallel_map(_cause_job, jobs, cfg.workers)
    tau = float(nlms.NLMS_REFINED.smoothing_s or 0.0)
    lines = [
        "## 0. Cause of the slow recovery (diagnostic)",
        "",
        (
            "D5.6's voice burst. Recovery (s) of `nlms-refined`; of the same model with D11.1's "
            "instantaneous energy (no smoothing; its own K table and tables); and of "
            "`nlms-refined` when only `ps` is replaced by the no-burst run's value "
            f"{ORACLE_DELAY_BLOCKS} blocks after the burst (oracle). Excess: `ps` over the "
            "no-burst run's at the burst's end. Predicted: tau·ln(excess / 2) for "
            f"tau = {tau:g} s, the time to fall to 3 dB above. Measured: time until `ps` "
            "stays within 3 dB of the no-burst run's."
        ),
        "",
    ]
    lines += e.table(
        [
            "level",
            "burst",
            "nlms-refined",
            "no smoothing",
            "oracle ps",
            "excess (dB)",
            "predicted (s)",
            "measured (s)",
        ],
        (
            [
                str(lv),
                k,
                f"{c.plain_s:.2f}",
                f"{c.no_smoothing_s:.2f}",
                f"{c.oracle_s:.2f}",
                f"{c.excess_db:+.1f}",
                f"{tau * np.log(10.0 ** ((c.excess_db - RECOVERY_DB) / 10.0)):.2f}",
                f"{c.ps_settle_s:.2f}",
            ]
            for (lv, k, _), c in zip(jobs, found, strict=True)
        ),
    )
    return lines


# ---------------------------------------------------------------- report
@dataclass(frozen=True)
class Config:
    """What to evaluate. Tests use small configs; :func:`full` is the report."""

    variant: nr.ReleaseVariant
    """The candidate (chosen on the tuning set by :mod:`ft991a_lab.nlms_release_tune`)."""
    event_s: float = 8.0
    event_levels: tuple[int, ...] = GATE_LEVELS
    stability_s: float = 4.0
    levels: tuple[int, ...] = tuple(range(1, 16))
    bisect_steps: int = 7
    sweep_levels: tuple[int, ...] = (1, 5, 10, 15)
    sweep_dbfs: tuple[float, ...] = LEVEL_DBFS
    quality_s: float = 10.0
    gate_levels: tuple[int, ...] = ev.FULL.gate_levels
    gate_dbfs: tuple[float, ...] = ev.FULL.gate_dbfs
    wav_levels: tuple[int, ...] = (8,)
    workers: int = field(default_factory=lambda: max(1, (os.cpu_count() or 2) // 2))

    @property
    def candidate(self) -> Model:
        """The candidate as a model."""
        return Model(self.variant)


@dataclass
class Verdicts:
    """Pass or fail of each gate item, collected while the sections are written."""

    items: dict[str, bool] = field(default_factory=dict)


def fmt_recovery(r: Recovery) -> str:
    """Peak gain dB / recovery s, as the report cells show them."""
    return f"{r.peak_gain_db:+.1f} / {r.recovery_s:.2f}"


def event_section(cfg: Config, verdicts: Verdicts) -> list[str]:
    """Gates 1, 2 and 5, and the CW and data rows."""
    sources = held_out(cfg.event_s)
    voice = sources.classes[0]
    drops = [f"drop {db:g}" for db in DROPS_DB]
    cells = [(sc, k) for sc in sources.classes for k in BURSTS] + [(voice, k) for k in drops]
    models = [STAGE_A, FTDX10, REFINED, cfg.candidate]
    found = events(models, cfg.event_levels, cells, sources, cfg.event_s, cfg.workers)
    cand, lines = cfg.candidate.name, []
    lines += [
        "## 1. Burst recovery (gates 1 and 2)",
        "",
        (
            f"Signal at {EVENT_DBFS:.0f} dBFS with a 0.5 s burst at {BURST_DBFS:.0f} dBFS RMS "
            f"from {EVENT_S[0]:g} s. Cell: peak 40 ms block gain over the input from the "
            "burst's start (dB) / recovery time (s) after the burst ends, until the output "
            "power stays within 3 dB of the same model's output without the burst."
        ),
        "",
    ]
    header = ["model", *(f"L{lv} {k}" for lv in cfg.event_levels for k in BURSTS)]
    ok = True
    for sc in sources.classes:
        lines += [f"### {sc.name}", ""]
        lines += e.table(
            header,
            (
                [
                    m.name,
                    *(
                        fmt_recovery(found[m.name, lv, sc.name, k])
                        for lv in cfg.event_levels
                        for k in BURSTS
                    ),
                ]
                for m in models
            ),
        )
        if sc is voice:
            for lv in cfg.event_levels:
                for k in BURSTS:
                    key = (lv, sc.name, k)
                    ok &= burst_ok(
                        found[(cand, *key)],
                        found[(STAGE_A.name, *key)],
                        found[(REFINED.name, *key)],
                    )
    verdicts.items["1-2. voice burst recovery and peak gain"] = ok
    lines += [
        "## 2. Sudden noise drop (gate 5)",
        "",
        (
            f"'{voice.name}' at {EVENT_DBFS:.0f} dBFS whose noise drops by 10 or 20 dB at "
            f"{EVENT_S[1]:g} s; the reference has the lower noise throughout. Cell: as §1, "
            "from the drop."
        ),
        "",
    ]
    lines += e.table(
        ["model", *(f"L{lv} {k}" for lv in cfg.event_levels for k in drops)],
        (
            [
                m.name,
                *(
                    fmt_recovery(found[m.name, lv, voice.name, k])
                    for lv in cfg.event_levels
                    for k in drops
                ),
            ]
            for m in models
        ),
    )
    gated = f"drop {GATED_DROP_DB:g}"
    verdicts.items["5. noise drop -10 dB"] = all(
        drop_ok(found[cand, lv, voice.name, gated], found[REFINED.name, lv, voice.name, gated])
        for lv in cfg.event_levels
    )
    return lines


def _stable_job(job: tuple[Model, int, Signal]) -> bool:
    model, level, x = job
    return not ev.diverges(model, level, x).diverged


def _headroom_job(job: tuple[Model, int, Signal, int]) -> float:
    model, level, x, steps = job
    return ev.headroom_dbfs(model, level, x, steps)


def _quality_job(job: tuple[Model, int, e.Scenario, float]) -> e.Quality:
    model, level, scen, dbfs = job
    return ev.quality(model, level, scen, dbfs)


def keep_section(cfg: Config, verdicts: Verdicts) -> list[str]:
    """Gate 3: full-scale stability, headroom and level independence."""
    models = [REFINED, cfg.candidate]
    full = list(e.full_scale_signals(cfg.stability_s).values())
    jobs = [(m, lv, x) for m in models for lv in cfg.levels for x in full]
    stable = e.parallel_map(_stable_job, jobs, cfg.workers)
    n = len(cfg.levels) * len(full)
    stable_all = {m.name: all(stable[k * n : (k + 1) * n]) for k, m in enumerate(models)}
    stress = list(e.stability_signals(cfg.stability_s).values())
    hjobs = [(m, lv, x, cfg.bisect_steps) for m in models for lv in cfg.levels for x in stress]
    heads = e.parallel_map(_headroom_job, hjobs, cfg.workers)
    s = len(stress)
    worst = {(j[0].name, j[1]): min(heads[k : k + s]) for k, j in list(enumerate(hjobs))[::s]}
    scen = e.scenarios(cfg.quality_s)[0]
    qjobs = [(m, lv, scen, db) for m in models for lv in cfg.sweep_levels for db in cfg.sweep_dbfs]
    gains = [q.snr_gain_db for q in e.parallel_map(_quality_job, qjobs, cfg.workers)]
    t = len(cfg.sweep_dbfs)
    spread = {
        (j[0].name, j[1]): max(gains[k : k + t]) - min(gains[k : k + t])
        for k, j in list(enumerate(qjobs))[::t]
    }
    cand = cfg.candidate.name
    verdicts.items["3a. full scale stable, all levels"] = stable_all[cand]
    verdicts.items[f"3b. headroom >= +{HEADROOM_DBFS} dBFS"] = all(
        worst[cand, lv] >= HEADROOM_DBFS for lv in cfg.levels
    )
    verdicts.items["3c. level independence"] = all(
        spread[cand, lv] <= LEVEL_SPREAD_DB for lv in cfg.sweep_levels
    )
    lines = [
        "## 3. Must-keeps (gate 3)",
        "",
        (
            f"Full scale: D5.2's four stress signals at a peak of 1.0, levels "
            f"{cfg.levels[0]}..{cfg.levels[-1]}: "
            + "; ".join(
                f"`{m.name}` {'stable' if stable_all[m.name] else 'DIVERGES'}" for m in models
            )
            + "."
        ),
        "",
        "Worst-signal headroom (dBFS RMS), D5.2's bisection:",
        "",
    ]
    lines += e.table(
        ["model", *(f"L{lv}" for lv in cfg.levels)],
        ([m.name, *(e.fmt_headroom(worst[m.name, lv]) for lv in cfg.levels)] for m in models),
    )
    lines += [
        (
            f"Level independence: spread (max - min, dB) of the SNR gain on '{scen.name}' over "
            f"{', '.join(f'{db:g}' for db in cfg.sweep_dbfs)} dBFS."
        ),
        "",
    ]
    lines += e.table(
        ["model", *(f"L{lv}" for lv in cfg.sweep_levels)],
        ([m.name, *(f"{spread[m.name, lv]:.2f}" for lv in cfg.sweep_levels)] for m in models),
    )
    return lines


def gate_section(cfg: Config, verdicts: Verdicts) -> list[str]:
    """Gate 4: the D11.1 quality gate on the held-out grid, against ``nlms-refined``'s."""
    scen = e.scenarios(cfg.quality_s)
    models = [STAGE_A, REFINED, cfg.candidate]
    jobs = [
        (m, lv, sc, db)
        for m in models
        for sc in scen
        for lv in cfg.gate_levels
        for db in cfg.gate_dbfs
    ]
    q = {
        (j[0].name, j[1], j[2].name, j[3]): r
        for j, r in zip(jobs, e.parallel_map(_quality_job, jobs, cfg.workers), strict=True)
    }
    base, cand = STAGE_A.name, cfg.candidate.name
    count = {REFINED.name: 0, cand: 0}
    regions = {r: {REFINED.name: 0, cand: 0} for r in ev.REGIONS}
    new_fails: list[str] = []
    changed: list[list[str]] = []
    for sc in scen:
        for lv in cfg.gate_levels:
            for db in cfg.gate_dbfs:
                b = q[base, lv, sc.name, db]
                qr, qc = q[REFINED.name, lv, sc.name, db], q[cand, lv, sc.name, db]
                was = ev.verdict(sc.name, lv, qr, b)
                now = ev.verdict(sc.name, lv, qc, b)
                for name, v in ((REFINED.name, was), (cand, now)):
                    count[name] += v == "FAIL"
                    regions[ev.region(sc.name, db)][name] += v == "FAIL"
                if now == "FAIL" and was != "FAIL":
                    new_fails.append(f"{sc.name} L{lv} {db:g} dBFS")
                if was != now or abs(qc.snr_gain_db - qr.snr_gain_db) >= 0.5:  # noqa: PLR2004 - listing threshold
                    changed.append(
                        [
                            sc.name,
                            str(lv),
                            f"{db:g}",
                            f"{qr.snr_gain_db - b.snr_gain_db:+.1f} {was}",
                            f"{qc.snr_gain_db - b.snr_gain_db:+.1f} {now}",
                        ]
                    )
    verdicts.items[f"4. D11.1 gate: <= {REFINED_FAILS} FAIL, no new FAIL"] = (
        count[cand] <= REFINED_FAILS and not new_fails
    )
    cells = len(scen) * len(cfg.gate_levels) * len(cfg.gate_dbfs)
    lines = [
        "## 4. D11.1 quality gate on the held-out grid (gate 4)",
        "",
        (
            f"D11.1's rule against `{base}` on D5.2's six scenarios, levels "
            f"{', '.join(map(str, cfg.gate_levels))}, inputs "
            f"{', '.join(f'{db:g}' for db in cfg.gate_dbfs)} dBFS ({cells} cells)."
        ),
        "",
    ]
    lines += e.table(
        ["region", f"`{REFINED.name}`", f"`{cand}`"],
        [[r, str(c[REFINED.name]), str(c[cand])] for r, c in regions.items()]
        + [["total", str(count[REFINED.name]), str(count[cand])]],
    )
    lines += [
        "New FAIL cells (FAIL for the candidate, not for `nlms-refined`): "
        + ("; ".join(new_fails) if new_fails else "none")
        + ".",
        "",
        (
            "Cells whose verdict changed or whose SNR gain moved by 0.5 dB or more. Cell: gain "
            "minus stage A's (dB) and the verdict."
        ),
        "",
    ]
    lines += e.table(["scenario", "level", "dBFS", f"`{REFINED.name}`", f"`{cand}`"], changed)
    return lines


def report(cfg: Config) -> str:
    """The whole generated report as Markdown."""
    verdicts = Verdicts()
    v = cfg.variant
    body = (
        cause_section(cfg)
        + event_section(cfg, verdicts)
        + keep_section(cfg, verdicts)
        + gate_section(cfg, verdicts)
    )
    lines = [
        "# D11.1c NLMS burst recovery: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.nlms_release_eval`; do "
            "not edit. Interpretation and the frozen gate: `d11.1c-nlms-burst-recovery.md`."
        ),
        "",
        (
            f"Candidate: `{v.name}`: `nlms-refined` with release_s = {v.release_s}, "
            f"ceiling = {v.ceiling}."
        ),
        "",
        "## Gate summary",
        "",
    ]
    lines += e.table(
        ["gate item", "outcome"],
        ([k, "pass" if ok else "FAIL"] for k, ok in verdicts.items.items()),
    )
    lines += [
        f"Overall: **{'pass' if all(verdicts.items.values()) else 'FAIL'}**.",
        "",
    ]
    return "\n".join(lines + body).rstrip() + "\n"


def render_wavs(out_dir: Path, cfg: Config) -> list[str]:
    """Write listening items (16-bit, 12 kHz) to ``out_dir``; returns the file names.

    The voice burst (both kinds) and the 20 dB noise drop at ``cfg.wav_levels``: the input
    as item 0, then stage A, ``nlms-refined`` and the candidate. Files of one item share a
    scale, so loudness differences are real.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    sources = held_out(cfg.event_s)
    models = [STAGE_A, REFINED, cfg.candidate]
    names = []
    for event in (*BURSTS, f"drop {DROPS_DB[-1]:g}"):
        x, _ = event_pair(sources.classes[0], event, sources, cfg.event_s)
        for level in cfg.wav_levels:
            outs = {"input": x, **{m.name: m.run(x, level) for m in models}}
            scale = li.PEAK / max(float(np.max(np.abs(o))) for o in outs.values())
            for k, (label, o) in enumerate(outs.items()):
                name = f"{event.replace(' ', '')}-L{level:02d}-{k}-{label}.wav"
                li.write_wav(out_dir / name, o, scale)
                names.append(name)
    return names


def main(argv: Sequence[str] | None = None, *, base: Config) -> int:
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


FULL: Final = Config(nr.NLMS_REFINED_CEIL)
"""The D11.1c report: the variant chosen on the tuning set."""

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(base=FULL))
