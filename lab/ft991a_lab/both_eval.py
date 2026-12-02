"""Evaluate the BOTH topologies (D11.6) against their parents on WS5's D5.3 scenarios.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.both_eval --out <file> --workers 2``
(the committed output is ``lab/reports/d11.6-both-results.md``). Scenarios, metrics and
the reference level are those of :mod:`ft991a_lab.dnr_eval`; the alignment search covers
the longest BOTH latency (531 samples). The interpretation is
``lab/reports/d11.6-both.md``.

**The gate is fixed here, in code, before the full evaluation was run** (:func:`gate`).
For each design and each processor, the level with the highest SNR gain is taken per
scenario (the D5.3 convention). A design passes only if all five checks hold against its
own LMS parent ``P`` and the Wiener NR ``W`` of the same frame size:

- **G1 voice SNR** (keep W's strength): on voice + white, voice + pink and fading voice,
  SNR gain >= W - :data:`VOICE_SNR_MARGIN_DB`;
- **G2 voice residual tones** (keep W's strength): on the same three, kurtosis ratio
  <= :data:`KURTOSIS_FACTOR` x W's;
- **G3 carrier retention** (keep P's strength): on carrier 1 kHz + white, SNR gain
  >= P - :data:`CARRIER_MARGIN_DB`;
- **G4 impulsive noise** (the better parent's): voice + impulsive SNR gain
  >= max(W, P) - :data:`IMPULSE_MARGIN_DB`;
- **G5 CW**: CW 700 Hz + white SNR gain >= max(W, P) - :data:`CW_MARGIN_DB`.

G1 and G2 beat P (whose voice gain and residual tones are far worse); G3 beats W (which
removes a steady carrier with the noise). A design that passes is better than either parent
alone at what the other is good at, without losing what each is good at.
"""

from __future__ import annotations

import argparse
import hashlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import both as b
from ft991a_lab import dnr_eval as ev
from ft991a_lab import dnr_lms as d
from ft991a_lab import nlms
from ft991a_lab import wiener as w

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import numpy.typing as npt

    Signal = ev.Signal
    Found = dict[tuple[str, str, int, str], ev.Quality]
    """(parent, processor, level, scenario) -> quality."""

MAX_DELAY: Final = 600
VOICE: Final = ("voice + white 5 dB", "voice + pink 5 dB", "fading voice + white 5 dB")
IMPULSIVE: Final = "voice + impulsive 5 dB"
CW: Final = "CW 700 Hz + white 0 dB"
CARRIER: Final = "carrier 1 kHz + white 0 dB"
VOICE_SNR_MARGIN_DB: Final = 1.0
KURTOSIS_FACTOR: Final = 1.25
CARRIER_MARGIN_DB: Final = 3.0
IMPULSE_MARGIN_DB: Final = 0.5
CW_MARGIN_DB: Final = 1.0
LMS: Final = "lms"
PARENTS: Final[tuple[b.LmsParent, ...]] = (d.STAGE_A, nlms.NLMS_FTDX10)


def wiener_name(frame: int) -> str:
    """Processor name of the Wiener parent at ``frame``."""
    return f"wiener/{frame}"


@dataclass(frozen=True)
class Config:
    """What to compare. Tests use a small config."""

    parents: tuple[b.LmsParent, ...] = PARENTS
    frames: tuple[int, ...] = (512, 256)
    weights: tuple[float, ...] = (0.25, 0.5, 0.75)
    levels: tuple[int, ...] = (1, 3, 5, 8, 10, 12, 15)
    quality_s: float = 10.0
    workers: int = 2


FULL: Final = Config()


def designs(cfg: Config, parent: b.LmsParent) -> list[b.Design]:
    """Every BOTH design for ``parent``: each topology at each frame size and weight."""
    out = []
    for frame in cfg.frames:
        out.append(b.Design(b.Topology.LMS_WIENER, parent, frame))
        out.append(b.Design(b.Topology.WIENER_LMS, parent, frame))
        out += [b.Design(b.Topology.PARALLEL, parent, frame, a) for a in cfg.weights]
        out.append(b.Design(b.Topology.TONAL, parent, frame))
    return out


def processors(cfg: Config, parent: b.LmsParent) -> list[str]:
    """Names of the parents and designs, in report order."""
    return [
        *(wiener_name(f) for f in cfg.frames),
        LMS,
        *(x.name for x in designs(cfg, parent)),
    ]


def _key(x: Signal) -> str:
    return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()


class LmsCache:
    """One parent-LMS run per input signal, shared by every design that feeds it ``x``."""

    def __init__(self, parent: b.LmsParent, level: int) -> None:
        """An empty cache for one parent and level."""
        self.parent = parent
        self.level = level
        self.outputs: dict[str, npt.NDArray[np.float32]] = {}

    def __call__(self, x: Signal) -> npt.NDArray[np.float32]:
        """The parent's output for ``x`` (computed once)."""
        key = _key(x)
        if key not in self.outputs:
            self.outputs[key] = b.make_lms(self.parent).process(x, self.level)
        return self.outputs[key]


