"""Evaluate the CW decoder model on a signal set (WS5 D5.6).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --out <file>`` (the committed
output is ``lab/reports/cwdec-dev-results.md``, development set only). The interpretation
is in ``lab/reports/cwdec-dev.md`` and the gates in ``lab/reports/cwdec-gates.md``.

The held-out set is refused while the gates are only proposed
(:data:`ft991a_lab.cwdec_gates.STATUS`): :func:`evaluate_set` raises
:class:`HeldOutLockedError`.
"""

from __future__ import annotations

import argparse
import itertools
import statistics
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a_lab import cw_metrics as m
from ft991a_lab import cw_signals as s
from ft991a_lab import cwdec, cwdec_cost, cwdec_gates, morse

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

SETS: Final = ("development", "held-out")
NO_SIGNAL: Final = frozenset({"noise", "carrier"})
OWN_BANDWIDTH: Final = frozenset({"bw", "noise"})
"""Kinds whose cells set the decoder bandwidth; every other kind runs the default."""


class HeldOutLockedError(RuntimeError):
    """The held-out set was asked for before the gates were set."""


@dataclass(frozen=True)
class Run:
    """The outcome of decoding one scenario."""

    scenario: s.Scenario
    reference: tuple[str, ...]
    decoded: tuple[str, ...]
    duration_s: float
    chars: m.Counts
    words: m.Counts
    acquisition: m.Acquisition | None
    latencies: tuple[float, ...]
    wpm_estimate: float

    @property
    def false_chars(self) -> int:
        """Decoded non-space tokens (meaningful on noise-only and carrier-only runs)."""
        return sum(1 for t in self.decoded if t != m.SPACE)


def decoder_config(sc: s.Scenario, base: cwdec.Config) -> cwdec.Config:
    """The decoder settings a scenario runs with."""
    return replace(base, bw_hz=sc.bw_hz) if sc.kind in OWN_BANDWIDTH else base


def run(sc: s.Scenario, base: cwdec.Config | None = None) -> Run:
    """Render ``sc``, decode it in 48-sample-equivalent streaming, and score it."""
    rendered = s.render(sc)
    dec = cwdec.CwDecoder(decoder_config(sc, base or cwdec.Config()))
    emitted = dec.process(rendered.audio)
    decoded = tuple(e.token for e in emitted)
    if rendered.keyed is None:
        empty = m.Counts(0, 0)
        return Run(sc, (), decoded, rendered.duration_s, empty, empty, None, (), dec.wpm)
    keyed = rendered.keyed
    ref = keyed.reference
    starts = [c[1] for c in keyed.chars]
    ends = [c[2] for c in keyed.chars]
    return Run(
        sc,
        ref,
        decoded,
        rendered.duration_s,
        m.char_counts(ref, decoded),
        m.word_counts(ref, decoded),
        m.acquisition(ref, starts, decoded),
        tuple(m.latencies(ref, ends, decoded, [e.time_s for e in emitted])),
        dec.wpm,
    )


def scenarios(name: str) -> list[s.Scenario]:
    """The scenarios of a set; the held-out set only once the gates are set."""
    if name == "development":
        return s.development_set()
    if name == "held-out":
        if cwdec_gates.STATUS != "SET":
            msg = (
                "the held-out set is locked until the maintainer sets the gates "
                f"(cwdec_gates.STATUS is {cwdec_gates.STATUS!r})"
            )
            raise HeldOutLockedError(msg)
        return s.heldout_set()
    msg = f"unknown set {name!r}; expected one of {SETS}"
    raise ValueError(msg)


def evaluate_set(name: str, base: cwdec.Config | None = None) -> list[Run]:
    """Decode every scenario of a set."""
    return [run(sc, base) for sc in scenarios(name)]


# ------------------------------------------------------------------ aggregation
def by_cell(runs: Sequence[Run]) -> dict[str, list[Run]]:
    """Runs grouped by cell, in set order."""
    cells: dict[str, list[Run]] = {}
    for r in runs:
        cells.setdefault(r.scenario.cell, []).append(r)
    return cells


def cell_cer(runs: Sequence[Run]) -> float:
    """Pooled CER of a cell."""
    return m.pooled_rate([r.chars for r in runs])


def cell_wer(runs: Sequence[Run]) -> float:
    """Pooled WER of a cell."""
    return m.pooled_rate([r.words for r in runs])


