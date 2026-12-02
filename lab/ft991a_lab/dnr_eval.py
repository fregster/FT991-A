"""Evaluate the leaky-LMS DNR variants: stability headroom and noise-reduction quality.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.dnr_eval --out <file>`` (the committed
output is ``lab/reports/d5.2-dnr-lms-results.md``; about 5 minutes on 8 idle cores). It
is a generated Markdown file of tables; the interpretation is in
``lab/reports/d5.2-dnr-lms-evaluation.md``.

Levels are input RMS in dBFS, where 0 dBFS RMS is a signal of RMS 1.0 in converter units
(a full-scale sine is -3 dBFS RMS). The level that reaches the DNR in the radio is not
known statically, and the LMS is not scale-invariant, so stability is reported as the
highest stable input level, and quality at a stated reference level.
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, metrics, signals
from ft991a_lab import dnr_lms as d

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = SAMPLE_RATE_HZ
REFERENCE_DBFS: Final = -30.0
"""Input RMS (noisy mix) for the quality tables."""
STABILITY_RANGE_DBFS: Final = (-60.0, 10.0)
SETTLE_S: Final = 4.0
"""Quality metrics skip the first 4 s: fast-start (up to 2 s) and fade-in (up to 1.7 s)."""


def at_dbfs(x: Signal, dbfs: float) -> Signal:
    """Scale ``x`` to an RMS of ``dbfs`` relative to 1.0."""
    return signals.normalise_rms(x, 10.0 ** (dbfs / 20.0))


# ---------------------------------------------------------------- signal sets
def stability_signals(duration_s: float) -> dict[str, Signal]:
    """Unit-RMS stress signals for the headroom search."""
    voice = signals.voice_like(duration_s, seed=21)
    noisy, _ = signals.mix_at_snr(voice, signals.white_noise(duration_s, seed=22), 5.0)
    return {
        "sine 1 kHz": signals.am_carrier(duration_s, 1000.0),
        "white noise": signals.white_noise(duration_s, seed=23),
        "voice + noise (5 dB)": signals.normalise_rms(noisy),
        "impulsive noise": signals.impulsive_noise(duration_s, seed=24),
    }


def full_scale_signals(duration_s: float) -> dict[str, Signal]:
    """Signals at the converter's full scale: peak 1.0 (the most the DNR input can hold)."""
    out = {}
    for name, x in stability_signals(duration_s).items():
        out[name] = x / float(np.max(np.abs(x)))
    return out


@dataclass(frozen=True)
class Scenario:
    """A clean signal plus noise at an SNR; the mix is scaled to :data:`REFERENCE_DBFS`."""

    name: str
    clean: Signal
    noise: Signal
    snr_db: float
    stationary: bool = False
    """Only for a stationary clean signal does a convergence time mean anything."""

    def mix(self, dbfs: float = REFERENCE_DBFS) -> tuple[Signal, Signal, Signal]:
        """Return ``(clean, noise, noisy)`` with the noisy mix at ``dbfs`` RMS."""
        noisy, noise = signals.mix_at_snr(self.clean, self.noise, self.snr_db)
        scale = 10.0 ** (dbfs / 20.0) / signals.rms(noisy)
        return self.clean * scale, noise * scale, noisy * scale


def scenarios(duration_s: float) -> list[Scenario]:
    """The quality scenarios (all seeded and synthetic)."""
    voice = signals.voice_like(duration_s, seed=31)
    white = signals.white_noise(duration_s, seed=32)
    return [
        Scenario("voice + white 5 dB", voice, white, 5.0),
        Scenario("voice + pink 5 dB", voice, signals.pink_noise(duration_s, seed=33), 5.0),
        Scenario(
            "fading voice + white 5 dB",
            voice * signals.fading_envelope(duration_s, seed=34),
            white,
            5.0,
        ),
        Scenario(
            "voice + impulsive 5 dB", voice, signals.impulsive_noise(duration_s, seed=35), 5.0
        ),
        Scenario("CW 700 Hz + white 0 dB", signals.cw(duration_s), white, 0.0),
        Scenario(
            "carrier 1 kHz + white 0 dB",
            signals.am_carrier(duration_s),
            white,
            0.0,
            stationary=True,
        ),
    ]


# ---------------------------------------------------------------- jobs
@dataclass(frozen=True)
class Config:
    """What to evaluate. :data:`FULL` is the report; tests use small configs."""

    variants: tuple[d.Variant, ...] = d.VARIANTS
    levels: tuple[int, ...] = tuple(range(1, 16))
    stability_s: float = 4.0
    quality_s: float = 10.0
    bisect_steps: int = 7
    sweep_levels: tuple[int, ...] = (1, 5, 10, 15)
    sweep_dbfs: tuple[float, ...] = (-45.0, -40.0, -35.0, -30.0, -25.0, -20.0)
    workers: int = field(default_factory=lambda: os.cpu_count() or 1)