def runner(
    name: str, cfg: Config, parent: b.LmsParent, level: int, cache: LmsCache
) -> Callable[[Signal], Signal]:
    """A fresh processor per call, as :func:`dnr_eval.score` expects."""
    by_name = {x.name: x for x in designs(cfg, parent)}

    def run(x: Signal) -> Signal:
        if name == LMS:
            return cache(x).astype(np.float64)
        if name in by_name:
            design = by_name[name]
            pre = cache(x) if design.lms_feeds_on_input else None
            return b.BothNr(design).process(x, level, pre).astype(np.float64)
        frame = int(name.split("/")[1])
        return w.WienerNr(w.layout(frame)).process(x, level).astype(np.float64)

    return run


def job(spec: tuple[Config, b.LmsParent, int, ev.Scenario]) -> dict[str, ev.Quality]:
    """Score every processor for one parent, level and scenario."""
    cfg, parent, level, scenario = spec
    cache = LmsCache(parent, level)
    return {
        name: ev.score(
            scenario, ev.REFERENCE_DBFS, runner(name, cfg, parent, level, cache), MAX_DELAY
        )
        for name in processors(cfg, parent)
    }


def evaluate(cfg: Config) -> Found:
    """All results, keyed (parent, processor, level, scenario)."""
    scen = ev.scenarios(cfg.quality_s)
    specs = [(cfg, p, k, s) for p in cfg.parents for s in scen for k in cfg.levels]
    found: Found = {}
    for (_, p, k, s), res in zip(specs, ev.parallel_map(job, specs, cfg.workers), strict=True):
        for name, q in res.items():
            found[p.name, name, k, s.name] = q
    return found


def best(
    found: Found, cfg: Config, parent: str, name: str, scenario: str
) -> tuple[int, ev.Quality]:
    """The level with the highest SNR gain, and its result."""
    results = [(k, found[parent, name, k, scenario]) for k in cfg.levels]
    return max(results, key=lambda r: r[1].snr_gain_db)


@dataclass(frozen=True)
class Verdict:
    """The gate checks for one design."""

    checks: dict[str, bool]

    @property
    def passed(self) -> bool:
        """All checks hold."""
        return all(self.checks.values())


def gate(found: Found, cfg: Config, parent: str, design: b.Design) -> Verdict:
    """Apply G1..G5 of the module docstring to ``design``."""

    def q(name: str, scenario: str) -> ev.Quality:
        return best(found, cfg, parent, name, scenario)[1]

    me, wn = design.name, wiener_name(design.frame)
    better = {s: max(q(wn, s).snr_gain_db, q(LMS, s).snr_gain_db) for s in (IMPULSIVE, CW)}
    return Verdict(
        {
            "G1 voice SNR": all(
                q(me, s).snr_gain_db >= q(wn, s).snr_gain_db - VOICE_SNR_MARGIN_DB for s in VOICE
            ),
            "G2 voice kurtosis": all(
                q(me, s).kurtosis_ratio <= KURTOSIS_FACTOR * q(wn, s).kurtosis_ratio for s in VOICE
            ),
            "G3 carrier": q(me, CARRIER).snr_gain_db
            >= q(LMS, CARRIER).snr_gain_db - CARRIER_MARGIN_DB,
            "G4 impulsive": q(me, IMPULSIVE).snr_gain_db >= better[IMPULSIVE] - IMPULSE_MARGIN_DB,
            "G5 CW": q(me, CW).snr_gain_db >= better[CW] - CW_MARGIN_DB,
        }
    )


# ---------------------------------------------------------------- cost
LMS_CYCLES: Final = {"stage-a": 27_000, "nlms-ftdx10": 15_000}
"""Per block: D10.1's rewritten ``lms()`` (about 26.5-27k, WS10), and the director's NLMS
target (the WS11 brief's static estimate is 28-35k; D11.2's gate is <= 40k)."""
COST_CASES: Final = {
    "today (GCC build)": {512: (250_000, 68_000), 256: (120_000, 31_000)},
    "after D10.9 target": {512: (40_000, 10_000), 256: (20_000, 5_000)},
}
"""(Wiener frame block, one forward real FFT) by frame. Today: WS10 ``analysis/perf/NOTES.md``
§9.1 (both FFTs about 128k plus the split, so about 68k for one; FAST scaled). After D10.9:
its target of about 40k worst block (+20k/-10k), with the FFT at about 8k for both after
option A; FAST halved. All inferred, static."""


def _ms(samples: int) -> str:
    return f"{samples} ({1000 * samples / ev.FS:.1f} ms)"


