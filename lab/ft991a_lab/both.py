"""Wiener + LMS "BOTH" noise reduction, WS11 D11.6: lab-only topology models.

Stage B today runs one DNR or the other: the Wiener NR (:mod:`ft991a_lab.wiener`) for
voice, an LMS (:mod:`ft991a_lab.dnr_lms` stage A, or the NLMS of :mod:`ft991a_lab.nlms`)
for CW and data. Each has a strength the other lacks (``lab/reports/d5.3-wiener-nr.md``):
the Wiener NR keeps broadband speech clean with few residual tones, and the LMS keeps and
enhances steady tones. This module combines them in four ways, so that
:mod:`ft991a_lab.both_eval` can decide whether a combination is worth building.

Both parents are imported unchanged. One DNR level 1..15 drives both, through each
parent's own mapping (:func:`ft991a_lab.wiener.strength` and the LMS tables).

**Topologies** (:class:`Topology`):

- ``LMS_WIENER``: the LMS output feeds the Wiener NR. Latency: LMS plus Wiener.
- ``WIENER_LMS``: the Wiener output feeds the LMS. Latency: Wiener plus LMS.
- ``PARALLEL``: ``out = a·LMS(x)[n - D] + (1 - a)·Wiener(x)``. The LMS path is delayed by
  ``D = Wiener latency - LMS_DELAY`` so the two paths line up; without it the sum would be a
  comb filter. Latency: the Wiener's.
- ``TONAL``: the Wiener NR on ``x``, with its gain floor raised to :data:`PROTECT_GAIN` in
  the bins where the LMS output shows a steady tone. The LMS output is used only as a
  detector; it never reaches the output. Latency: the Wiener's.

**Tonal detector** (our own design, kept deliberately simple). Every Wiener frame, the
LMS output is framed and windowed the same way as the input (same hop, same window, no
extra latency: the LMS output lags by :data:`LMS_DELAY` samples, which a *steady* tone
does not notice). Per bin:

1. ``S = c·S + (1 - c)·|D|²``, the LMS output power smoothed over about ``tau_s``
   (``c = exp(-hop / (tau·fs))``), so only a tone that persists counts;
2. the bin is *tonal* if ``S`` exceeds ``peak_db`` above the mean of ``S`` over the bins
   ``GUARD+1 .. neighbours`` away on each side (a local, not a global, reference: pink
   noise's slope must not look like a tone).
   Only bins inside :data:`DETECT_BAND_HZ`, the LMS pre-filter's passband, can be tonal:
   above it the LMS output is only the elliptic stopband's residue, whose ripple looks
   like tones (the first full run protected about 15 bins of pink noise there);
3. tonal bins and their ``±GUARD`` neighbours (the window's main lobe) are protected:
   ``G = max(G_wiener, PROTECT_GAIN)``.

The LMS passes a steady tone almost whole and leaks broadband noise away, so a tone stands
far above its neighbours in ``S`` even where the Wiener NR, whose noise estimate has absorbed
the tone, would put it at the gain floor.

The decision-directed state of the Wiener NR is updated with its own, unprotected, gain:
protection is applied after it, so it does not feed back into the a-priori SNR.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, SAMPLE_RATE_HZ, nlms
from ft991a_lab import dnr_lms as d
from ft991a_lab import wiener as w

if TYPE_CHECKING:
    import numpy.typing as npt

    F32 = npt.NDArray[np.float32]

LMS_DELAY: Final = 35
"""Group delay of the LMS DNR on speech (31-sample ring plus the pre-filter), measured by
cross-correlation in :mod:`ft991a_lab.both_eval`'s tests for both LMS parents."""
GUARD: Final = 1
PROTECT_GAIN: Final = np.float32(1.0)
DETECT_BAND_HZ: Final = (100.0, 2800.0)
"""The LMS pre-filter passband (:mod:`ft991a_lab.dnr_lms`); 100 Hz as in the metrics."""

type LmsParent = d.Variant | nlms.NlmsVariant


@dataclass(frozen=True)
class Detector:
    """The tonal detector's three parameters (steps 1 and 2 of the module docstring)."""

    peak_db: float = 10.0
    """How far above the local mean a bin must stand to be tonal."""
    tau_s: float = 0.25
    """Smoothing time constant of the LMS output power."""
    neighbours: int = 8
    """Half-width of the local reference, in bins."""

    @property
    def label(self) -> str:
        """Short label, e.g. ``10dB,0.25s,±8``."""
        return f"{self.peak_db:g}dB,{self.tau_s:g}s,±{self.neighbours}"


DEFAULT_DETECTOR: Final = Detector()
"""The D11.6 first-pass detector: 10 dB, 0.25 s, ±8 bins."""


class Topology(Enum):
    """How the two parents are combined."""

    LMS_WIENER = "lms>wiener"
    WIENER_LMS = "wiener>lms"
    PARALLEL = "parallel"
    TONAL = "tonal"


