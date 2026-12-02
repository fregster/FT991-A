"""Compare the stock FT-991A AGC with the FTX-1-style design (D5.5).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.agc_eval --out <file>`` (the committed
output is ``lab/reports/d5.5-agc-results.md``). The interpretation is in
``lab/reports/d5.5-agc.md``.

Everything runs at the IF rate (96 kHz) with baseband test signals. Levels are RMS in
dBFS. Both AGCs share the stock target level and maximum gain, so the static curve is the
same and the cases measure the dynamics: attack overshoot, recovery after a strong
signal, the gain hole after a click, and how far noise is pumped up in speech and CW
pauses.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import agc, signals
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = agc.FS
WINDOW: Final = 96
"""Output level is measured over 1 ms windows."""
DELAYS_MS: Final = (300.0, 2000.0)
MODELS: Final[tuple[tuple[str, type[agc.StockAgc | agc.FtxAgc]], ...]] = (
    ("stock", agc.StockAgc),
    ("ftx-1 style", agc.FtxAgc),
)
STEP_AT_S: Final = 1.0
NOISE_DBFS: Final = -90.0
FTX_RECOVERY_PER_DELAY: Final = (40.0 - 3.0) / agc.FTX_DECAY_DB
"""Recovery (to 3 dB) of a 40 dB step as a fraction of the FTX-1-style delay."""


def amp(dbfs: float) -> float:
    """Sine amplitude for an RMS level in dBFS."""
    return math.sqrt(2.0) * math.pow(10.0, dbfs / 20.0)


def level_db(y: npt.NDArray[np.floating]) -> npt.NDArray[np.float64]:
    """RMS level of each :data:`WINDOW`-sample window, in dB."""
    count = len(y) // WINDOW
    frames = y[: count * WINDOW].astype(np.float64).reshape(count, WINDOW)
    found: npt.NDArray[np.float64] = 10.0 * np.log10(np.mean(frames * frames, axis=1) + 1e-30)
    return found


def run(model: str, settings: agc.Settings, x: Signal) -> tuple[Signal, Signal]:
    """Output and gain in dB of ``model`` (a :data:`MODELS` name) on ``x``."""
    cls = dict(MODELS)[model]
    y, g = cls(settings).process(x)
    return y.astype(np.float64), 20.0 * np.log10(g.astype(np.float64))


def step(before_dbfs: float, after_dbfs: float, duration_s: float = 3.0) -> Signal:
    """A 1 kHz tone that changes level at :data:`STEP_AT_S`, over -90 dBFS noise."""
    cut = round(STEP_AT_S * FS)
    tone = signals.tone(duration_s, 1000.0, 1.0, fs=FS)
    env = np.where(np.arange(len(tone)) < cut, amp(before_dbfs), amp(after_dbfs))
    noise = signals.white_noise(duration_s, seed=41, fs=FS) * 10.0 ** (NOISE_DBFS / 20.0)
    found: Signal = tone * env + noise
    return found


def first_within(values: npt.NDArray[np.floating], final: float, tol_db: float) -> int:
    """Index of the first value after which all stay within ``tol_db`` of ``final``."""
    outside = np.flatnonzero(np.abs(values - final) > tol_db)
    return 0 if len(outside) == 0 else int(outside[-1]) + 1


@dataclass(frozen=True)
class Attack:
    """A 40 dB step up: output overshoot and time to settle."""

    overshoot_db: float
    settle_ms: float


def attack(model: str, settings: agc.Settings) -> Attack:
    """Tone from -80 to -40 dBFS."""
    y, _ = run(model, settings, step(-80.0, -40.0))
    lv = level_db(y)
    at = round(STEP_AT_S * FS) // WINDOW
    final = float(np.median(lv[-200:]))
    after = lv[at : at + 500]
    return Attack(float(np.max(after)) - final, first_within(after, final, 1.0) * 1.0)


def recovery_ms(model: str, settings: agc.Settings) -> float:
    """A 40 dB step down (-40 to -80 dBFS): ms until the gain is within 3 dB of final."""
    _, g = run(model, settings, step(-40.0, -80.0, duration_s=1.0 + settings.delay_ms / 300.0))
    at = round(STEP_AT_S * FS)
    tail = g[at:]
    return first_within(tail, float(tail[-1]), 3.0) / FS * 1e3


def click_hole_ms(model: str, settings: agc.Settings) -> float:
    """A -70 dBFS tone hit by a 1 ms burst at -20 dBFS: ms the tone stays 6 dB down."""
    x = step(-70.0, -70.0, duration_s=1.0 + settings.delay_ms / 200.0)
    at = round(STEP_AT_S * FS)
    x[at : at + FS // 1000] += signals.white_noise(0.001, seed=42, fs=FS) * 0.1
    _, g = run(model, settings, x)
    before = float(np.median(g[at - FS // 10 : at]))
    low = np.flatnonzero(g[at:] < before - 6.0)
    return 0.0 if len(low) == 0 else (int(low[-1]) + 1) / FS * 1e3


def pause_rise_db(model: str, settings: agc.Settings, clean: Signal, noise_dbfs: float) -> float:
    """Output level in the pauses of ``clean`` relative to its active parts (dB).

    ``clean`` is scaled to -60 dBFS RMS and white noise at ``noise_dbfs`` is added; the
    lower the result, the less the AGC lifts the noise between words or elements.
    """
    x = signals.normalise_rms(clean, 10.0 ** (-60.0 / 20.0))
    x = x + signals.white_noise(len(x) / FS, seed=43, fs=FS)[: len(x)] * 10.0 ** (noise_dbfs / 20.0)
    y, _ = run(model, settings, x)
    active = level_db(clean)
    out = level_db(y)
    loud = active > float(np.max(active)) - 20.0
    quiet = active < float(np.max(active)) - 50.0
    return float(np.median(out[quiet]) - np.median(out[loud]))


def voice_signal(duration_s: float = 6.0) -> Signal:
    """Voice-like audio at 96 kHz (seed 44)."""
    return signals.voice_like(duration_s, seed=44, fs=FS)


def cw_signal(duration_s: float = 6.0) -> Signal:
    """CW at 20 WPM, 700 Hz, at 96 kHz."""
    return signals.cw(duration_s, pitch_hz=700.0, wpm=20.0, fs=FS)


@dataclass(frozen=True)
class Row:
    """All measurements for one model at one delay."""

    model: str
    delay_ms: float
    attack: Attack
    recovery_ms: float
    click_hole_ms: float
    voice_pause_db: float
    cw_pause_db: float


def measure(model: str, delay_ms: float) -> Row:
    """Every case for one model and delay."""
    s = agc.Settings(delay_ms=delay_ms)
    return Row(
        model,
        delay_ms,
        attack(model, s),
        recovery_ms(model, s),
        click_hole_ms(model, s),
        pause_rise_db(model, s, voice_signal(), -90.0),
        pause_rise_db(model, s, cw_signal(), -90.0),
    )


def static_curve(levels_dbfs: Sequence[float]) -> list[tuple[float, float]]:
    """Settled output level (dBFS) of a steady tone at each input level (stock model)."""
    found = []
    for lv in levels_dbfs:
        y, _ = run("stock", agc.Settings(), signals.tone(0.5, 1000.0, amp(lv), fs=FS))
        found.append((lv, float(np.median(level_db(y)[-100:]))))
    return found


def report(delays: Sequence[float] = DELAYS_MS, workers: int = ev.FULL.workers) -> str:
    """The results file."""
    stock = ev.parallel_map(_measure_job, [("stock", d) for d in delays], workers)
    matched = [round(r.recovery_ms / FTX_RECOVERY_PER_DELAY) for r in stock]
    ftx = ev.parallel_map(
        _measure_job, [("ftx-1 style", float(d)) for d in (*delays, *matched)], workers
    )
    rows = [
        r for pair in zip(stock, ftx[: len(delays)], ftx[len(delays) :], strict=True) for r in pair
    ]
    s = agc.Settings()
    lines = [
        "# D5.5 AGC: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.agc_eval --out "
            "lab/reports/d5.5-agc-results.md`; do not edit. Interpretation: `d5.5-agc.md`."
        ),
        "",
        "## Static curve (both models)",
        "",
        (
            f"Target output {20 * math.log10(float(agc.REF)):.1f} dBFS RMS; maximum gain "
            f"{float(s.gmax_db):.1f} dB (E 1023, P1 = P2 = 255)."
        ),
        "",
        *ev.table(
            ["input dBFS", "output dBFS"],
            [[f"{a:.0f}", f"{b:.1f}"] for a, b in static_curve((-120.0, -100.0, -80.0, -40.0))],
        ),
        "",
        "## Dynamics",
        "",
        (
            "Delay is P3 for the stock (the release gap falls to 4.3 % after it) and the FTX-1 "
            "delay (40 dB of release per delay). Attack: 1 kHz from -80 to -40 dBFS (overshoot "
            "of the 1 ms output level above its settled value / time to stay within 1 dB). "
            "Recovery: from -40 to -80 dBFS, until the gain is within 3 dB of final. Click: a "
            "-70 dBFS tone hit by a 1 ms -20 dBFS burst, time the gain stays 6 dB down. Pause "
            "rise: signal at -60 dBFS over -90 dBFS white noise, output in pauses relative to "
            "the active parts (lower is better). Each stock row is followed by the FTX-1 "
            "style at the same delay number and at the delay that gives the same recovery "
            "time."
        ),
        "",
        *ev.table(
            ["model", "delay", "attack", "recovery", "click hole", "voice pauses", "CW pauses"],
            [_row_cells(r) for r in rows],
        ),
    ]
    return "\n".join(lines).rstrip() + "\n"


def _measure_job(job: tuple[str, float]) -> Row:
    return measure(*job)


def _row_cells(r: Row) -> list[str]:
    return [
        r.model,
        f"{r.delay_ms:.0f} ms",
        f"+{r.attack.overshoot_db:.1f} dB / {r.attack.settle_ms:.0f} ms",
        f"{r.recovery_ms:.0f} ms",
        f"{r.click_hole_ms:.0f} ms",
        f"{r.voice_pause_db:.1f} dB",
        f"{r.cw_pause_db:.1f} dB",
    ]


def main(argv: Sequence[str] | None = None, *, delays: Sequence[float] = DELAYS_MS) -> int:
    """Write the report to ``--out``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=ev.FULL.workers)
    args = parser.parse_args(argv)
    args.out.write_text(report(delays, args.workers), encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
