"""Render a blind A/B listening set: stage A (LMS) against the Wiener NR, on synthetic signals.

For the maintainer's listening check (``lab/listening/README.md``). Each scenario gives
three 16-bit mono WAV files at 12 kHz: ``NN-noisy.wav`` (unprocessed), ``NN-A.wav`` and
``NN-B.wav``. Which of A and B is the Wiener NR is drawn at random per scenario and
written only to ``key.csv``. Both processed files are aligned to the noisy one and
matched to its RMS level, so loudness and delay do not give the answer away.

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.listening --out <dir>``. The files are
synthetic but are rendered locally and never committed; the default directory is outside
the repository.
"""

from __future__ import annotations

import argparse
import csv
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, metrics, signals
from ft991a_lab import dnr_eval as ev
from ft991a_lab import dnr_lms as d
from ft991a_lab import wiener as w

if TYPE_CHECKING:
    from collections.abc import Sequence

    Signal = ev.Signal

DEFAULT_OUT: Final = Path(tempfile.gettempdir()) / "ft991a-listening"
STAGE_A_LEVEL: Final = 1
"""Stage A's best level on speech at the reference level (d5.2 report)."""
WIENER_LEVEL: Final = 10
"""A mid-range Wiener setting: most of the gain, little residual-tone noise (d5.3)."""
PEAK: Final = 0.5
"""Peak of the loudest file after normalisation (leaves headroom for playback)."""


@dataclass(frozen=True)
class Item:
    """One rendered scenario."""

    index: int
    scenario: str
    wiener_is: str
    """"A" or "B"."""


def write_wav(path: Path, x: Signal, scale: float) -> None:
    """16-bit mono PCM at the lab rate; ``scale`` maps the signal to full scale."""
    pcm = np.clip(np.round(x * scale * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE_HZ)
        f.writeframes(pcm.tobytes())


def aligned(noisy: Signal, processed: Signal, max_delay: int) -> Signal:
    """``processed`` advanced by its delay against ``noisy``."""
    delay = metrics.align(noisy, processed, max_delay=max_delay).delay
    return processed[delay:]


def matched(reference: Signal, x: Signal) -> Signal:
    """``x`` scaled to the RMS level of ``reference``."""
    return x * (signals.rms(reference) / max(signals.rms(x), 1e-12))


def render(
    out_dir: Path, duration_s: float = 12.0, seed: int = 2026, settle_s: float = 4.0
) -> list[Item]:
    """Write the listening set to ``out_dir``; returns what was written (the key)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    settle = int(settle_s * SAMPLE_RATE_HZ)
    items = []
    for index, scenario in enumerate(ev.scenarios(duration_s), start=1):
        _, _, noisy = scenario.mix(ev.REFERENCE_DBFS)
        lms = d.LmsDnr(d.STAGE_A).process(noisy, STAGE_A_LEVEL).astype(np.float64)
        wnr = w.WienerNr().process(noisy, WIENER_LEVEL).astype(np.float64)
        lms_a = aligned(noisy, lms, 64)[settle:]
        wnr_a = aligned(noisy, wnr, w.LATENCY + 64)[settle:]
        n = min(len(lms_a), len(wnr_a))
        ref = noisy[settle : settle + n]
        clips = {"noisy": ref, "lms": matched(ref, lms_a[:n]), "wiener": matched(ref, wnr_a[:n])}
        scale = PEAK / max(float(np.max(np.abs(c))) for c in clips.values())
        wiener_is = "A" if rng.random() < 0.5 else "B"  # noqa: PLR2004 - a fair coin
        names = {"wiener": wiener_is, "lms": "B" if wiener_is == "A" else "A"}
        write_wav(out_dir / f"{index:02d}-noisy.wav", clips["noisy"], scale)
        for proc, label in names.items():
            write_wav(out_dir / f"{index:02d}-{label}.wav", clips[proc], scale)
        items.append(Item(index, scenario.name, wiener_is))
    with (out_dir / "key.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["item", "scenario", "wiener", "stage_a"])
        for it in items:
            writer.writerow(
                [it.index, it.scenario, it.wiener_is, "B" if it.wiener_is == "A" else "A"]
            )
    return items


def main(argv: Sequence[str] | None = None) -> int:
    """Render the set to ``--out`` (default: a directory under the system temp dir)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seconds", type=float, default=12.0)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args(argv)
    items = render(args.out, args.seconds, args.seed)
    print(f"wrote {3 * len(items)} WAV files and key.csv to {args.out}")  # noqa: T201
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
