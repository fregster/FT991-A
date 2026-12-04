"""CW decoder lab gates (WS5 D5.6): **SET** by the maintainer on 2026-12-04.

The maintainer approved the proposal with one change: G15 is at most 10,000 cycles on
the serial (pessimistic) pricing basis, in place of 6,000 on an unstated basis.

These values were written and committed before any decoder model existed, and before any
signal was decoded (the commit order on the D5.6 branch is the record). The reasoning is
in ``lab/reports/cwdec-gates.md``, whose gate table is generated from :data:`GATES` and
checked by a test, so the two cannot drift apart.

Procedure (as WS11 did for NLMS, ``docs/status/WS11-decisions.md``):

1. WS5 proposes (this file, :data:`STATUS` = ``"PROPOSED"``).
2. The maintainer edits the values if wanted and sets :data:`STATUS` to ``"SET"`` in a
   commit of its own, before any tuning that the gates would judge.
3. Only then may :func:`ft991a_lab.cwdec_eval.evaluate_set` run the held-out set; it
   raises while the status is ``"PROPOSED"``.

Every rate gate applies **per cell**: the cell's runs are pooled (summed edit distance
over summed reference length) and the pooled value must meet the limit. The decoder runs
with its defaults (bandwidth 100 Hz, AFC on) unless the cell sets a bandwidth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

STATUS: Final[str] = "SET"
"""``"PROPOSED"`` until the maintainer sets the gates; then ``"SET"``."""


@dataclass(frozen=True)
class Gate:
    """One gate: a metric over a selection of cells, and its limit."""

    gate_id: str
    signal: str
    """Which cells, in words (the selection itself is :attr:`kinds`, :attr:`wpm` and
    :attr:`min_snr_db`)."""
    metric: str
    limit: float
    kinds: tuple[str, ...]
    min_snr_db: float | None = None
    wpm: tuple[int, ...] | None = None
    """Character speeds the gate covers (``None``: every speed in the selected cells)."""

    def passes(self, value: float) -> bool:
        """``value`` meets the limit (every metric here is smaller-is-better)."""
        return value <= self.limit

    def limit_text(self) -> str:
        """The limit as the report prints it."""
        return _LIMIT_TEXT[self.metric].format(self.limit)


_LIMIT_TEXT: Final = {
    "cer": "CER ≤ {:.0%}",
    "false_per_min": "≤ {:g} false character per minute",
    "acq_max_chars": "every run acquires within ≤ {:g} characters",
    "acq_median_chars": "median acquisition ≤ {:g} characters",
    "wpm_abs_error": "WPM estimate within ±{:.0%} at the end of every run",
    "latency_excess_ms": "median latency ≤ 3 dots + {:.0f} ms",
    "cer_spread": "CER spread across levels ≤ {:.0%} (absolute)",
    "worst_block_cycles": "≤ {:,.0f} cycles in the worst 48-sample block (serial estimate)",
    "state_bytes": "≤ {:,.0f} B of state",
}

GATES: Final = (
    Gate("G1", "machine CW 15-30 WPM, SNR ≥ +3 dB", "cer", 0.02,
         ("machine",), 3.0, (15, 20, 25, 30)),
    Gate("G2", "machine CW 40 WPM, SNR ≥ +6 dB", "cer", 0.05, ("machine",), 6.0, (40,)),
    Gate("G3", "Farnsworth 25 WPM at 12 and 18 WPM overall, SNR ≥ +6 dB", "cer", 0.03,
         ("farnsworth",), 6.0),
    Gate("G4", "hand-sent (moderate fist) 15-25 WPM, SNR ≥ +10 dB", "cer", 0.08,
         ("hand",), 10.0),
    Gate("G5", "QSB 0.1 and 0.5 Hz Rayleigh, mean SNR ≥ +10 dB", "cer", 0.10, ("qsb",), 10.0),
    Gate("G6", "off-pitch ±100 Hz (SNR ≥ +6 dB) and drift ±1 Hz/s (+10 dB)", "cer", 0.03,
         ("offpitch", "drift"), 6.0),
    Gate("G7", "QRM: CW at ±200 Hz and carrier at ±250 Hz, both at equal level, +10 dB",
         "cer", 0.03, ("qrm-cw", "qrm-carrier"), 10.0),
    Gate("G8", "noise only, each bandwidth 25/50/100/250 Hz", "false_per_min", 1.0,
         ("noise",)),
    Gate("G9", "carrier only at the pitch (+10 and +30 dB), with its on and off edges",
         "false_per_min", 1.0, ("carrier",)),
    Gate("G10", "machine CW 15-40 WPM, SNR ≥ +6 dB", "acq_max_chars", 10.0,
         ("machine",), 6.0),
    Gate("G11", "machine CW 15-40 WPM, SNR ≥ +6 dB", "acq_median_chars", 5.0,
         ("machine",), 6.0),
    Gate("G12", "machine CW 15-40 WPM and Farnsworth (character speed), SNR ≥ +3 dB",
         "wpm_abs_error", 0.10, ("machine", "farnsworth"), 3.0),
    Gate("G13", "machine CW 15-40 WPM, SNR ≥ +6 dB", "latency_excess_ms", 50.0,
         ("machine",), 6.0),
    Gate("G14", "20 WPM at +6 dB, whole input scaled by -30, 0 and +20 dB", "cer_spread",
         0.01, ("level",)),
    Gate("G15", "cost model, any setting, serial (pessimistic) pricing", "worst_block_cycles",
         10_000.0, ()),
    Gate("G16", "state layout of the model", "state_bytes", 1536.0, ()),
)  # fmt: skip
"""The gates, as set. G15 and G16 are lab estimates; C2 measures the C kernel against
the same budget and adds the 3 KB code limit."""


def markdown_table() -> str:
    """The gate table as ``lab/reports/cwdec-gates.md`` carries it."""
    lines = ["| gate | signal | limit |", "|---|---|---|"]
    lines += [f"| {g.gate_id} | {g.signal} | {g.limit_text()} |" for g in GATES]
    return "\n".join(lines) + "\n"
