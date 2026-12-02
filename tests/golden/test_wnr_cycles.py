"""WS10 D10.9: the Wiener NR kernel of ``dnr-v2b-noborrow`` run in the C674x interpreter.

The code section of the committed patch set (``patches/dnr-v2b/dnr-v2b-noborrow.toml``:
GCC's output for ``dsp/target/dnr_v2b_noborrow``) is disassembled and run by
``tests/c674x_emu.py`` with concrete data: ``wnr_init`` and then a stream of
``wnr_process`` blocks in each mode, and single ``wnr_rfft`` / ``wnr_irfft`` calls. The
test pins:

- the cycles of the worst block (a frame block: analysis, gain and synthesis) and of every
  other block, and of each transform: the measurements WS10 D10.9 (c) to (f) report
  (``analysis/perf/NOTES.md`` section 9.7);
- a digest of each mode's output, which an optimisation step that is bit-identical on the
  host must keep.

The interpreter models RCPSP as the correctly rounded reciprocal (TI specifies 8 bits), and
no memory or cache stalls. Needs tic6x binutils (skipped otherwise); no firmware.
"""

import hashlib
import importlib.util
import math
import random
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from c674x_emu import MASK32, REGISTERS, Machine, Pool, Value, parse_listing
from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "dnr-v2b" / "dnr-v2b-noborrow.toml"
LAYOUT = REPO_ROOT / "dsp" / "target" / "dnr_v2b_noborrow" / "dnr_v2b_noborrow.layout"
CODE_ADDRESS = 0x1181EC00
BLOCK = 48  # samples per wnr_process call
SCRATCH = (0x11A00000, 0x11A40000)  # state, buffers, I/O and stack: unused by the model
STATE, BUFFERS, INPUT, OUTPUT = 0x11A00000, 0x11A08000, 0x11A30000, 0x11A31000
STACK = 0x11A3FFF0
RETURN = 0x0BADF00C  # a return address no code occupies


def _assembler_driver() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_assemble", REPO_ROOT / "tools" / "toolchain" / "assemble.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


asm = _assembler_driver()
pytestmark = pytest.mark.skipif(not asm.available("tic6x"), reason="tic6x binutils not built")


@dataclass(frozen=True)
class Pin:
    """What one mode must measure."""

    mode: int
    frame: int
    blocks: int  # enough for the start-up frames and some steady-state ones
    frame_block: int  # cycles of the worst block: one that processes a steady-state frame
    other_block: int  # cycles of every block that processes no frame
    rfft: int
    irfft: int
    output: str  # SHA-256 of the output samples' bits, first 16 hex digits


PINS = (
    Pin(0, 512, 64, 213_028, 1_636, 49_949, 54_955, "9fdd1e248dbd77a9"),
    Pin(1, 256, 40, 103_646, 1_636, 23_003, 25_511, "60131da9814102bf"),
)


def symbols() -> dict[str, int]:
    """Symbol addresses from the image's committed layout file."""
    found = {}
    for line in LAYOUT.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if not line.startswith("#") and not fields[0].startswith("."):
            found[fields[0]] = int(fields[1], 16)
    return found


def text_size() -> int:
    """Bytes of ``.text`` at the start of the code section."""
    for line in LAYOUT.read_text(encoding="utf-8").splitlines():
        if line.startswith(".text "):
            return int(line.split()[2], 16)
    raise AssertionError(LAYOUT)  # pragma: no cover - the build always writes .text