@dataclass(frozen=True)
class Design:
    """One BOTH configuration."""

    topology: Topology
    lms: LmsParent
    frame: int = w.FRAME
    """Wiener frame: 512 (NORMAL) or 256 (FAST)."""
    weight: float = 0.5
    """LMS share ``a`` of the parallel sum; ignored by the other topologies."""
    detector: Detector = DEFAULT_DETECTOR
    """Tonal detector parameters; ignored by the other topologies."""

    @property
    def name(self) -> str:
        """Short label, e.g. ``parallel(0.25)/512`` or ``tonal[6dB,0.1s,±4]/512``."""
        top = self.topology.value
        if self.topology is Topology.PARALLEL:
            top = f"{top}({self.weight:g})"
        elif self.topology is Topology.TONAL and self.detector != DEFAULT_DETECTOR:
            top = f"{top}[{self.detector.label}]"
        return f"{top}/{self.frame}"

    @property
    def layout(self) -> w.Layout:
        """The Wiener layout for :attr:`frame`."""
        return w.layout(self.frame)

    @property
    def latency(self) -> int:
        """Output delay in samples, against the input."""
        series = self.topology in {Topology.LMS_WIENER, Topology.WIENER_LMS}
        return self.layout.latency + (LMS_DELAY if series else 0)

    @property
    def lms_feeds_on_input(self) -> bool:
        """True if the LMS stage sees the raw input (so one LMS run can serve every design)."""
        return self.topology is not Topology.WIENER_LMS


def make_lms(parent: LmsParent) -> d.LmsDnr:
    """A fresh LMS DNR (stock code or NLMS) in its boot state."""
    if isinstance(parent, nlms.NlmsVariant):
        return nlms.NlmsDnr(parent)
    return d.LmsDnr(parent)


class Delay:
    """A fixed delay of ``samples`` (zero-filled at start)."""

    def __init__(self, samples: int) -> None:
        """Start with ``samples`` zeros in the line."""
        self.line = np.zeros(samples, dtype=np.float32)

    def process_block(self, block: F32) -> F32:
        """Push ``block`` in and take the same number of samples out."""
        joined = np.concatenate((self.line, block))
        out = joined[: len(block)]
        self.line = joined[len(block) :]
        return out


class TonalWiener(w.WienerNr):
    """The Wiener NR with its gain floor raised in bins the detector marks as tonal."""

    def __init__(
        self,
        lay: w.Layout = w.DEFAULT,
        detector: Detector = DEFAULT_DETECTOR,
        *,
        record: bool = False,
    ) -> None:
        """Wiener state plus the detector's frame, pending samples and smoothed power.

        With ``record``, the protected mask of every frame is kept in :attr:`history`.
        """
        super().__init__(lay)
        self.detector = detector
        self.history: list[npt.NDArray[np.bool_]] | None = [] if record else None
        self.det_frame = np.zeros(lay.frame, dtype=np.float32)
        self.det_pending = np.zeros(0, dtype=np.float32)
        self.det_power = np.zeros(lay.bins, dtype=np.float32)
        self.det_smooth = np.float32(np.exp(-lay.hop / (detector.tau_s * SAMPLE_RATE_HZ)))
        self.protected = np.zeros(lay.bins, dtype=bool)
        hz = np.fft.rfftfreq(lay.frame, 1.0 / SAMPLE_RATE_HZ)
        self.band = (hz >= DETECT_BAND_HZ[0]) & (hz <= DETECT_BAND_HZ[1])

    def _detect(self) -> None:
        hop = self.layout.hop
        self.det_frame = np.concatenate((self.det_frame[hop:], self.det_pending[:hop]))
        self.det_pending = self.det_pending[hop:]
        spectrum = np.fft.rfft(self.det_frame * self.window)
        power = (spectrum.real * spectrum.real + spectrum.imag * spectrum.imag).astype(np.float32)
        c = self.det_smooth
        self.det_power = (c * self.det_power + (np.float32(1.0) - c) * power).astype(np.float32)
        self.protected = protect_mask(self.det_power, self.band, self.detector)
        if self.history is not None:
            self.history.append(self.protected)

    def _gain(self, power: F32, s: w.Strength) -> F32:
        self._detect()
        gain = super()._gain(power, s)
        out: F32 = np.where(self.protected, np.maximum(gain, PROTECT_GAIN), gain).astype(np.float32)
        return out

    def process_pair(self, block: F32, detector: F32, level: int) -> F32:
        """One 48-sample block of input and the matching block of LMS output."""
        if level != 0:
            self.det_pending = np.concatenate((self.det_pending, detector.astype(np.float32)))
        return self.process_block(block, level)

    def process_signals(self, signal: npt.NDArray[np.floating], detector: F32, level: int) -> F32:
        """Process a signal and its LMS output block by block; a short tail is dropped."""
        count = min(len(signal), len(detector)) // BLOCK_SIZE
        x = np.asarray(signal[: count * BLOCK_SIZE], dtype=np.float32)
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            out[span] = self.process_pair(x[span], detector[span], level)
        return out