FULL: Final = Config()


def diverges(variant: d.Variant, level: int, x: Signal) -> metrics.Stability:
    """Run ``x`` through a fresh DNR and apply :func:`metrics.stability_check`."""
    out = d.LmsDnr(variant).process(x, level).astype(np.float64)
    return metrics.stability_check(x[: len(out)], out, d.clip_level(variant))


def headroom_dbfs(variant: d.Variant, level: int, x: Signal, steps: int) -> float:
    """Highest stable RMS level of unit-RMS ``x`` by bisection in ``STABILITY_RANGE_DBFS``.

    Returns the low end if even that diverges, the high end if nothing does.
    """
    lo, hi = STABILITY_RANGE_DBFS
    if diverges(variant, level, at_dbfs(x, lo)).diverged:
        return lo
    if not diverges(variant, level, at_dbfs(x, hi)).diverged:
        return hi
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        if diverges(variant, level, at_dbfs(x, mid)).diverged:
            hi = mid
        else:
            lo = mid
    return lo


@dataclass(frozen=True)
class Quality:
    """Quality metrics for one variant, level and scenario."""

    snr_gain_db: float
    seg_snr_db: float
    lsd_db: float
    kurtosis_ratio: float
    convergence_s: float


def score(
    scenario: Scenario,
    dbfs: float,
    run: Callable[[Signal], Signal],
    max_delay: int = 256,
) -> Quality:
    """Score any processor ``run`` (a fresh instance per call) on ``scenario`` at ``dbfs``.

    Metrics are taken after :data:`SETTLE_S`; convergence time from switch-on. ``max_delay``
    bounds the alignment search (the LMS delays by 35 samples, the Wiener NR by 496).
    """
    clean, noise, noisy = scenario.mix(dbfs)
    out = run(noisy)
    n = len(out)
    tail = slice(round(SETTLE_S * FS), n)
    ref, inp, proc = clean[:n][tail], noisy[:n][tail], out[tail]
    alignment = metrics.align(ref, proc, max_delay)
    noise_out = run(noise)[tail]
    residual = metrics.apply_alignment(clean[:n], out, alignment)
    return Quality(
        snr_gain_db=metrics.snr_db(ref, proc, alignment)
        - metrics.snr_db(ref, inp, metrics.Alignment(0, 1.0)),
        seg_snr_db=metrics.segmental_snr_db(ref, proc, alignment),
        lsd_db=metrics.log_spectral_distance_db(ref, proc, alignment),
        kurtosis_ratio=metrics.kurtosis_ratio(noise[:n][tail], noise_out),
        convergence_s=metrics.convergence_time_s(residual) if scenario.stationary else np.nan,
    )


def quality(variant: d.Variant, level: int, scenario: Scenario, dbfs: float) -> Quality:
    """:func:`score` for one LMS DNR variant and level."""

    def run(x: Signal) -> Signal:
        return d.LmsDnr(variant).process(x, level).astype(np.float64)

    return score(scenario, dbfs, run)


def _headroom_job(job: tuple[d.Variant, int, str, Signal, int]) -> float:
    variant, level, _, x, steps = job
    return headroom_dbfs(variant, level, x, steps)


def _full_scale_job(job: tuple[d.Variant, int, str, Signal]) -> metrics.Stability:
    variant, level, _, x = job
    return diverges(variant, level, x)


def _quality_job(job: tuple[d.Variant, int, Scenario, float]) -> Quality:
    variant, level, scenario, dbfs = job
    return quality(variant, level, scenario, dbfs)


def parallel_map[T, R](fn: Callable[[T], R], jobs: Sequence[T], workers: int) -> list[R]:
    """``[fn(job) for job in jobs]``, in worker processes when ``workers > 1``."""
    if workers <= 1:
        return [fn(job) for job in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, jobs, chunksize=1))


# ---------------------------------------------------------------- report
def table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    """A Markdown table followed by a blank line."""
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return [*lines, ""]


def fmt_seconds(value: float) -> str:
    """Seconds with one decimal, or "-" for not applicable (NaN)."""
    return "-" if np.isnan(value) else f"{value:.1f}"


def fmt_headroom(value: float) -> str:
    """Format a headroom, marking values pinned at either end of the search range."""
    lo, hi = STABILITY_RANGE_DBFS
    if value <= lo:
        return f"< {lo:.0f}"
    if value >= hi:
        return f"> {hi:.0f}"
    return f"{value:.1f}"


