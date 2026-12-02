"""Load the C Wiener NR kernel (``dsp/kernels/``, D5.4) into Python to test it against the model.

:func:`build` compiles the kernel (all modes) into a shared library with the system C
compiler (``$CC``, default ``cc``), using the same no-FMA flag as the kernel's own gates,
and caches it by a hash of the sources. :class:`CKernel` runs one instance through
:mod:`ctypes` with the same streaming interface as :class:`ft991a_lab.wiener.WienerNr`;
its mode index is the index into :data:`ft991a_lab.wiener.MODES`.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

from ft991a_lab import BLOCK_SIZE
from ft991a_lab import wiener as w

if TYPE_CHECKING:
    import numpy.typing as npt

KERNEL_DIR: Final = Path(__file__).resolve().parents[2] / "dsp" / "kernels"
SOURCES: Final = tuple(KERNEL_DIR / "src" / n for n in ("wnr.c", "wnr_fft.c", "wnr_tables.c"))
HEADERS: Final = (
    KERNEL_DIR / "include" / "wnr.h",
    KERNEL_DIR / "src" / "wnr_fft.h",
    KERNEL_DIR / "src" / "wnr_tables.h",
)
CFLAGS: Final = ("-std=c99", "-O2", "-ffp-contract=off", "-fPIC", "-shared")
RAMP: Final = 48
"""``WNR_RAMP``: samples of fade-in after a mode change."""
CACHE_DIR: Final = Path(tempfile.gettempdir()) / "ft991a-lab-wnr"

_FloatPtr = ctypes.POINTER(ctypes.c_float)


def build(cache_dir: Path = CACHE_DIR) -> Path:
    """Compile (or reuse) the kernel library and return its path."""
    digest = hashlib.sha256(sys.platform.encode())
    for path in (*SOURCES, *HEADERS):
        digest.update(path.read_bytes())
    lib = cache_dir / f"wnr-{digest.hexdigest()[:16]}.so"
    if not lib.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}.tmp")
        cmd = [
            os.environ.get("CC", "cc"),
            *CFLAGS,
            f"-I{KERNEL_DIR / 'include'}",
            f"-I{KERNEL_DIR / 'src'}",
            *map(str, SOURCES),
            "-o",
            str(tmp),
            "-lm",
        ]
        subprocess.run(cmd, check=True, capture_output=True)  # noqa: S603 - fixed argv
        tmp.replace(lib)  # atomic: parallel test workers never see a half-written file
    return lib


class CKernel:
    """One C kernel instance (its own state), fed 48-sample blocks like the model."""

    def __init__(self, mode: int = 0) -> None:
        """Load the library and initialise a state in ``mode``."""
        self.lib = ctypes.CDLL(str(build()))
        self.lib.wnr_process.argtypes = [ctypes.c_void_p, _FloatPtr, _FloatPtr, ctypes.c_int]
        self.lib.wnr_process.restype = ctypes.c_int
        for name in ("wnr_init", "wnr_set_mode"):
            getattr(self.lib, name).argtypes = [ctypes.c_void_p, ctypes.c_int]
            getattr(self.lib, name).restype = ctypes.c_int
        for name in ("wnr_mode_frame", "wnr_mode_steps_per_block", "wnr_mode_queue"):
            getattr(self.lib, name).argtypes = [ctypes.c_int]
            getattr(self.lib, name).restype = ctypes.c_uint
        self.lib.wnr_latency.argtypes = [ctypes.c_void_p]
        self.lib.wnr_latency.restype = ctypes.c_uint
        self.lib.wnr_state_size.restype = ctypes.c_uint
        self.state = ctypes.create_string_buffer(self.state_size())
        self.init_status: int = self.lib.wnr_init(self.state, mode)

    def state_size(self) -> int:
        """``sizeof(wnr_state)``."""
        size: int = self.lib.wnr_state_size()
        return size

    def latency(self) -> int:
        """The current mode's output delay in samples."""
        value: int = self.lib.wnr_latency(self.state)
        return value

    def mode_layout(self, mode: int) -> tuple[int, int, int]:
        """(frame, steps per block, queue) of a mode; zeros for an invalid one."""
        return (
            int(self.lib.wnr_mode_frame(mode)),
            int(self.lib.wnr_mode_steps_per_block(mode)),
            int(self.lib.wnr_mode_queue(mode)),
        )

    def set_mode(self, mode: int) -> int:
        """Request a mode change (applied at the end of the next processed block)."""
        status: int = self.lib.wnr_set_mode(self.state, mode)
        return status

    def process_block(self, block: npt.NDArray[np.floating], level: int) -> tuple[int, w.F32]:
        """Process one block; returns the kernel's status and the output block."""
        x = np.ascontiguousarray(block, dtype=np.float32)
        y = np.empty(BLOCK_SIZE, dtype=np.float32)
        status: int = self.lib.wnr_process(
            self.state, x.ctypes.data_as(_FloatPtr), y.ctypes.data_as(_FloatPtr), level
        )
        return status, y

    def process(self, signal: npt.NDArray[np.floating], level: int) -> w.F32:
        """Process a signal at a fixed level; a tail shorter than one block is dropped."""
        count = len(signal) // BLOCK_SIZE
        out = np.zeros(count * BLOCK_SIZE, dtype=np.float32)
        for k in range(count):
            span = slice(k * BLOCK_SIZE, (k + 1) * BLOCK_SIZE)
            _, out[span] = self.process_block(signal[span], level)
        return out
