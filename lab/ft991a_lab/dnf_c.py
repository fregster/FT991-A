"""Load the C DNF kernel (``dsp/kernels/``, D5.5) into Python to test it against the model.

:func:`build` compiles the kernel into a shared library with the system C compiler
(``$CC``, default ``cc``), using the same no-FMA flag as the kernel's own gates, and
caches it by a hash of the sources. :class:`CDnf` runs it through :mod:`ctypes` with the
same streaming interface as :class:`ft991a_lab.dnf.FtxDnf`, and :func:`agree` compares
the two.
"""

from __future__ import annotations

import ctypes
import hashlib
import math
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE, signals
from ft991a_lab import dnf as m
from ft991a_lab import dnf_eval as de
from ft991a_lab import dnr_eval as ev

if TYPE_CHECKING:
    import numpy.typing as npt

KERNEL_DIR: Final = Path(__file__).resolve().parents[2] / "dsp" / "kernels"
SOURCES: Final = (KERNEL_DIR / "src" / "dnf.c",)
HEADERS: Final = (KERNEL_DIR / "include" / "dnf.h",)
CFLAGS: Final = ("-std=c99", "-O2", "-ffp-contract=off", "-fPIC", "-shared")
CACHE_DIR: Final = Path(tempfile.gettempdir()) / "ft991a-lab-dnf"

SPEEDS: Final = {"slow": 1e-4, "normal": 3e-4, "fast": 1e-3}
"""Menu speed (the kernel's ``DNF_SPEED_*`` in this order) to the normalised step."""
SPEED_INDEX: Final = {name: k for k, name in enumerate(SPEEDS)}

TOLERANCE_PEAK: Final = 1e-4
"""Worst sample error, relative to the reference's peak (as for the Wiener kernel)."""
TOLERANCE_RMS_DB: Final = -90.0
"""Error RMS relative to the reference's RMS, in dB."""

_FloatPtr = ctypes.POINTER(ctypes.c_float)


class State(ctypes.Structure):
    """``dnf_state``, for reading the kernel's state in tests."""

    _fields_ = (
        ("weights", ctypes.c_float * m.FTX_12K.taps),
        ("line", ctypes.c_float * (m.FTX_12K.delay + m.FTX_12K.taps - 1 + BLOCK_SIZE)),
        ("gain", ctypes.c_float),
        ("mu", ctypes.c_float),
        ("leak", ctypes.c_float),
        ("on", ctypes.c_int),
        ("speed", ctypes.c_int),
    )


def params(speed: str) -> m.FtxParams:
    """The model's parameters for a menu speed: ``mu`` and leak ``1 - mu / 1000``."""
    mu = SPEEDS[speed]
    return replace(m.FTX_12K, mu=np.float32(mu), leak=np.float32(1.0 - mu / 1000.0))


def build(cache_dir: Path = CACHE_DIR) -> Path:
    """Compile (or reuse) the kernel library and return its path."""
    digest = hashlib.sha256(sys.platform.encode())
    for path in (*SOURCES, *HEADERS):
        digest.update(path.read_bytes())
    lib = cache_dir / f"dnf-{digest.hexdigest()[:16]}.so"
    if not lib.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}.tmp")
        cmd = [
            os.environ.get("CC", "cc"),
            *CFLAGS,
            f"-I{KERNEL_DIR / 'include'}",
            *map(str, SOURCES),
            "-o",
            str(tmp),
        ]
        subprocess.run(cmd, check=True, capture_output=True)  # noqa: S603 - fixed argv
        tmp.replace(lib)  # atomic: parallel test workers never see a half-written file
    return lib


