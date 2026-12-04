"""Evaluate a weight clamp and a short pre-stage on the leaky-LMS DNR (WS5 D5.6).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.dnr_cp_eval --out <file>`` (the committed
output is ``lab/reports/d5.6-dnr-clamp-prestage-results.md``; about 90 minutes on 12
cores on a busy machine). It reuses D5.2's signals, scenarios, divergence test and scoring
(:mod:`ft991a_lab.dnr_eval`) unchanged and adds: a weight census, burst recovery, a
tuning (convergence) test and a tonal-interference scenario. ``--wav <dir>`` also renders
a listening set (never committed). The interpretation is in
``lab/reports/d5.6-dnr-clamp-prestage.md``.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, metrics, nlms, signals
from ft991a_lab import dnr_clamp as c
from ft991a_lab import dnr_eval as e
from ft991a_lab import dnr_lms as d
from ft991a_lab import dnr_prestage as p
from ft991a_lab import listening as li

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = SAMPLE_RATE_HZ
AnyVariant = d.Variant | c.ClampVariant | p.PrestageVariant | nlms.NlmsVariant


@dataclass(frozen=True)
class Model:
    """A DNR to evaluate."""

    variant: AnyVariant

    @property
    def name(self) -> str:
        """The variant's name."""
        return self.variant.name

    def make(self) -> d.LmsDnr | p.EntryPrestageDnr:
        """A fresh instance in its boot state (with a trace where the class has one)."""
        v = self.variant
        if isinstance(v, c.ClampVariant):
            return c.ClampedDnr(v, trace=True)
        if isinstance(v, p.PrestageVariant):
            return p.make(v)
        if isinstance(v, nlms.NlmsVariant):
            return nlms.NlmsDnr(v, trace=True)
        return d.LmsDnr(v, trace=True)

    def clip(self) -> float:
        """Output level at which the LMS prediction sits at its clip."""
        v = self.variant
        if isinstance(v, c.ClampVariant):
            return d.clip_level(v.tables())
        if isinstance(v, p.PrestageVariant):
            return d.clip_level(v.base)
        if isinstance(v, nlms.NlmsVariant):
            return float(d.CLIP)
        return d.clip_level(v)

    def run(self, x: Signal, level: int) -> Signal:
        """Process ``x`` at a fixed level with a fresh instance."""
        return self.make().process(x, level).astype(np.float64)


def clamped(base: d.Variant, clamp: float | None, *, per_block: bool = False) -> Model:
    """``base`` with a clamp, named after both."""
    tag = "none" if clamp is None else f"{clamp:g}{'/blk' if per_block else ''}"
    return Model(c.ClampVariant(f"{base.name} C={tag}", base, clamp, per_block=per_block))


AGGRESSIVE: Final = replace(d.FTDX10_TABLES_UNSCALED, name="ftdx10-unscaled x2 step")
"""Stress case: the unscaled FTDX10 tables with every step doubled (via ``step_scale``)."""


def aggressive(clamp: float | None, *, per_block: bool = False) -> Model:
    """:data:`AGGRESSIVE` with a clamp."""
    tag = "none" if clamp is None else f"{clamp:g}{'/blk' if per_block else ''}"
    return Model(
        c.ClampVariant(
            f"{AGGRESSIVE.name} C={tag}",
            d.FTDX10_TABLES_UNSCALED,
            clamp,
            step_scale=2.0,
            per_block=per_block,
        )
    )


def prestage(  # noqa: PLR0913, PLR0917 - the sweep's axes
    base: d.Variant,
    topology: p.Topology,
    taps: int,
    step: float,
    leak: float,
    placement: p.Placement = p.Placement.ENTRY,
) -> Model:
    """``base`` with a pre-stage, named after its parameters."""
    name = f"{base.name}+{topology.value} {taps}t s{step:g} A{leak:g}"
    if placement is p.Placement.INSIDE:
        name += " (inside)"
    return Model(
        p.PrestageVariant(name, base, p.PreStage(taps, 1, step, leak), topology, placement)
    )


STRESS_CLAMPS: Final = ((None, False), (1.0, False), (0.5, False), (0.5, True))
"""``(clamp, per_block)`` settings for the stress and burst tests."""


