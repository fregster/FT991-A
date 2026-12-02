"""Compare the stock CW APF (types 1 to 3) with WS5's three-section cascade (D11.5a).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.apf3_eval --out <file>`` (the committed
output is ``lab/reports/d11.5a-apf-results.md``). The interpretation is in
``lab/reports/d11.5a-apf-stock.md``.

The metrics are WS5's (``apf_eval``): widths, rejection 100 and 300 Hz away (worse side,
relative to the gain at the set frequency ``f``), noise bandwidth and SNR gain over a
500 Hz filter, the loss 10 Hz off tune, and dit peak, gap fill and ring time on the letter
S. Two adaptations are needed because the stock is a mixer chain, not one LTI filter:

- Its passband is centred on ``f + 16`` Hz, so widths are measured relative to the peak
  (the same thing for the cascades, which peak at ``f``), on the lobe that contains it.
- It has an image band just below Nyquist (``5958 - f`` to ``6011 - f`` Hz before the
  shift). The noise bandwidth is therefore given up to 4 kHz (used for the SNR gain) and
  over the full band; the far floor is taken from ``f + 1.5`` kHz to 4 kHz and the image
  level separately.

Added: the group delay at ``f`` (the latency of a keyed carrier) and the shift of the
passband centre from ``f``.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, signals
from ft991a_lab import apf as ws5
from ft991a_lab import apf3_stock as st
from ft991a_lab import apf_eval as ws5e
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy.typing as npt

FREQS: Final = ws5e.FREQS
CENTRES: Final = ws5e.CENTRES
IN_BAND_HZ: Final = 4000.0
"""Upper limit of the in-band noise bandwidth and of the far floor."""
WPMS: Final = (20.0, 30.0, 40.0)
KEYING_F_HZ: Final = 700.0
CASCADE_50_HZ: Final = 50.0
GAP_FLOOR_DB: Final = -120.0
INBAND: Final = FREQS[IN_BAND_HZ >= FREQS]
"""The grid up to 4 kHz: where the peak and the lobe widths are looked for."""

Response = Callable[["npt.NDArray[np.float64]"], "npt.NDArray[np.float64]"]
"""Power response in dB at the given input frequencies."""
Process = Callable[["npt.NDArray[np.float64]"], "npt.NDArray[np.float64]"]
"""A whole signal through the stage in 48-sample blocks."""


class Design:
    """One design at one set frequency: its response, delay and time-domain run."""

    def __init__(self, name: str, f_hz: float) -> None:
        """``name`` is ``stock N``, ``stock M``, ``stock W``, ``3x <width> Hz`` or ``3x =N``."""
        self.name = name
        self.f_hz = f_hz
        if name.startswith("stock "):
            self.apf_type = "NMW".index(name[-1]) + 1
            self.width = 0.0
        else:
            self.apf_type = 0
            tail = name.removeprefix("3x ")
            self.width = (
                stock_width_hz("NMW".index(tail[-1]) + 1, f_hz)
                if tail.startswith("=")
                else float(tail.removesuffix(" Hz"))
            )

    def response_db(self, freqs_hz: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """Power response in dB, output gain included."""
        if self.apf_type:
            return st.response_db(self.apf_type, self.f_hz, freqs_hz)
        return cascade_db(self.f_hz, self.width, freqs_hz)

    def delay_ms(self) -> float:
        """Group delay at ``f`` in ms."""
        at = np.array([self.f_hz])
        if self.apf_type:
            samples = float(st.group_delay_samples(self.apf_type, self.f_hz, at)[0])
        else:
            samples = cascade_group_delay(self.f_hz, self.width, self.f_hz)
        return 1000.0 * samples / st.FS

    def process(self, x: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """``x`` through the stage in blocks, scaled to unity gain at ``f``."""
        n = len(x) - len(x) % BLOCK_SIZE
        if self.apf_type:
            stage = st.StockApf3()
            stage.set(st.word(self.apf_type, self.f_hz))
            y = np.concatenate(
                [stage.process(x[k : k + BLOCK_SIZE]) for k in range(0, n, BLOCK_SIZE)]
            ).astype(np.float64)
        else:
            y = cascade_run(self.f_hz, self.width, x[:n])
        gain = 10.0 ** (float(self.response_db(np.array([self.f_hz]))[0]) / 20.0)
        scaled: npt.NDArray[np.float64] = y / gain
        return scaled


def stock_width_hz(apf_type: int, f_hz: float) -> float:
    """The stock's -3 dB width (relative to its peak) at ``f``."""
    d = Design(f"stock {'NMW'[apf_type - 1]}", f_hz)
    return lobe_width_hz(d.response_db(INBAND), 3.0)


