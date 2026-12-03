"""Robustness test signals for the D11.6 tonal-protection gate (WS11).

All synthetic and seeded. There is no recorded speech in the repository, so the "steady
vowel" signal is the D5.1 source-filter model (formant resonators on a glottal pulse train,
:func:`ft991a_lab.signals.voice_like`) with its pitch held constant through each vowel.
**It is not real speech**: real sustained vowels have jitter, shimmer and formant movement,
which make them look less like a steady tone than these do. So these signals are a harsh
case for a tone detector, not a typical one.

The cases (:func:`robust_cases`), on top of WS5's six D5.3 scenarios (:func:`d53_cases`):

- a 1 kHz carrier switching **on** halfway through, and one switching **off** at 60 %;
- **two** carriers (700 and 1500 Hz) in white noise;
- **three** carriers in speech, one at 750 Hz, next to the /a/ first formant (730 Hz);
- **steady vowels** (300-600 ms each, constant pitch) in white and in pink noise;
- a carrier **drifting** at 5 Hz/s (a triangle: 1000 to 1025 Hz and back), a stress case.

SNRs are over the whole signal, as in :func:`ft991a_lab.signals.mix_at_snr`: a carrier that
is present for half the signal is about 3 dB stronger than the stated SNR while it is on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, signals
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    Signal = ev.Signal

FS: Final = SAMPLE_RATE_HZ
VOWELS: Final = (
    (730.0, 1090.0, 2440.0),  # /a/
    (270.0, 2290.0, 3010.0),  # /i/
    (300.0, 870.0, 2240.0),  # /u/
    (530.0, 1840.0, 2480.0),  # /e/
    (570.0, 840.0, 2410.0),  # /o/
)
"""Formants F1-F3 in Hz (Peterson and Barney, 1952), as in the D5.1 voice model."""
FORMANT_BW_HZ: Final = (90.0, 110.0, 170.0)
VOWEL_S: Final = (0.3, 0.6)
GAP_S: Final = (0.1, 0.4)
F0_HZ: Final = (90.0, 220.0)
RAMP_S: Final = 0.03
CARRIER_RAMP_S: Final = 0.01
ONSET_AT: Final = 0.5
"""Carrier switch-on, as a fraction of the signal (5 s of 10)."""
OFFSET_AT: Final = 0.6
"""Carrier switch-off, as a fraction of the signal (6 s of 10)."""
DRIFT_HZ_PER_S: Final = 5.0


class Kind(Enum):
    """Which robustness checks a case feeds."""

    D53 = "d5.3"
    ONSET = "onset"
    OFFSET = "offset"
    TWO_CARRIERS = "two carriers"
    CARRIERS_IN_VOICE = "carriers in voice"
    VOWELS = "vowels"
    DRIFT = "drift"


@dataclass(frozen=True)
class Carrier:
    """A carrier's frequency track: ``hz``, plus a triangle drift of ``drift_hz_per_s``."""

    hz: float
    drift_hz_per_s: float = 0.0

    def at(self, t: Signal, duration_s: float) -> Signal:
        """Frequency at times ``t``: up at the drift rate to mid-signal, then back down."""
        rise = np.minimum(t, duration_s - t)
        out: Signal = self.hz + self.drift_hz_per_s * rise
        return out


@dataclass(frozen=True)
class Case:
    """A scenario plus what the gate needs to know about its carriers."""

    scenario: ev.Scenario
    kind: Kind
    carriers: tuple[Carrier, ...] = ()
    onset_s: float = 0.0
    offset_s: float = float("inf")
    duration_s: float = field(default=0.0)

    @property
    def name(self) -> str:
        """The scenario's name."""
        return self.scenario.name


