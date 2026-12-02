"""Generate the D5.4 results: C kernel layouts and cost, C-vs-model agreement, 256 vs 512.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.wnr_report --out <file>`` (the committed
output is ``lab/reports/d5.4-wiener-c-results.md``). It needs a C compiler
(:mod:`ft991a_lab.wnr_c`).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import dnr_eval as ev
from ft991a_lab import signals, wnr_c, wnr_cost
from ft991a_lab import wiener as w
from ft991a_lab import wiener_eval as we

if TYPE_CHECKING:
    from collections.abc import Sequence

CONFIGS: Final = ((512, 1), (512, 2), (512, 3), (512, 5), (256, 3), (256, 5))
"""(frame, steps per block) pairs the kernel supports and the C gates build."""
TOLERANCE_PEAK: Final = 1e-4
"""Agreement gate: max |C - model| at most this fraction of the model output's peak.

Typical agreement is about 1e-7 (float32 rounding of a different FFT). The margin is for
clicks: at an impulse's SNR (about 1e4) ``exp(-snr * ratio)`` in the noise tracker turns
a one-ulp difference in ``snr`` into about 1e-3 in the presence probability, and the
tracker carries that for about a second (``d5.4-wiener-c-kernel.md``).
"""
TOLERANCE_RMS_DB: Final = -90.0
"""Agreement gate: RMS of (C - model) at least 90 dB below the model output's RMS."""


@dataclass(frozen=True)
class Config:
    """What to run. Tests use a small config."""

    configs: tuple[tuple[int, int], ...] = CONFIGS
    agree_levels: tuple[int, ...] = (1, 8, 15)
    agree_s: float = 10.0
    quality_levels: tuple[int, ...] = tuple(range(1, 16))
    quality_s: float = 10.0
    workers: int = field(default_factory=lambda: ev.FULL.workers)


FULL: Final = Config()


@dataclass(frozen=True)
class Agreement:
    """How closely the C kernel follows the model on one signal."""

    peak_ratio: float
    """max |C - model| / max |model|."""
    rms_db: float
    """RMS(C - model) / RMS(model), in dB."""
    same_latency: bool

    @property
    def passes(self) -> bool:
        """Within both stated tolerances."""
        return (
            self.peak_ratio <= TOLERANCE_PEAK
            and self.rms_db <= TOLERANCE_RMS_DB
            and self.same_latency
        )


def agreement_signals(duration_s: float) -> dict[str, ev.Signal]:
    """The six quality scenarios at the reference level, plus two full-scale stress signals."""
    found = {s.name: s.mix(ev.REFERENCE_DBFS)[2] for s in ev.scenarios(duration_s)}
    for name, raw in (
        ("white noise, full scale", signals.white_noise(duration_s, seed=81)),
        ("impulsive noise, full scale", signals.impulsive_noise(duration_s, seed=82)),
    ):
        found[name] = raw / np.max(np.abs(raw))
    return found


def agree(frame: int, steps: int, level: int, x: ev.Signal) -> Agreement:
    """Run the C kernel and the model on ``x`` and compare them sample by sample."""
    lay = w.layout(frame, steps)
    kernel = wnr_c.CKernel(frame, steps)
    model = w.WienerNr(lay).process(x, level).astype(np.float64)
    c = kernel.process(x, level).astype(np.float64)
    diff = c - model
    rms = float(np.sqrt(np.mean(diff * diff)) / np.sqrt(np.mean(model * model)))
    return Agreement(
        peak_ratio=float(np.max(np.abs(diff)) / np.max(np.abs(model))),
        rms_db=20.0 * float(np.log10(max(rms, 1e-30))),
        same_latency=kernel.info("wnr_latency") == lay.latency,
    )


def _agree_job(job: tuple[int, int, int, str, float]) -> Agreement:
    frame, steps, level, name, duration = job
    return agree(frame, steps, level, agreement_signals(duration)[name])


def _quality_job(job: tuple[int, int, ev.Scenario]) -> ev.Quality:
    frame, level, scenario = job
    return ev.score(scenario, ev.REFERENCE_DBFS, we.run_wiener(level, frame), we.MAX_DELAY)