def stability_section(cfg: Config) -> list[str]:
    """Headroom and full-scale tables."""
    stress = stability_signals(cfg.stability_s)
    jobs = [
        (v, level, name, x, cfg.bisect_steps)
        for v in cfg.variants
        for level in cfg.levels
        for name, x in stress.items()
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in jobs),
            parallel_map(_headroom_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lo, hi = STABILITY_RANGE_DBFS
    lines = [
        "## Stability headroom",
        "",
        (
            "Highest input RMS (dBFS) at which the model does not diverge (bisection, "
            f"{cfg.bisect_steps} steps over {lo:.0f}..{hi:.0f} dBFS, "
            f"{cfg.stability_s:.0f} s from switch-on). The worst signal is shown per cell; "
            "the per-signal values follow."
        ),
        "",
    ]
    header = ["level", *(v.name for v in cfg.variants)]
    rows = []
    for level in cfg.levels:
        row = [str(level)]
        for v in cfg.variants:
            worst = min(found[v.name, level, name] for name in stress)
            row.append(fmt_headroom(worst))
        rows.append(row)
    lines += table(header, rows)
    for name in stress:
        lines += [f"### {name}", ""]
        lines += table(
            header,
            (
                [str(level), *(fmt_headroom(found[v.name, level, name]) for v in cfg.variants)]
                for level in cfg.levels
            ),
        )

    fs_signals = full_scale_signals(cfg.stability_s)
    fs_jobs = [
        (v, level, name, x)
        for v in cfg.variants
        for level in cfg.levels
        for name, x in fs_signals.items()
    ]
    fs_found = dict(
        zip(
            ((j[0].name, j[1], j[2]) for j in fs_jobs),
            parallel_map(_full_scale_job, fs_jobs, cfg.workers),
            strict=True,
        )
    )
    lines += [
        "## Full-scale input",
        "",
        (
            "Each stress signal scaled to a peak of 1.0 (converter full scale). Cell: the "
            "signals on which the model diverged (S = sine, W = white noise, V = voice + "
            "noise, I = impulsive noise); - = stable on all."
        ),
        "",
    ]
    lines += table(
        header,
        (
            [
                str(level),
                *(
                    "".join(n[0].upper() for n in fs_signals if fs_found[v.name, level, n].diverged)
                    or "-"
                    for v in cfg.variants
                ),
            ]
            for level in cfg.levels
        ),
    )
    return lines


def quality_section(cfg: Config) -> list[str]:
    """Quality tables per scenario at the reference level, and a level sweep."""
    scen = scenarios(cfg.quality_s)
    jobs = [
        (v, level, s, REFERENCE_DBFS) for s in scen for v in cfg.variants for level in cfg.levels
    ]
    found = dict(
        zip(
            ((j[0].name, j[1], j[2].name) for j in jobs),
            parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    lines = [
        "## Quality at the reference level",
        "",
        (
            f"Noisy input at {REFERENCE_DBFS:.0f} dBFS RMS, {cfg.quality_s:.0f} s; metrics "
            f"after {SETTLE_S:.0f} s. Cell: SNR gain dB / segmental SNR dB / log-spectral "
            "distance dB / kurtosis ratio (noise only) / convergence s (stationary signals "
            "only)."
        ),
        "",
    ]
    header = ["level", *(v.name for v in cfg.variants)]
    for s in scen:
        lines += [f"### {s.name}", ""]
        rows = []
        for level in cfg.levels:
            row = [str(level)]
            for v in cfg.variants:
                q = found[v.name, level, s.name]
                row.append(
                    f"{q.snr_gain_db:+.1f} / {q.seg_snr_db:.1f} / {q.lsd_db:.1f} / "
                    f"{q.kurtosis_ratio:.2f} / {fmt_seconds(q.convergence_s)}"
                )
            rows.append(row)
        lines += table(header, rows)

    sweep = scen[0]
    sjobs = [
        (v, level, sweep, db)
        for v in cfg.variants
        for level in cfg.sweep_levels
        for db in cfg.sweep_dbfs
    ]
    sfound = dict(
        zip(
            ((j[0].name, j[1], j[3]) for j in sjobs),
            parallel_map(_quality_job, sjobs, cfg.workers),
            strict=True,
        )
    )
    lines += [
        "## Level sensitivity",
        "",
        (
            f"SNR gain (dB) for '{sweep.name}' against input RMS. The LMS is not "
            "scale-invariant, so the same setting behaves differently at different input levels."
        ),
        "",
    ]
    lines += table(
        ["variant", "level", *(f"{db:.0f} dBFS" for db in cfg.sweep_dbfs)],
        (
            [
                v.name,
                str(level),
                *(f"{sfound[v.name, level, db].snr_gain_db:+.1f}" for db in cfg.sweep_dbfs),
            ]
            for v in cfg.variants
            for level in cfg.sweep_levels
        ),
    )
    return lines


def report(cfg: Config) -> str:
    """The whole generated report as Markdown."""
    lines = [
        "# D5.2 leaky-LMS DNR: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.dnr_eval`; do not edit. "
            "Interpretation: `d5.2-dnr-lms-evaluation.md`."
        ),
        "",
        "Variants: " + ", ".join(f"`{v.name}`" for v in cfg.variants) + ".",
        "",
    ]
    lines += stability_section(cfg)
    lines += quality_section(cfg)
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
