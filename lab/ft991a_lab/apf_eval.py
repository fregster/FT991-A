"""Compare the stock FT-991A APF with the three-section candidates (D5.5).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.apf_eval --out <file>`` (the committed
output is ``lab/reports/d5.5-apf-results.md``). The interpretation is in
``lab/reports/d5.5-apf.md``.

The cases measure the selectivity (widths at -3, -20 and -40 dB, rejection 100 and 300 Hz
away, the far floor), the noise bandwidth, the tolerance to tuning 10 Hz off, and the time
behaviour on CW: how far a dit gets towards full level, how much the gaps between dits
fill in, and how long the filter rings after key-up.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, signals
from ft991a_lab import apf as m
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

FREQS: Final = np.arange(20.0, 5980.0, 0.25)
"""0.25 Hz grid for the responses."""
CENTRES: Final = (400.0, 700.0, 1000.0)
KEY_DOWN: Final = 0.5
"""Keying-envelope level taken as key down."""
RING_LEVEL: Final = 0.01
"""-40 dB of full level: the end of the ring after key-up."""
ENVELOPE_WINDOW: Final = 24
"""Samples (2 ms) for the peak envelope; longer than one cycle at 500 Hz."""


def centred(design: str, f_hz: float) -> npt.NDArray[np.float64]:
    """Response in dB relative to the gain at ``f_hz``."""
    r = m.response_db(design, f_hz, FREQS)
    return r - float(m.response_db(design, f_hz, np.array([f_hz]))[0])


def width_hz(design: str, f_hz: float, down_db: float) -> float:
    """Width of the band within ``down_db`` of the centre gain."""
    inside = np.flatnonzero(centred(design, f_hz) >= -down_db)
    return float(FREQS[inside[-1]] - FREQS[inside[0]])


def rejection_db(design: str, f_hz: float, offset_hz: float) -> float:
    """Gain (dB, relative to the centre) at ``f +- offset``, the worse (higher) side."""
    at = m.response_db(design, f_hz, np.array([f_hz - offset_hz, f_hz + offset_hz]))
    centre = float(m.response_db(design, f_hz, np.array([f_hz]))[0])
    return float(np.max(at)) - centre


def noise_bandwidth_hz(design: str, f_hz: float) -> float:
    """Equivalent noise bandwidth: the power response integrated, over the centre power."""
    p = 10.0 ** (centred(design, f_hz) / 10.0)
    return float(np.sum(p) * (FREQS[1] - FREQS[0]))


def run(design: str, f_hz: float, x: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """``x`` through the stage in 48-sample blocks, scaled to unity gain at ``f_hz``."""
    stage = m.Apf(design)
    stage.set(f_hz)
    n = len(x) - len(x) % BLOCK_SIZE
    y = np.concatenate([stage.process(x[k : k + BLOCK_SIZE]) for k in range(0, n, BLOCK_SIZE)])
    gain = 10.0 ** (float(m.response_db(design, f_hz, np.array([f_hz]))[0]) / 20.0)
    scaled: npt.NDArray[np.float64] = y.astype(np.float64) / gain
    return scaled


def envelope(y: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Peak envelope over ``ENVELOPE_WINDOW`` samples (one value per sample, trailing)."""
    a = np.abs(y)
    padded = np.concatenate([np.zeros(ENVELOPE_WINDOW - 1), a])
    windows = np.lib.stride_tricks.sliding_window_view(padded, ENVELOPE_WINDOW)
    found: npt.NDArray[np.float64] = windows.max(axis=1)
    return found


