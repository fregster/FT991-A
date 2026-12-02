"""Synthetic, licence-clean test signals at the FT-991A audio-chain rate.

Every signal is generated here from a seed. Nothing is recorded or downloaded, so the
signals carry no third-party rights and every run is reproducible. Amplitudes are in
*converter units*: 1.0 is the full scale of the 24-bit codec after the DSP's 2^-23
conversion (``analysis/dsp/NOTES.md`` §10.3). The level actually reaching the DNR after
the demodulator is not known statically [unverified], so evaluations sweep it.

Clean signals are returned at unit RMS (``normalise_rms``) unless stated otherwise; scale
them with :func:`mix_at_snr` or by hand.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ

if TYPE_CHECKING:
    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

SSB_PASSBAND_HZ: Final = (300.0, 2700.0)
"""Nominal SSB audio passband used to band-limit the voice-like signal."""

# Vowel formants (F1, F2, F3) in Hz and bandwidths: classic averages for an adult voice
# (Peterson and Barney, 1952). Values are physical constants of speech, not data.
_VOWELS: Final = (
    (730.0, 1090.0, 2440.0),  # /a/
    (270.0, 2290.0, 3010.0),  # /i/
    (300.0, 870.0, 2240.0),  # /u/
    (530.0, 1840.0, 2480.0),  # /e/
    (570.0, 840.0, 2410.0),  # /o/
)
_FORMANT_BW_HZ: Final = (90.0, 110.0, 170.0)

# International Morse code for the characters used by :func:`cw`.
_MORSE: Final = {
    "C": "-.-.",
    "Q": "--.-",
    "D": "-..",
    "E": ".",
    "T": "-",
    "S": "...",
    "1": ".----",
    "2": "..---",
    "3": "...--",
}


def _n(duration_s: float, fs: int) -> int:
    n = round(duration_s * fs)
    if n <= 0:
        msg = f"duration must give at least one sample, got {duration_s} s"
        raise ValueError(msg)
    return n


def rms(x: Signal) -> float:
    """Root-mean-square value of ``x``."""
    return float(np.sqrt(np.mean(np.square(x))))


def normalise_rms(x: Signal, target: float = 1.0) -> Signal:
    """Scale ``x`` to the given RMS. A silent input is returned unchanged."""
    level = rms(x)
    if level == 0.0:
        return x.copy()
    return x * (target / level)


def band_limit(x: Signal, low_hz: float, high_hz: float, fs: int = SAMPLE_RATE_HZ) -> Signal:
    """Ideal (brick-wall, zero-phase) band-pass by FFT masking."""
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / fs)
    spectrum[(freqs < low_hz) | (freqs > high_hz)] = 0.0
    return np.fft.irfft(spectrum, n=len(x))


def white_noise(duration_s: float, seed: int, fs: int = SAMPLE_RATE_HZ) -> Signal:
    """Gaussian white noise at unit RMS (expected)."""
    return np.random.default_rng(seed).standard_normal(_n(duration_s, fs))


def pink_noise(duration_s: float, seed: int, fs: int = SAMPLE_RATE_HZ) -> Signal:
    """Gaussian noise with a 1/f power spectrum (-3 dB/octave), normalised to unit RMS.

    White noise is shaped in the frequency domain by 1/sqrt(f); the DC bin is removed.
    """
    n = _n(duration_s, fs)
    spectrum = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    shaping = np.zeros_like(freqs)
    shaping[1:] = 1.0 / np.sqrt(freqs[1:])
    return normalise_rms(np.fft.irfft(spectrum * shaping, n=n))


def impulsive_noise(
    duration_s: float,
    seed: int,
    rate_hz: float = 50.0,
    decay_ms: float = 0.5,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """Impulsive (ignition/static-crash-like) noise: Poisson clicks with random sign.

    Each click is a decaying exponential (time constant ``decay_ms``) with a Rayleigh
    amplitude. The result is normalised to unit RMS; its peak-to-RMS ratio is high,
    which is what stresses an un-normalised LMS.
    """
    n = _n(duration_s, fs)
    rng = np.random.default_rng(seed)
    count = rng.poisson(rate_hz * n / fs)
    impulses = np.zeros(n)
    positions = rng.integers(0, n, size=count)
    np.add.at(impulses, positions, rng.rayleigh(1.0, count) * rng.choice((-1.0, 1.0), count))
    tau = decay_ms * 1e-3 * fs
    kernel = np.exp(-np.arange(int(np.ceil(8.0 * tau)) + 1) / tau)
    return normalise_rms(np.convolve(impulses, kernel)[:n])


def tone(
    duration_s: float,
    freq_hz: float,
    amplitude: float = 1.0,
    phase: float = 0.0,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A sine tone (``amplitude`` is the peak value)."""
    t = np.arange(_n(duration_s, fs)) / fs
    return amplitude * np.sin(2.0 * np.pi * freq_hz * t + phase)


