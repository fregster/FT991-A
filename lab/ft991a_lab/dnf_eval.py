"""Compare the stock FT-991A DNF with the FTX-1-style design (D5.5).

Run ``PYTHONPATH=lab uv run python -m ft991a_lab.dnf_eval --out <file>`` (the committed
output is ``lab/reports/d5.5-dnf-results.md``). The interpretation is in
``lab/reports/d5.5-dnf.md``.

Steady tones (heterodynes) over band noise measure the notch; voice-like audio with and
without a tone measures what the DNF does to speech. The DNF is switched on at the start.
Levels are RMS in dBFS as in :mod:`ft991a_lab.dnr_eval`. The level that reaches the DNF
in the radio is not known statically, so the notch is reported over a range of levels.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, metrics, signals
from ft991a_lab import dnf as m
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

FS: Final = ev.FS
VOICE_DBFS: Final = -30.0
NOISE_DBFS: Final = -60.0
"""Band noise under the tones in the notch tests (white, RMS)."""
TONE_LEVELS_DBFS: Final = (-60.0, -50.0, -40.0, -30.0, -20.0, -10.0)
VOICE_TONE_LEVELS_DBFS: Final = (-40.0, -30.0, -20.0)
NOTCH_DB: Final = 20.0
"""Notch time is until the tone stays at least this far below its input level."""
WINDOW: Final = 1200
"""Tone level is measured in 100 ms windows."""
MULTI_TONES_HZ: Final = (700.0, 1500.0, 2300.0)
HOP_HZ: Final = (1000.0, 1600.0)
HOP_AT_S: Final = 5.0


@dataclass(frozen=True)
class Variant:
    """A DNF to evaluate: the stock model (``params=None``) or an FTX-1-style design."""

    name: str
    params: m.FtxParams | None = None


STOCK: Final = Variant("stock")
FTX_24K: Final = Variant("ftx-1 style, 24 kHz", m.FtxParams())
FTX_12K: Final = Variant("ftx-1 style, 12 kHz", m.FTX_12K)
VARIANTS: Final = (STOCK, FTX_24K, FTX_12K)
STEPS: Final = (1e-4, 3e-4, 1e-3, 3e-3)
"""Normalised step sizes for the trade-off table (12 kHz design, leak ``1 - mu / 1000``)."""


def with_step(mu: float) -> Variant:
    """The 12 kHz FTX-1-style design with step ``mu`` and the matching leak."""
    params = replace(m.FTX_12K, mu=np.float32(mu), leak=np.float32(1.0 - mu / 1000.0))
    return Variant(f"mu {mu:g}", params)


def make(variant: Variant, *, adapt: bool = True) -> Callable[[Signal], Signal]:
    """A fresh processor for ``variant``, on from the first block.

    ``adapt=False`` gives the variant's fixed path (weights held at zero): the same
    filtering, delay and fades without any cancellation.
    """
    if variant.params is None:
        stock = m.StockDnf(adapt=adapt)
        return lambda x: stock.process(x).astype(np.float64)
    params = variant.params if adapt else replace(variant.params, mu=np.float32(0.0))
    ftx = m.FtxDnf(params)
    return lambda x: ftx.process(x).astype(np.float64)


def tone_level(y: Signal, freq_hz: float, start: int, stop: int) -> float:
    """Amplitude of the ``freq_hz`` component of ``y[start:stop]`` (least-squares fit)."""
    t = np.arange(start, stop) / FS
    basis = np.stack([np.sin(2 * np.pi * freq_hz * t), np.cos(2 * np.pi * freq_hz * t)], 1)
    coef, *_ = np.linalg.lstsq(basis, y[start:stop].astype(np.float64), rcond=None)
    return float(np.hypot(coef[0], coef[1]))


def suppression_db(x: Signal, y: Signal, freq_hz: float, start: int, stop: int) -> float:
    """How far the tone at ``freq_hz`` is below its input level in ``[start, stop)``, in dB."""
    ratio = tone_level(y, freq_hz, start, stop) / max(tone_level(x, freq_hz, start, stop), 1e-12)
    return 20.0 * math.log10(max(ratio, 1e-12))


def notch_time_s(x: Signal, y: Signal, freq_hz: float, start: int = 0) -> float:
    """Seconds from ``start`` until the tone stays :data:`NOTCH_DB` down (NaN if never)."""
    windows = range(start, len(y) - WINDOW + 1, WINDOW)
    down = [suppression_db(x, y, freq_hz, a, a + WINDOW) <= -NOTCH_DB for a in windows]
    if not down[-1]:
        return math.nan
    last_up = max((i for i, ok in enumerate(down) if not ok), default=-1)
    return (last_up + 1) * WINDOW / FS


def tones(duration_s: float, freqs: Sequence[float], dbfs: float, *, hop: bool) -> Signal:
    """Steady tones at ``dbfs`` RMS each.

    ``hop`` moves the first tone to ``HOP_HZ[1]`` at ``HOP_AT_S``.
    """
    amp = math.sqrt(2.0) * 10.0 ** (dbfs / 20.0)
    found = np.zeros(round(duration_s * FS))
    for k, f in enumerate(freqs):
        found += signals.tone(duration_s, f, amp, phase=0.7 * k)
    if hop:
        cut = round(HOP_AT_S * FS)
        found[cut:] = signals.tone(duration_s, HOP_HZ[1], amp)[cut:]
    return found


@dataclass(frozen=True)
class Notch:
    """Tone suppression with only band noise present."""

    suppression_db: float
    """Worst tone's level change over the last :data:`ev.SETTLE_S` s (negative = removed)."""
    notch_s: float
    """Slowest tone's time to :data:`NOTCH_DB` (from switch-on, or from the retune)."""