def keying(design: str, f_hz: float, wpm: float) -> tuple[float, float, float]:
    """Three dits (the letter S) at ``wpm`` on ``f_hz``.

    Returns the mean dit peak (dB re full level), the mean level in the middle of the gaps
    (dB re the dit peak), and the ring time after the last key-up to -40 dB re full level
    (ms).
    """
    env = signals.keying_envelope("S", wpm=wpm)
    env = np.concatenate([np.zeros(480), env, np.zeros(2400)])
    x = env * signals.tone(len(env) / m.FS, f_hz)
    e = envelope(run(design, f_hz, x))
    on = env > KEY_DOWN
    starts = np.flatnonzero(np.diff(on.astype(int)) == 1) + 1
    stops = np.flatnonzero(np.diff(on.astype(int)) == -1) + 1
    peaks = [float(np.max(e[a : b + ENVELOPE_WINDOW])) for a, b in zip(starts, stops, strict=True)]
    mids = [float(e[(b + a) // 2]) for b, a in zip(stops[:-1], starts[1:], strict=True)]
    peak_db = 20.0 * np.log10(np.mean(peaks))
    gap_db = 20.0 * np.log10(np.mean(mids) / np.mean(peaks))
    tail = e[stops[-1] :]
    ring = int(np.flatnonzero(tail >= RING_LEVEL)[-1]) + 1
    return float(peak_db), float(gap_db), 1000.0 * ring / m.FS


def selectivity_rows() -> list[list[str]]:
    """Widths, rejection and floor for every design and centre."""
    rows = []
    for d in m.DESIGNS:
        for f in CENTRES:
            far = float(np.max(centred(d, f)[f + 1500.0 <= FREQS]))
            rows.append(
                [
                    d,
                    f"{f:.0f}",
                    *(f"{width_hz(d, f, down):.1f}" for down in (3.0, 20.0, 40.0)),
                    *(f"{rejection_db(d, f, off):.1f}" for off in (100.0, 300.0)),
                    f"{far:.1f}",
                ]
            )
    return rows


def noise_rows() -> list[list[str]]:
    """Noise bandwidth, SNR gain over a 500 Hz filter, and the loss 10 Hz off tune."""
    rows = []
    for d in m.DESIGNS:
        for f in CENTRES:
            enbw = noise_bandwidth_hz(d, f)
            rows.append(
                [
                    d,
                    f"{f:.0f}",
                    f"{enbw:.1f}",
                    f"{10.0 * np.log10(500.0 / enbw):.1f}",
                    f"{rejection_db(d, f, 10.0):.1f}",
                ]
            )
    return rows


def keying_rows() -> list[list[str]]:
    """Dit peak, gap fill and ring time at 700 Hz, 20 to 40 wpm."""
    rows = []
    for d in m.DESIGNS:
        for wpm in (20.0, 30.0, 40.0):
            peak_db, gap_db, ring_ms = keying(d, 700.0, wpm)
            rows.append([d, f"{wpm:.0f}", f"{peak_db:.1f}", f"{gap_db:.1f}", f"{ring_ms:.0f}"])
    return rows


def report() -> str:
    """The results file."""
    lines = [
        "# D5.5 APF: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.apf_eval --out "
            "lab/reports/d5.5-apf-results.md`; do not edit. Interpretation: `d5.5-apf.md`."
        ),
        "",
        "## Selectivity",
        "",
        (
            "Widths in Hz at -3, -20 and -40 dB; rejection in dB relative to the centre at "
            "100 and 300 Hz away (the worse side); far floor is the highest response from "
            "f + 1.5 kHz up."
        ),
        "",
        *ev.table(
            ["design", "f Hz", "-3 dB", "-20 dB", "-40 dB", "100 Hz", "300 Hz", "far floor"],
            selectivity_rows(),
        ),
        "## Noise and tuning",
        "",
        (
            "Equivalent noise bandwidth (Hz), the SNR gain on a steady carrier in white "
            "noise over a 500 Hz filter (dB), and the loss when tuned 10 Hz off (dB)."
        ),
        "",
        *ev.table(["design", "f Hz", "ENBW", "SNR gain", "10 Hz off"], noise_rows()),
        "## CW keying at 700 Hz",
        "",
        (
            "The letter S (three dits, one-dit gaps) with 5 ms edges. Dit peak relative "
            "to full level (dB), the level halfway through the gaps relative to the dit "
            "peak (dB), and the time after "
            "the last key-up until the output stays below -40 dB of full level (ms)."
        ),
        "",
        *ev.table(["design", "wpm", "dit peak", "gap fill", "ring ms"], keying_rows()),
    ]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Write the report to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.write_text(report(), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
