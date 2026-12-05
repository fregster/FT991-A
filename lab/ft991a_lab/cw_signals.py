"""CW decoder test signals (WS5 D5.6): text, keying, channel, and the two signal sets.

Everything is synthetic and seeded; nothing is recorded or downloaded (ADR 0004).

**What the decoder sees.** 12 kHz audio as the DSP's CW zero-in tap would receive it
(``analysis/dsp/cw_decode.md`` §4.2): a keyed tone at the CW pitch (default 700 Hz) plus
noise. The receiver's IF filter ahead of that tap is not modelled [unverified: its
bandwidth at the tap is not known statically], so the noise is white across 0-6 kHz and
the SNR is quoted in a stated bandwidth, independent of any filter:

    SNR_500 = (key-down tone power) / (noise power in 500 Hz)
            = (A^2 / 2) / (sigma^2 * 500 / 6000)

for a tone of peak amplitude ``A`` and white noise of RMS ``sigma`` over the full band.
Noise is fixed at :data:`NOISE_RMS` (-40 dBFS) and the tone is scaled; with fading, ``A``
is the RMS-mean amplitude, so the SNR is the mean key-down SNR.

**Sending models** (:class:`Sending`):

- machine: exact PARIS timing at ``wpm`` (dot = 1.2 / wpm s), dash/dot ratio 3;
- Farnsworth: characters at ``wpm``, character and word gaps stretched so that the
  overall speed is ``farnsworth_wpm`` (the ARRL formula: a word has 31 units of
  characters and 19 of spacing);
- hand-sent: each mark and each gap scaled by ``1 + sigma * N(0, 1)`` (separate sigma for
  marks and gaps, truncated at 0.3), a dash/dot ratio that drifts sinusoidally, and a
  slow sinusoidal speed drift.

**Channel** (:class:`Scenario`): white noise, Rayleigh QSB (``signals.fading_envelope``),
a static pitch offset and a linear drift, and QRM: a second CW signal or a steady carrier
at an offset and relative level. The keying has raised-cosine edges (default 4 ms, one of
the FT-991A's rise-time settings).

**Sets.** :func:`development_set` and :func:`heldout_set` build the same cells (one
condition each) from disjoint seeds, so their text, noise and jitter share nothing. The
development set is for building and tuning the model (since round 2 it includes the
round-1 held-out set, which has been seen); the held-out set is evaluated only
after the maintainer sets the gates (``lab/reports/cwdec-gates.md``), and
:mod:`ft991a_lab.cwdec_eval` refuses to run it before then.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, morse, signals

if TYPE_CHECKING:
    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

NOISE_RMS: Final = 0.01
"""White-noise RMS over 0-6 kHz in converter units (-40 dBFS)."""
CLEAN_AMPLITUDE: Final = 0.1
"""Tone peak amplitude when a scenario has no noise (-20 dBFS)."""
SNR_BANDWIDTH_HZ: Final = 500.0
DEFAULT_PITCH_HZ: Final = 700.0
DEFAULT_RISE_MS: Final = 4.0
LEAD_IN_S: Final = 1.0
"""Noise before the first key-down, so the decoder's trackers start on noise."""
TAIL_S: Final = 1.5
"""Noise after the last key-up, so the last character and word gap can be emitted."""
MIN_SCALE: Final = 0.3
"""Lower bound of a hand-sent duration factor (a mark or gap never shrinks below this)."""

# ------------------------------------------------------------------ text sources
_GROUP_ALPHABET: Final = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
# A small QSO vocabulary written for this lab: common amateur abbreviations, Q codes and
# signal reports. The plain-text source also inserts call signs and the procedure signs.
_QSO_WORDS: Final = (
    "CQ", "DE", "K", "UR", "RST", "599", "579", "559", "NAME", "IS", "QTH", "TNX", "FER",
    "CALL", "HR", "WX", "ES", "73", "GM", "GA", "GE", "FB", "OM", "RIG", "ANT", "PWR",
    "100W", "BK", "AGN", "PSE", "SO", "HW", "CPY", "TU", "QSL", "QRZ?", "DIPOLE", "SUNNY",
    "COLD", "RAIN", "FINE", "BEAM", "UP", "5W", "VERT", "OP", "NICE", "QSO", "CUL", "GL",
    "=", "+", "<SK>", "<KA>", "<AS>", "/", "VY", "HPE", "2DAY", "BAND", "OPEN", "40M", "20M",
)  # fmt: skip
TEXT_KINDS: Final = ("groups", "qso", "calls")