def am_carrier(
    duration_s: float,
    carrier_hz: float = 1000.0,
    mod_hz: float = 0.0,
    mod_index: float = 0.0,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A steady carrier as heard in the audio (a heterodyne), optionally amplitude modulated.

    With the defaults it is a pure tone: the hardest case for a line enhancer's memory,
    because the weights converge to a sharp resonance.
    """
    t = np.arange(_n(duration_s, fs)) / fs
    envelope = 1.0 + mod_index * np.sin(2.0 * np.pi * mod_hz * t)
    return normalise_rms(envelope * np.sin(2.0 * np.pi * carrier_hz * t))


def keying_envelope(
    pattern: str,
    wpm: float = 20.0,
    rise_ms: float = 5.0,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A Morse keying envelope (0..1) with raised-cosine edges.

    ``pattern`` is plain text using the characters in ``_MORSE`` and spaces. Timing is
    PARIS: one dot is 1.2/wpm seconds; gaps are 1 (element), 3 (letter), 7 (word) dots.
    """
    dot = round(1.2 / wpm * fs)
    units: list[int] = []
    for word in pattern.upper().split():
        for letter in word:
            for element in _MORSE[letter]:
                units.extend([1] * (dot if element == "." else 3 * dot))
                units.extend([0] * dot)
            units.extend([0] * (2 * dot))
        units.extend([0] * (4 * dot))
    keyed = np.asarray(units, dtype=np.float64)
    rise = max(1, round(rise_ms * 1e-3 * fs))
    edge = 0.5 - 0.5 * np.cos(np.pi * np.arange(1, rise + 1) / (rise + 1))
    kernel = np.diff(np.concatenate(([0.0], edge, [1.0])))
    shaped: Signal = np.clip(np.convolve(keyed, kernel)[: len(keyed)], 0.0, 1.0)
    return shaped


def cw(
    duration_s: float,
    pitch_hz: float = 700.0,
    wpm: float = 20.0,
    text: str = "CQ TEST DE 1",
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A CW signal: ``text`` keyed at ``wpm`` on a ``pitch_hz`` tone, repeated to fill.

    The tone has unit peak amplitude during key-down (it is *not* RMS-normalised, so key-up
    gaps stay silent and key-down level is the same for every pattern).
    """
    n = _n(duration_s, fs)
    env = keying_envelope(text, wpm=wpm, fs=fs)
    env = np.tile(env, int(np.ceil(n / len(env))))[:n]
    return env * tone(duration_s, pitch_hz, fs=fs)


def _resonator(x: Signal, freq_hz: float, bw_hz: float, fs: int) -> Signal:
    """Two-pole resonator (Klatt 1980 formant section) with unity gain at DC."""
    r = np.exp(-np.pi * bw_hz / fs)
    a1 = 2.0 * r * np.cos(2.0 * np.pi * freq_hz / fs)
    a2 = -r * r
    gain = 1.0 - a1 - a2
    y = np.zeros_like(x)
    y1 = y2 = 0.0
    for i, sample in enumerate(x):
        y0 = gain * sample + a1 * y1 + a2 * y2
        y[i] = y0
        y2, y1 = y1, y0
    return y


def voice_like(
    duration_s: float,
    seed: int,
    f0_hz: float = 120.0,
    syllable_hz: float = 4.0,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """Voice-like SSB audio: a formant-filtered glottal pulse train with syllabic gaps.

    A source-filter model (Fant 1960; Klatt 1980):

    - source: an impulse train at a pitch that drifts around ``f0_hz`` (+/-15 %, slow
      random walk plus 5 Hz vibrato), passed through a one-pole glottal low-pass;
    - filter: three formant resonators, with a new random vowel per syllable;
    - envelope: syllables at about ``syllable_hz`` with raised-cosine shape, and a pause
      of 0.4 to 0.8 s after every 3 to 6 syllables (talk-spurts, so noise-only stretches exist);
    - band-limited to the SSB passband and normalised to unit RMS over the whole signal.

    It is not intelligible speech. It has speech's spectral envelope, harmonic structure,
    pitch movement and on/off statistics, which is what the noise reducers react to.
    """
    n = _n(duration_s, fs)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fs

    walk = np.cumsum(rng.standard_normal(n)) / np.sqrt(fs * 4.0)
    walk = np.clip(walk - walk.mean(), -0.15, 0.15)
    f0 = f0_hz * (1.0 + walk + 0.02 * np.sin(2.0 * np.pi * 5.0 * t))
    phase = np.cumsum(f0 / fs)
    source = np.zeros(n)
    source[1:][np.diff(np.floor(phase)) > 0] = 1.0
    glottal = np.zeros(n)
    acc = 0.0
    for i, pulse in enumerate(source):
        acc = 0.9 * acc + pulse
        glottal[i] = acc

    envelope = np.zeros(n)
    vowel_index = np.zeros(n, dtype=np.int64)
    pos = 0
    while pos < n:
        for _ in range(int(rng.integers(3, 7))):
            length = round(fs / syllable_hz * rng.uniform(0.7, 1.3))
            end = min(n, pos + length)
            k = np.arange(end - pos)
            envelope[pos:end] = np.sin(np.pi * (k + 0.5) / length) ** 2
            vowel_index[pos:end] = rng.integers(0, len(_VOWELS))
            pos = end
        pos += round(fs * rng.uniform(0.4, 0.8))

    voiced = np.zeros(n)
    for v, formants in enumerate(_VOWELS):
        mask = vowel_index == v
        shaped = glottal
        for freq, bw in zip(formants, _FORMANT_BW_HZ, strict=True):
            shaped = _resonator(shaped, freq, bw, fs)
        voiced[mask] = shaped[mask]
    low, high = SSB_PASSBAND_HZ
    return normalise_rms(band_limit(voiced * envelope, low, high, fs))


def fading_envelope(
    duration_s: float,
    seed: int,
    doppler_hz: float = 0.5,
    fs: int = SAMPLE_RATE_HZ,
) -> Signal:
    """A Rayleigh flat-fading (QSB) amplitude envelope with unit mean power.

    The magnitude of complex Gaussian noise low-passed to ``doppler_hz`` (an ideal FFT
    low-pass, which approximates the Watterson/Clarke model for slow HF fading).
    """
    n = _n(duration_s, fs)
    rng = np.random.default_rng(seed)
    gains = []
    for _ in range(2):
        spectrum = np.fft.rfft(rng.standard_normal(n))
        spectrum[np.fft.rfftfreq(n, 1.0 / fs) > doppler_hz] = 0.0
        gains.append(np.fft.irfft(spectrum, n=n))
    envelope: Signal = np.hypot(gains[0], gains[1])
    return envelope / float(np.sqrt(np.mean(np.square(envelope))))


def mix_at_snr(clean: Signal, noise: Signal, snr_db: float) -> tuple[Signal, Signal]:
    """Scale ``noise`` so that ``clean`` + noise has the given SNR over the full band.

    Returns ``(noisy, scaled_noise)``. ``clean`` keeps its level.
    """
    if len(clean) != len(noise):
        msg = f"clean and noise lengths differ: {len(clean)} != {len(noise)}"
        raise ValueError(msg)
    scale = rms(clean) / (rms(noise) * 10.0 ** (snr_db / 20.0))
    scaled = noise * scale
    return clean + scaled, scaled
