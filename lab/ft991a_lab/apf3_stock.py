"""Model of the stock FT-991A CW APF, stage 0x1180692C types 1 to 3 (D11.5a).

The decode is in ``analysis/features/apf_stock.md``; the comparison with the WS5 cascade
is in ``apf3_eval``. Types 1, 2 and 3 are menu 111 NARROW, MEDIUM and WIDE: MAIN sends
``+0x0DE = (w + 1) << 12 | f / 10`` in CW with APF on (WS11 D11.4).

Per sample, in the order of 0x118062D4 (verified from the listing):

1. Three phase accumulators advance and wrap at 2 pi; each feeds ``sinf`` (0x11813B20).
   The increments are ``2 pi (2984 - f) / 12000``, ``pi / 4`` (1500 Hz) and
   ``2 pi (1492 - f) / 12000``.
2. ``u = x * s1``; ``v = 2 * A(u) * s2``; ``w = 2 * B(v) * s3``; ``y = 2 * C(w) * g``,
   where ``A`` is the type's high-pass FIR, ``B`` its low-pass FIR, ``C`` a 91-tap low-pass
   shared by all types, and ``g`` is +5, +4 or +3 dB.

So the band-pass is built at 3 kHz: ``A`` sets the lower edge (3000 - d), ``B`` after the
1500 Hz shift sets the upper edge (1500 + d, which is 3000 + d before the shift), and
``C`` removes the sum products after the final shift. The net shift is
``(2984 - f) - 1500 - (1492 - f) = -8`` Hz, so a tone at ``fin`` comes out at ``fin - 8``,
and the passband centre (3000 Hz before the shifts) is ``f + 16`` Hz.

The seven FIR tables are stored in ``.cinit`` (no designer runs on the DSP). They are not
copied here. They are regenerated from their inferred design: a Kaiser-windowed sinc of the
stored length with a round cutoff (high-pass by modulating a low-pass with ``(-1)^n``),
then made minimum-phase with the magnitude kept. The run loop 0x11814970 multiplies the
first stored coefficient by the **oldest** sample, so the filter that runs is the stored
table reversed in time, which is maximum-phase.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from ft991a_lab import SAMPLE_RATE_HZ

F32 = np.float32
FS: Final = SAMPLE_RATE_HZ
OSC1_BASE_HZ: Final = 2984.0  # 0x453A8000 at 0x118069D0 (verified)
OSC2_HZ: Final = 1500.0  # increment 0x3F490FDB = pi / 4 (verified)
OSC3_BASE_HZ: Final = 1492.0  # 0x44BA8000 at 0x11806A24 (verified)
MIX_GAIN: Final = 2.0  # 0x40000000 after each FIR (verified)
TWO_PI: Final = F32(6.2831855)  # 0x40C90FDB, the wrap limit (verified)
CENTRE_HZ: Final = 3000.0
"""Centre of the band-pass before the shifts: A's edge 3000 - d, B's 1500 + d (inferred)."""
TYPE_GAIN: Final[dict[int, float]] = {
    1: float(np.uint32(0x3FE39EA9).view(F32)),  # +5 dB
    2: float(np.uint32(0x3FCADDC8).view(F32)),  # +4 dB
    3: float(np.uint32(0x3FB4CE08).view(F32)),  # +3 dB
}
TYPE_NAMES: Final[dict[int, str]] = {1: "NARROW", 2: "MEDIUM", 3: "WIDE"}
MIN_PHASE_FFT: Final = 1 << 16


@dataclass(frozen=True)
class FirSpec:
    """One stored FIR: length, cutoff (-6 dB) in Hz, Kaiser beta, high-pass or not."""

    taps: int
    cutoff_hz: float
    beta: float
    highpass: bool


TYPE_FIRS: Final[dict[int, tuple[FirSpec, FirSpec]]] = {
    # (A: high-pass at 3000 - d, B: low-pass at 1500 + d); d = 40, 75, 100 Hz.
    # Lengths and table addresses verified (init 0x118061A4); cutoffs and betas inferred
    # by fitting the stored magnitudes (relative error about 1e-3).
    1: (FirSpec(291, 2960.0, 2.832, highpass=True), FirSpec(291, 1540.0, 2.835, highpass=False)),
    2: (FirSpec(189, 2925.0, 3.559, highpass=True), FirSpec(189, 1575.0, 3.562, highpass=False)),
    3: (FirSpec(101, 2900.0, 2.297, highpass=True), FirSpec(101, 1600.0, 2.315, highpass=False)),
}
FIR_C: Final = FirSpec(91, 1500.0, 6.775, highpass=False)


def linear_phase(spec: FirSpec) -> npt.NDArray[np.float64]:
    """The Kaiser-windowed sinc that the stored table is the minimum-phase form of."""
    m = np.arange(spec.taps) - (spec.taps - 1) / 2.0
    fc = FS / 2.0 - spec.cutoff_hz if spec.highpass else spec.cutoff_hz
    h: npt.NDArray[np.float64] = 2.0 * fc / FS * np.sinc(2.0 * fc / FS * m)
    h = h * np.kaiser(spec.taps, spec.beta)
    if spec.highpass:
        h = h * (-1.0) ** np.arange(spec.taps)
    return h


def minimum_phase(h: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Minimum-phase FIR of the same length and magnitude (folded real cepstrum)."""
    mag = np.abs(np.fft.fft(h, MIN_PHASE_FFT))
    cep = np.fft.ifft(np.log(np.maximum(mag, 1e-10 * float(np.max(mag))))).real
    fold = np.zeros(MIN_PHASE_FFT)
    fold[0] = 1.0
    fold[1 : MIN_PHASE_FFT // 2] = 2.0
    fold[MIN_PHASE_FFT // 2] = 1.0
    found: npt.NDArray[np.float64] = np.fft.ifft(np.exp(np.fft.fft(cep * fold))).real
    return found[: len(h)]


@functools.cache
def stored_table(spec: FirSpec) -> npt.NDArray[np.float32]:
    """The table in the order the firmware stores it (energy at the start).

    The stored high-pass tables start with a negative tap, so they are the negated
    minimum-phase filter (only the output polarity depends on this).
    """
    sign = -1.0 if spec.highpass else 1.0
    return (sign * minimum_phase(linear_phase(spec))).astype(F32)


def impulse_response(spec: FirSpec) -> npt.NDArray[np.float64]:
    """The filter 0x11814970 actually runs: the stored table reversed in time."""
    return stored_table(spec)[::-1].astype(np.float64)


def fir_response(spec: FirSpec, freqs_hz: npt.NDArray[np.float64]) -> npt.NDArray[np.complex128]:
    """Complex response of the running filter at ``freqs_hz``."""
    h = impulse_response(spec)
    e = np.exp(-2j * np.pi * np.outer(freqs_hz, np.arange(len(h))) / FS)
    found: npt.NDArray[np.complex128] = (e @ h).astype(np.complex128)
    return found


def fir_group_delay(spec: FirSpec, freqs_hz: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Group delay of the running filter in samples."""
    h = impulse_response(spec)
    n = np.arange(len(h))
    e = np.exp(-2j * np.pi * np.outer(freqs_hz, n) / FS)
    found: npt.NDArray[np.float64] = np.real((e @ (n * h)) / (e @ h))
    return found


def fold(freqs_hz: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Real-signal alias of a frequency into 0 .. FS/2."""
    found: npt.NDArray[np.float64] = np.abs((freqs_hz + FS / 2.0) % FS - FS / 2.0)
    return found


def osc_hz(f_hz: float) -> tuple[float, float, float]:
    """The three oscillator frequencies for a set frequency ``f_hz``."""
    return abs(OSC1_BASE_HZ - f_hz), OSC2_HZ, abs(OSC3_BASE_HZ - f_hz)


Paths = list[tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]]
"""(output frequency, amplitude) for each mixing path, per input frequency."""


def paths(apf_type: int, f_hz: float, fin_hz: npt.NDArray[np.float64]) -> Paths:
    """Every mixing path of a unit-amplitude tone, the main path first.

    Each real mixer gives the sum and the difference at half amplitude; the stage's x2 after
    each FIR restores unit amplitude. The output gain is included.
    """
    fa, fb = TYPE_FIRS[apf_type]
    o1, o2, o3 = osc_hz(f_hz)
    out: Paths = []
    for s1 in (1.0, -1.0):
        u = fold(fin_hz + s1 * o1)
        amp_u = np.abs(fir_response(fa, u))
        for s2 in (-1.0, 1.0):
            v = fold(u + s2 * o2)
            amp_v = amp_u * np.abs(fir_response(fb, v))
            for s3 in (-1.0, 1.0):
                w = fold(v + s3 * o3)
                amp = amp_v * np.abs(fir_response(FIR_C, w)) * TYPE_GAIN[apf_type]
                out.append((w, amp))
    return out


def response_db(
    apf_type: int, f_hz: float, fin_hz: npt.NDArray[np.float64], *, main_only: bool = False
) -> npt.NDArray[np.float64]:
    """Output power (dB) for a unit tone at ``fin_hz``: all paths, or the main one."""
    p = paths(apf_type, f_hz, fin_hz)
    power = p[0][1] ** 2 if main_only else sum(a**2 for _, a in p)
    found: npt.NDArray[np.float64] = 10.0 * np.log10(np.maximum(power, 1e-30))
    return found


def group_delay_samples(
    apf_type: int, f_hz: float, fin_hz: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """Envelope delay of the main path: the three FIR group delays added."""
    fa, fb = TYPE_FIRS[apf_type]
    o1, o2, o3 = osc_hz(f_hz)
    u = fold(fin_hz + o1)
    v = fold(u - o2)
    w = fold(v - o3)
    found: npt.NDArray[np.float64] = (
        fir_group_delay(fa, u) + fir_group_delay(fb, v) + fir_group_delay(FIR_C, w)
    )
    return found


class _Fir:
    """A descriptor of 0x11814880/0x11814970: shared delay line, own index."""

    def __init__(self, spec: FirSpec, line: npt.NDArray[np.float32]) -> None:
        self.c = stored_table(spec)
        self.n = spec.taps
        self.line = line
        self.idx = 0

    def step(self, x: np.float32) -> np.float32:
        """Store ``x``, advance, and sum the oldest sample times ``c[0]`` onwards."""
        self.line[self.idx] = x
        self.idx = (self.idx + 1) % self.n
        k = self.n - self.idx
        head = np.dot(self.line[self.idx : self.n], self.c[:k])
        tail = np.dot(self.line[: self.idx], self.c[k:])
        return F32(head + tail)


class StockApf3:
    """Stage 0x1180692C for types 1 to 3, float32, sample by sample as the firmware."""

    def __init__(self) -> None:
        """The state after init 0x118061A4: zeroed lines and phases, inactive."""
        line_a = np.zeros(TYPE_FIRS[1][0].taps, dtype=F32)
        line_b = np.zeros(TYPE_FIRS[1][1].taps, dtype=F32)
        line_c = np.zeros(FIR_C.taps, dtype=F32)
        self.fir_a = {t: _Fir(TYPE_FIRS[t][0], line_a) for t in TYPE_FIRS}
        self.fir_b = {t: _Fir(TYPE_FIRS[t][1], line_b) for t in TYPE_FIRS}
        self.fir_c = _Fir(FIR_C, line_c)
        self.word = 0
        self.apf_type = 0
        self.phase = [F32(0.0)] * 3
        self.inc = [F32(0.0)] * 3

    def set(self, word: int) -> None:
        """A new +0x0DE word; on a change the phases restart, the delay lines do not."""
        if word == self.word:
            return
        apf_type = (word >> 12) & 0xF
        f_hz = 10.0 * (word & 0xFFF)
        if apf_type == 0 and f_hz != 0.0:
            msg = "type 0 is the WS5 resonator (apf.py), not modelled here"
            raise ValueError(msg)
        self.word = word
        self.apf_type = apf_type if apf_type in TYPE_FIRS else 0
        o1, o2, o3 = (OSC1_BASE_HZ - f_hz, OSC2_HZ, OSC3_BASE_HZ - f_hz)
        self.inc = [F32(F32(2.0 * F32(o / FS)) * F32(math.pi)) for o in (o1, o2, o3)]
        self.inc[1] = F32(math.pi / 4.0)
        self.phase = [F32(0.0)] * 3

    def _osc(self, k: int) -> np.float32:
        p = F32(self.phase[k] + self.inc[k])
        while p > TWO_PI:
            p = F32(p - TWO_PI)
        self.phase[k] = p
        return F32(math.sin(float(p)))

    def process(self, x: npt.NDArray[np.floating]) -> npt.NDArray[np.float32]:
        """One block (any length); inactive means passed through unchanged."""
        y = x.astype(F32)
        if self.apf_type == 0:
            return y
        t = self.apf_type
        gain = F32(TYPE_GAIN[t])
        two = F32(MIX_GAIN)
        a, b, c = self.fir_a[t], self.fir_b[t], self.fir_c
        for n, xn in enumerate(y):
            s1, s2, s3 = self._osc(0), self._osc(1), self._osc(2)
            v = F32(F32(two * a.step(F32(xn * s1))) * s2)
            w = F32(F32(two * b.step(v)) * s3)
            y[n] = F32(F32(two * c.step(w)) * gain)
        return y


def word(apf_type: int, f_hz: float) -> int:
    """The +0x0DE word MAIN sends for a type and an APF frequency (10 Hz steps)."""
    return (apf_type << 12) | round(f_hz / 10.0)