def clamp_set(
    bases: Sequence[d.Variant], settings: Sequence[tuple[float | None, bool]]
) -> tuple[Model, ...]:
    """Every base with every ``(clamp, per_block)`` setting."""
    return tuple(clamped(b, cl, per_block=blk) for b in bases for cl, blk in settings)


# ---------------------------------------------------------------- signals
def tuning_signal(duration_s: float, dbfs: float) -> tuple[Signal, float, float]:
    """White noise throughout; a carrier from 1/3 of the time at 1 kHz, at 2/3 at 1.4 kHz.

    The carrier has the noise's RMS (0 dB SNR); the whole is scaled to ``dbfs``. Returns
    ``(signal, onset_s, jump_s)``.
    """
    n = round(duration_s * FS)
    onset, jump = n // 3, 2 * n // 3
    t = np.arange(n) / FS
    tone = np.zeros(n)
    tone[onset:jump] = np.sqrt(2.0) * np.sin(2.0 * np.pi * 1000.0 * t[onset:jump])
    tone[jump:] = np.sqrt(2.0) * np.sin(2.0 * np.pi * 1400.0 * t[jump:])
    x = tone + signals.white_noise(duration_s, seed=41)
    return e.at_dbfs(x, dbfs), onset / FS, jump / FS


TUNE_BLOCK: Final = 120
"""Lock-in block for the tuning test: 10 ms, a whole number of cycles at 1 and 1.4 kHz."""


def tone_amplitude(x: Signal, freq_hz: float, block: int = TUNE_BLOCK) -> Signal:
    """Peak amplitude of the ``freq_hz`` component per ``block`` (a lock-in)."""
    count = len(x) // block
    t = np.arange(count * block) / FS
    z = x[: count * block] * np.exp(-2j * np.pi * freq_hz * t)
    amp: Signal = 2.0 * np.abs(z.reshape(count, block).mean(axis=1))
    return amp