def cell_false_per_min(runs: Sequence[Run]) -> float:
    """Pooled false characters per minute of a no-signal cell."""
    return sum(r.false_chars for r in runs) * 60.0 / sum(r.duration_s for r in runs)


def true_wpm(sc: s.Scenario) -> float:
    """The character speed sent."""
    return sc.sending.wpm


def acquisition_chars(r: Run) -> float:
    """Characters before acquisition; a run that never acquires counts as infinite."""
    return float("inf") if r.acquisition is None else float(r.acquisition.chars_before)


def latency_excess_ms(r: Run) -> float:
    """Median latency minus three dots, in ms (infinite if nothing was decoded)."""
    if not r.latencies:
        return float("inf")
    dots = 3.0 * morse.dot_seconds(true_wpm(r.scenario))
    return (statistics.median(r.latencies) - dots) * 1000.0


def selected(gate: cwdec_gates.Gate, runs: Sequence[Run]) -> dict[str, list[Run]]:
    """The cells a gate covers."""
    out: dict[str, list[Run]] = {}
    for cell, rs in by_cell(runs).items():
        sc = rs[0].scenario
        if sc.kind not in gate.kinds:
            continue
        if gate.min_snr_db is not None and (sc.snr_db is None or sc.snr_db < gate.min_snr_db):
            continue
        if gate.wpm is not None and int(sc.sending.wpm) not in gate.wpm:
            continue
        out[cell] = rs
    return out


def _worst_cell(
    cells: dict[str, list[Run]], value: Callable[[list[Run]], float]
) -> tuple[float, str]:
    worst = max(cells, key=lambda c: value(cells[c]))
    return value(cells[worst]), worst


def _wpm_abs_error(r: Run) -> float:
    return abs(m.wpm_error(r.wpm_estimate, true_wpm(r.scenario)))


def _cer_spread(cells: dict[str, list[Run]]) -> tuple[float, str]:
    rates = [cell_cer(rs) for rs in cells.values()]
    return max(rates) - min(rates), "-"


def _worst_run(flat: list[Run], value: Callable[[Run], float]) -> tuple[float, str]:
    worst = max(flat, key=value)
    return value(worst), worst.scenario.cell


_CELL_METRICS: Final[dict[str, Callable[[dict[str, list[Run]]], tuple[float, str]]]] = {
    "cer": lambda cells: _worst_cell(cells, cell_cer),
    "false_per_min": lambda cells: _worst_cell(cells, cell_false_per_min),
    "cer_spread": _cer_spread,
    "acq_max_chars": lambda cells: _worst_run(_flat(cells), acquisition_chars),
    "acq_median_chars": lambda cells: (
        statistics.median(acquisition_chars(r) for r in _flat(cells)),
        "-",
    ),
    "wpm_abs_error": lambda cells: _worst_run(_flat(cells), _wpm_abs_error),
    "latency_excess_ms": lambda cells: (
        statistics.median(latency_excess_ms(r) for r in _flat(cells)),
        "-",
    ),
}


def _flat(cells: dict[str, list[Run]]) -> list[Run]:
    return [r for rs in cells.values() for r in rs]


def gate_value(gate: cwdec_gates.Gate, runs: Sequence[Run]) -> tuple[float, str]:
    """The gate's metric on ``runs`` and where it is worst (``"-"`` if not a cell)."""
    if gate.metric == "worst_block_cycles":
        return float(cwdec_cost.block_cycles(cwdec_cost.NOMINAL)[1]), "-"
    if gate.metric == "state_bytes":
        return float(cwdec_cost.state_bytes()), "-"
    if gate.metric not in _CELL_METRICS:
        msg = f"unknown metric {gate.metric!r}"
        raise ValueError(msg)
    cells = selected(gate, runs)
    if not cells:
        return float("nan"), "no cells"
    value, where = _CELL_METRICS[gate.metric](cells)
    return float(value), where


# ------------------------------------------------------------------ report
def _pct(x: float) -> str:
    return f"{100.0 * x:.1f}"


def _grid(
    runs: Sequence[Run], kind: str, row: Callable[[s.Scenario], str], title: str
) -> list[str]:
    cells = {c: rs for c, rs in by_cell(runs).items() if rs[0].scenario.kind == kind}
    rows: dict[str, dict[float, float]] = {}
    snrs: set[float] = set()
    for rs in cells.values():
        sc = rs[0].scenario
        snr = float(sc.snr_db if sc.snr_db is not None else 0.0)
        snrs.add(snr)
        rows.setdefault(row(sc), {})[snr] = cell_cer(rs)
    order = sorted(snrs)
    lines = [
        f"| {title} | " + " | ".join(f"{x:+.0f} dB" for x in order) + " |",
        "|---|" + "---|" * len(order),
    ]
    for name, values in rows.items():
        cols = [_pct(values[x]) if x in values else "" for x in order]
        lines.append(f"| {name} | " + " | ".join(cols) + " |")
    return lines


