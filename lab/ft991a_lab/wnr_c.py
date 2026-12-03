"""Load the C Wiener NR kernel (``dsp/kernels/``, D5.4) into Python to test it against the model.

:func:`build` compiles the kernel (all modes) into a shared library with the system C
compiler (``$CC``, default ``cc``), using the same no-FMA flag as the kernel's own gates,
and caches it by a hash of the sources. :class:`CKernel` runs one instance (its
``wnr_state`` and its ``wnr_buffers``) through :mod:`ctypes` with the same streaming
interface as :class:`ft991a_lab.wiener.WienerNr`; its mode index is the index into
:data:`ft991a_lab.wiener.MODES`.

:class:`RefKernel` runs ``dsp/kernels/tests/wnr_ref.c``, the frozen kernel from before
issue #95 split its state, for the bit-identity test. Its mode numbers are its own
(:data:`REF_MODES`).

:class:`TargetKernel` is the kernel with the DSP build's arithmetic (WS10 D10.9 (a)):
every division as the C674x computes it (``dsp/kernels/tests/c674x_div.c``, with a chosen
model of the RCPSP estimate) and the DSP's own ``expf`` (``dsp/target/rt/expf.c``).
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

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
REF_SOURCES: Final = (KERNEL_DIR / "tests" / "wnr_ref.c", *SOURCES[1:])
REF_HEADERS: Final = (KERNEL_DIR / "tests" / "wnr_ref.h", *HEADERS[1:])
REF_MODES: Final = (0, 2)
"""The pre-#95 kernel's numbers for the modes in :data:`ft991a_lab.wiener.MODES` (its
mode 1 was the dropped 512-point spread mode)."""
RT_EXPF: Final = KERNEL_DIR.parent / "target" / "rt" / "expf.c"
TARGET_SOURCES: Final = (*SOURCES, KERNEL_DIR / "tests" / "c674x_div.c", RT_EXPF)
TARGET_HEADERS: Final = (
    *HEADERS,
    KERNEL_DIR / "src" / "wnr_div.h",
    KERNEL_DIR / "tests" / "c674x_div.h",
)
TARGET_FLAGS: Final = ("-DWNR_C674X_DIV", "-DWNR_RT_EXPF", "-DRT_EXPF=wnr_rt_expf")
"""Route the kernel's divisions through the C674x model and its ``expf`` to the DSP's own,
compiled as ``wnr_rt_expf`` (``RT_EXPF`` in ``expf.c``, ``WNR_EXPF`` in ``wnr_div.h``).
No libc name is redefined, so the host's ``<math.h>`` stays intact (glibc breaks under
``-Dexpf=...``)."""
SEEDS: Final = ("exact", "high", "low", "trunc", "hash", "max", "min")
"""The RCPSP seed models of ``c674x_div.h`` (``C674X_SEED_*``), by index."""
CFLAGS: Final = ("-std=c99", "-O2", "-ffp-contract=off", "-fPIC", "-shared")
RAMP: Final = 48
"""``WNR_RAMP``: samples of fade-in after a mode change."""
CACHE_DIR: Final = Path(tempfile.gettempdir()) / "ft991a-lab-wnr"

_FloatPtr = ctypes.POINTER(ctypes.c_float)


def build(
    cache_dir: Path = CACHE_DIR,
    sources: tuple[Path, ...] = SOURCES,
    headers: tuple[Path, ...] = HEADERS,
    flags: tuple[str, ...] = (),
) -> Path:
    """Compile (or reuse) a kernel library from ``sources`` and return its path."""
    digest = hashlib.sha256(sys.platform.encode())
    digest.update("\0".join(flags).encode())
    for path in (*sources, *headers):
        digest.update(path.read_bytes())
    lib = cache_dir / f"wnr-{digest.hexdigest()[:16]}.so"
    if not lib.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = lib.with_suffix(f".{os.getpid()}.tmp")
        cmd = [
            os.environ.get("CC", "cc"),
            *CFLAGS,
            *flags,
            f"-I{KERNEL_DIR / 'include'}",
            f"-I{KERNEL_DIR / 'src'}",
            f"-I{KERNEL_DIR / 'tests'}",
            *map(str, sources),
            "-o",
            str(tmp),
            "-lm",
        ]
        subprocess.run(cmd, check=True, capture_output=True)  # noqa: S603 - fixed argv
        tmp.replace(lib)  # atomic: parallel test workers never see a half-written file
    return lib


class _Kernel:
    """One instance of a kernel library whose public names start with ``prefix``."""

    prefix = "wnr_"

    def __init__(self, lib_path: Path) -> None:
        self.lib = ctypes.CDLL(str(lib_path))
        self._fn("process").argtypes = [ctypes.c_void_p, _FloatPtr, _FloatPtr, ctypes.c_int]
        self._fn("process").restype = ctypes.c_int
        self._fn("set_mode").argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._fn("set_mode").restype = ctypes.c_int
        self._fn("latency").argtypes = [ctypes.c_void_p]
        self._fn("latency").restype = ctypes.c_uint
        self._fn("state_size").restype = ctypes.c_uint
        self.state = ctypes.create_string_buffer(self.state_size())

    def _fn(self, name: str) -> Any:  # noqa: ANN401 - a ctypes foreign function
        return getattr(self.lib, self.prefix + name)

    def state_size(self) -> int:
        """``sizeof(wnr_state)``."""
        return int(self._fn("state_size")())

    def latency(self) -> int:
        """The current mode's output delay in samples."""
        return int(self._fn("latency")(self.state))

    def set_mode(self, mode: int) -> int:
        """Request a mode change (applied at the end of the next processed block)."""
        return int(self._fn("set_mode")(self.state, mode))

    def process_block(self, block: npt.NDArray[np.floating], level: int) -> tuple[int, w.F32]:
        """Process one block; returns the kernel's status and the output block."""
        x = np.ascontiguousarray(block, dtype=np.float32)
        y = np.empty(BLOCK_SIZE, dtype=np.float32)
        status = int(
            self._fn("process")(
                self.state, x.ctypes.data_as(_FloatPtr), y.ctypes.data_as(_FloatPtr), level
            )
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


class CKernel(_Kernel):
    """One C kernel instance: its ``wnr_state`` and its ``wnr_buffers``."""

    def __init__(self, mode: int = 0, lib_path: Path | None = None) -> None:
        """Load the library (default: the plain build) and start both objects in ``mode``."""
        super().__init__(build() if lib_path is None else lib_path)
        self.lib.wnr_init.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        self.lib.wnr_init.restype = ctypes.c_int
        for name in ("wnr_mode_frame", "wnr_mode_queue"):
            getattr(self.lib, name).argtypes = [ctypes.c_int]
            getattr(self.lib, name).restype = ctypes.c_uint
        self.lib.wnr_buffers_size.restype = ctypes.c_uint
        self.buffers = ctypes.create_string_buffer(self.buffers_size())
        self.init_status = int(self.lib.wnr_init(self.state, self.buffers, mode))

    def buffers_size(self) -> int:
        """``sizeof(wnr_buffers)``."""
        return int(self.lib.wnr_buffers_size())

    def mode_layout(self, mode: int) -> tuple[int, int]:
        """(frame, queue) of a mode; zeros for an invalid one."""
        return (int(self.lib.wnr_mode_frame(mode)), int(self.lib.wnr_mode_queue(mode)))


class RefKernel(_Kernel):
    """The pre-#95 kernel (``tests/wnr_ref.c``), started in its own mode ``ref_mode``."""

    prefix = "wnr_ref_"

    def __init__(self, ref_mode: int) -> None:
        """Load the reference library and initialise its single state object."""
        super().__init__(build(sources=REF_SOURCES, headers=REF_HEADERS))
        self.lib.wnr_ref_init.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lib.wnr_ref_init.restype = ctypes.c_int
        self.init_status = int(self.lib.wnr_ref_init(self.state, ref_mode))


class TargetKernel(CKernel):
    """The kernel with the DSP's division and ``expf`` (see the module docstring)."""

    def __init__(
        self, mode: int = 0, seed: int = 0, ulp: int = 0, *, pow2_exact: bool = False
    ) -> None:
        """Load the target-semantics library, choose the division model, start in ``mode``.

        ``seed`` indexes :data:`SEEDS`; ``ulp`` moves the refined reciprocal that many
        floats away from zero (toward zero if negative). ``pow2_exact`` keeps the reciprocal
        of a power of two exact under every model (an assumption about RCPSP); the default
        False applies the model to powers of two too. The choice
        is global to the library, so it holds for every instance until the next one is made.
        """
        super().__init__(
            mode, build(sources=TARGET_SOURCES, headers=TARGET_HEADERS, flags=TARGET_FLAGS)
        )
        self.lib.c674x_div_config.argtypes = [ctypes.c_int, ctypes.c_int]
        self.lib.c674x_div_config.restype = ctypes.c_int
        self.lib.c674x_div_pow2_exact.argtypes = [ctypes.c_int]
        self.lib.c674x_div_pow2_exact.restype = None
        self.lib.c674x_div_pow2_exact(int(pow2_exact))
        self.config_status = int(self.lib.c674x_div_config(seed, ulp))