@dataclass(frozen=True)
class NotchCase:
    """Tones over white band noise at :data:`NOISE_DBFS`."""

    name: str
    tones_hz: tuple[float, ...]
    tone_dbfs: float
    hop: bool = False


def notch(variant: Variant, case: NotchCase, duration_s: float) -> Notch:
    """Run ``variant`` on ``case`` and measure the notch."""
    noise = ev.at_dbfs(signals.white_noise(duration_s, seed=53), NOISE_DBFS)
    x = noise + tones(duration_s, case.tones_hz, case.tone_dbfs, hop=case.hop)
    y = make(variant)(x)
    n = len(y)
    x = x[:n]
    freqs, start = ((HOP_HZ[1],), round(HOP_AT_S * FS)) if case.hop else (case.tones_hz, 0)
    tail = (n - round(ev.SETTLE_S * FS), n)
    return Notch(
        suppression_db=max(suppression_db(x, y, f, *tail) for f in freqs),
        notch_s=max(notch_time_s(x, y, f, start) for f in freqs),
    )


@dataclass(frozen=True)
class Voice:
    """Voice with or without a tone: what the DNF does to the voice."""

    suppression_db: float
    """The tone's level change over the last seconds (NaN without a tone)."""
    voice_snr_db: float
    """The voice through the fixed path, against everything else in the output."""
    voice_snr_in_db: float


@dataclass(frozen=True)
class VoiceCase:
    """Voice at ``voice_dbfs`` plus an optional 1 kHz tone at ``tone_dbfs``."""

    name: str
    voice_dbfs: float = VOICE_DBFS
    tone_dbfs: float | None = None


def voice(variant: Variant, case: VoiceCase, duration_s: float) -> Voice:
    """Run ``variant`` on ``case``.

    The reference is the voice alone through the variant's fixed path, so the voice SNR
    counts only what adaptation does: residual tone plus voice cancelled or distorted
    (not the low-pass or the delay, which are the same for every setting).
    """
    clean = ev.at_dbfs(signals.voice_like(duration_s, seed=51), case.voice_dbfs)
    tone = (
        np.zeros_like(clean)
        if case.tone_dbfs is None
        else tones(duration_s, (1000.0,), case.tone_dbfs, hop=False)
    )
    x = clean + tone
    y = make(variant)(x)
    ref = make(variant, adapt=False)(clean)
    n = len(y)
    a = n - round(ev.SETTLE_S * FS)
    err = y[a:n] - ref[a:n]
    snr = 10.0 * math.log10(float(np.dot(ref[a:n], ref[a:n])) / max(float(np.dot(err, err)), 1e-30))
    tone_in = float(np.dot(tone[a:n], tone[a:n]))
    return Voice(
        suppression_db=math.nan
        if case.tone_dbfs is None
        else suppression_db(x[:n], y, 1000.0, a, n),
        voice_snr_db=snr,
        voice_snr_in_db=math.inf
        if tone_in == 0.0
        else 10.0 * math.log10(float(np.dot(clean[a:n], clean[a:n])) / tone_in),
    )