def layout_section(cfg: Config) -> list[str]:
    """Latency, cycle and memory estimate for every configuration."""
    rows = []
    for frame, steps in cfg.configs:
        e = wnr_cost.estimate(w.layout(frame, steps))
        lay = e.layout
        rows.append(
            [
                str(frame),
                str(steps),
                f"{lay.latency} ({1000 * lay.latency / ev.FS:.1f} ms)",
                f"{e.worst_block:,} ({100 * e.worst_fraction:.2f} %)",
                f"{e.mean_block:,.0f}",
                f"{e.frame_cycles:,}",
                f"{e.state_bytes:,}",
                f"{e.table_bytes:,}",
            ]
        )
    steps_rows = [
        [name, *(f"{wnr_cost.step_cycles(f)[i]:,}" for f in (512, 256))]
        for i, name in enumerate(wnr_cost.STEP_NAMES)
    ]
    return [
        "## Configurations",
        "",
        (
            "Estimated C674x cycles (pessimistic; assumptions in `wnr_cost.py`). Budget "
            f"{wnr_cost.BLOCK_BUDGET:,} cycles per 4 ms block, about "
            f"{wnr_cost.SSB_USED:,} used in SSB. State is `sizeof(wnr_state)`; tables are "
            "read-only."
        ),
        "",
        *ev.table(
            [
                "frame",
                "steps/block",
                "latency samples",
                "worst block cycles",
                "mean block",
                "per frame",
                "state bytes",
                "table bytes",
            ],
            rows,
        ),
        "Cycles per work step:",
        "",
        *ev.table(["step", "frame 512", "frame 256"], steps_rows),
    ]


def agreement_section(cfg: Config) -> list[str]:
    """Worst C-vs-model agreement per configuration over every signal and level."""
    names = list(agreement_signals(0.1))
    jobs = [
        (f, s, level, n, cfg.agree_s)
        for f, s in cfg.configs
        for level in cfg.agree_levels
        for n in names
    ]
    found = ev.parallel_map(_agree_job, jobs, cfg.workers)
    rows = []
    for f, s in cfg.configs:
        mine = [a for j, a in zip(jobs, found, strict=True) if j[:2] == (f, s)]
        rows.append(
            [
                str(f),
                str(s),
                f"{max(a.peak_ratio for a in mine):.1e}",
                f"{max(a.rms_db for a in mine):.0f}",
                "yes" if all(a.same_latency for a in mine) else "NO",
                "pass" if all(a.passes for a in mine) else "FAIL",
            ]
        )
    return [
        "## C kernel against the model",
        "",
        (
            f"Each configuration on {len(names)} signals at levels "
            f"{', '.join(map(str, cfg.agree_levels))}, sample by sample. Worst case shown. "
            f"Tolerances: max |C - model| <= {TOLERANCE_PEAK:.0e} of the model's peak and "
            f"RMS error <= {TOLERANCE_RMS_DB:.0f} dB."
        ),
        "",
        *ev.table(
            ["frame", "steps/block", "max error / peak", "RMS error dB", "latency", "gate"],
            rows,
        ),
    ]


def quality_section(cfg: Config) -> list[str]:
    """512- against 256-point frames on the D5.2/D5.3 scenarios."""
    scen = ev.scenarios(cfg.quality_s)
    frames = (512, 256)
    jobs = [(f, k, s) for s in scen for f in frames for k in cfg.quality_levels]
    found = dict(
        zip(
            ((j[0], j[1], j[2].name) for j in jobs),
            ev.parallel_map(_quality_job, jobs, cfg.workers),
            strict=True,
        )
    )
    best_rows = []
    for s in scen:
        row = [s.name]
        for f in frames:
            results = [found[f, k, s.name] for k in cfg.quality_levels]
            best = we.best_level(cfg.quality_levels, results)
            q = found[f, best, s.name]
            row.append(
                f"{best}: {q.snr_gain_db:+.1f} / {q.seg_snr_db:.1f} / {q.lsd_db:.1f} / "
                f"{q.kurtosis_ratio:.2f}"
            )
        best_rows.append(row)
    level_rows = [
        [s.name, str(k), *(f"{found[f, k, s.name].snr_gain_db:+.1f}" for f in frames)]
        for s in scen
        for k in cfg.quality_levels
        if k in {1, 5, 10, 15}
    ]
    return [
        "## Frame 256 against 512 (quality)",
        "",
        (
            f"Model, input at {ev.REFERENCE_DBFS:.0f} dBFS RMS, best level per scenario. "
            "Cell: level: SNR gain dB / segmental SNR dB / LSD dB / kurtosis ratio."
        ),
        "",
        *ev.table(["scenario", "frame 512", "frame 256"], best_rows),
        "SNR gain (dB) at selected levels:",
        "",
        *ev.table(["scenario", "level", "frame 512", "frame 256"], level_rows),
    ]


def report(cfg: Config) -> str:
    """The whole generated file."""
    lines = [
        "# D5.4 C Wiener NR kernel: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.wnr_report`; do not "
            "edit. Interpretation: `d5.4-wiener-c-kernel.md`."
        ),
        "",
        *layout_section(cfg),
        *agreement_section(cfg),
        *quality_section(cfg),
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