def call_sign(rng: np.random.Generator) -> str:
    """A synthetic call sign: one or two letters, a figure, one to three letters, maybe /P.

    The shape is that of the ITU call-sign series; the call signs are random strings and
    are not meant to belong to anyone.
    """
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    prefix = "".join(rng.choice(list(letters), size=int(rng.integers(1, 3))))
    suffix = "".join(rng.choice(list(letters), size=int(rng.integers(1, 4))))
    portable = "/P" if rng.random() < 0.1 else ""  # noqa: PLR2004 (one call in ten)
    return f"{prefix}{int(rng.integers(0, 10))}{suffix}{portable}"


def text(kind: str, n_chars: int, seed: int) -> str:
    """At least ``n_chars`` characters (tokens, not counting spaces) of seeded text.

    ``groups``: random five-character groups of letters and figures; ``qso``: plain
    language from a QSO vocabulary with call signs and procedure signs; ``calls``: call
    signs only.
    """
    rng = np.random.default_rng(seed)
    words: list[str] = []
    count = 0
    while count < n_chars:
        if kind == "groups":
            word = "".join(rng.choice(list(_GROUP_ALPHABET), size=5))
        elif kind == "qso":
            word = call_sign(rng) if rng.random() < 0.15 else str(rng.choice(_QSO_WORDS))  # noqa: PLR2004 (about one word in seven)
        elif kind == "calls":
            word = call_sign(rng)
        else:
            msg = f"unknown text kind {kind!r}; expected one of {TEXT_KINDS}"
            raise ValueError(msg)
        words.append(word)
        count += sum(1 for t in morse.tokens(word))
    return " ".join(words)


# ------------------------------------------------------------------ keying
@dataclass(frozen=True)
class Sending:
    """How the text is keyed (see the module docstring)."""

    wpm: float = 20.0
    farnsworth_wpm: float | None = None
    dah_ratio: float = 3.0
    mark_jitter: float = 0.0
    gap_jitter: float = 0.0
    ratio_drift: float = 0.0
    speed_drift: float = 0.0
    drift_period_s: float = 20.0

    def spacing_dot_s(self) -> float:
        """Length of the unit that scales character and word gaps."""
        dot = morse.dot_seconds(self.wpm)
        if self.farnsworth_wpm is None or self.farnsworth_wpm >= self.wpm:
            return dot
        # ARRL Farnsworth: 60/s = 31 dots at the character speed + 19 spacing units.
        return (60.0 / self.farnsworth_wpm - 31.0 * dot) / 19.0


@dataclass(frozen=True)
class Keyed:
    """A keying timeline: mark intervals and the reference character spans, in seconds."""

    marks: tuple[tuple[float, float], ...]
    chars: tuple[tuple[str, float, float], ...]
    """``(token, first key-down, last key-up)`` for every character, spaces excluded."""
    reference: tuple[str, ...]
    """The reference tokens with single spaces between words."""
    end_s: float


def key(text_: str, sending: Sending, seed: int, start_s: float = LEAD_IN_S) -> Keyed:
    """Key ``text_`` with ``sending`` from ``start_s``; jitter and drift use ``seed``."""
    rng = np.random.default_rng(seed)
    phase_speed, phase_ratio = rng.uniform(0.0, 2.0 * math.pi, size=2)
    ref = morse.tokens(text_)
    two_pi_over_period = 2.0 * math.pi / sending.drift_period_s
    gap_stretch = sending.spacing_dot_s() / morse.dot_seconds(sending.wpm)

    def unit(t: float) -> float:
        speed = 1.0 + sending.speed_drift * math.sin(two_pi_over_period * t + phase_speed)
        return morse.dot_seconds(sending.wpm) / speed

    def ratio(t: float) -> float:
        wobble = math.sin(0.7 * two_pi_over_period * t + phase_ratio)
        return sending.dah_ratio + sending.ratio_drift * wobble

    def scale(sigma: float) -> float:
        return max(MIN_SCALE, 1.0 + sigma * float(rng.standard_normal())) if sigma else 1.0

    t = start_s
    marks: list[tuple[float, float]] = []
    chars: list[tuple[str, float, float]] = []
    for i, token in enumerate(ref):
        if token == morse.WORD_SPACE:
            continue
        if i and ref[i - 1] == morse.WORD_SPACE:
            t += morse.WORD_GAP_UNITS * unit(t) * gap_stretch * scale(sending.gap_jitter)
        elif i:
            t += morse.CHAR_GAP_UNITS * unit(t) * gap_stretch * scale(sending.gap_jitter)
        first = t
        for j, element in enumerate(morse.ITU_M1677[token]):
            if j:
                t += morse.ELEMENT_GAP_UNITS * unit(t) * scale(sending.gap_jitter)
            units = ratio(t) if element == "-" else 1.0
            length = units * unit(t) * scale(sending.mark_jitter)
            marks.append((t, t + length))
            t += length
        chars.append((token, first, t))
    return Keyed(tuple(marks), tuple(chars), tuple(ref), t)