def snr_at_half_cer(points: Sequence[tuple[float, float]]) -> float | None:
    """SNR where CER first falls to 50 %, interpolated linearly.

    ``None`` if it never does, and the lowest SNR if it is already below there.
    """
    ordered = sorted(points)
    if ordered[0][1] <= 0.5:  # noqa: PLR2004 (50 %)
        return ordered[0][0]
    for (x0, y0), (x1, y1) in itertools.pairwise(ordered):
        if y1 <= 0.5:  # noqa: PLR2004 (50 %)
            return x0 + (y0 - 0.5) * (x1 - x0) / (y0 - y1)
    return None


def _bandwidth_lines(runs: Sequence[Run]) -> list[str]:
    lines = _grid(runs, "bw", lambda sc: f"{sc.bw_hz:.0f} Hz", "bandwidth")
    lines += ["", "| bandwidth | SNR at 50 % CER (500 Hz) |", "|---|---|"]
    for bw in s.BW_STEPS_HZ:
        pts = [
            (float(rs[0].scenario.snr_db or 0.0), cell_cer(rs))
            for rs in by_cell(runs).values()
            if rs[0].scenario.kind == "bw" and rs[0].scenario.bw_hz == bw
        ]
        half = snr_at_half_cer(pts) if pts else None
        lines.append(f"| {bw:.0f} Hz | " + ("never" if half is None else f"{half:+.1f} dB") + " |")
    return lines


def _cell_table(runs: Sequence[Run], kinds: tuple[str, ...]) -> list[str]:
    lines = ["| cell | CER % | WER % |", "|---|---|---|"]
    for cell, rs in by_cell(runs).items():
        if rs[0].scenario.kind in kinds:
            lines.append(f"| {cell} | {_pct(cell_cer(rs))} | {_pct(cell_wer(rs))} |")
    return lines


def _no_signal_lines(runs: Sequence[Run]) -> list[str]:
    lines = ["| cell | minutes | false characters | per minute |", "|---|---|---|---|"]
    for cell, rs in by_cell(runs).items():
        if rs[0].scenario.kind in NO_SIGNAL:
            minutes = sum(r.duration_s for r in rs) / 60.0
            count = sum(r.false_chars for r in rs)
            lines.append(f"| {cell} | {minutes:.1f} | {count} | {cell_false_per_min(rs):.2f} |")
    return lines