def _resonator(x: Signal, freq_hz: float, bw_hz: float) -> Signal:
    """Two-pole formant resonator with unity gain at DC (Klatt, 1980)."""
    r = np.exp(-np.pi * bw_hz / FS)
    a1 = 2.0 * r * np.cos(2.0 * np.pi * freq_hz / FS)
    a2 = -r * r
    gain = 1.0 - a1 - a2
    y = np.zeros_like(x)
    y1 = y2 = 0.0
    for i, sample in enumerate(x):
        y0 = gain * sample + a1 * y1 + a2 * y2
        y[i] = y0
        y2, y1 = y1, y0
    return y


def vowel(length: int, f0_hz: float, formants: tuple[float, float, float]) -> Signal:
    """One sustained vowel: constant pitch, three formants, 30 ms raised-cosine ends."""
    phase = np.arange(length) * f0_hz / FS
    pulses = np.zeros(length)
    pulses[1:][np.diff(np.floor(phase)) > 0] = 1.0
    pulses[0] = 1.0
    glottal = np.zeros(length)
    acc = 0.0
    for i, p in enumerate(pulses):
        acc = 0.9 * acc + p
        glottal[i] = acc
    shaped = glottal
    for freq, bw in zip(formants, FORMANT_BW_HZ, strict=True):
        shaped = _resonator(shaped, freq, bw)
    ramp = max(1, min(round(RAMP_S * FS), length // 2))
    envelope = np.ones(length)
    edge = 0.5 - 0.5 * np.cos(np.pi * (np.arange(ramp) + 0.5) / ramp)
    envelope[:ramp] = edge
    envelope[length - ramp :] = edge[::-1]
    return signals.normalise_rms(shaped * envelope)


def steady_vowels(duration_s: float, seed: int) -> Signal:
    """Sustained vowels of 300-600 ms with 100-400 ms gaps, unit RMS, SSB band.

    Each vowel has a random formant set from :data:`VOWELS` and a constant pitch drawn
    from 90-220 Hz: no drift or vibrato, which is the worst case for a tone detector.
    """
    n = round(duration_s * FS)
    rng = np.random.default_rng(seed)
    out = np.zeros(n)
    pos = round(rng.uniform(*GAP_S) * FS)
    while pos < n:
        length = round(rng.uniform(*VOWEL_S) * FS)
        f0 = float(rng.uniform(*F0_HZ))
        formants = VOWELS[int(rng.integers(0, len(VOWELS)))]
        end = min(n, pos + length)
        out[pos:end] = vowel(length, f0, formants)[: end - pos]
        pos = end + round(rng.uniform(*GAP_S) * FS)
    low, high = signals.SSB_PASSBAND_HZ
    return signals.normalise_rms(signals.band_limit(out, low, high, FS))


def carriers(
    duration_s: float,
    tones: tuple[Carrier, ...],
    onset_s: float = 0.0,
    offset_s: float = float("inf"),
) -> Signal:
    """Equal-amplitude carriers, gated on at ``onset_s`` and off at ``offset_s``.

    Unit RMS while on. The gate edges are 10 ms raised-cosine ramps.
    """
    n = round(duration_s * FS)
    t = np.arange(n) / FS
    total = np.zeros(n)
    for tone in tones:
        phase = 2.0 * np.pi * np.cumsum(tone.at(t, duration_s)) / FS
        total += np.sin(phase)
    ramp = CARRIER_RAMP_S
    rise = np.clip((t - onset_s) / ramp, 0.0, 1.0)
    fall = np.clip((offset_s - t) / ramp, 0.0, 1.0)
    gate = (0.5 - 0.5 * np.cos(np.pi * rise)) * (0.5 - 0.5 * np.cos(np.pi * fall))
    out: Signal = total * gate * np.sqrt(2.0 / len(tones))
    return out


def d53_cases(duration_s: float, seed_offset: int = 0) -> list[Case]:
    """WS5's six D5.3 scenarios; with ``seed_offset`` 0 they are :func:`dnr_eval.scenarios`.

    A non-zero offset gives the same scenarios built from other seeds (the hold-out set).
    """
    if seed_offset == 0:
        scen = ev.scenarios(duration_s)
    else:
        o = seed_offset
        voice = signals.voice_like(duration_s, seed=31 + o)
        white = signals.white_noise(duration_s, seed=32 + o)
        scen = [
            ev.Scenario("voice + white 5 dB", voice, white, 5.0),
            ev.Scenario(
                "voice + pink 5 dB", voice, signals.pink_noise(duration_s, seed=33 + o), 5.0
            ),
            ev.Scenario(
                "fading voice + white 5 dB",
                voice * signals.fading_envelope(duration_s, seed=34 + o),
                white,
                5.0,
            ),
            ev.Scenario(
                "voice + impulsive 5 dB",
                voice,
                signals.impulsive_noise(duration_s, seed=35 + o),
                5.0,
            ),
            ev.Scenario("CW 700 Hz + white 0 dB", signals.cw(duration_s), white, 0.0),
            ev.Scenario(
                "carrier 1 kHz + white 0 dB",
                signals.am_carrier(duration_s),
                white,
                0.0,
                stationary=True,
            ),
        ]
    out = [Case(s, Kind.D53, duration_s=duration_s) for s in scen]
    last = out[-1]
    out[-1] = Case(last.scenario, Kind.D53, (Carrier(1000.0),), duration_s=duration_s)
    return out


def robust_cases(duration_s: float, seed_offset: int = 0) -> list[Case]:
    """The seven robustness cases of the module docstring."""
    o = seed_offset
    d = duration_s
    white = signals.white_noise(d, seed=41 + o)
    one = (Carrier(1000.0),)
    two = (Carrier(700.0), Carrier(1500.0))
    three = (Carrier(750.0), Carrier(1400.0), Carrier(2100.0))
    drift = (Carrier(1000.0, DRIFT_HZ_PER_S),)
    on, off = ONSET_AT * d, OFFSET_AT * d
    voice = signals.voice_like(d, seed=42 + o)
    vowels = steady_vowels(d, seed=43 + o)
    pink = signals.pink_noise(d, seed=44 + o)

    def case(
        kind: Kind, scenario: ev.Scenario, tones: tuple[Carrier, ...] = (), **kw: float
    ) -> Case:
        return Case(scenario, kind, tones, duration_s=d, **kw)

    return [
        case(
            Kind.ONSET,
            ev.Scenario(
                "carrier on at 50 % + white 0 dB", carriers(d, one, onset_s=on), white, 0.0
            ),
            one,
            onset_s=on,
        ),
        case(
            Kind.OFFSET,
            ev.Scenario(
                "carrier off at 60 % + white 0 dB", carriers(d, one, offset_s=off), white, 0.0
            ),
            one,
            offset_s=off,
        ),
        case(
            Kind.TWO_CARRIERS,
            ev.Scenario("carriers 700 + 1500 Hz + white 0 dB", carriers(d, two), white, 0.0),
            two,
        ),
        case(
            Kind.CARRIERS_IN_VOICE,
            ev.Scenario(
                "voice + carriers 750/1400/2100 Hz + white 5 dB",
                voice + carriers(d, three),
                white,
                5.0,
            ),
            three,
        ),
        case(Kind.VOWELS, ev.Scenario("steady vowels + white 5 dB", vowels, white, 5.0)),
        case(Kind.VOWELS, ev.Scenario("steady vowels + pink 5 dB", vowels, pink, 5.0)),
        case(
            Kind.DRIFT,
            ev.Scenario("carrier drifting 5 Hz/s + white 0 dB", carriers(d, drift), white, 0.0),
            drift,
        ),
    ]


def all_cases(duration_s: float, seed_offset: int = 0) -> list[Case]:
    """D5.3 cases then robustness cases."""
    return [*d53_cases(duration_s, seed_offset), *robust_cases(duration_s, seed_offset)]