@dataclass(frozen=True)
class Plain:
    """A variant at full scale: latency of the fixed path, peak and finiteness."""

    latency: int
    peak: float
    finite: bool


def plain(variant: Variant, x: Signal) -> Plain:
    """Run ``variant`` on ``x``; the latency is that of its fixed path on ``x``."""
    y = make(variant)(x)
    ref = make(variant, adapt=False)(x)
    n = len(ref)
    return Plain(
        latency=metrics.align(x[:n], ref, 256).delay,
        peak=float(np.max(np.abs(y))),
        finite=bool(np.all(np.isfinite(y))),
    )


@dataclass(frozen=True)
class Config:
    """What to run. Tests use a small config."""

    variants: tuple[Variant, ...] = VARIANTS
    levels: tuple[float, ...] = TONE_LEVELS_DBFS
    voice_levels: tuple[float, ...] = VOICE_TONE_LEVELS_DBFS
    duration_s: float = 12.0
    steps: tuple[float, ...] = STEPS
    workers: int = field(default_factory=lambda: ev.FULL.workers)


FULL: Final = Config()


def notch_cases(cfg: Config) -> list[NotchCase]:
    """One tone at each level, three tones, and a retune."""
    found = [NotchCase(f"1 kHz at {lv:.0f} dBFS", (1000.0,), lv) for lv in cfg.levels]
    found.append(NotchCase("700, 1500, 2300 Hz at -40 dBFS", MULTI_TONES_HZ, -40.0))
    found.append(NotchCase("1000 -> 1600 Hz at 5 s, -30 dBFS", (HOP_HZ[0],), -30.0, hop=True))
    return found


def voice_cases(cfg: Config) -> list[VoiceCase]:
    """Voice alone, voice with a tone at each level, and loud voice that reaches the clip."""
    found = [VoiceCase("voice alone")]
    found += [VoiceCase(f"voice + 1 kHz at {lv:.0f} dBFS", tone_dbfs=lv) for lv in cfg.voice_levels]
    found.append(VoiceCase("quiet voice (-45 dBFS) + 1 kHz at -50 dBFS", -45.0, -50.0))
    found.append(VoiceCase("loud voice (-12 dBFS) + 1 kHz at -30 dBFS", -12.0, -30.0))
    return found


def _notch_job(job: tuple[Variant, NotchCase, float]) -> Notch:
    return notch(*job)


def _voice_job(job: tuple[Variant, VoiceCase, float]) -> Voice:
    return voice(*job)


def _plain_job(job: tuple[Variant, str, float]) -> Plain:
    variant, name, duration = job
    return plain(variant, ev.full_scale_signals(duration)[name])


@dataclass(frozen=True)
class Cost:
    """Estimated C674x cycles per 48-sample block, and memory."""

    cycles: int
    """Pessimistic: per-tap work not software-pipelined (as WS2 counted the stock code)."""
    cycles_pipelined: int
    state_bytes: int
    runs_when_off: bool


STOCK_CYCLES: Final = 135_000
"""WS2's static count of 0x118072C0 (``analysis/dsp/NOTES.md`` §11.2, verified)."""
STOCK_STATE_BYTES: Final = 2 * 0xE1C + 48 + 8192
"""Two bank structs, the filter state, and the 2,048-float capture ring (no reader)."""
BIQUAD_CYCLES: Final = 6 * 96 * 10
"""Six sections over 96 samples at about 10 cycles per section-sample."""