def _timing_lines(runs: Sequence[Run]) -> list[str]:
    lines = [
        (
            "| machine, SNR ≥ +6 dB | acquisition chars (median / max) | acquisition s (median) "
            "| latency ms (median) | 3 dots ms | WPM estimate error % (worst) |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for wpm in s.MACHINE_WPM:
        rs = [
            r
            for r in runs
            if r.scenario.kind == "machine"
            and int(r.scenario.sending.wpm) == wpm
            and (r.scenario.snr_db or 0) >= 6  # noqa: PLR2004 (the gate's SNR)
        ]
        acq = [acquisition_chars(r) for r in rs]
        secs = [r.acquisition.seconds for r in rs if r.acquisition is not None]
        lat = [x for r in rs for x in r.latencies]
        err = max(abs(m.wpm_error(r.wpm_estimate, wpm)) for r in rs)
        lines.append(
            f"| {wpm} WPM | {statistics.median(acq):g} / {max(acq):g} "
            f"| {statistics.median(secs) if secs else float('nan'):.2f} "
            f"| {1000.0 * statistics.median(lat) if lat else float('nan'):.0f} "
            f"| {3000.0 * morse.dot_seconds(wpm):.0f} | {100.0 * err:.1f} |"
        )
    return lines


def _gate_lines(runs: Sequence[Run], set_name: str) -> list[str]:
    lines = [
        f"Status: **{cwdec_gates.STATUS}**. Values on the **{set_name}** set; "
        + (
            "this is a preview for development, not a verdict."
            if set_name == "development"
            else "this is the verdict."
        ),
        "",
        "| gate | limit | value | worst cell | meets |",
        "|---|---|---|---|---|",
    ]
    for gate in cwdec_gates.GATES:
        value, where = gate_value(gate, runs)
        shown = _show(gate.metric, value)
        lines.append(
            f"| {gate.gate_id} | {gate.limit_text()} | {shown} | {where} "
            f"| {'yes' if gate.passes(value) else 'no'} |"
        )
    return lines


def _show(metric: str, value: float) -> str:
    if metric in {"cer", "wpm_abs_error", "cer_spread"}:
        return f"{100.0 * value:.1f} %"
    if metric in {"worst_block_cycles", "state_bytes"}:
        return f"{value:,.0f}"
    return f"{value:.2f}" if metric == "false_per_min" else f"{value:g}"


def _cost_lines() -> list[str]:
    nominal = cwdec_cost.block_cycles(cwdec_cost.NOMINAL)
    serial = cwdec_cost.block_cycles(cwdec_cost.SERIAL)
    lines = ["| stage | nominal | serial |", "|---|---|---|"]
    lines += [
        f"| {st.name} | {st.cycles(cwdec_cost.NOMINAL):,} | {st.cycles(cwdec_cost.SERIAL):,} |"
        for st in cwdec_cost.stages()
    ]
    lines += [
        f"| **typical block** | **{nominal[0]:,}** | **{serial[0]:,}** |",
        f"| **worst block** | **{nominal[1]:,}** | **{serial[1]:,}** |",
        "",
        (
            f"Worst block: {100.0 * nominal[1] / cwdec_cost.BLOCK_BUDGET:.2f} % (nominal) and "
            f"{100.0 * serial[1] / cwdec_cost.BLOCK_BUDGET:.2f} % (serial) of the "
            f"{cwdec_cost.BLOCK_BUDGET:,}-cycle block. A pitch or bandwidth change costs about "
            f"{cwdec_cost.setting_change_cycles():,} cycles once."
        ),
        "",
        "| state | bytes |",
        "|---|---|",
    ]
    lines += [f"| {i.name} | {i.size} |" for i in cwdec_cost.state_layout()]
    lines += [f"| **total state** | **{cwdec_cost.state_bytes():,}** |", ""]
    lines += ["| constants | bytes |", "|---|---|"]
    lines += [f"| {i.name} | {i.size} |" for i in cwdec_cost.constant_layout()]
    lines += [f"| **total constants** | **{cwdec_cost.constant_bytes():,}** |"]
    return lines


def report(set_name: str = "development", base: cwdec.Config | None = None) -> str:
    """The generated results report for a set."""
    runs = evaluate_set(set_name, base)
    cfg = base or cwdec.Config()
    lines = [
        f"# CW decoder model ({set_name} set): generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval`; do not edit. "
            f"{len(runs)} runs. Decoder: `{cfg}`. CER and WER are pooled per cell, in per cent; "
            "SNR is in 500 Hz (`cw_signals`)."
        ),
        "",
        "## Gates",
        "",
        *_gate_lines(runs, set_name),
        "",
        "## Machine CW: CER % against SNR",
        "",
        *_grid(runs, "machine", lambda sc: f"{sc.sending.wpm:g} WPM", "speed"),
        "",
        "## Bandwidth (20 WPM): CER % against SNR",
        "",
        *_bandwidth_lines(runs),
        "",
        "## Farnsworth and hand-sent: CER % against SNR",
        "",
        *_grid(runs, "farnsworth", lambda sc: f"25/{sc.sending.farnsworth_wpm:g} WPM", "speed"),
        "",
        *_grid(runs, "hand", lambda sc: f"hand {sc.sending.wpm:g} WPM", "fist"),
        "",
        *_grid(runs, "hand-poor", lambda sc: f"poor {sc.sending.wpm:g} WPM", "fist"),
        "",
        "## Channel: QSB, pitch, QRM and level (20 WPM)",
        "",
        *_cell_table(runs, ("qsb", "offpitch", "drift", "qrm-cw", "qrm-carrier", "level")),
        "",
        "## No signal: noise only and carrier only",
        "",
        *_no_signal_lines(runs),
        "",
        "## Acquisition, latency and speed estimate",
        "",
        *_timing_lines(runs),
        "",
        "## Cost estimate (gates G15, G16)",
        "",
        *_cost_lines(),
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Write the report for ``--set`` (default: development) to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--set", choices=SETS, default="development")
    args = parser.parse_args(argv)
    args.out.write_text(report(args.set), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