def protect_mask(
    power: F32, band: npt.NDArray[np.bool_], detector: Detector = DEFAULT_DETECTOR
) -> npt.NDArray[np.bool_]:
    """Bins to protect: tonal bins in ``band`` (step 2 of the docstring) widened by ``±GUARD``."""
    bins = len(power)
    half = detector.neighbours
    p = power.astype(np.float64)
    pad = np.pad(p, half, mode="reflect")
    offsets = [k for k in range(-half, half + 1) if abs(k) > GUARD]
    local = sum(pad[half + k : half + k + bins] for k in offsets) / len(offsets)
    ratio = 10.0 ** (detector.peak_db / 10.0)
    tonal: npt.NDArray[np.bool_] = (p > ratio * local) & band
    widened = tonal.copy()
    for k in range(1, GUARD + 1):
        widened[k:] |= tonal[:-k]
        widened[:-k] |= tonal[k:]
    return widened


class BothNr:
    """Streaming BOTH noise reducer, fed 48-sample blocks like the parents."""

    def __init__(self, design: Design) -> None:
        """Both parents in their boot state, plus any delay line the topology needs."""
        self.design = design
        lay = design.layout
        self.lms = make_lms(design.lms)
        self.wiener: w.WienerNr = (
            TonalWiener(lay, design.detector)
            if design.topology is Topology.TONAL
            else w.WienerNr(lay)
        )
        self.delay = Delay(lay.latency - LMS_DELAY)
        self.weight = np.float32(design.weight)

    def process_block(self, block: F32, level: int, lms_block: F32 | None = None) -> F32:
        """Process one block at ``level``.

        ``lms_block`` may carry the LMS output for this block when the caller has already
        computed it (:attr:`Design.lms_feeds_on_input` designs only); the result is the same.
        """
        x = block.astype(np.float32)
        top = self.design.topology
        if top is Topology.WIENER_LMS:
            return self.lms.process_block(self.wiener.process_block(x, level), level)
        y = self.lms.process_block(x, level) if lms_block is None else lms_block
        if top is Topology.LMS_WIENER:
            return self.wiener.process_block(y, level)
        if top is Topology.TONAL:
            assert isinstance(self.wiener, TonalWiener)  # noqa: S101 - set in __init__
            return self.wiener.process_pair(x, y, level)
        late = self.delay.process_block(y)
        wiener_out = self.wiener.process_block(x, level)
        one = np.float32(1.0)
        out: F32 = (self.weight * late + (one - self.weight) * wiener_out).astype(np.float32)
        return out

    def process(
        self, signal: npt.NDArray[np.floating], level: int, lms_out: F32 | None = None
    ) -> F32:
        """Process a signal at a fixed level; a tail shorter than one block is dropped.

        ``lms_out``, if given, is the parent LMS's output for ``signal`` at ``level``.
        """
        count = len(signal) // BLOCK_SIZE
        x = np.asarray(signal[: count * BLOCK_SIZE], dtype=np.float32)
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            pre = None if lms_out is None else lms_out[span]
            out[span] = self.process_block(x[span], level, pre)
        return out


# ---------------------------------------------------------------- cost
BLOCK_BUDGET: Final = round(368.64e6 * BLOCK_SIZE / SAMPLE_RATE_HZ)
"""Cycles per 48-sample block at 368.64 MHz (``analysis/dsp/NOTES.md`` §11)."""


@dataclass(frozen=True)
class CostInputs:
    """Cycle figures taken from other reports (all inferred, static)."""

    wiener_frame: int
    """One Wiener frame block (FFT pair, per-bin work, window and overlap-add)."""
    lms_block: int
    """The parent LMS per block."""
    fft: int
    """One forward real FFT of a frame (the detector's)."""


def added_cycles(design: Design, c: CostInputs) -> dict[str, int]:
    """Worst-block cycles BOTH adds on top of each parent alone.

    Keys ``over_wiener`` (stage B voice today) and ``over_lms`` (stage B CW/data today).
    The detector is one FFT plus about 30 cycles per bin (smoothing, local mean, compare);
    the parallel sum about 3 cycles per sample (delay line and weighted add).
    """
    extra = 0
    if design.topology is Topology.TONAL:
        extra = c.fft + 30 * design.layout.bins
    elif design.topology is Topology.PARALLEL:
        extra = 3 * BLOCK_SIZE
    return {"over_wiener": c.lms_block + extra, "over_lms": c.wiener_frame + extra}


def added_bytes(design: Design) -> int:
    """State BOTH needs beyond the two parents' own (float32)."""
    lay = design.layout
    if design.topology is Topology.TONAL:
        return 4 * (lay.frame + lay.hop + lay.bins)
    if design.topology is Topology.PARALLEL:
        return 4 * (lay.latency - LMS_DELAY)
    return 0