class Dsp:
    """The image's code section in the interpreter, with memory that persists across calls."""

    def __init__(self) -> None:
        patch = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
        (code,) = [s for s in patch.sections if s.address == CODE_ADDRESS]
        self.image = code.data
        text = "\n".join(_listing(self.image[: text_size()]))
        self.packets = parse_listing(text)
        self.symbols = symbols()
        self.written: dict[int, int] = {}

    def word(self, address: int) -> int:
        """The word at ``address``: written by an earlier call, the image, or zero."""
        if address in self.written:
            return self.written[address]
        offset = address - CODE_ADDRESS
        if 0 <= offset < len(self.image):
            return int.from_bytes(self.image[offset : offset + 4], "little")
        return 0

    def call(self, name: str, *args: int) -> tuple[int, int]:
        """Call ``name`` with up to four integer arguments; return (cycles, A4)."""
        regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
        regs.update(zip(("a4", "b4", "a6", "b6"), (a & MASK32 for a in args), strict=False))
        regs.update(b15=STACK, b3=RETURN)
        machine = Machine(
            self.packets,
            Pool(concrete=True),
            regs,
            self.word,
            lambda a: SCRATCH[0] <= a < SCRATCH[1],
        )
        cycles = machine.call(self.symbols[name], RETURN)
        self.written.update({a: concrete(v) for a, v in machine.stores.items()})
        return cycles, concrete(machine.regs["a4"])


def concrete(value: Value) -> int:
    """A value of a concrete run (every one is an integer)."""
    assert isinstance(value, int)
    return value


def _listing(data: bytes) -> list[str]:
    """``objdump`` lines (``addr:<TAB>bytes<TAB>text``) for the code at CODE_ADDRESS."""
    flags = asm.ARCH_TOOLS["tic6x"].objdump_flags
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "code.bin"
        path.write_bytes(data)
        command = [
            str(asm.tool("tic6x", "objdump")), "-D", "-b", "binary", *flags,
            f"--adjust-vma=0x{CODE_ADDRESS:X}", str(path),
        ]  # fmt: skip
        out = subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603
    return out.splitlines()


def bits(value: float) -> int:
    """A float's single-precision bits."""
    return int.from_bytes(struct.pack("<f", value), "little")


def signal(blocks: int) -> list[int]:
    """A tone in noise, as float bits: deterministic test data."""
    rng = random.Random(7)  # noqa: S311 - test data
    return [
        bits(0.3 * math.sin(2 * math.pi * 700 * t / 12000) + 0.1 * rng.uniform(-1, 1))
        for t in range(blocks * BLOCK)
    ]


@pytest.mark.parametrize("pin", PINS, ids=[f"frame{p.frame}" for p in PINS])
def test_wnr_process_cycles_and_output(pin: Pin) -> None:
    dsp = Dsp()
    assert dsp.call("wnr_init", STATE, BUFFERS, pin.mode)[1] == 0
    x = signal(pin.blocks)
    digest = hashlib.sha256()
    cycles = []
    for b in range(pin.blocks):
        for i in range(BLOCK):
            dsp.written[INPUT + 4 * i] = x[b * BLOCK + i]
        spent, status = dsp.call("wnr_process", STATE, INPUT, OUTPUT, 15)
        assert status == 0
        cycles.append(spent)
        for i in range(BLOCK):
            digest.update(dsp.word(OUTPUT + 4 * i).to_bytes(4, "little"))
    frames = [c for c in cycles if c != pin.other_block]
    assert max(cycles) == pin.frame_block, sorted(set(cycles))
    assert min(frames) > 10 * pin.other_block  # every other block only queues samples
    assert len(frames) >= pin.blocks * BLOCK // (pin.frame // 2) - 1
    assert digest.hexdigest()[:16] == pin.output


@pytest.mark.parametrize("pin", PINS, ids=[f"frame{p.frame}" for p in PINS])
def test_transform_cycles(pin: Pin) -> None:
    dsp = Dsp()
    rng = random.Random(pin.frame)  # noqa: S311 - test data
    for name, want in (("wnr_rfft", pin.rfft), ("wnr_irfft", pin.irfft)):
        for i in range(pin.frame + 2):
            dsp.written[INPUT + 4 * i] = bits(rng.uniform(-1.0, 1.0))
        assert dsp.call(name, INPUT, pin.frame)[0] == want