def cost_section(cfg: Config) -> list[str]:
    """Latency, added state and added worst-block cycles per design."""
    lines = [
        "## Latency, state and cycles",
        "",
        (
            f"Budget {b.BLOCK_BUDGET} cycles per 48-sample block. 'over W' is what the design "
            "adds to stage B voice today (Wiener only): the LMS plus any detector or sum. "
            "'over P' is what it adds to stage B CW/data today (LMS only): a Wiener frame plus "
            "any detector or sum. Cycle inputs are inferred static figures (see `both_eval.py`)."
        ),
        "",
    ]
    header = ["design", "latency samples", "added state B"]
    for case in COST_CASES:
        header += [f"{case}: over W", f"{case}: over P"]
    rows = []
    for parent in cfg.parents:
        for design in designs(cfg, parent):
            row = [f"{parent.name} {design.name}", _ms(design.latency), str(b.added_bytes(design))]
            for frames in COST_CASES.values():
                wiener_frame, fft = frames[design.frame]
                inputs = b.CostInputs(wiener_frame, LMS_CYCLES[parent.name], fft)
                added = b.added_cycles(design, inputs)
                row += [f"{added['over_wiener'] // 1000}k", f"{added['over_lms'] // 1000}k"]
            rows.append(row)
    lines += ev.table(header, rows)
    return lines


# ---------------------------------------------------------------- report
def _cell(level: int, q: ev.Quality) -> str:
    return (
        f"{level}: {q.snr_gain_db:+.1f} / {q.seg_snr_db:.1f} / {q.lsd_db:.1f} / "
        f"{q.kurtosis_ratio:.2f}"
    )


def report(cfg: Config) -> str:
    """The generated comparison as Markdown."""
    found = evaluate(cfg)
    scen = [s.name for s in ev.scenarios(cfg.quality_s)]
    lines = [
        "# D11.6 BOTH (Wiener + LMS): generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.both_eval`; do not edit. "
            "Interpretation: `d11.6-both.md`."
        ),
        "",
        (
            f"Input at {ev.REFERENCE_DBFS:.0f} dBFS RMS, {cfg.quality_s:g} s, metrics after "
            f"{ev.SETTLE_S:g} s. Levels: {', '.join(map(str, cfg.levels))}. One level drives "
            "both parents. `lms` is the parent LMS alone; `wiener/N` the Wiener NR alone."
        ),
        "",
        "## Gate",
        "",
        (
            "Best level per scenario per processor (highest SNR gain). G1: voice SNR gain >= "
            f"W - {VOICE_SNR_MARGIN_DB:g} dB on {', '.join(VOICE)}. G2: kurtosis ratio <= "
            f"{KURTOSIS_FACTOR:g} x W on the same. G3: carrier SNR gain >= P - "
            f"{CARRIER_MARGIN_DB:g} dB. G4: impulsive SNR gain >= max(W, P) - "
            f"{IMPULSE_MARGIN_DB:g} dB. G5: CW SNR gain >= max(W, P) - {CW_MARGIN_DB:g} dB. "
            "W is the Wiener NR at the design's frame size, P the design's LMS parent."
        ),
        "",
    ]
    for parent in cfg.parents:
        verdicts = [(x, gate(found, cfg, parent.name, x)) for x in designs(cfg, parent)]
        names = list(verdicts[0][1].checks)
        lines += [f"### Parent {parent.name}", ""]
        lines += ev.table(
            ["design", *names, "verdict"],
            (
                [
                    x.name,
                    *("pass" if v.checks[n] else "FAIL" for n in names),
                    "**pass**" if v.passed else "fail",
                ]
                for x, v in verdicts
            ),
        )
    lines += [
        "## Best setting per scenario",
        "",
        (
            "Cell: level: SNR gain dB / segmental SNR dB / log-spectral distance dB / kurtosis "
            "ratio (noise only)."
        ),
        "",
    ]
    for parent in cfg.parents:
        lines += [f"### Parent {parent.name}", ""]
        lines += ev.table(
            ["processor", *scen],
            (
                [name, *(_cell(*best(found, cfg, parent.name, name, s)) for s in scen)]
                for name in processors(cfg, parent)
            ),
        )
    lines += cost_section(cfg)
    lines += [
        "## Every level",
        "",
        "Cell: SNR gain dB / kurtosis ratio.",
        "",
    ]
    for parent in cfg.parents:
        for s in scen:
            lines += [f"### {parent.name}: {s}", ""]
            lines += ev.table(
                ["processor", *map(str, cfg.levels)],
                (
                    [
                        name,
                        *(
                            f"{found[parent.name, name, k, s].snr_gain_db:+.1f} / "
                            f"{found[parent.name, name, k, s].kurtosis_ratio:.2f}"
                            for k in cfg.levels
                        ),
                    ]
                    for name in processors(cfg, parent)
                ),
            )
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None, *, base: Config = FULL) -> int:
    """Write the comparison for ``base`` to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=base.workers)
    args = parser.parse_args(argv)
    args.out.write_text(report(replace(base, workers=args.workers)), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