def cascade_db(
    f_hz: float, width_hz: float, freqs_hz: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """WS5's cascade (``apf.cascade_coeffs``), three sections, 0 dB at ``f``."""
    b0, b1, b2, a1, a2 = ws5.cascade_coeffs(f_hz, width_hz)
    z = np.exp(-2j * np.pi * freqs_hz / st.FS)
    h = (b0 + b1 * z + b2 * z * z) / (1.0 + a1 * z + a2 * z * z)
    found: npt.NDArray[np.float64] = 20.0 * np.log10(np.abs(h) ** ws5.SECTIONS)
    return found


def cascade_group_delay(f_hz: float, width_hz: float, at_hz: float) -> float:
    """Group delay of the cascade at ``at_hz`` in samples (numerical phase slope)."""
    b0, b1, b2, a1, a2 = ws5.cascade_coeffs(f_hz, width_hz)
    step = 0.01
    w = 2.0 * np.pi * np.array([at_hz - step, at_hz + step]) / st.FS
    z = np.exp(-1j * w)
    h = (b0 + b1 * z + b2 * z * z) / (1.0 + a1 * z + a2 * z * z)
    phase = np.unwrap(np.angle(h))
    return float(-ws5.SECTIONS * (phase[1] - phase[0]) / (w[1] - w[0]))


def cascade_run(
    f_hz: float, width_hz: float, x: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """Three DF2T sections in float64 (the cascade has no output gain)."""
    b0, b1, b2, a1, a2 = ws5.cascade_coeffs(f_hz, width_hz)
    y = x.astype(np.float64).copy()
    for _ in range(ws5.SECTIONS):
        s1 = s2 = 0.0
        for n, xn in enumerate(y):
            yn = b0 * xn + s1
            s1 = b1 * xn - a1 * yn + s2
            s2 = b2 * xn - a2 * yn
            y[n] = yn
    return y


def lobe_width_hz(r: npt.NDArray[np.float64], down_db: float) -> float:
    """Width of the band around the peak within ``down_db`` of it (``r`` on ``INBAND``)."""
    peak = int(np.argmax(r))
    below = r < r[peak] - down_db
    lo = np.flatnonzero(below[:peak])
    hi = np.flatnonzero(below[peak:])
    first = int(lo[-1]) + 1 if lo.size else 0
    last = peak + int(hi[0]) - 1 if hi.size else len(r) - 1
    return float(INBAND[last] - INBAND[first])


def at_f_db(d: Design) -> float:
    """Response at ``f`` in dB."""
    return float(d.response_db(np.array([d.f_hz]))[0])


def rejection_db(d: Design, offset_hz: float) -> float:
    """WS5's rejection: the worse side of ``f +- offset``, relative to the gain at ``f``."""
    at = d.response_db(np.array([d.f_hz - offset_hz, d.f_hz + offset_hz]))
    return float(np.max(at)) - at_f_db(d)


def noise_bandwidth_hz(d: Design, top_hz: float = FREQS[-1]) -> float:
    """WS5's equivalent noise bandwidth, integrated up to ``top_hz``."""
    keep = top_hz >= FREQS
    p = 10.0 ** ((d.response_db(FREQS[keep]) - at_f_db(d)) / 10.0)
    return float(np.sum(p) * (FREQS[1] - FREQS[0]))


def keying(d: Design, wpm: float, *, align: bool = True) -> tuple[float, float, float]:
    """Dit peak, gap level and ring time on the letter S (WS5's test).

    Without ``align`` this is exactly ``apf_eval.keying``: the gap level is read halfway
    through each key-up gap. That reads the delayed dit of a slow filter as gap fill, so
    with ``align`` (the report) the dit windows and the mid-gap sample move one group delay
    at ``f`` later (the gap level is floored at ``GAP_FLOOR_DB``). The ring time includes
    the delay in both cases.
    """
    env = signals.keying_envelope("S", wpm=wpm)
    env = np.concatenate([np.zeros(480), env, np.zeros(2400)])
    x = env * signals.tone(len(env) / st.FS, d.f_hz)
    e = ws5e.envelope(d.process(x))
    on = env > ws5e.KEY_DOWN
    starts = np.flatnonzero(np.diff(on.astype(int)) == 1) + 1
    stops = np.flatnonzero(np.diff(on.astype(int)) == -1) + 1
    lag = round(d.delay_ms() * st.FS / 1000.0) if align else 0
    reach = ws5e.ENVELOPE_WINDOW + lag
    windows = [(int(a), int(b) + reach) for a, b in zip(starts, stops, strict=True)]
    peaks = [float(np.max(e[a:b])) for a, b in windows]
    gaps = [float(e[(b + a) // 2 + lag]) for b, a in zip(stops[:-1], starts[1:], strict=True)]
    peak_db = 20.0 * np.log10(np.mean(peaks))
    ratio = max(float(np.mean(gaps)) / float(np.mean(peaks)), 10.0 ** (GAP_FLOOR_DB / 20.0))
    tail = e[stops[-1] :]
    ring = int(np.flatnonzero(tail >= ws5e.RING_LEVEL)[-1]) + 1
    return float(peak_db), 20.0 * float(np.log10(ratio)), 1000.0 * ring / st.FS


def names() -> list[str]:
    """Stock N/M/W, a cascade matched to each stock width, and WS5's 50 Hz cascade."""
    return [
        "stock N",
        "3x =N",
        "stock M",
        "3x =M",
        "stock W",
        "3x =W",
        f"3x {CASCADE_50_HZ:.0f} Hz",
    ]


def label(d: Design) -> str:
    """Row label: the cascades show the width they were matched to."""
    if d.apf_type:
        return f"stock {st.TYPE_NAMES[d.apf_type]}"
    return f"3x band-pass, {d.width:.1f} Hz"


def selectivity_rows() -> list[list[str]]:
    """Widths, centre shift, rejection, floor and image for every design and centre."""
    rows = []
    for f in CENTRES:
        for name in names():
            d = Design(name, f)
            r = d.response_db(INBAND)
            peak = int(np.argmax(r))
            band = f + 1500.0 <= INBAND
            image = float(np.max(d.response_db(FREQS[IN_BAND_HZ < FREQS])))
            rows.append(
                [
                    label(d),
                    f"{f:.0f}",
                    *(f"{lobe_width_hz(r, down):.1f}" for down in (3.0, 20.0, 40.0)),
                    f"{INBAND[peak] - f:+.1f}",
                    f"{at_f_db(d) - float(r[peak]):.1f}",
                    *(f"{rejection_db(d, off):.1f}" for off in (100.0, 300.0)),
                    f"{float(np.max(r[band])) - at_f_db(d):.1f}",
                    f"{image - at_f_db(d):.1f}",
                ]
            )
    return rows


def noise_rows() -> list[list[str]]:
    """Noise bandwidth, SNR gain, loss 10 Hz off and latency."""
    rows = []
    for f in CENTRES:
        for name in names():
            d = Design(name, f)
            enbw = noise_bandwidth_hz(d, IN_BAND_HZ)
            rows.append(
                [
                    label(d),
                    f"{f:.0f}",
                    f"{enbw:.1f}",
                    f"{noise_bandwidth_hz(d):.1f}",
                    f"{10.0 * np.log10(500.0 / enbw):.1f}",
                    f"{rejection_db(d, 10.0):.1f}",
                    f"{d.delay_ms():.1f}",
                ]
            )
    return rows


def keying_rows() -> list[list[str]]:
    """Dit peak, gap fill, ring time and delay at 700 Hz."""
    rows = []
    for name in names():
        d = Design(name, KEYING_F_HZ)
        for wpm in WPMS:
            peak_db, gap_db, ring_ms = keying(d, wpm)
            rows.append(
                [
                    label(d),
                    f"{wpm:.0f}",
                    f"{peak_db:.1f}",
                    f"{gap_db:.1f}",
                    f"{ring_ms:.0f}",
                    f"{d.delay_ms():.0f}",
                ]
            )
    return rows


def report() -> str:
    """The results file."""
    lines = [
        "# D11.5a APF: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.apf3_eval --out "
            "lab/reports/d11.5a-apf-results.md`; do not edit. Interpretation: "
            "`d11.5a-apf-stock.md`. Stock = stage 0x1180692C types 1-3 as modelled in "
            "`apf3_stock.py` (regenerated FIRs); 3x = WS5's three RBJ band-pass sections "
            "centred on f, with the -3 dB width matched to the stock type at that f, or 50 Hz."
        ),
        "",
        "## Selectivity",
        "",
        (
            "Widths in Hz at -3, -20 and -40 dB relative to the peak, on the lobe that "
            "contains it; shift of the peak from f (Hz); gain at f relative to the peak "
            "(dB); rejection 100 and 300 Hz from f, worse side, relative to the gain at f "
            "(dB); far floor = highest response from f + 1.5 kHz to 4 kHz, and image = "
            "highest response above 4 kHz, both relative to the gain at f (dB)."
        ),
        "",
        *ev.table(
            [
                "design",
                "f Hz",
                "-3 dB",
                "-20 dB",
                "-40 dB",
                "peak shift",
                "at f",
                "100 Hz",
                "300 Hz",
                "far floor",
                "image",
            ],
            selectivity_rows(),
        ),
        "## Noise, tuning and latency",
        "",
        (
            "Equivalent noise bandwidth (Hz) up to 4 kHz and over the full band (relative "
            "to the gain at f), the SNR gain over a 500 Hz filter from the 4 kHz figure "
            "(dB), the loss 10 Hz off tune (dB, worse side) and the group delay at f (ms)."
        ),
        "",
        *ev.table(
            ["design", "f Hz", "ENBW 4k", "ENBW full", "SNR gain", "10 Hz off", "delay ms"],
            noise_rows(),
        ),
        "## CW keying at 700 Hz",
        "",
        (
            "WS5's test: the letter S with 5 ms edges. Dit peak relative to full level (dB), "
            "the level halfway through the gaps relative to the dit peak (dB), and the time "
            "after the last key-up until the output stays below -40 dB of full level (ms). "
            "Because the stock delays by up to 44 ms, WS5's dit windows and mid-gap sample are "
            "moved one group delay (at f) later; the gap level is floored at -120 dB. The "
            "ring time includes the group delay, which is given again for reference."
        ),
        "",
        *ev.table(["design", "wpm", "dit peak", "gap fill", "ring ms", "delay ms"], keying_rows()),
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
