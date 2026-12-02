"""Load the C Wiener NR kernel (``dsp/kernels/``, D5.4) into Python to test it against the model.

:func:`build` compiles the kernel for one configuration into a shared library with the
system C compiler (``$CC``, default ``cc``), using the same no-FMA flag as the kernel's
own gates, and caches it by a hash of the sources and the configuration.
:class:`CKernel` runs it through :mod:`ctypes` with the same streaming interface as
:class:`ft991a_lab.wiener.WienerNr`.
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
CACHE_DIR: Final = Path(tempfile.gettempdir()) / "ft991a-lab-wnr"

_FloatPtr = ctypes.POINTER(ctypes.c_float)


def build(frame: int, steps_per_block: int, cache_dir: Path = CACHE_DIR) -> Path:
    """Compile (or reuse) the kernel library for one configuration and return its path."""
    digest = hashlib.sha256(f"{frame}:{steps_per_block}:{sys.platform}".encode())
    for path in (*SOURCES, *HEADERS):
        digest.update(path.read_bytes())
    lib = cache_dir / f"wnr-{frame}-{steps_per_block}-{digest.hexdigest()[:16]}.so"
    if not lib.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}.tmp")
        cmd = [
            os.environ.get("CC", "cc"),
            *CFLAGS,
            f"-I{KERNEL_DIR / 'include'}",
            f"-I{KERNEL_DIR / 'src'}",
            f"-DWNR_FRAME={frame}",
            f"-DWNR_STEPS_PER_BLOCK={steps_per_block}",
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

    def __init__(self, frame: int = 512, steps_per_block: int = 1) -> None:
        """Build or load the library for this configuration and initialise a state."""
        self.lib = ctypes.CDLL(str(build(frame, steps_per_block)))
        self.lib.wnr_process.argtypes = [ctypes.c_void_p, _FloatPtr, _FloatPtr, ctypes.c_int]
        self.lib.wnr_process.restype = ctypes.c_int
        self.state = ctypes.create_string_buffer(self.info("wnr_state_size"))
        self.lib.wnr_init(self.state)

    def info(self, name: str) -> int:
        """One of the ``unsigned wnr_*(void)`` layout getters."""
        fn = getattr(self.lib, name)
        fn.restype = ctypes.c_uint
        value: int = fn()
        return value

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