def envelope(
    marks: tuple[tuple[float, float], ...],
    n: int,
    rise_ms: float = DEFAULT_RISE_MS,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """Keying envelope (0..1) of ``n`` samples with raised-cosine edges of ``rise_ms``.

    The rectangular key is convolved with the derivative of a raised-cosine step, so every
    edge rises (or falls) over ``rise_ms`` starting at the key event.
    """
    keyed = np.zeros(n)
    for start, end in marks:
        keyed[min(n, round(start * fs)) : min(n, round(end * fs))] = 1.0
    rise = max(1, round(rise_ms * 1e-3 * fs))
    edge = 0.5 - 0.5 * np.cos(np.pi * np.arange(1, rise + 1) / (rise + 1))
    kernel = np.diff(np.concatenate(([0.0], edge, [1.0])))
    shaped: Signal = np.clip(np.convolve(keyed, kernel)[:n], 0.0, 1.0)
    return shaped


def keyed_tone(  # noqa: PLR0913 (the tone's physical parameters, all keyword-only)
    keyed_env: Signal,
    *,
    pitch_hz: float,
    amplitude: float,
    drift_hz_per_s: float = 0.0,
    phase: float = 0.0,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A tone at ``pitch_hz`` (plus a linear drift) shaped by ``keyed_env``."""
    t = np.arange(len(keyed_env)) / fs
    tone_phase = 2.0 * np.pi * (pitch_hz * t + 0.5 * drift_hz_per_s * t * t) + phase
    out: Signal = amplitude * keyed_env * np.cos(tone_phase)
    return out


def amplitude_for_snr(snr_db: float, noise_rms: float = NOISE_RMS) -> float:
    """Peak tone amplitude that gives ``snr_db`` in :data:`SNR_BANDWIDTH_HZ` over the noise."""
    noise_in_band = noise_rms**2 * SNR_BANDWIDTH_HZ / (SAMPLE_RATE_HZ / 2)
    return math.sqrt(2.0 * noise_in_band * 10.0 ** (snr_db / 10.0))


# ------------------------------------------------------------------ scenarios
@dataclass(frozen=True)
class Qrm:
    """An interferer: a second CW signal (``wpm`` set) or a steady carrier (``wpm`` None)."""

    offset_hz: float
    relative_db: float = 0.0
    wpm: float | None = None


@dataclass(frozen=True)
class Scenario:
    """One test signal: a condition and the seed that realises it."""

    cell: str
    """The condition, shared by every seed of the cell and by both sets."""
    kind: str
    """Gate class: machine, farnsworth, hand, hand-poor, qsb, offpitch, drift, qrm-cw,
    qrm-carrier, level, bw, noise or carrier."""
    seed: int
    sending: Sending = field(default_factory=Sending)
    text_kind: str = "groups"
    n_chars: int = 40
    snr_db: float | None = None
    pitch_offset_hz: float = 0.0
    drift_hz_per_s: float = 0.0
    fade_hz: float = 0.0
    qrm: Qrm | None = None
    level_db: float = 0.0
    """Gain applied to the whole mix (noise and signal), for level independence."""
    bw_hz: float = 100.0
    """Decoder bandwidth to run this scenario with."""
    duration_s: float = 0.0
    """Length of noise-only and carrier-only signals (0: set by the text)."""


@dataclass(frozen=True)
class Rendered:
    """A rendered scenario: the audio and its ground truth."""

    audio: Signal
    keyed: Keyed | None
    """``None`` for noise-only and carrier-only signals."""
    duration_s: float


def _carrier_only(sc: Scenario, n: int, amplitude: float) -> Signal:
    """A carrier at the pitch from 5 s to 5 s before the end, with 4 ms edges."""
    on = ((5.0, sc.duration_s - 5.0),)
    return keyed_tone(
        envelope(on, n), pitch_hz=DEFAULT_PITCH_HZ + sc.pitch_offset_hz, amplitude=amplitude
    )


def render(sc: Scenario, fs: int = SAMPLE_RATE_HZ) -> Rendered:
    """Generate the audio of ``sc``."""
    rng = np.random.default_rng(sc.seed)
    seeds = rng.integers(0, 2**31, size=6)
    amplitude = CLEAN_AMPLITUDE if sc.snr_db is None else amplitude_for_snr(sc.snr_db)
    keyed: Keyed | None = None
    if sc.kind in {"noise", "carrier"}:
        duration = sc.duration_s
        n = round(duration * fs)
        wanted = np.zeros(n) if sc.kind == "noise" else _carrier_only(sc, n, amplitude)
    else:
        keyed = key(text(sc.text_kind, sc.n_chars, int(seeds[0])), sc.sending, int(seeds[1]))
        duration = keyed.end_s + TAIL_S
        n = round(duration * fs)
        env = envelope(keyed.marks, n)
        if sc.fade_hz > 0.0:
            env = env * signals.fading_envelope(duration, int(seeds[2]), sc.fade_hz, fs)
        wanted = keyed_tone(
            env,
            pitch_hz=DEFAULT_PITCH_HZ + sc.pitch_offset_hz,
            amplitude=amplitude,
            drift_hz_per_s=sc.drift_hz_per_s,
            phase=float(rng.uniform(0.0, 2.0 * math.pi)),
        )
    audio = wanted
    if sc.qrm is not None:
        audio = audio + _interferer(sc, n, amplitude, int(seeds[3]))
    if sc.snr_db is not None:
        audio = audio + NOISE_RMS * signals.white_noise(duration, int(seeds[4]), fs)[:n]
    gain = 10.0 ** (sc.level_db / 20.0)
    return Rendered(audio * gain, keyed, duration)


def _interferer(sc: Scenario, n: int, amplitude: float, seed: int) -> Signal:
    assert sc.qrm is not None  # noqa: S101 (render checks it)
    level = amplitude * 10.0 ** (sc.qrm.relative_db / 20.0)
    pitch = DEFAULT_PITCH_HZ + sc.qrm.offset_hz
    if sc.qrm.wpm is None:
        return keyed_tone(np.ones(n), pitch_hz=pitch, amplitude=level)
    rng = np.random.default_rng(seed)
    other = key(text("qso", 400, int(rng.integers(0, 2**31))), Sending(sc.qrm.wpm), seed, 0.3)
    return keyed_tone(envelope(other.marks, n), pitch_hz=pitch, amplitude=level, phase=1.0)


# ------------------------------------------------------------------ sets
MACHINE_WPM: Final = (15, 20, 25, 30, 40)
SNR_GRID_DB: Final = (-9, -6, -3, 0, 3, 6, 10, 20)
BW_STEPS_HZ: Final = (25.0, 50.0, 100.0, 250.0)
HAND = Sending(mark_jitter=0.10, gap_jitter=0.20, ratio_drift=0.4, speed_drift=0.10)
"""A moderate hand-sent fist (straight key or paddle by a steady operator)."""
HAND_POOR = Sending(
    mark_jitter=0.20, gap_jitter=0.35, dah_ratio=2.6, ratio_drift=0.5, speed_drift=0.15
)
"""A poor fist: report only, never gated."""
NOISE_ONLY_S: Final = 120.0
CARRIER_ONLY_S: Final = 60.0


def _cell(cell: str, kind: str, **kw: object) -> Scenario:
    return Scenario(cell, kind, 0, **kw)  # type: ignore[arg-type]


def _speed_cells() -> list[Scenario]:
    """Machine, Farnsworth and hand-sent cells."""
    cells = [
        _cell(f"machine {wpm} WPM, {snr:+d} dB", "machine", sending=Sending(wpm), snr_db=snr)
        for wpm in MACHINE_WPM
        for snr in SNR_GRID_DB
    ]
    cells += [
        _cell(
            f"Farnsworth 25/{eff} WPM, {snr:+d} dB",
            "farnsworth",
            sending=Sending(25, farnsworth_wpm=eff),
            snr_db=snr,
        )
        for eff in (12, 18)
        for snr in (0, 3, 6, 10, 20)
    ]
    cells += [
        _cell(
            f"hand {wpm} WPM, {snr:+d} dB",
            "hand",
            sending=replace(HAND, wpm=wpm),
            snr_db=snr,
            text_kind="qso",
        )
        for wpm in (15, 20, 25)
        for snr in (3, 6, 10, 20)
    ]
    cells += [
        _cell(
            f"poor fist {wpm} WPM, {snr:+d} dB",
            "hand-poor",
            sending=replace(HAND_POOR, wpm=wpm),
            snr_db=snr,
        )
        for wpm in (15, 20)
        for snr in (10, 20)
    ]
    return cells


def _channel_cells() -> list[Scenario]:
    """QSB, pitch, QRM and level cells (20 WPM machine CW)."""
    cells = [
        _cell(f"QSB {fade} Hz, {snr:+d} dB mean", "qsb", fade_hz=fade, snr_db=snr)
        for fade in (0.1, 0.5)
        for snr in (6, 10, 20)
    ]
    cells += [
        _cell(
            f"off-pitch {offset:+.0f} Hz, {snr:+d} dB",
            "offpitch",
            pitch_offset_hz=offset,
            snr_db=snr,
        )
        for offset in (-100.0, 100.0)
        for snr in (6, 10)
    ]
    cells += [
        _cell(
            f"drift {start:+.0f} Hz {rate:+.0f} Hz/s, +10 dB",
            "drift",
            pitch_offset_hz=start,
            drift_hz_per_s=rate,
            snr_db=10,
        )
        for start, rate in ((-30.0, 1.0), (30.0, -1.0))
    ]
    cells += [
        _cell(f"QRM CW {f:+.0f} Hz 0 dB, +10 dB", "qrm-cw", qrm=Qrm(f, 0.0, 25.0), snr_db=10)
        for f in (-200.0, 200.0)
    ]
    cells += [
        _cell(f"QRM carrier {f:+.0f} Hz 0 dB, +10 dB", "qrm-carrier", qrm=Qrm(f), snr_db=10)
        for f in (-250.0, 250.0)
    ]
    cells += [
        _cell(f"level {level:+.0f} dB, 20 WPM, +6 dB", "level", level_db=level, snr_db=6)
        for level in (-30.0, 0.0, 20.0)
    ]
    return cells


def _bandwidth_cells() -> list[Scenario]:
    """The bandwidth sweep, noise only per bandwidth, and carrier only."""
    cells: list[Scenario] = []
    for bw in BW_STEPS_HZ:
        cells += [
            _cell(f"BW {bw:.0f} Hz, 20 WPM, {snr:+d} dB", "bw", bw_hz=bw, snr_db=snr)
            for snr in SNR_GRID_DB
        ]
        cells.append(
            _cell(
                f"noise only, BW {bw:.0f} Hz",
                "noise",
                bw_hz=bw,
                snr_db=0,
                duration_s=NOISE_ONLY_S,
            )
        )
    cells += [
        _cell(f"carrier only, {snr:+d} dB", "carrier", snr_db=snr, duration_s=CARRIER_ONLY_S)
        for snr in (10, 30)
    ]
    return cells


def _cells() -> list[Scenario]:
    """Every condition once, with seed 0 (the set builders give each its seeds)."""
    return _speed_cells() + _channel_cells() + _bandwidth_cells()


@dataclass(frozen=True)
class SetSpec:
    """How a set realises the cells: seeds per cell, seed base and text length."""

    name: str
    seed_base: int
    seeds_per_cell: int
    noise_seeds: int
    n_chars: int


DEVELOPMENT: Final = SetSpec("development", 10_000, 2, 1, 40)
SEEN_HELDOUT: Final = SetSpec("held-out, round 1 (seen)", 70_000, 4, 3, 50)
"""The first held-out set, run once on 2026-12-04 (``cwdec-heldout1-results.md``). It has
been seen, so it now belongs to the development set."""
HELDOUT: Final = SetSpec("held-out", 130_000, 4, 3, 50)
"""The second held-out set (round 2), fixed before any round-2 model change.

Disjoint seed ranges, ``base + 100 i + k`` for cell ``i`` and realisation ``k`` (fewer than
100 cells, so each range spans under 10,000): development 10,000+, round-1 held-out
70,000+, round-2 held-out 130,000+."""


def build_set(spec: SetSpec) -> list[Scenario]:
    """The scenarios of a set: each cell realised with the set's seeds."""
    out: list[Scenario] = []
    for i, cell in enumerate(_cells()):
        count = spec.noise_seeds if cell.kind in {"noise", "carrier"} else spec.seeds_per_cell
        for k in range(count):
            text_kind = cell.text_kind
            if cell.kind not in {"hand", "noise", "carrier"}:
                text_kind = TEXT_KINDS[k % len(TEXT_KINDS)]
            out.append(
                replace(
                    cell,
                    seed=spec.seed_base + 100 * i + k,
                    n_chars=spec.n_chars,
                    text_kind=text_kind,
                )
            )
    return out


def development_set() -> list[Scenario]:
    """The development set: build and tune the model on this only.

    Since round 2 it includes the round-1 held-out set, which has been seen.
    """
    return build_set(DEVELOPMENT) + build_set(SEEN_HELDOUT)


def heldout_set() -> list[Scenario]:
    """The held-out set: frozen here, evaluated only once the gates are set."""
    return build_set(HELDOUT)