def ftx_cost(params: m.FtxParams) -> Cost:
    """Op-count estimate of the FTX-1-style DNF, in the style of ``wnr_cost``.

    Per predictor sample: the FIR (2 operations per tap) and the leaky update (3 per tap),
    a running regressor energy (4), one division (30) and loop overhead (20). Pipelined,
    the fused FIR and update need 4 multiplies per tap on the C674x's two .M units: 2
    cycles per tap.
    """
    samples = params.factor * BLOCK_SIZE
    per = 5 * params.taps + 4 + 30 + 20
    per_pipelined = 2 * params.taps + 4 + 30 + 20
    extra = BIQUAD_CYCLES if params.interpolate else 0
    line = params.delay + params.taps - 1 + samples
    return Cost(
        cycles=samples * per + extra + 4 * BLOCK_SIZE,
        cycles_pipelined=samples * per_pipelined + extra + 4 * BLOCK_SIZE,
        state_bytes=4 * (params.taps + line + (12 if params.interpolate else 0) + 2),
        runs_when_off=False,
    )


def cost(variant: Variant) -> Cost:
    """Cycle and memory estimate for ``variant``."""
    if variant.params is None:
        return Cost(STOCK_CYCLES, STOCK_CYCLES, STOCK_STATE_BYTES, runs_when_off=True)
    return ftx_cost(variant.params)


def _fmt(value: float, unit: str = "") -> str:
    return "never" if math.isnan(value) else f"{value:.1f}{unit}"


def _notch_cell(n: Notch) -> str:
    return f"{n.suppression_db:.0f} dB / {_fmt(n.notch_s, ' s')}"


def _stability_cell(p: Plain) -> str:
    return f"{p.latency} / {p.peak:.2f}{'' if p.finite else ' NaN'}"


def notch_section(cfg: Config) -> list[str]:
    """Every variant on every notch case."""
    all_cases = notch_cases(cfg)
    jobs = [(v, c, cfg.duration_s) for c in all_cases for v in cfg.variants]
    found = dict(
        zip(
            ((j[0].name, j[1].name) for j in jobs),
            ev.parallel_map(_notch_job, jobs, cfg.workers),
            strict=True,
        )
    )
    rows = [
        [
            c.name,
            *(_notch_cell(found[v.name, c.name]) for v in cfg.variants),
        ]
        for c in all_cases
    ]
    return [
        "## Notch: tones over band noise",
        "",
        (
            f"White noise at {NOISE_DBFS:.0f} dBFS plus steady tones, DNF on from the start, "
            f"{cfg.duration_s:.0f} s. Cell: tone level change over the last "
            f"{ev.SETTLE_S:.0f} s (worst tone) / time until every tone stays "
            f"{NOTCH_DB:.0f} dB down, from the start (or from the retune)."
        ),
        "",
        *ev.table(["tones", *(v.name for v in cfg.variants)], rows),
    ]


def voice_section(cfg: Config) -> list[str]:
    """Every variant on every voice case."""
    all_cases = voice_cases(cfg)
    jobs = [(v, c, cfg.duration_s) for c in all_cases for v in cfg.variants]
    found = dict(
        zip(
            ((j[0].name, j[1].name) for j in jobs),
            ev.parallel_map(_voice_job, jobs, cfg.workers),
            strict=True,
        )
    )
    rows = []
    for c in all_cases:
        first = found[cfg.variants[0].name, c.name]
        rows.append(
            [
                c.name,
                "-" if math.isinf(first.voice_snr_in_db) else f"{first.voice_snr_in_db:.1f}",
                *(
                    f"{found[v.name, c.name].voice_snr_db:.1f} dB"
                    + (
                        ""
                        if math.isnan(found[v.name, c.name].suppression_db)
                        else f" / {found[v.name, c.name].suppression_db:.0f} dB"
                    )
                    for v in cfg.variants
                ),
            ]
        )
    return [
        "## Voice",
        "",
        (
            f"Voice-like audio at {VOICE_DBFS:.0f} dBFS unless stated, DNF on from the start, "
            "measured over the last "
            f"{ev.SETTLE_S:.0f} s. Cell: voice SNR of the output / tone level change. The "
            "voice SNR counts everything adaptation leaves or takes: the reference is the "
            "voice alone through the same variant with its weights held at zero, so the "
            "fixed low-pass and delay do not count. Higher is better; with no tone it "
            "measures only how much of the voice the DNF cancels."
        ),
        "",
        *ev.table(["case", "voice SNR in (dB)", *(v.name for v in cfg.variants)], rows),
    ]