class CDnf:
    """One C kernel instance (its own state), fed 48-sample blocks like the model."""

    def __init__(self, speed: str = "normal") -> None:
        """Build or load the library, initialise a state and select ``speed``."""
        self.lib = ctypes.CDLL(str(build()))
        self.lib.dnf_process.argtypes = [ctypes.c_void_p, _FloatPtr, _FloatPtr, ctypes.c_int]
        self.lib.dnf_process.restype = ctypes.c_int
        self.lib.dnf_set_speed.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lib.dnf_set_speed.restype = ctypes.c_int
        self.lib.dnf_state_size.restype = ctypes.c_uint
        self.state = State()
        self.lib.dnf_init(ctypes.byref(self.state))
        self.set_speed(SPEED_INDEX[speed])

    def state_size(self) -> int:
        """``sizeof(dnf_state)`` as the kernel sees it."""
        size: int = self.lib.dnf_state_size()
        return size

    def set_speed(self, speed: int) -> int:
        """``dnf_set_speed``; returns the kernel's status."""
        status: int = self.lib.dnf_set_speed(ctypes.byref(self.state), speed)
        return status

    def process_block(self, block: npt.NDArray[np.floating], on: int) -> tuple[int, m.F32]:
        """Process one block; returns the kernel's status and the output block."""
        x = np.ascontiguousarray(block, dtype=np.float32)
        y = np.empty(BLOCK_SIZE, dtype=np.float32)
        status: int = self.lib.dnf_process(
            ctypes.byref(self.state), x.ctypes.data_as(_FloatPtr), y.ctypes.data_as(_FloatPtr), on
        )
        return status, y

    def process(self, signal: npt.NDArray[np.floating], on: int = 1) -> m.F32:
        """Process a signal with a fixed setting; a tail shorter than a block is dropped."""
        count = len(signal) // BLOCK_SIZE
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            _, out[span] = self.process_block(signal[span], on)
        return out


@dataclass(frozen=True)
class Agreement:
    """How closely the C kernel follows the model on one signal."""

    peak_error: float
    """Worst sample error relative to the model output's peak."""
    rms_error_db: float
    """Error RMS relative to the model output's RMS, in dB."""

    @property
    def passes(self) -> bool:
        """Within both tolerances."""
        return self.peak_error <= TOLERANCE_PEAK and self.rms_error_db <= TOLERANCE_RMS_DB


def compare(reference: npt.NDArray[np.floating], candidate: npt.NDArray[np.floating]) -> Agreement:
    """Agreement of ``candidate`` with ``reference`` (same length)."""
    ref = reference.astype(np.float64)
    err = candidate.astype(np.float64) - ref
    peak = max(float(np.max(np.abs(ref))), 1e-30)
    ref_rms = max(float(np.sqrt(np.mean(ref * ref))), 1e-30)
    err_rms = float(np.sqrt(np.mean(err * err)))
    return Agreement(
        peak_error=float(np.max(np.abs(err))) / peak,
        rms_error_db=20.0 * math.log10(max(err_rms / ref_rms, 1e-30)),
    )


def agreement_signals(duration_s: float) -> dict[str, npt.NDArray[np.float64]]:
    """The signals the kernel is compared with the model on.

    Tones from -60 to -10 dBFS over band noise, three tones with a retune, voice with and
    without a tone, and the full-scale stress signals.
    """
    noise = signals.white_noise(duration_s, seed=31) * 10.0 ** (de.NOISE_DBFS / 20.0)
    voice = signals.normalise_rms(signals.voice_like(duration_s, seed=32), 10.0 ** (-30.0 / 20.0))
    found = {
        f"1 kHz at {lv:.0f} dBFS": noise + de.tones(duration_s, (1000.0,), lv, hop=False)
        for lv in (-60.0, -30.0, -10.0)
    }
    found["three tones at -40 dBFS, hop"] = noise + de.tones(
        duration_s, de.MULTI_TONES_HZ, -40.0, hop=True
    )
    found["voice"] = voice + noise
    found["voice + 1 kHz at -30 dBFS"] = found["voice"] + de.tones(
        duration_s, (1000.0,), -30.0, hop=False
    )
    found.update(ev.full_scale_signals(duration_s))
    return found


def agree(signal: npt.NDArray[np.floating], speed: str = "normal") -> Agreement:
    """Run the model and the C kernel on ``signal`` (DNF on throughout) and compare."""
    reference = m.FtxDnf(params(speed)).process(signal)
    return compare(reference, CDnf(speed).process(signal))
