"""Objective metrics for noise reducers, each with a known-answer test.

All metrics compare a *reference* (the clean signal) with a *processed* signal. Noise
reducers delay and scale the signal (the FT-991A DNR delays by about 31 samples plus its
pre-filter), so :func:`align` first finds the integer delay and the least-squares gain,
and the SNR-type metrics are computed after that compensation. A metric that rewarded a
gain change would be measuring a volume control.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ

if TYPE_CHECKING:
    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]

_EPS: Final = 1e-20
FRAME: Final = 256
"""Analysis frame, 21.3 ms at 12 kHz (inside the usual 15 to 30 ms speech range)."""
HOP: Final = 128
SEG_FLOOR_DB: Final = -10.0
SEG_CEILING_DB: Final = 35.0
LSD_FLOOR_DB: Final = -80.0
STABILITY_BLOCK: Final = 480
"""Block for power comparisons in :func:`stability_check`: 40 ms at 12 kHz."""


@dataclass(frozen=True)
class Alignment:
    """Delay (samples, processed lags reference) and gain that best map reference to processed."""

    delay: int
    gain: float


def align(reference: Signal, processed: Signal, max_delay: int = 256) -> Alignment:
    """Find the delay in ``0..max_delay`` and gain minimising ``|processed - g·reference|``.

    The delay maximises the cross-correlation; the gain is the least-squares fit at that
    delay. Only non-negative delays are searched: a causal processor cannot lead.
    """
    if len(reference) != len(processed):
        msg = f"lengths differ: {len(reference)} != {len(processed)}"
        raise ValueError(msg)
    n = len(reference)
    best_delay, best_score = 0, -np.inf
    for delay in range(min(max_delay, n - 1) + 1):
        ref = reference[: n - delay]
        score = float(np.dot(ref, processed[delay:])) / np.sqrt(float(np.dot(ref, ref)) + _EPS)
        if score > best_score:
            best_delay, best_score = delay, score
    ref = reference[: n - best_delay]
    gain = float(np.dot(ref, processed[best_delay:])) / (float(np.dot(ref, ref)) + _EPS)
    return Alignment(best_delay, gain)


def apply_alignment(reference: Signal, processed: Signal, alignment: Alignment) -> Signal:
    """Residual ``processed - gain·reference`` after removing the delay.

    The first ``delay`` samples of ``processed`` are dropped (they precede the reference).
    """
    d = alignment.delay
    return processed[d:] - alignment.gain * reference[: len(reference) - d]


def snr_db(reference: Signal, processed: Signal, alignment: Alignment | None = None) -> float:
    """SNR of ``processed`` against ``reference`` in dB, after delay and gain compensation.

    Signal power is that of the gain-scaled reference; noise is everything else. With
    ``alignment=None`` it is estimated by :func:`align`.
    """
    a = align(reference, processed) if alignment is None else alignment
    residual = apply_alignment(reference, processed, a)
    signal = a.gain * reference[: len(reference) - a.delay]
    ratio = (float(np.dot(signal, signal)) + _EPS) / (float(np.dot(residual, residual)) + _EPS)
    return 10.0 * float(np.log10(ratio))


def snr_gain_db(reference: Signal, noisy: Signal, processed: Signal) -> float:
    """SNR improvement: SNR(processed) minus SNR(noisy input), both aligned to ``reference``."""
    return snr_db(reference, processed) - snr_db(reference, noisy, Alignment(0, 1.0))


def _frames(x: Signal, frame: int = FRAME, hop: int = HOP) -> npt.NDArray[np.float64]:
    if len(x) < frame:
        msg = f"signal shorter than one frame ({len(x)} < {frame})"
        raise ValueError(msg)
    count = 1 + (len(x) - frame) // hop
    index = np.arange(frame)[None, :] + hop * np.arange(count)[:, None]
    framed: npt.NDArray[np.float64] = x[index]
    return framed


def segmental_snr_db(
    reference: Signal,
    processed: Signal,
    alignment: Alignment | None = None,
    *,
    activity_db: float = -40.0,
) -> float:
    """Segmental SNR (Quackenbush, Barnwell and Clements, 1988), aligned.

    Per frame SNR is clamped to ``[SEG_FLOOR_DB, SEG_CEILING_DB]`` (-10 to +35 dB) and
    averaged over frames whose reference energy is within ``activity_db`` of the loudest
    frame (speech-active frames), so silent gaps do not dominate.
    """
    a = align(reference, processed) if alignment is None else alignment
    signal = a.gain * reference[: len(reference) - a.delay]
    residual = apply_alignment(reference, processed, a)
    sig_e = np.sum(np.square(_frames(signal)), axis=1)
    res_e = np.sum(np.square(_frames(residual)), axis=1)
    active = sig_e >= sig_e.max() * 10.0 ** (activity_db / 10.0)
    per_frame = 10.0 * np.log10((sig_e[active] + _EPS) / (res_e[active] + _EPS))
    return float(np.mean(np.clip(per_frame, SEG_FLOOR_DB, SEG_CEILING_DB)))


def power_spectrogram(x: Signal, frame: int = FRAME, hop: int = HOP) -> npt.NDArray[np.float64]:
    """Hann-windowed short-time power spectrum, shape (frames, frame // 2 + 1)."""
    frames = _frames(x, frame, hop) * np.hanning(frame)[None, :]
    power: npt.NDArray[np.float64] = np.square(np.abs(np.fft.rfft(frames, axis=1)))
    return power


def log_spectral_distance_db(
    reference: Signal,
    processed: Signal,
    alignment: Alignment | None = None,
    *,
    band_hz: tuple[float, float] = (100.0, 3000.0),
    activity_db: float = -40.0,
) -> float:
    """Mean log-spectral distance (RMS over frequency of the dB difference, averaged over frames).

    Computed between the aligned, gain-compensated reference and the processed signal,
    within ``band_hz``, over the reference's active frames (as in
    :func:`segmental_snr_db`). Each spectrogram is floored ``LSD_FLOOR_DB`` below its
    own peak so that empty bins do not produce infinities.
    """
    a = align(reference, processed) if alignment is None else alignment
    ref = a.gain * reference[: len(reference) - a.delay]
    proc = processed[a.delay :]
    freqs = np.fft.rfftfreq(FRAME, 1.0 / SAMPLE_RATE_HZ)
    band = (freqs >= band_hz[0]) & (freqs <= band_hz[1])

    def to_db(x: Signal) -> npt.NDArray[np.float64]:
        p = power_spectrogram(x)[:, band]
        level: npt.NDArray[np.float64] = 10.0 * np.log10(
            np.maximum(p, p.max() * 10.0 ** (LSD_FLOOR_DB / 10.0) + _EPS)
        )
        return level

    energy = np.sum(np.square(_frames(ref)), axis=1)
    active = energy >= energy.max() * 10.0 ** (activity_db / 10.0)
    diff = (to_db(ref) - to_db(proc))[active]
    return float(np.mean(np.sqrt(np.mean(np.square(diff), axis=1))))


def convergence_time_s(
    error: Signal,
    *,
    fs: int = SAMPLE_RATE_HZ,
    tolerance_db: float = 3.0,
    block: int = 480,
    tail_fraction: float = 0.2,
) -> float:
    """Time until the short-term power of ``error`` settles within ``tolerance_db`` of its end.

    Power is measured in non-overlapping blocks (40 ms by default). The settled value is
    the median block power over the last ``tail_fraction`` of the signal. The result is
    the start time of the first block after which every block stays within tolerance
    (0.0 if it never leaves the tolerance band).
    """
    count = len(error) // block
    if count < 2:  # noqa: PLR2004 - need a settled tail and at least one other block
        msg = f"need at least two blocks of {block} samples"
        raise ValueError(msg)
    power = np.mean(np.square(error[: count * block].reshape(count, block)), axis=1)
    level = 10.0 * np.log10(power + _EPS)
    settled = float(np.median(level[-max(1, int(count * tail_fraction)) :]))
    outside = np.nonzero(np.abs(level - settled) > tolerance_db)[0]
    first_settled = 0 if len(outside) == 0 else int(outside[-1]) + 1
    return first_settled * block / fs


KURTOSIS_BAND_HZ: Final = (100.0, 3000.0)
"""Band for the residual-tone indicator: the receive audio passband (as for the LSD)."""


def tf_kurtosis(x: Signal) -> float:
    """Kurtosis (not excess) of the short-time power values over the time-frequency plane.

    Each frequency bin is first divided by its own mean power over time, so a coloured but
    steady noise (pink, or white after a fixed filter) scores like white noise and only
    fluctuations count. For Gaussian noise each normalised value is then exponentially
    distributed, whose kurtosis is 9. Isolated short-lived spectral peaks ("musical
    noise", "watery" residual tones) make the distribution heavier-tailed and raise it.
    Only bins inside :data:`KURTOSIS_BAND_HZ` count.
    """
    freqs = np.fft.rfftfreq(FRAME, 1.0 / SAMPLE_RATE_HZ)
    band = (freqs >= KURTOSIS_BAND_HZ[0]) & (freqs <= KURTOSIS_BAND_HZ[1])
    spec = power_spectrogram(x)[:, band]
    p = (spec / (spec.mean(axis=0, keepdims=True) + _EPS)).ravel()
    centred = p - p.mean()
    var = float(np.mean(np.square(centred)))
    return float(np.mean(centred**4)) / (var * var + _EPS)


def kurtosis_ratio(noise_in: Signal, noise_out: Signal) -> float:
    """Residual-tone ("watery") indicator: kurtosis ratio of output to input noise.

    Uemura, Takahashi, Saruwatari, Shikano and Kondo (IWAENC 2008) showed that musical
    noise correlates with the growth of the kurtosis of the noise power spectrum. Feed
    the noise-only input and the processor's output for that noise-only input. 1.0 means
    no added tonality; larger is more "watery". It is a relative indicator, not a
    perceptual score.
    """
    return tf_kurtosis(noise_out) / tf_kurtosis(noise_in)


@dataclass(frozen=True)
class Stability:
    """Outcome of :func:`stability_check`."""

    finite: bool
    peak_gain_db: float
    clip_fraction: float
    diverged: bool


def stability_check(
    input_signal: Signal,
    output: Signal,
    clip_level: float,
    *,
    max_gain_db: float = 20.0,
    max_clip_fraction: float = 0.01,
) -> Stability:
    """Decide whether a processor diverged on a (typically full-scale) input.

    It diverged if the output is not finite, if any 40 ms block of output is more than
    ``max_gain_db`` louder than the same block of input (blocks with input more than
    60 dB below the input's peak block are skipped), or if more than ``max_clip_fraction``
    of output samples sit at the processor's internal clip level (an LMS that runs into
    its clip is no longer adapting; it is oscillating).
    """
    finite = bool(np.all(np.isfinite(output)))
    if not finite:
        return Stability(finite=False, peak_gain_db=np.inf, clip_fraction=1.0, diverged=True)
    block = STABILITY_BLOCK
    count = len(output) // block
    if count == 0:
        count, block = 1, len(output)
    pin = np.mean(np.square(input_signal[: count * block].reshape(count, block)), axis=1)
    pout = np.mean(np.square(output[: count * block].reshape(count, block)), axis=1)
    live = pin >= pin.max() * 1e-6
    gain = 10.0 * np.log10((pout[live] + _EPS) / (pin[live] + _EPS))
    peak = float(gain.max())  # the loudest input block is always live
    clip_fraction = float(np.mean(np.abs(output) >= clip_level * (1.0 - 1e-6)))
    diverged = peak > max_gain_db or clip_fraction > max_clip_fraction
    return Stability(finite=True, peak_gain_db=peak, clip_fraction=clip_fraction, diverged=diverged)
