"""Generate the D5.4 results: modes, cost, memory, C-vs-model agreement, switching, 256 vs 512.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.wnr_report --out <file>`` (the committed
output is ``lab/reports/d5.4-wiener-c-results.md``). It needs a C compiler
(:mod:`ft991a_lab.wnr_c`).
"""

from __future__ import annotations

import argparse
import itertools
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, signals, wnr_c, wnr_cost
from ft991a_lab import dnr_eval as ev
from ft991a_lab import wiener as w
from ft991a_lab import wiener_eval as we

if TYPE_CHECKING:
    from collections.abc import Sequence

MODES: Final = tuple(range(len(w.MODES)))
"""The kernel's run-time modes (``WNR_MODE_*``), indices into :data:`wiener.MODES`."""
SWITCH_BLOCK: Final = 150
"""Mode changes in the switching section are requested before this block (1.8 s)."""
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

    modes: tuple[int, ...] = MODES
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


def agree(mode: int, level: int, x: ev.Signal) -> Agreement:
    """Run the C kernel and the model in ``mode`` on ``x`` and compare them sample by sample."""
    lay = w.MODES[mode]
    kernel = wnr_c.CKernel(mode)
    model = w.WienerNr(lay).process(x, level).astype(np.float64)
    c = kernel.process(x, level).astype(np.float64)
    diff = c - model
    rms = float(np.sqrt(np.mean(diff * diff)) / np.sqrt(np.mean(model * model)))
    return Agreement(
        peak_ratio=float(np.max(np.abs(diff)) / np.max(np.abs(model))),
        rms_db=20.0 * float(np.log10(max(rms, 1e-30))),
        same_latency=kernel.latency() == lay.latency,
    )


def _agree_job(job: tuple[int, int, str, float]) -> Agreement:
    mode, level, name, duration = job
    return agree(mode, level, agreement_signals(duration)[name])


def _quality_job(job: tuple[int, int, ev.Scenario]) -> ev.Quality:
    frame, level, scenario = job
    return ev.score(scenario, ev.REFERENCE_DBFS, we.run_wiener(level, frame), we.MAX_DELAY)


def layout_section(cfg: Config) -> list[str]:
    """Latency and cycle estimate for every mode."""
    rows = []
    for mode in cfg.modes:
        e = wnr_cost.estimate(w.MODES[mode])
        lay = e.layout
        rows.append(
            [
                w.MODE_NAMES[mode],
                str(lay.frame),
                f"{lay.latency} ({1000 * lay.latency / ev.FS:.1f} ms)",
                f"{e.worst_block:,} ({100 * e.worst_fraction:.2f} %)",
                f"{e.mean_block:,.0f}",
                f"{e.frame_cycles:,}",
            ]
        )
    steps_rows = [
        [name, *(f"{wnr_cost.step_cycles(f)[i]:,}" for f in (512, 256))]
        for i, name in enumerate(wnr_cost.STEP_NAMES)
    ]
    return [
        "## Modes",
        "",
        (
            "Estimated C674x cycles (pessimistic; assumptions in `wnr_cost.py`). Budget "
            f"{wnr_cost.BLOCK_BUDGET:,} cycles per 4 ms block, about "
            f"{wnr_cost.SSB_USED:,} used in SSB."
        ),
        "",
        *ev.table(
            [
                "mode",
                "frame",
                "latency samples",
                "worst block cycles",
                "mean block",
                "per frame",
            ],
            rows,
        ),
        "Cycles per work step:",
        "",
        *ev.table(["step", "frame 512", "frame 256"], steps_rows),
    ]


def memory_section() -> list[str]:
    """State, tables and estimated code of the all-modes build, and the #95 placement."""
    state = wnr_cost.state_bytes()
    buffers = wnr_cost.buffers_bytes()
    tables = wnr_cost.table_bytes()
    low, high = wnr_cost.code_bytes()
    rows = [
        [
            "`wnr_state` (core: history, work area and overlap, per-bin estimates)",
            f"{state:,}",
            f"B, budget {wnr_cost.STATE_BUDGET:,}",
        ],
        [
            "`wnr_buffers` (output ring)",
            f"{buffers:,}",
            f"A, budget {wnr_cost.BUFFERS_BUDGET:,}",
        ],
        ["tables (read-only, all modes)", f"{tables:,}", "A (loaded)"],
        ["code, estimated C674x", f"{low:,} to {high:,}", "A (loaded)"],
    ]
    region_rows = [[r.name, f"{r.size:,}"] for r in wnr_cost.REGIONS]
    return [
        "## Memory (all modes in one build)",
        "",
        *ev.table(["region", "bytes"], region_rows),
        *ev.table(["item", "bytes", "placed in (issue #95)"], rows),
        (
            "The state is two objects (issue #95), so that an integration can put the core "
            "in region B beside `dnf_state` and the output side in what region A has left "
            "after the loaded code and tables. State sizes are `sizeof` with GCC 16.2.0 "
            f"tic6x. Code estimate: ARM build {wnr_cost.HOST_CODE_BYTES:,} bytes x "
            f"{wnr_cost.C674X_CODE_FACTOR[0]} to {wnr_cost.C674X_CODE_FACTOR[1]}, plus "
            f"{wnr_cost.RTS_BYTES} for `expf` and division; the GCC tic6x build measures "
            "less (`lab/reports/d5.4-wiener-c-kernel.md`)."
        ),
        "",
    ]


