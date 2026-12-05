"""CW decoder reference model (WS5 D5.6, plan C1): the specification for the C2 kernel.

A textbook decoder, written for this project (``analysis/dsp/cw_decode.md`` §4.2). The
FTDX101's bandwidth steps (25/50/100/250 Hz) are taken as parameter ideas only; no Yaesu
code or table is used, and the Morse table is :mod:`ft991a_lab.morse` (ITU-R M.1677-1).
Arithmetic is float64 (numpy for the front end, Python floats per sample); C2 fixes the
float32 order and states its tolerance against this model. The defaults below were tuned
on the development set only (``lab/reports/cwdec-dev.md``).

The model takes 12 kHz audio in blocks of any length (the chain delivers 48 samples) and
gives the same output for every block size (:meth:`CwDecoder.process`).

**1. Decimating band-pass, 12 kHz to 1 kHz.** Three cascaded 12-sample boxcars (a 34-tap
FIR, the impulse response of a third-order CIC decimator; Hogenauer 1981), whose nulls fall
on every multiple of 1 kHz, the frequencies that alias onto the pitch. The taps are rotated
to the pitch, ``c[k] = h[k] exp(+j 2 pi f_p k / fs)``, so the filter is a complex band-pass
on the real input and only every 12th output is computed: 4 outputs per block, 2 x 34 real
MACs each, with no mixer at 12 kHz. A rotation at 1 kHz by the pitch plus the AFC offset
then puts the tone at 0 Hz. The pass band is +-250 Hz within 2.8 dB.

**2. AFC and spectral squelch.** Every 32 decimated samples (32 ms), a Hann-windowed
32-point FFT of the baseband before the AFC rotation is equalised for the decimator's
response (:func:`afc_equaliser`) and averaged into a power spectrum (weight
``AFC_SMOOTHING``). With AFC on, if the largest bin within +-``afc_span_hz`` exceeds the
mean of the other bins by ``afc_margin_db``, the offset moves halfway to it (refined by a
parabola). The **squelch** opens while the bin at the current offset exceeds the mean of the
others by ``squelch_db`` (1 dB of hysteresis): a CW tone is a sustained narrow line, noise
is flat, so this separates them far better than an envelope level ratio.

**3. Channel filter.** A 4th-order Butterworth low-pass at ``bw_hz / 2`` (two-sided width
``bw_hz``), designed at run time by the bilinear transform with pre-warping (two RBJ
low-pass sections, Q = 0.5412 and 1.3066; Bristow-Johnson, "Audio EQ cookbook").

**4. Detector (round 2: built for fading).** A coherent one-pole low-pass on the complex
baseband (time constant ``coherent_tau`` of the dot, about a quarter of the matched
filter's length, so it narrows the noise before the magnitude without smearing the
edges), then ``|z|`` and a moving average over ``smoothing`` of the dot (at most 40 ms).

The noise floor and the signal peak are tracked separately, with different time
constants:

- the **noise** learns only in gaps, and only once a mark's smoothed tail has gone (one
  average length plus 5 ms), with 0.3 s; a key-down far longer than any mark (a carrier)
  creeps into it with 5 s. Round 1 let the noise creep during every mark, which at high
  SNR held it at 2-3 times the true floor;
- the **mark level** follows the envelope while it is above the threshold or the key is
  down (5 ms up, 30 ms down) and relaxes towards the noise in gaps (1 s).

Key-up is below ``noise + (threshold - hysteresis / 2) (mark - noise)``, relative to the
mark being measured. Key-down is above the lower of ``noise + (threshold + hysteresis / 2)
(mark - noise)`` and ``onset_ratio`` times the noise, so a mark that has faded since the
previous one is still caught. A mark caught low is then re-dated: if the envelope later
crosses the usual key-down level, its start moves to that crossing; if it never does (a
faded mark), its start moves by the ramp of the moving average between the onset height
and the usual height. The gap before it moves by the same amount, so both are measured
as they would be at the usual level. Everything needs the squelch open and the mark level
``level_db`` over the noise. A change of key state counts once it has lasted ``debounce``
of a dot (5 to 12 ms) and is dated back to where it began; a gap is reported together
with the mark that ends it.

**5. Timing.** Marks go into a 12-entry history; two-means clustering gives the dot and
dash when the centres differ by 1.8 times or more, otherwise the single centre updates the
nearer one. Once warm, a mark is learnt as at most 1.5 dashes, so one overlong mark (two
dashes run together) cannot become the dash cluster. A mark is a dash above the geometric
mean of the two (during warm-up, above two element gaps). A gap shorter than the character
threshold, or than two units, is an element gap; their median (once there are three) is
the element gap, and the character threshold is twice that. The two-unit escape lets a
too-short element gap (learnt from one noise dropout) recover, instead of locking every
real element gap out of the history. Longer gaps go into a second history, in units of
the current speed (so a hand-sent speed drift does not smear the clusters), whose two-means
split places the word threshold at the harmonic mean of the centres (with a jitter
proportional to the gap, as in a hand-sent fist, both sides are then equally likely to be
misread), so Farnsworth spacing is followed. A mark over 2.5 dashes clears the character
(a carrier, a tune-up).

The speed is ``1200 / u`` WPM with ``u = (dot + dash / 2 + 1.5 element gap) / 4``: a
threshold that sits low lengthens every mark and shortens every gap by the same amount,
and ``dot + gap`` and ``dash + gap`` (2 and 4 units) are free of it.

**6. Acquisition and characters.** A new signal is decoded *cold*: elements and gaps are
buffered until 8 marks and 3 long gaps have been learnt, then the buffer is decoded with
the settled timing in one go. After that each element is added to the current character
(at most 16); a character is emitted as soon as the gap reaches the character threshold,
and a space once it reaches the word threshold. A run that defines no character (two
characters whose gap was misread) is split once at its longest element gap
(:func:`split_decode`); if a part is still undefined, nothing is printed. After 3 s of
closed squelch the next signal is acquired cold again.

**7. Decode quality.** Every mark is graded against its cluster centre (dot or dash) and
every element gap against the element gap: within a factor ``quality_tolerance`` it fits.
:attr:`CwDecoder.quality` is a running average of the fits (weight ``quality_rate``), and
characters are printed only while it is at least ``quality_min``. Real CW keeps it near 1;
noise that has opened the squelch near the decoding threshold gives durations that fit no
cluster, so the decoder stays silent instead of printing garbage. The cold-start buffer is
graded as a whole before it is decoded, so its first characters are judged too.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import SAMPLE_RATE_HZ, morse

if TYPE_CHECKING:
    import numpy.typing as npt

    Signal = npt.NDArray[np.float64]
    Complex = npt.NDArray[np.complex128]

DECIMATION: Final = 12
RATE_HZ: Final = SAMPLE_RATE_HZ // DECIMATION
"""Decimated rate: 1 kHz, so one sample is 1 ms."""
BOXCAR: Final = 12
STAGES: Final = 3
TAPS: Final = STAGES * (BOXCAR - 1) + 1
BW_STEPS_HZ: Final = (25.0, 50.0, 100.0, 250.0)
BUTTERWORTH_Q: Final = (0.5411961, 1.3065630)
"""Section Qs of a 4th-order Butterworth: 1 / (2 cos(pi/8)), 1 / (2 cos(3 pi/8))."""
AFC_FFT: Final = 32
AFC_SMOOTHING: Final = 0.25
"""Weight of a new frame in the averaged AFC spectrum (about 4 frames, 128 ms)."""
AVERAGE_MAX: Final = 40
"""Longest envelope moving average, in decimated samples (40 ms)."""
SETTLE_MS: Final = 64
"""Decimated samples before the trackers start (the filters' start-up transient)."""
HISTORY: Final = 12
DOT_RANGE_MS: Final = (24.0, 240.0)
"""Dot estimate limits: 50 WPM to 5 WPM."""
INITIAL_DOT_MS: Final = 40.0
"""Starting dot estimate (30 WPM)."""
MIN_DEBOUNCE_MS: Final = 5
"""At least this long: a 4 ms block then holds at most one key transition."""
MAX_DEBOUNCE_MS: Final = 12
"""At most this long, so a wrong (long) dot estimate cannot swallow real gaps."""
WARM_MARKS: Final = 8
"""Marks learnt before warm-up; until then a dash is longer than two element gaps."""
WARM_LONG_GAPS: Final = 3
MIN_SHORT_GAPS: Final = 3
NOISE_GUARD_MS: Final = 5
"""After a mark's smoothed tail (one average length), wait this long before noise learns."""
"""Short gaps before the element gap moves from its initial estimate."""
MAX_EVENTS: Final = 48
"""Elements and gaps buffered while cold; a full buffer forces the decoder warm."""
RESET: Final = 0.0
"""Buffered event that clears the pattern (a mark too long, or cut by the squelch)."""
COOL_MS: Final = 3000
"""After the squelch has been closed this long, the next signal is acquired afresh."""
TWO_CLUSTER_RATIO: Final = 1.8
GAP_CLUSTER_RATIO: Final = 1.6
MAX_PATTERN: Final = 8
MAX_ELEMENTS: Final = 2 * MAX_PATTERN
"""Elements held for one character; a longer run (a stuck or noisy key) is dropped."""
MAX_MARK_DASHES: Final = 2.5
QUALITY_START: Final = 0.5
MARK_STEP: Final = 1.5
"""Once warm, a mark is learnt as at most this many dashes."""
LONG_GAP_CAP_UNITS: Final = 20.0
"""Gaps longer than this many units (pauses) are not added to the gap history."""


@dataclass(frozen=True)
class Config:
    """Decoder settings. The first four are the user's; the rest are lab tunables."""

    pitch_hz: float = 700.0
    bw_hz: float = 100.0
    afc: bool = True
    squelch_db: float = 5.0
    level_db: float = 3.0
    threshold: float = 0.55
    hysteresis: float = 0.2
    noise_space_s: float = 0.3
    noise_mark_s: float = 5.0
    smoothing: float = 0.6
    mark_ms: float = 30.0
    mark_rise_ms: float = 5.0
    mark_release_s: float = 1.0
    debounce: float = 0.25
    afc_span_hz: float = 150.0
    afc_margin_db: float = 6.0
    onset_ratio: float = 2.0
    coherent_tau: float = 0.15
    quality_min: float = 0.7
    quality_tolerance: float = 1.5
    quality_rate: float = 0.1


@dataclass(frozen=True)
class Emission:
    """A decoded token (or a word space) and the time it was emitted, in seconds."""

    token: str
    time_s: float


def decimator_taps() -> Signal:
    """The 34-tap low-pass prototype (three 12-sample boxcars), unity gain at 0 Hz."""
    h = np.ones(BOXCAR)
    for _ in range(STAGES - 1):
        h = np.convolve(h, np.ones(BOXCAR))
    taps: Signal = h / h.sum()
    return taps


def bandpass_taps(pitch_hz: float) -> Complex:
    """The prototype rotated to the pitch: a complex band-pass for the real input."""
    k = np.arange(TAPS)
    rotation = np.exp(2j * np.pi * pitch_hz * k / SAMPLE_RATE_HZ)
    c: Complex = np.asarray(decimator_taps() * rotation, dtype=np.complex128)
    return c


def afc_equaliser() -> Signal:
    """Per-bin weights that undo the decimator's power response in the AFC spectrum.

    Bin ``k`` of the 32-point FFT is at ``k * 1000 / 32`` Hz from the pitch (negative
    frequencies from bin 16 up). With them, white noise gives a flat averaged spectrum, so
    the squelch's bin-against-the-rest comparison is unbiased.
    """
    f = np.fft.fftfreq(AFC_FFT, 1.0 / RATE_HZ)
    k = np.arange(TAPS)
    response = np.exp(-2j * np.pi * np.outer(f, k) / SAMPLE_RATE_HZ) @ decimator_taps()
    weights: Signal = 1.0 / np.abs(response) ** 2
    return weights


def lowpass_sections(bw_hz: float) -> tuple[tuple[float, ...], ...]:
    """Two biquads ``(b0, b1, b2, a1, a2)`` (a0 = 1) for the channel filter at 1 kHz."""
    if bw_hz not in BW_STEPS_HZ:
        msg = f"bandwidth must be one of {BW_STEPS_HZ}, got {bw_hz}"
        raise ValueError(msg)
    w0 = 2.0 * math.pi * (bw_hz / 2.0) / RATE_HZ
    cos_w0 = math.cos(w0)
    sections = []
    for q in BUTTERWORTH_Q:
        alpha = math.sin(w0) / (2.0 * q)
        a0 = 1.0 + alpha
        b0 = (1.0 - cos_w0) / 2.0 / a0
        sections.append((b0, 2.0 * b0, b0, -2.0 * cos_w0 / a0, (1.0 - alpha) / a0))
    return tuple(sections)


def _others(power: Signal, centre: int) -> float:
    """Mean power of the AFC bins outside ``centre - 1 .. centre + 1``."""
    near = sum(float(power[(centre + d) % AFC_FFT]) for d in (-1, 0, 1))
    return (float(power.sum()) - near) / (AFC_FFT - 3)


def _coef(time_constant_samples: float) -> float:
    """One-pole smoothing weight for a time constant in decimated samples."""
    return 1.0 - math.exp(-1.0 / time_constant_samples)


def median(values: list[float]) -> float:
    """Median of a non-empty list (the mean of the middle two for an even count)."""
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else 0.5 * (ordered[mid - 1] + ordered[mid])


def harmonic(low: float, high: float) -> float:
    """Threshold between two clusters whose spread is proportional to their size.

    With a relative jitter ``s`` on both, ``(x - low) / (s low) = (high - x) / (s high)``
    gives ``x = 2 low high / (low + high)``: a hand-sent gap is as likely to be misread
    from either side.
    """
    return 2.0 * low * high / (low + high)


def two_means(values: list[float]) -> tuple[float, float]:
    """Centres of a two-cluster split of ``values`` (three iterations from min and max).

    If every value lies on one side of the split, that side's centre is returned for
    both (the caller compares the ratio of the centres).
    """
    low, high = min(values), max(values)
    for _ in range(3):
        split = 0.5 * (low + high)
        below = [v for v in values if v <= split]
        above = [v for v in values if v > split]
        low = sum(below) / len(below)
        high = sum(above) / len(above) if above else low
    return low, high


@dataclass
class _Timing:
    """Dot/dash and gap clustering (section 5 of the module docstring)."""

    dot: float = INITIAL_DOT_MS
    dash: float = 3.0 * INITIAL_DOT_MS
    element_gap: float = INITIAL_DOT_MS
    word_units: float = 5.0
    """Word threshold in units of the current speed (:attr:`unit`)."""
    marks: list[float] = field(default_factory=list)
    short_gaps: list[float] = field(default_factory=list)
    long_gaps: list[float] = field(default_factory=list)

    @property
    def unit(self) -> float:
        return 0.5 * (self.dot + self.dash / 3.0)

    @property
    def speed_unit(self) -> float:
        """The unit free of a threshold bias (marks and gaps biased in opposite ways)."""
        return (self.dot + 0.5 * self.dash + 1.5 * self.element_gap) / 4.0

    @property
    def word_gap(self) -> float:
        return self.word_units * self.unit

    @property
    def char_gap(self) -> float:
        return 2.0 * self.element_gap

    def is_dash(self, mark: float) -> bool:
        if len(self.marks) < WARM_MARKS and len(self.short_gaps) >= 2:  # noqa: PLR2004
            return mark > 2.0 * self.element_gap
        return mark > math.sqrt(self.dot * self.dash)

    def learn_mark(self, mark: float) -> None:
        if len(self.marks) >= WARM_MARKS:
            # One overlong mark (two dashes run together) must not become the dash
            # cluster; a real speed change still gets through in a few marks.
            mark = min(mark, MARK_STEP * self.dash)
        self.marks = [*self.marks[-(HISTORY - 1) :], mark]
        low, high = two_means(self.marks)
        if high >= TWO_CLUSTER_RATIO * low:
            self.dot, self.dash = low, high
        elif not self.is_dash(low):
            self.dot = low
            self.dash = max(self.dash, 3.0 * low) if self.dash >= 2.0 * low else 3.0 * low
        else:
            self.dash = high
            self.dot = min(self.dot, high / 3.0) if self.dot <= high / 2.0 else high / 3.0
        lo, hi = DOT_RANGE_MS
        self.dot = min(max(self.dot, lo), hi)
        self.dash = min(max(self.dash, 2.0 * self.dot), 5.0 * self.dot)

    def learn_gap(self, gap: float) -> None:
        if gap < max(self.char_gap, 2.0 * self.unit):
            self.short_gaps = [*self.short_gaps[-(HISTORY - 1) :], gap]
            if len(self.short_gaps) >= MIN_SHORT_GAPS:
                lo, hi = DOT_RANGE_MS
                self.element_gap = min(max(median(self.short_gaps), lo), hi)
        elif gap <= LONG_GAP_CAP_UNITS * self.element_gap:
            self.long_gaps = [*self.long_gaps[-(HISTORY - 1) :], gap / self.unit]
        self._update_word_gap()

    def _update_word_gap(self) -> None:
        u = self.unit
        floor = 5.0 * self.element_gap / u
        if len(self.long_gaps) < 3:  # noqa: PLR2004 (too few gaps to cluster)
            self.word_units = floor
            return
        low, high = two_means(self.long_gaps)
        if high >= GAP_CLUSTER_RATIO * low:
            self.word_units = max(harmonic(low, high), (self.char_gap + self.element_gap) / u)
        else:
            self.word_units = max(floor, 5.0 / 3.0 * low)


class CwDecoder:
    """The streaming decoder: feed 12 kHz blocks, collect :class:`Emission` items."""

    def __init__(self, config: Config | None = None) -> None:
        """Start a decoder with ``config`` (defaults: 700 Hz, 100 Hz, AFC on)."""
        self.config = config or Config()
        cfg = self.config
        self._taps = bandpass_taps(cfg.pitch_hz)
        self._sections = lowpass_sections(cfg.bw_hz)
        self._history: Signal = np.zeros(TAPS - 1)
        self._n = 0  # input samples consumed
        self._pitch_phase = 0.0
        self._afc_phase = 0.0
        self.afc_offset_hz = 0.0
        self.spectral_open = False
        self._afc_frame: list[complex] = []
        self._afc_power: Signal = np.zeros(AFC_FFT)
        self._afc_window: Signal = np.hanning(AFC_FFT + 2)[1:-1]
        self._afc_equaliser = afc_equaliser()
        self._biquad = [[0j, 0j] for _ in self._sections]
        self._recent = [0.0] * AVERAGE_MAX
        self._noise = 0.0
        self._coherent = 0j
        self._s = 0.0
        self._smooth_ms = 1
        self._onset = 0.0
        self._usual = 0.0
        self._since_onset = 0
        self._crossed = -1
        self._gap_held = 0.0
        self._since_above = 0
        self._samples = 0
        self._peak = 0.0
        self._open = False
        self._key = False
        self._pending = 0
        self._run = 0
        self._elements: list[bool] = []  # the current character: True for a dash
        self._inner: list[float] = []  # its element gaps, in ms
        self._need_space = False
        self._after_mark = False
        self._warm = False
        self._events: list[float] = []
        self._closed = 0
        self.timing = _Timing()
        self.quality = QUALITY_START
        self._noise_space = _coef(cfg.noise_space_s * RATE_HZ)
        self._noise_mark = _coef(cfg.noise_mark_s * RATE_HZ)
        self._peak_mark = _coef(cfg.mark_ms * RATE_HZ / 1000.0)
        self._peak_rise = _coef(cfg.mark_rise_ms * RATE_HZ / 1000.0)
        self._peak_space = _coef(cfg.mark_release_s * RATE_HZ)
        self._open_ratio = 10.0 ** (cfg.level_db / 20.0)
        self._close_ratio = 10.0 ** ((cfg.level_db - 1.0) / 20.0)

    @property
    def wpm(self) -> float:
        """Current speed estimate (PARIS) from the dot and dash clusters."""
        return 1200.0 / self.timing.speed_unit

    def process(self, block: Signal) -> list[Emission]:
        """Decode one block of 12 kHz audio (any length) and return what it emitted."""
        buf = np.concatenate((self._history, block))
        first = (DECIMATION - 1 - self._n) % DECIMATION
        ends = np.arange(first, len(block), DECIMATION) + (TAPS - 1)
        windows = buf[ends[:, None] - np.arange(TAPS)[None, :]]
        v = windows @ self._taps
        out_index = self._n + ends - (TAPS - 1)
        self._history = buf[-(TAPS - 1) :]
        self._n += len(block)
        emitted: list[Emission] = []
        step = 2.0 * math.pi * self.config.pitch_hz / RATE_HZ
        for value, index in zip(v.tolist(), out_index.tolist(), strict=True):
            raw = value * cmath.exp(-1j * self._pitch_phase)
            self._pitch_phase = (self._pitch_phase + step) % (2.0 * math.pi)
            self._afc(raw)
            z = raw * cmath.exp(-1j * self._afc_phase)
            self._afc_phase = (self._afc_phase + 2.0 * math.pi * self.afc_offset_hz / RATE_HZ) % (
                2.0 * math.pi
            )
            time_s = (index + 1) / SAMPLE_RATE_HZ
            emitted += [Emission(tok, time_s) for tok in self._sample(self._channel(z))]
        return emitted

    # ------------------------------------------------------------- front end
    def _channel(self, z: complex) -> complex:
        for (b0, b1, b2, a1, a2), state in zip(self._sections, self._biquad, strict=True):
            y = b0 * z + state[0]
            state[0] = b1 * z - a1 * y + state[1]
            state[1] = b2 * z - a2 * y
            z = y
        return z

    def _afc(self, raw: complex) -> None:
        self._afc_frame.append(raw)
        if len(self._afc_frame) < AFC_FFT:
            return
        frame = np.asarray(self._afc_frame) * self._afc_window
        self._afc_frame = []
        power = np.abs(np.fft.fft(frame)) ** 2 * self._afc_equaliser
        self._afc_power += AFC_SMOOTHING * (power - self._afc_power)
        spacing = RATE_HZ / AFC_FFT
        p = self._afc_power
        if self.config.afc:
            span = int(self.config.afc_span_hz // spacing)
            best = max(range(-span, span + 1), key=lambda k: p[k])
            if p[best] > _others(p, best) * 10.0 ** (self.config.afc_margin_db / 10.0):
                left, mid, right = float(p[best - 1]), float(p[best]), float(p[best + 1])
                # The peak is a strict maximum here, so the curvature is negative.
                shift = 0.5 * (left - right) / (left - 2.0 * mid + right)
                target = (best + shift) * spacing
                self.afc_offset_hz += 0.5 * (target - self.afc_offset_hz)
        here = round(self.afc_offset_hz / spacing)
        margin = self.config.squelch_db - (1.0 if self.spectral_open else 0.0)
        self.spectral_open = bool(p[here] >= _others(p, here) * 10.0 ** (margin / 10.0))

    # ------------------------------------------------------------- detector
    def _sample(self, z: complex) -> list[str]:
        cfg = self.config
        t = self.timing
        reference = min(t.dot, max(t.element_gap, 0.5 * t.dot))
        # Coherent one-pole low-pass (before the magnitude), then a moving average.
        self._coherent += _coef(max(cfg.coherent_tau * reference, 1.0)) * (z - self._coherent)
        self._recent = [*self._recent[1:], abs(self._coherent)]
        length = min(max(round(cfg.smoothing * reference), 1), AVERAGE_MAX)
        s = sum(self._recent[-length:]) / length
        self._samples += 1
        if self._samples <= SETTLE_MS:
            self._noise = self._peak = s
            return []
        side = -0.5 if self._key else 0.5
        level = cfg.threshold + side * cfg.hysteresis
        threshold = self._noise + level * (self._peak - self._noise)
        if self._key or self._pending:
            self._since_onset += 1
            if self._crossed < 0 and s > self._usual:
                self._crossed = self._since_onset
        if not self._key and not self._pending:
            # The onset threshold: never more than onset_ratio over the noise, so that a
            # mark that has faded since the last one is still caught.
            self._usual = threshold
            threshold = min(threshold, cfg.onset_ratio * self._noise)
        above = s > threshold
        self._s, self._smooth_ms = s, length
        self._since_above = 0 if above else self._since_above + 1
        if not above and self._since_above > length + NOISE_GUARD_MS:
            # Noise is learnt only once a mark's smoothed tail has gone.
            self._noise += self._noise_space * (s - self._noise)
        elif above and self._run > MAX_MARK_DASHES * t.dash:
            # A key-down far too long for a mark (a carrier) slowly becomes the noise.
            self._noise += self._noise_mark * (s - self._noise)
        if above:
            rate = self._peak_rise if s > self._peak else self._peak_mark
            self._peak += rate * (s - self._peak)
        else:
            self._peak += self._peak_space * (self._noise - self._peak)
        self._peak = max(self._peak, self._noise)
        ratio = self._close_ratio if self._open else self._open_ratio
        was_open = self._open
        self._open = self.spectral_open and self._peak >= ratio * self._noise
        self._closed = 0 if self._open else self._closed + 1
        if self._closed > COOL_MS:
            self._cool()
        if was_open and not self._open and self._key:
            # A mark cut off by the squelch is not learnt and spoils its character.
            self._key = False
            self._pending = 0
            self._run = 0
            self._reset_pattern()
            self._after_mark = False
        return self._debounced(self._open and above)

    def _cool(self) -> None:
        """Forget a partial acquisition after a long squelch closure (timing is kept)."""
        self._warm = False
        self._events = []

    def _reset_pattern(self) -> None:
        self._elements, self._inner = [], []
        if not self._warm:
            self._events.append(RESET)

    def _debounced(self, raw: bool) -> list[str]:  # noqa: FBT001 (internal)
        t = self.timing
        self._run += 1
        if raw == self._key:
            self._pending = 0
        else:
            self._pending += 1
            if self._pending == 1 and raw:
                self._onset = self._s
                self._since_onset = 0
                self._crossed = 0 if self._s > self._usual else -1
            hold = min(max(MIN_DEBOUNCE_MS, round(self.config.debounce * t.dot)), MAX_DEBOUNCE_MS)
            if self._pending >= hold:
                ended = float(self._run - self._pending)
                self._key = raw
                self._run = self._pending
                self._pending = 0
                if raw:
                    self._gap_held = ended  # reported with its mark, once that is measured
                    return []
                shift = self._onset_shift()
                return self._gap_ended(self._gap_held + shift) + self._mark_ended(ended - shift)
        if self._key:
            return []
        return self._space(float(self._run - self._pending))

    def _onset_shift(self) -> float:
        """How much earlier the key went down than a half-height crossing would date it.

        The moving average turns a mark's edge into a ramp as long as the average. A mark
        caught by the onset threshold (low, near the noise) is dated from low on that ramp;
        this moves its start, and the end of the gap before it, to the half-height point
        of the mark as finally measured.
        """
        if self._crossed >= 0:
            return float(self._crossed)
        span = self._peak - self._noise
        if span <= 0.0:
            return 0.0
        usual = self.config.threshold + 0.5 * self.config.hysteresis
        height = min(max((self._onset - self._noise) / span, 0.0), usual)
        return (usual - height) * self._smooth_ms

    def _space(self, space: float) -> list[str]:
        """Emit what a gap of ``space`` ms so far completes (warm decoding only)."""
        t = self.timing
        if not self._warm:
            return []
        if self._elements and space >= t.char_gap:
            return self._emit_char()
        if self._need_space and space >= t.word_gap:
            self._need_space = False
            return [morse.WORD_SPACE]
        return []

    def _gap_ended(self, gap: float) -> list[str]:
        if not self._after_mark:
            return []
        self.timing.learn_gap(gap)
        if self._warm:
            if self._elements and gap < self.timing.char_gap:  # within the character
                self._grade(gap, self.timing.element_gap)
                self._inner.append(gap)
            return []
        self._events.append(gap)
        return self._try_warm()

    def _mark_ended(self, mark: float) -> list[str]:
        t = self.timing
        self._after_mark = True
        if mark > MAX_MARK_DASHES * t.dash:
            self._reset_pattern()
            if mark <= 2.0 * MAX_MARK_DASHES * t.dash:
                t.learn_mark(mark)  # so that a dash estimate that is far too short recovers
            return []
        dash = t.is_dash(mark)
        if not self._warm:
            t.learn_mark(mark)
            self._events.append(-mark)
            return self._try_warm()
        self._grade(mark, t.dash if dash else t.dot)
        t.learn_mark(mark)
        self._add_element(dash)
        return []

    def _grade(self, value: float, centre: float) -> None:
        """Move :attr:`quality` towards 1 if ``value`` fits its cluster, else towards 0."""
        cfg = self.config
        fits = centre / cfg.quality_tolerance <= value <= centre * cfg.quality_tolerance
        self.quality += cfg.quality_rate * (fits - self.quality)

    def _add_element(self, dash: bool) -> None:  # noqa: FBT001 (internal)
        if len(self._elements) == MAX_ELEMENTS:
            self._elements, self._inner = [], []
        self._elements.append(dash)

    def _try_warm(self) -> list[str]:
        """Once the timing has settled, decode the buffered elements with it."""
        t = self.timing
        enough = len(t.marks) >= WARM_MARKS and len(t.long_gaps) >= WARM_LONG_GAPS
        if not enough and len(self._events) < MAX_EVENTS:
            return []
        self._warm = True
        self._grade_buffer()
        out: list[str] = []
        for event in self._events:
            if event == RESET:
                self._elements, self._inner = [], []
            elif event < 0.0:
                self._add_element(t.is_dash(-event))
            elif self._elements and event < t.char_gap:
                self._inner.append(event)
            else:
                if self._elements:
                    out += self._emit_char()
                if self._need_space and event >= t.word_gap:
                    self._need_space = False
                    out.append(morse.WORD_SPACE)
        self._events = []
        return out

    def _grade_buffer(self) -> None:
        """Grade the whole cold-start buffer, so that its first characters are judged too."""
        t = self.timing
        for event in self._events:
            if event < 0.0:
                self._grade(-event, t.dash if t.is_dash(-event) else t.dot)
            elif RESET < event < t.char_gap:
                self._grade(event, t.element_gap)

    def _emit_char(self) -> list[str]:
        tokens = split_decode(self._elements, self._inner)
        if self.quality < self.config.quality_min:
            tokens = []
        self._elements, self._inner = [], []
        self._need_space = self._need_space or bool(tokens)
        return tokens


def split_decode(elements: list[bool], gaps: list[float]) -> list[str]:
    """Tokens for one character's elements, splitting a run that defines none.

    Two characters whose gap was misread as an element gap (a hand-sent fist, a noise
    burst) usually form an undefined pattern. Such a run is split once, at its longest
    element gap, and kept only if both parts decode; otherwise nothing is printed.
    ``gaps[i]`` lies between ``elements[i]`` and ``elements[i + 1]``.
    """
    whole = _lookup(elements)
    if whole is not None:
        return [whole]
    if len(gaps) != len(elements) - 1 or not gaps:
        return []
    cut = max(range(len(gaps)), key=gaps.__getitem__) + 1
    left, right = _lookup(elements[:cut]), _lookup(elements[cut:])
    return [left, right] if left is not None and right is not None else []


def _lookup(elements: list[bool]) -> str | None:
    """The token for a pattern of at most :data:`MAX_PATTERN` elements, if defined."""
    if len(elements) > MAX_PATTERN:
        return None
    index = 1
    for dash in elements:
        index = 2 * index + dash
    return morse.decode_index(index)


def decode(audio: Signal, config: Config | None = None, block: int = 0) -> list[Emission]:
    """Decode a whole signal, in blocks of ``block`` samples (0: all at once)."""
    dec = CwDecoder(config)
    if block <= 0:
        return dec.process(audio)
    out: list[Emission] = []
    for start in range(0, len(audio), block):
        out += dec.process(audio[start : start + block])
    return out