def _step_job(job: tuple[float, float]) -> tuple[Voice, Voice, Notch, Notch]:
    mu, duration = job
    v = with_step(mu)
    return (
        voice(v, VoiceCase("voice alone"), duration),
        voice(v, VoiceCase("voice + tone", tone_dbfs=-30.0), duration),
        notch(v, NotchCase("tone", (1000.0,), -40.0), duration),
        notch(v, NotchCase("tone", (1000.0,), -60.0), duration),
    )


def step_section(cfg: Config) -> list[str]:
    """Notch speed against voice loss for the FTX-1-style step size."""
    found = ev.parallel_map(_step_job, [(mu, cfg.duration_s) for mu in cfg.steps], cfg.workers)
    rows = [
        [
            f"{mu:g}",
            f"{alone.voice_snr_db:.1f}",
            f"{mixed.voice_snr_db:.1f} / {mixed.suppression_db:.0f}",
            f"{n40.suppression_db:.0f} / {_fmt(n40.notch_s, ' s')}",
            f"{n60.suppression_db:.0f} / {_fmt(n60.notch_s, ' s')}",
        ]
        for mu, (alone, mixed, n40, n60) in zip(cfg.steps, found, strict=True)
    ]
    return [
        "## Step size (FTX-1 style, 12 kHz)",
        "",
        (
            "The normalised step trades notch speed against voice loss. Leak "
            "`1 - mu / 1000`. Columns: voice alone (voice SNR dB); voice + 1 kHz at "
            "-30 dBFS (voice SNR dB / tone change dB); 1 kHz at -40 and at -60 dBFS over "
            "band noise (tone change dB / notch time)."
        ),
        "",
        *ev.table(["mu", "voice alone", "voice + tone", "tone -40 dBFS", "tone -60 dBFS"], rows),
    ]


def plain_section(cfg: Config) -> list[str]:
    """Latency and full-scale behaviour, and cost."""
    names = list(ev.full_scale_signals(1.0))
    jobs = [(v, n, cfg.duration_s) for n in names for v in cfg.variants]
    found = dict(
        zip(
            ((j[0].name, j[1]) for j in jobs),
            ev.parallel_map(_plain_job, jobs, cfg.workers),
            strict=True,
        )
    )
    rows = [
        [
            f"{n}, full scale",
            *(_stability_cell(found[v.name, n]) for v in cfg.variants),
        ]
        for n in names
    ]
    cost_rows = [
        [
            v.name,
            f"{cost(v).cycles:,} ({100 * cost(v).cycles / 1_474_560:.1f} %)",
            f"{cost(v).cycles_pipelined:,}",
            f"{cost(v).state_bytes:,}",
            "yes" if cost(v).runs_when_off else "no",
        ]
        for v in cfg.variants
    ]
    return [
        "## Full scale and latency",
        "",
        "Peak 1.0 input. Cell: delay of the fixed path in samples at 12 kHz / output peak.",
        "",
        *ev.table(["signal", *(v.name for v in cfg.variants)], rows),
        "## Cost (C674x estimate) and memory",
        "",
        (
            "Stock: WS2's static count. FTX-1 style: op-count estimate (`dnf_eval.ftx_cost`), "
            "unpipelined and with the per-tap loop software-pipelined. Budget 1,474,560 "
            "cycles per block."
        ),
        "",
        *ev.table(
            ["variant", "cycles/block", "pipelined", "state bytes", "runs when off"],
            cost_rows,
        ),
    ]


def report(cfg: Config) -> str:
    """The whole generated file."""
    lines = [
        "# D5.5 DNF: generated results",
        "",
        (
            "Generated by `PYTHONPATH=lab uv run python -m ft991a_lab.dnf_eval`; do not "
            "edit. Interpretation: `d5.5-dnf.md`."
        ),
        "",
        *notch_section(cfg),
        *voice_section(cfg),
        *step_section(cfg),
        *plain_section(cfg),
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