def rise_time_s(amp: Signal, start: int, end: int, block: int = TUNE_BLOCK) -> float:
    """Time from block ``start`` until ``amp`` is at 90 % of its settled value for 2 blocks.

    The settled value is the median of the last third of ``amp[start:end]``. Two
    consecutive blocks are required so that one noise peak does not count.
    """
    seg = amp[start:end]
    settled = float(np.median(seg[-max(1, len(seg) // 3) :]))
    above = seg >= 0.9 * settled
    hit = np.nonzero(above[:-1] & above[1:])[0]
    return float(hit[0]) * block / FS if len(hit) else float(len(seg)) * block / FS


def tonal_interference(duration_s: float) -> e.Scenario:
    """Voice in white noise (5 dB) plus a steady 1.3 kHz carrier at the voice's RMS.

    The carrier counts as noise: a DNR that enhances it is scored down for it.
    """
    voice = signals.voice_like(duration_s, seed=31)
    _, white = signals.mix_at_snr(voice, signals.white_noise(duration_s, seed=32), 5.0)
    carrier = signals.tone(duration_s, 1300.0, amplitude=np.sqrt(2.0))
    noise = white + carrier
    return e.Scenario(
        "voice + white 5 dB + carrier 1.3 kHz",
        voice,
        noise,
        10.0 * np.log10(signals.rms(voice) ** 2 / signals.rms(noise) ** 2),
    )


def step_signal(duration_s: float) -> Signal:
    """Voice + noise (5 dB) that jumps by +30 dB at half time; unit RMS overall."""
    voice = signals.voice_like(duration_s, seed=51)
    noisy, _ = signals.mix_at_snr(voice, signals.white_noise(duration_s, seed=52), 5.0)
    gain = np.ones(len(noisy))
    gain[: len(noisy) // 2] = 10.0 ** (-30.0 / 20.0)
    return signals.normalise_rms(noisy * gain)


def overload_signal(duration_s: float) -> Signal:
    """A 1 kHz carrier driven 10 dB into a hard ±1 clip (converter overload), unit RMS."""
    return signals.normalise_rms(np.clip(3.16 * signals.tone(duration_s, 1000.0), -1.0, 1.0))


def stress_signals(duration_s: float) -> dict[str, Signal]:
    """D5.2's four stress signals plus a +30 dB level step and a clipped carrier."""
    out = e.stability_signals(duration_s)
    out["level step +30 dB"] = step_signal(duration_s)
    out["clipped carrier"] = overload_signal(duration_s)
    return out


BURST_S: Final = (3.0, 3.5)
"""Start and end (s) of the overload burst."""


def burst_signal(
    duration_s: float, kind: str, burst_s: tuple[float, float] = BURST_S
) -> tuple[Signal, Signal]:
    """Voice + white (5 dB) at -30 dBFS, with and without a 0.5 s burst at -3 dBFS RMS.

    ``kind`` is ``"impulsive"`` or ``"carrier"``. Returns ``(with_burst, without)``.
    """
    scen = e.scenarios(duration_s)[0]
    _, _, base = scen.mix(e.REFERENCE_DBFS)
    a, b = round(burst_s[0] * FS), round(burst_s[1] * FS)
    if kind == "impulsive":
        burst = signals.impulsive_noise(duration_s, seed=61)
    else:
        burst = signals.am_carrier(duration_s, 1200.0)
    burst = e.at_dbfs(burst, -3.0)
    out = base.copy()
    out[a:b] += burst[a:b]
    return out, base


def leaky(base: d.Variant, leak_scale: float, step_scale: float, clamp: float | None) -> Model:
    """``base`` with a weaker leak, a scaled step and a clamp, named after all three."""
    tag = "none" if clamp is None else f"{clamp:g}"
    name = f"{base.name} leak/{leak_scale:g} step x{step_scale:g} C={tag}"
    return Model(c.ClampVariant(name, base, clamp, leak_scale=leak_scale, step_scale=step_scale))


# ---------------------------------------------------------------- config
PICK: Final = (24, 0.05, 0.999995)
"""Pre-stage ``(taps, step, leak)`` carried into the comparison: the idea source's stage-1
length, step value (here normalised) and leak."""
COMPARISON: Final = (
    Model(d.STOCK),
    Model(d.STAGE_A),
    Model(nlms.NLMS_FTDX10),
    clamped(d.STAGE_A, 1.0),
    prestage(d.STOCK, p.Topology.FEED, *PICK),
    prestage(d.STOCK, p.Topology.CASCADE, *PICK),
    prestage(d.STOCK, p.Topology.CASCADE, *PICK, p.Placement.INSIDE),
    prestage(d.STAGE_A, p.Topology.FEED, *PICK),
    prestage(d.STAGE_A, p.Topology.CASCADE, *PICK),
)
"""The models of the comparison and tuning sections."""
WAV_MODELS: Final = (
    Model(d.STOCK),
    Model(d.STAGE_A),
    clamped(d.STAGE_A, 1.0),
    prestage(d.STAGE_A, p.Topology.CASCADE, *PICK),
    prestage(d.STOCK, p.Topology.FEED, *PICK),
)
"""The models in the listening set."""


@dataclass(frozen=True)
class Config:
    """What to evaluate. :data:`FULL` is the report; tests use small configs."""

    census_models: tuple[Model, ...] = (
        Model(d.STOCK),
        Model(d.FTDX10_TABLES_UNSCALED),
        Model(d.STAGE_A),
        Model(nlms.NLMS_FTDX10),
    )
    census_levels: tuple[int, ...] = (1, 3, 5, 8, 10, 12, 15)
    census_dbfs: tuple[float, ...] = (-40.0, -30.0, -20.0, -10.0)
    census_s: float = 8.0
    stress_models: tuple[Model, ...] = (
        *clamp_set((d.STOCK, d.FTDX10_TABLES_UNSCALED, d.STAGE_A), STRESS_CLAMPS),
        *(aggressive(cl, per_block=blk) for cl, blk in STRESS_CLAMPS),
        *(
            prestage(base, topo, *PICK)
            for base in (d.STOCK, d.STAGE_A)
            for topo in (p.Topology.FEED, p.Topology.CASCADE)
        ),
    )
    stress_levels: tuple[int, ...] = (1, 4, 8, 12, 15)
    stability_s: float = 4.0
    bisect_steps: int = 7
    burst_models: tuple[Model, ...] = (
        *clamp_set((d.STOCK, d.STAGE_A), (*STRESS_CLAMPS, (0.25, False))),
        *(leaky(base, 4.0, 1.0, cl) for base in (d.STOCK, d.STAGE_A) for cl in (None, 1.0)),
    )
    burst_levels: tuple[int, ...] = (1, 8, 15)
    burst_s: float = 8.0
    cost_models: tuple[Model, ...] = clamp_set(
        (d.STOCK, d.STAGE_A),
        ((None, False), (1.0, False), (0.5, False), (0.25, False), (0.25, True)),
    )
    cost_dbfs: tuple[float, ...] = (-30.0, -20.0)
    quality_levels: tuple[int, ...] = (1, 5, 10, 15)
    quality_s: float = 10.0
    quality_scenarios: int = 7
    """How many of D5.2's six scenarios plus :func:`tonal_interference` to score."""
    picked_scenarios: tuple[int, ...] = (0, 1, 4)
    """D5.2 scenarios (voice + white, voice + pink, CW) for the leak and sweep sections."""
    leak_bases: tuple[d.Variant, ...] = (d.STOCK, d.STAGE_A)
    leak_settings: tuple[tuple[float, float, float | None], ...] = (
        (1.0, 1.0, None),
        (2.0, 1.0, None),
        (4.0, 1.0, None),
        (4.0, 1.0, 1.0),
        (10.0, 1.0, 1.0),
        (4.0, 0.25, 1.0),
    )
    """``(leak_scale, step_scale, clamp)``."""
    leak_stability_levels: tuple[int, ...] = (1, 8, 15)
    sweep_taps: tuple[int, ...] = (16, 24, 32)
    sweep_steps: tuple[float, ...] = (0.01, 0.05, 0.2)
    sweep_leaks: tuple[float, ...] = (0.9999, 0.999995)
    sweep_levels: tuple[int, ...] = (1, 5, 10)
    comparison: tuple[Model, ...] = COMPARISON
    wav_models: tuple[Model, ...] = WAV_MODELS
    wav_levels: tuple[int, ...] = (1, 10)
    wav_s: float = 9.0
    tuning_dbfs: tuple[float, ...] = (-30.0, -45.0)
    tuning_s: float = 9.0
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)


FULL: Final = Config()


# ---------------------------------------------------------------- jobs
@dataclass(frozen=True)
class Census:
    """Weights seen in one run."""

    diverged: bool
    max_abs: float
    """Largest ``|w[i]|`` at any block end."""
    p99: float
    """99th percentile over blocks of the per-block ``max |w[i]|``."""
    tap: int
    """Tap holding the largest ``|w[i]|`` at the end."""


def _census_job(job: tuple[Model, int, e.Scenario, float]) -> Census:
    model, level, scen, dbfs = job
    _, _, noisy = scen.mix(dbfs)
    m = model.make()
    if not isinstance(m, d.LmsDnr) or m.trace is None:
        raise AssertionError  # census models are stock-code models with a trace
    out = m.process(noisy, level).astype(np.float64)
    st = metrics.stability_check(noisy[: len(out)], out, model.clip())
    mx = np.asarray(m.trace.max_abs_weight)
    return Census(
        st.diverged,
        float(mx.max()),
        float(np.percentile(mx, 99.0)),
        int(np.argmax(np.abs(m.weights))),
    )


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


def _headroom_job(job: tuple[Model, int, Signal, int]) -> float:
    model, level, x, steps = job
    return headroom_dbfs(model, level, x, steps)


def _full_scale_job(job: tuple[Model, int, Signal]) -> float:
    model, level, x = job
    return diverges(model, level, x / float(np.max(np.abs(x)))).peak_gain_db


@dataclass(frozen=True)
class Burst:
    """Outcome of a burst run against the same run without the burst."""

    peak_gain_db: float
    recovery_s: float
    """From the burst's end until output block power stays within 3 dB of the no-burst run."""


def burst_outcome(model: Model, level: int, kind: str, duration_s: float) -> Burst:
    """Run ``model`` on :func:`burst_signal` with and without the burst."""
    x, ref = burst_signal(duration_s, kind)
    out, out_ref = model.run(x, level), model.run(ref, level)
    block = metrics.STABILITY_BLOCK
    count = len(out) // block
    pw = np.mean(np.square(out[: count * block].reshape(count, block)), axis=1)
    pr = np.mean(np.square(out_ref[: count * block].reshape(count, block)), axis=1)
    pin = np.mean(np.square(x[: count * block].reshape(count, block)), axis=1)
    peak = float(np.max(10.0 * np.log10((pw + 1e-20) / (pin + 1e-20))))
    end = -(-round(BURST_S[1] * FS) // block)  # first block wholly after the burst
    dev = np.abs(10.0 * np.log10((pw[end:] + 1e-20) / (pr[end:] + 1e-20)))
    bad = np.nonzero(dev > 3.0)[0]  # noqa: PLR2004 - the stated tolerance
    recovery = 0.0 if len(bad) == 0 else float(bad[-1] + 1) * block / FS
    return Burst(peak, recovery)


def _burst_job(job: tuple[Model, int, str, float]) -> Burst:
    return burst_outcome(*job)


def _quality_job(job: tuple[Model, int, e.Scenario, float]) -> e.Quality:
    model, level, scen, dbfs = job
    return e.score(scen, dbfs, lambda x: model.run(x, level))


@dataclass(frozen=True)
class Tuning:
    """Tone rise times (s) after the carrier appears and after it jumps."""

    onset_s: float
    jump_s: float
    delay: int
    """Output delay against clean voice found by :func:`metrics.align` (samples)."""


def tuning_outcome(model: Model, level: int, dbfs: float, duration_s: float) -> Tuning:
    """Rise times of the output carrier on :func:`tuning_signal`."""
    x, onset, jump = tuning_signal(duration_s, dbfs)
    out = model.run(x, level)
    a, b = round(onset * FS) // TUNE_BLOCK, round(jump * FS) // TUNE_BLOCK
    first = rise_time_s(tone_amplitude(out, 1000.0), a, b)
    amp2 = tone_amplitude(out, 1400.0)
    second = rise_time_s(amp2, b, len(amp2))
    return Tuning(first, second, latency(model, level, duration_s))


def latency(model: Model, level: int, duration_s: float) -> int:
    """Output delay (samples) against the clean voice of D5.2's first scenario at -30 dBFS."""
    clean, _, noisy = e.scenarios(duration_s)[0].mix(e.REFERENCE_DBFS)
    out = model.run(noisy, level)
    tail = slice(round(e.SETTLE_S * FS), len(out))
    return metrics.align(clean[: len(out)][tail], out[tail], 128).delay


def _tuning_job(job: tuple[Model, int, float, float]) -> Tuning:
    return tuning_outcome(*job)


# ---------------------------------------------------------------- sections
def census_section(cfg: Config) -> list[str]:
    """Natural weight maxima per model and level over every scenario and input level."""
    scen = e.scenarios(cfg.census_s)
    jobs = [
        (m, level, s, db)
        for m in cfg.census_models
        for level in cfg.census_levels
        for s in scen
        for db in cfg.census_dbfs
    ]
    res = e.parallel_map(_census_job, jobs, cfg.workers)
    found: dict[tuple[str, int, float], list[Census]] = {}
    for (m, level, _, db), r in zip(jobs, res, strict=True):
        found.setdefault((m.name, level, db), []).append(r)
    lines = [
        "## 1. Natural weight census",
        "",
        (
            f"Largest |w[i]| at any block end over D5.2's six quality scenarios "
            f"({cfg.census_s:.0f} s from switch-on), per input level. Runs that diverged are "
            "left out (they are not normal use); the number left out is shown as (n div). "
            "Cell: max |w| / 99th percentile of the per-block max."
        ),
        "",
    ]
    header = ["model", "level", *(f"{db:.0f} dBFS" for db in cfg.census_dbfs), "max tap"]
    rows = []
    for m in cfg.census_models:
        for level in cfg.census_levels:
            row = [m.name, str(level)]
            taps: list[int] = []
            for db in cfg.census_dbfs:
                runs = found[m.name, level, db]
                ok = [r for r in runs if not r.diverged]
                div = len(runs) - len(ok)
                if ok:
                    best = max(ok, key=lambda r: r.max_abs)
                    taps.append(best.tap)
                    cell = f"{best.max_abs:.3f} / {max(r.p99 for r in ok):.3f}"
                else:
                    cell = "all div"
                row.append(cell + (f" ({div} div)" if div else ""))
            row.append(",".join(str(t) for t in sorted(set(taps))) or "-")
            rows.append(row)
    return lines + e.table(header, rows)


def stress_section(cfg: Config) -> list[str]:
    """Headroom and full-scale peak gain with and without the clamp."""
    stress = stress_signals(cfg.stability_s)
    jobs = [
        (m, level, x, cfg.bisect_steps)
        for m in cfg.stress_models
        for level in cfg.stress_levels
        for x in stress.values()
    ]
    res = e.parallel_map(_headroom_job, jobs, cfg.workers)
    keys = [
        (m.name, level, n) for m in cfg.stress_models for level in cfg.stress_levels for n in stress
    ]
    found = dict(zip(keys, res, strict=True))
    fs_jobs = [
        (m, level, x)
        for m in cfg.stress_models
        for level in cfg.stress_levels
        for x in stress.values()
    ]
    fs_found = dict(zip(keys, e.parallel_map(_full_scale_job, fs_jobs, cfg.workers), strict=True))
    lo, hi = e.STABILITY_RANGE_DBFS
    lines = [
        "## 2. Stress: does the clamp prevent divergence?",
        "",
        (
            f"Headroom: highest input RMS (dBFS) without divergence (bisection, "
            f"{cfg.bisect_steps} steps over {lo:.0f}..{hi:.0f} dBFS, {cfg.stability_s:.0f} s). "
            "Cell: worst signal's headroom / worst signal name initial / largest peak block "
            "gain (dB) at peak full scale over all signals. Signals: S sine, W white, "
            "V voice + noise, I impulsive, L level step +30 dB, C clipped carrier."
        ),
        "",
    ]
    initials = {n: "SWVILC"[i] for i, n in enumerate(stress)}
    header = ["model", *(f"level {level}" for level in cfg.stress_levels)]
    rows = []
    for m in cfg.stress_models:
        row = [m.name]
        for level in cfg.stress_levels:
            heads = {n: found[m.name, level, n] for n in stress}
            worst = min(heads, key=heads.__getitem__)
            peak = max(fs_found[m.name, level, n] for n in stress)
            row.append(
                f"{e.fmt_headroom(found[m.name, level, worst])} {initials[worst]} / {peak:+.0f}"
            )
        rows.append(row)
    lines += e.table(header, rows)
    lines += ["### Per-signal headroom (dBFS) at level 1", ""]
    first = cfg.stress_levels[0]
    lines += e.table(
        ["model", *stress],
        (
            [m.name, *(e.fmt_headroom(found[m.name, first, n]) for n in stress)]
            for m in cfg.stress_models
        ),
    )
    return lines


def burst_section(cfg: Config) -> list[str]:
    """Peak gain during and recovery after a 0.5 s overload burst."""
    kinds = ("impulsive", "carrier")
    jobs = [
        (m, level, k, cfg.burst_s)
        for m in cfg.burst_models
        for level in cfg.burst_levels
        for k in kinds
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in jobs),
            e.parallel_map(_burst_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lines = [
        "## 3. Burst recovery",
        "",
        (
            "Voice + white noise (5 dB) at -30 dBFS with a 0.5 s burst at -3 dBFS RMS from "
            "3.0 s (impulsive noise, or a 1.2 kHz carrier). Cell: peak 40 ms block gain over "
            "input (dB) / recovery time (s) after the burst ends, until the output power "
            "stays within 3 dB of the same model's output without the burst."
        ),
        "",
    ]
    header = ["model", *(f"L{lv} {k}" for lv in cfg.burst_levels for k in kinds)]
    rows = [
        [
            m.name,
            *(
                f"{found[m.name, lv, k].peak_gain_db:+.0f} / {found[m.name, lv, k].recovery_s:.2f}"
                for lv in cfg.burst_levels
                for k in kinds
            ),
        ]
        for m in cfg.burst_models
    ]
    return lines + e.table(header, rows)


def _quality_table(
    cfg: Config, models: Sequence[Model], scen: Sequence[e.Scenario], dbfs: float
) -> dict[tuple[str, int, str], e.Quality]:
    jobs = [(m, level, s, dbfs) for m in models for level in cfg.quality_levels for s in scen]
    return dict(
        zip(
            ((j[0].name, j[1], j[2].name) for j in jobs),
            e.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )


def _q(q: e.Quality) -> str:
    return f"{q.snr_gain_db:+.1f} / {q.lsd_db:.1f} / {q.kurtosis_ratio:.2f}"


def cost_section(cfg: Config) -> list[str]:
    """Quality with the clamp at the reference level and 10 dB above."""
    scen = [*e.scenarios(cfg.quality_s), tonal_interference(cfg.quality_s)]
    scen = scen[: cfg.quality_scenarios]
    lines = [
        "## 4. Quality cost of the clamp",
        "",
        (
            f"Cell: SNR gain dB / log-spectral distance dB / kurtosis ratio, {cfg.quality_s:.0f}"
            f" s, scored after {e.SETTLE_S:.0f} s. Rows identical to C=none mean the clamp "
            "never engaged."
        ),
        "",
    ]
    for db in cfg.cost_dbfs:
        found = _quality_table(cfg, cfg.cost_models, scen, db)
        for s in scen:
            lines += [f"### {s.name}, {db:.0f} dBFS", ""]
            lines += e.table(
                ["model", *(f"level {lv}" for lv in cfg.quality_levels)],
                (
                    [m.name, *(_q(found[m.name, lv, s.name]) for lv in cfg.quality_levels)]
                    for m in cfg.cost_models
                ),
            )
    return lines


def leak_models(cfg: Config) -> list[Model]:
    """The weaker-leak models for :func:`leak_section`."""
    return [leaky(base, k, st, cl) for base in cfg.leak_bases for k, st, cl in cfg.leak_settings]


def leak_section(cfg: Config) -> list[str]:
    """A weaker leak, with and without the clamp: quality and headroom."""
    models = leak_models(cfg)
    scen = e.scenarios(cfg.quality_s)
    picked = [scen[i] for i in cfg.picked_scenarios]
    found = _quality_table(cfg, models, picked, e.REFERENCE_DBFS)
    stress = stress_signals(cfg.stability_s)
    jobs = [
        (m, level, x, cfg.bisect_steps)
        for m in models
        for level in cfg.leak_stability_levels
        for x in stress.values()
    ]
    res = e.parallel_map(_headroom_job, jobs, cfg.workers)
    keys = [
        (m.name, level, n) for m in models for level in cfg.leak_stability_levels for n in stress
    ]
    head = dict(zip(keys, res, strict=True))
    lines = [
        "## 5. Weaker leak",
        "",
        (
            "leak/k: A' = 1 - (1 - A)/k. Quality at -30 dBFS (SNR gain / LSD / kurtosis "
            "ratio), then the worst-signal headroom (dBFS) over the six stress signals."
        ),
        "",
    ]
    for s in picked:
        lines += [f"### {s.name}", ""]
        lines += e.table(
            ["model", *(f"level {lv}" for lv in cfg.quality_levels)],
            (
                [m.name, *(_q(found[m.name, lv, s.name]) for lv in cfg.quality_levels)]
                for m in models
            ),
        )
    lines += ["### Worst-signal headroom", ""]
    lines += e.table(
        ["model", *(f"level {lv}" for lv in cfg.leak_stability_levels)],
        (
            [
                m.name,
                *(
                    e.fmt_headroom(min(head[m.name, lv, n] for n in stress))
                    for lv in cfg.leak_stability_levels
                ),
            ]
            for m in models
        ),
    )
    return lines


def sweep_models(cfg: Config) -> list[Model]:
    """Every pre-stage in the sweep (ENTRY placement, stock long stage)."""
    return [
        prestage(d.STOCK, topo, taps, step, leak)
        for topo in p.Topology
        for taps in cfg.sweep_taps
        for step in cfg.sweep_steps
        for leak in cfg.sweep_leaks
    ]


def sweep_section(cfg: Config) -> list[str]:
    """Pre-stage parameter sweep on the stock long stage."""
    scen = e.scenarios(cfg.quality_s)
    picked = [scen[i] for i in cfg.picked_scenarios]
    models = [Model(d.STOCK), *sweep_models(cfg)]
    jobs = [
        (m, level, s, e.REFERENCE_DBFS)
        for m in models
        for level in cfg.sweep_levels
        for s in picked
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2].name) for j in jobs),
            e.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lines = [
        "## 6. Pre-stage sweep (stock long stage, entry placement)",
        "",
        (
            f"Mean over levels {', '.join(map(str, cfg.sweep_levels))} at -30 dBFS. Cell: "
            "SNR gain dB / kurtosis ratio."
        ),
        "",
    ]
    rows = []
    for m in models:
        row = [m.name]
        for s in picked:
            qs = [found[m.name, lv, s.name] for lv in cfg.sweep_levels]
            row.append(
                f"{np.mean([q.snr_gain_db for q in qs]):+.1f} / "
                f"{np.mean([q.kurtosis_ratio for q in qs]):.2f}"
            )
        rows.append(row)
    return lines + e.table(["model", *(s.name for s in picked)], rows)


def comparison_section(cfg: Config) -> list[str]:
    """Quality, convergence and latency of the chosen pre-stage against the alternatives."""
    models = cfg.comparison
    scen = [*e.scenarios(cfg.quality_s), tonal_interference(cfg.quality_s)]
    scen = scen[: cfg.quality_scenarios]
    found = _quality_table(cfg, models, scen, e.REFERENCE_DBFS)
    lines = [
        "## 7. Pre-stage against stock, stage A and the NLMS",
        "",
        "Cell: SNR gain dB / LSD dB / kurtosis ratio at -30 dBFS.",
        "",
    ]
    for s in scen:
        lines += [f"### {s.name}", ""]
        lines += e.table(
            ["model", *(f"level {lv}" for lv in cfg.quality_levels)],
            (
                [m.name, *(_q(found[m.name, lv, s.name]) for lv in cfg.quality_levels)]
                for m in models
            ),
        )
    jobs = [
        (m, lv, db, cfg.tuning_s)
        for m in models
        for lv in cfg.quality_levels
        for db in cfg.tuning_dbfs
    ]
    tun = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in jobs),
            e.parallel_map(_tuning_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lines += [
        "## 8. Tuning: convergence after a new carrier and a frequency jump",
        "",
        (
            f"White noise throughout; a carrier (0 dB SNR) appears at {cfg.tuning_s / 3:.0f} s "
            f"at 1 kHz and jumps to 1.4 kHz at {2 * cfg.tuning_s / 3:.0f} s. Cell: rise time "
            "(s, to 90 % of the settled output amplitude for two 10 ms blocks) after the onset / "
            "after the jump; output delay against clean voice (samples)."
        ),
        "",
    ]
    for db in cfg.tuning_dbfs:
        lines += [f"### {db:.0f} dBFS", ""]
        lines += e.table(
            ["model", *(f"level {lv}" for lv in cfg.quality_levels)],
            (
                [
                    m.name,
                    *(
                        f"{tun[m.name, lv, db].onset_s:.2f} / {tun[m.name, lv, db].jump_s:.2f}"
                        f"; {tun[m.name, lv, db].delay}"
                        for lv in cfg.quality_levels
                    ),
                ]
                for m in models
            ),
        )
    return lines


def report(cfg: Config) -> str:
    """The whole generated report as Markdown."""
    lines = [
        "# D5.6 DNR weight clamp and pre-stage: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.dnr_cp_eval`; do not "
            "edit. Interpretation: `d5.6-dnr-clamp-prestage.md`."
        ),
        "",
    ]
    lines += census_section(cfg)
    lines += stress_section(cfg)
    lines += burst_section(cfg)
    lines += cost_section(cfg)
    lines += leak_section(cfg)
    lines += sweep_section(cfg)
    lines += comparison_section(cfg)
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- listening
def render_wavs(out_dir: Path, cfg: Config) -> list[str]:
    """Write a listening set (16-bit, 12 kHz) to ``out_dir``; returns the file names.

    Tuning (``tune-*``), burst (``burst-*``) and voice (``voice-*``) items for
    ``cfg.wav_models`` at ``cfg.wav_levels``, with the input as item 0. Files of one item
    share a scale, so loudness differences are real.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_s = cfg.wav_s
    models = cfg.wav_models
    tune, _, _ = tuning_signal(duration_s, e.REFERENCE_DBFS)
    burst, _ = burst_signal(duration_s, "impulsive")
    _, _, voice = e.scenarios(duration_s)[0].mix(e.REFERENCE_DBFS)
    names = []
    for item, x in (("tune", tune), ("burst", burst), ("voice", voice)):
        for level in cfg.wav_levels:
            outs = {"input": x, **{m.name: m.run(x, level) for m in models}}
            scale = li.PEAK / max(float(np.max(np.abs(o))) for o in outs.values())
            for k, (label, o) in enumerate(outs.items()):
                name = f"{item}-L{level:02d}-{k}-{label.replace(' ', '_').replace('/', '_')}.wav"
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