def agreement_section(cfg: Config) -> list[str]:
    """Worst C-vs-model agreement per configuration over every signal and level."""
    names = list(agreement_signals(0.1))
    jobs = [
        (m, level, n, cfg.agree_s) for m in cfg.modes for level in cfg.agree_levels for n in names
    ]
    found = ev.parallel_map(_agree_job, jobs, cfg.workers)
    rows = []
    for m in cfg.modes:
        mine = [a for j, a in zip(jobs, found, strict=True) if j[0] == m]
        rows.append(
            [
                w.MODE_NAMES[m],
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
            f"Each mode on {len(names)} signals at levels "
            f"{', '.join(map(str, cfg.agree_levels))}, sample by sample. Worst case shown. "
            f"Tolerances: max |C - model| <= {TOLERANCE_PEAK:.0e} of the model's peak and "
            f"RMS error <= {TOLERANCE_RMS_DB:.0f} dB."
        ),
        "",
        *ev.table(
            ["mode", "max error / peak", "RMS error dB", "latency", "gate"],
            rows,
        ),
    ]


@dataclass(frozen=True)
class Switch:
    """One mid-stream mode change, measured on the C kernel."""

    largest_step: float
    """Largest sample-to-sample step from the block before the change to the end."""
    bound: float
    """Largest steady step of either mode on the same signal plus peak / (RAMP + 1)."""
    finite: bool
    gap_ms: float
    """Silence between the faded-out block and the start of the new mode's fade-in."""


def _max_step(y: w.F32) -> float:
    return float(np.max(np.abs(np.diff(y.astype(np.float64)))))


def measure_switch(old: int, new: int, x: ev.Signal, level: int = 10) -> Switch:
    """Change from ``old`` to ``new`` before :data:`SWITCH_BLOCK` and measure the result."""
    blocks = len(x) // BLOCK_SIZE
    k = wnr_c.CKernel(old)
    y = np.zeros(blocks * BLOCK_SIZE, dtype=np.float32)
    for b in range(blocks):
        if b == SWITCH_BLOCK:
            k.set_mode(new)
        _, y[b * BLOCK_SIZE : (b + 1) * BLOCK_SIZE] = k.process_block(
            x[b * BLOCK_SIZE : (b + 1) * BLOCK_SIZE], level
        )
    at = SWITCH_BLOCK * BLOCK_SIZE
    settled = at // 2  # past the old mode's start-up
    before = wnr_c.CKernel(old).process(x, level)[settled:at]
    after = wnr_c.CKernel(new).process(x[at:], level)
    steady = max(_max_step(before), _max_step(after))
    peak = float(max(np.max(np.abs(before)), np.max(np.abs(after))))
    return Switch(
        largest_step=_max_step(y[at - 1 :]),
        bound=steady + peak / (wnr_c.RAMP + 1),
        finite=bool(np.all(np.isfinite(y))),
        gap_ms=1000.0 * w.MODES[new].latency / ev.FS,
    )


def switching_section(cfg: Config) -> list[str]:
    """Every ordered pair of modes switched mid-stream on voice in noise."""
    scenario = ev.scenarios(cfg.agree_s)[0]
    x = scenario.mix(ev.REFERENCE_DBFS)[2]
    rows = []
    for old, new in itertools.permutations(cfg.modes, 2):
        m = measure_switch(old, new, x)
        rows.append(
            [
                f"{w.MODE_NAMES[old]} -> {w.MODE_NAMES[new]}",
                f"{m.largest_step:.4f}",
                f"{m.bound:.4f}",
                f"{m.gap_ms:.1f}",
                "pass" if m.finite and m.largest_step <= m.bound else "FAIL",
            ]
        )
    return [
        "## Mode switching",
        "",
        (
            f"C kernel, {scenario.name} at {ev.REFERENCE_DBFS:.0f} dBFS, level 10, change "
            f"requested before block {SWITCH_BLOCK}. The block it is applied in fades out "
            "linearly, the kernel restarts, and the new mode fades in over 48 samples once "
            "its latency has passed. Bound: the larger steady step of either mode on this "
            "signal plus peak / 49 (the most a linear 48-step fade can add)."
        ),
        "",
        *ev.table(["change", "largest step", "bound", "silent gap ms", "gate"], rows),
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
        *memory_section(),
        *agreement_section(cfg),
        *switching_section(cfg),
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
