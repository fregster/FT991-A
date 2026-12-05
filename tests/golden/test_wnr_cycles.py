"""WS10 D10.9: the Wiener NR kernel of ``dnr-v2b-noborrow`` run in the C674x interpreter.

The code section of the committed patch set (``patches/dnr-v2b/dnr-v2b-noborrow.toml``:
GCC's output for ``dsp/target/dnr_v2b_noborrow``) is disassembled and run by
``tests/c674x_emu.py`` with concrete data: ``wnr_init`` and then a stream of
``wnr_process`` blocks in each mode, and single ``wnr_rfft`` / ``wnr_irfft`` calls. The
test pins:

- the cycles of the worst block (a frame block: analysis, gain and synthesis) and of the
  costliest other block, and of each transform: the measurements WS10 D10.9 (c) to (f) report
  (``analysis/perf/NOTES.md`` section 9.7);
- a digest of each mode's output, which an optimisation step that is bit-identical on the
  host must keep;
- D10.9 (d): the hand-scheduled butterfly kernel ``wnr_bfly`` (``dsp/kernels/src/wnr_fft.c``)
  run on symbolic data, whose stores must be the very operation graphs of the C
  definition (translation validation, as for D10.1), for every run shape the FFT uses;
- D10.9 (e): likewise the windowed multiply-add ``wnr_wmac`` and the word copy ``wnr_copy``
  (``dsp/kernels/src/wnr.c``) that window, overlap-add, copy and queue the samples.
- D10.9 (f): likewise the per-bin kernel ``wnr_bins`` (``wnr.c``): the noise tracker and the
  gain fused into one software-pipelined loop, with the DSP's division and the runtime
  ``expf`` (``dsp/target/rt/expf.c``) inlined, every branch a select.

The interpreter models RCPSP as the correctly rounded reciprocal (TI specifies 8 bits), and
no memory or cache stalls. The symbolic proofs do not depend on that model: RCPSP of a
symbolic value is a node. Needs tic6x binutils (skipped otherwise); no firmware.
"""

import hashlib
import importlib.util
import math
import random
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from c674x_emu import (
    INTERRUPT_CASES,
    MASK32,
    REGISTERS,
    Machine,
    Pool,
    Value,
    interrupt,
    parse_listing,
)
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
SIGN_BIT = 0x80000000
WMAC_CYCLES, COPY_CYCLES, EMPTY_CALL = 28, 18, 7  # kernel cycles: 2 n + these, or none to do
RPOST_CYCLES, IPRE_CYCLES, BITREV_CYCLES = 42, 39, 19  # 4 n + these (rpost, ipre), 2 n + this
MIN_INTERRUPTED = 24  # trips from which every SPLOOP kernel here can be interrupted
#: WS10 DF: three single-cycle instructions in wnr_bins (offsets from its entry) that still
#: write the register file through a unit in the same cycle as a 4-cycle instruction issued
#: 3 cycles earlier (SPRUFE8B 3.8.12, undefined results on the DSP): .L2 at +0x268 (ADD
#: after ADDSP), .S1 at +0x370 (CMPLTSP after ADDSP), .L1 at +0x38C ([A2] MV after ADDSP).
#: No unit swap removes them; the loop needs a new schedule. Known open: the model records
#: them instead of failing, and test_per_bin_kernel_matches_a_concrete_reference pins the
#: set, so a fix must empty it and no new hazard can hide behind it.
OPEN_BINS_HAZARDS = (0x268, 0x370, 0x38C)
IMAGES = ("dnr_v2b", "dnr_v2b_canary", "dnr_v2b_nlms", "dnr_v2b_noborrow", "placement")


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
    other_block: int  # cycles of the costliest block that processes no frame
    rfft: int
    irfft: int
    output: str  # SHA-256 of the output samples' bits, first 16 hex digits


PINS = (
    Pin(0, 512, 64, 33_327, 303, 8_413, 9_481, "9fdd1e248dbd77a9"),
    Pin(1, 256, 40, 18_143, 303, 4_661, 5_217, "60131da9814102bf"),
)


def symbols(layout: Path = LAYOUT) -> dict[str, int]:
    """Symbol addresses from an image's committed layout file."""
    found = {}
    for line in layout.read_text(encoding="utf-8").splitlines():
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
        self.tolerated = frozenset(self.symbols["wnr_bins"] + o for o in OPEN_BINS_HAZARDS)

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
        machine.tolerated = self.tolerated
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
    frames = [c for c in cycles if c > pin.other_block]
    assert max(cycles) == pin.frame_block, sorted(set(cycles))
    assert max(c for c in cycles if c <= pin.other_block) == pin.other_block, sorted(set(cycles))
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


def butterflies(
    pool: Pool,
    memory: dict[int, Value],
    run: tuple[int, int, int, int, int, int, int, int],
) -> dict[int, Value]:
    """The stores of ``wnr_bfly(za, zb, count, zstep, wr_at, tstep, mask, ws_at)`` by its C
    definition (wnr_fft.c): butterfly n with wr = wr_at[2 n tstep], wi = ws_at[...] ^ mask."""
    za, zb, count, zstep, wr_at, tstep, mask, ws_at = run
    out: dict[int, Value] = {}
    for n in range(count):
        a, b, t = za + 8 * n * zstep, zb + 8 * n * zstep, 8 * n * tstep
        wr, ws = memory[wr_at + t], memory[ws_at + t]
        assert isinstance(ws, int)
        wi = ws ^ mask
        zbr, zbi, zar, zai = memory[b], memory[b + 4], memory[a], memory[a + 4]
        br = pool.fop("subsp", pool.fop("mpysp", zbr, wr), pool.fop("mpysp", zbi, wi))
        bi = pool.fop("addsp", pool.fop("mpysp", zbr, wi), pool.fop("mpysp", zbi, wr))
        out[b], out[b + 4] = pool.fop("subsp", zar, br), pool.fop("subsp", zai, bi)
        out[a], out[a + 4] = pool.fop("addsp", zar, br), pool.fop("addsp", zai, bi)
    return out


# (count, zstep, tstep, half): one butterfly; a twiddle's run over every group (tstep 0,
# early stages); a group's run over its twiddles (late stages); and the largest of each
RUNS = ((1, 1, 1, 1), (2, 4, 0, 2), (3, 1, 2, 4), (5, 1, 1, 8), (128, 2, 0, 1), (64, 1, 1, 128))


@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize("quarter", [False, True], ids=["direct", "quarter"])
@pytest.mark.parametrize("mask", [0, SIGN_BIT], ids=["forward", "inverse"])
@pytest.mark.parametrize("shape", RUNS, ids=[f"count{r[0]}-zstep{r[1]}-tstep{r[2]}" for r in RUNS])
def test_butterfly_kernel_is_the_c_definition(
    shape: tuple[int, int, int, int], mask: int, *, quarter: bool, interrupts: str | int
) -> None:
    """D10.9 (d), and the interrupt audit: the stores do not change when interrupts land
    every result in flight between packets and pipe the SPLOOP down and up again
    (``c674x_emu.interrupt``)."""
    count, zstep, tstep, half = shape
    dsp = Dsp()
    pool = Pool()
    za, table = STATE, BUFFERS
    zb = za + 8 * half
    memory: dict[int, Value] = {za + 4 * i: pool.symbol("z", i) for i in range(1100)}
    # distinct concrete twiddle bits, so a wrong table address changes the graph
    memory.update({table + 4 * i: 0x3F000000 + 977 * i for i in range(300)})
    wr_at, ws_at = (table + 12, table + 8) if quarter else (table + 8, table + 12)
    run = (za, zb, count, zstep, wr_at, tstep, mask, ws_at)
    regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    regs.update(zip(("a4", "b4", "a6", "b6", "a8", "b8", "a10", "b10"), run, strict=True))
    regs.update(b15=STACK, b3=RETURN)
    machine = Machine(
        dsp.packets, pool, dict(regs), memory.__getitem__, lambda a: za <= a < za + 4 * 1100
    )
    cycles = interrupt(machine, interrupts).call(dsp.symbols["wnr_bfly"], RETURN)
    assert machine.stores == butterflies(pool, memory, run)
    assert interrupts != "plain" or cycles == 4 * count + 31
    assert machine.sploop_interrupts == (interrupts != "plain") or count < MIN_INTERRUPTED
    # it uses only A16-A31 and B16-B29: A0-A15 and B0-B15 (arguments included) are kept
    assert all(machine.regs[r] == regs[r] for r in REGISTERS if int(r[1:]) < 16)


CALLEE_SAVED = (
    "a10",
    "a11",
    "a12",
    "a13",
    "a14",
    "a15",
    "b3",
    "b10",
    "b11",
    "b12",
    "b13",
    "b14",
    "b15",
)


def run_kernel(  # noqa: PLR0913 - one call's inputs
    name: str,
    pool: Pool,
    memory: dict[int, Value],
    args: tuple[int, ...],
    writable: range,
    *,
    interrupts: str | int = "plain",
) -> tuple[Machine, int]:
    """Run the image's kernel ``name`` on ``memory`` (reads outside it fail) with ``args`` in
    A4, B4, A6, ... and ``interrupts`` (``c674x_emu.interrupt``); check it keeps the
    callee-saved registers; return it and its cycles."""
    dsp = Dsp()
    regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    regs.update(
        zip(("a4", "b4", "a6", "b6", "a8", "b8", "a10"), (a & MASK32 for a in args), strict=False)
    )
    regs.update(b15=STACK, b3=RETURN)
    machine = Machine(dsp.packets, pool, dict(regs), memory.__getitem__, writable.__contains__)
    cycles = interrupt(machine, interrupts).call(dsp.symbols[name], RETURN)
    assert all(machine.regs[r] == regs[r] for r in CALLEE_SAVED)
    return machine, cycles


def multiply_adds(
    pool: Pool, memory: dict[int, Value], run: tuple[int, int, int, int, int, int, int]
) -> dict[int, Value]:
    """The stores of ``wnr_wmac(add, dst, astep, src, tab, tstep, count)`` by its C definition
    (wnr.c): dst[n] = src[n] * tab[n tstep] + add[n astep]."""
    add, dst, astep, src, tab, tstep, count = run
    out: dict[int, Value] = {}
    for n in range(count):
        product = pool.fop("mpysp", memory[src + 4 * n], memory[tab + 4 * n * tstep])
        out[dst + 4 * n] = pool.fop("addsp", product, memory[add + 4 * n * astep])
    return out


# (count, astep, tstep, where dst is): none; one; the window products (add -0.0, astep 0)
# rising and falling, in place; the output block (tab 1.0, tstep 0); overlap-adds into the
# ring (dst = add); and the largest of each
WMAC_RUNS = (
    (0, 1, 1, "apart"),
    (1, 1, 1, "apart"),
    (3, 0, -1, "src"),
    (5, 1, 2, "add"),
    (48, 0, 0, "apart"),
    (128, 0, -2, "src"),
    (256, 1, 1, "add"),
)


@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize(
    "shape", WMAC_RUNS, ids=[f"count{r[0]}-astep{r[1]}-tstep{r[2]}-{r[3]}" for r in WMAC_RUNS]
)
def test_multiply_add_kernel_is_the_c_definition(
    shape: tuple[int, int, int, str], interrupts: str | int
) -> None:
    """D10.9 (e): ``wnr_wmac`` (wnr.c) on symbolic data stores the C definition's operation
    graphs, one element every 2 cycles."""
    count, astep, tstep, where = shape
    pool = Pool()
    src, add, table = STATE, STATE + 0x1000, BUFFERS
    memory: dict[int, Value] = {src + 4 * i: pool.symbol("src", i) for i in range(260)}
    memory.update({add + 4 * i: pool.symbol("add", i) for i in range(260)})
    # distinct concrete table bits, so a wrong table address changes the graph
    memory.update({table + 4 * i: 0x3F000000 + 977 * i for i in range(520)})
    dst = {"apart": STATE + 0x2000, "add": add, "src": src}[where]
    tab = table + 4 * (256 if tstep < 0 else 0)
    run = (add, dst, astep, src, tab, tstep, count)
    machine, cycles = run_kernel(
        "wnr_wmac", pool, memory, run, range(dst, dst + 4 * 260), interrupts=interrupts
    )
    assert machine.stores == multiply_adds(pool, memory, run)
    assert interrupts != "plain" or cycles == (2 * count + WMAC_CYCLES if count else EMPTY_CALL)
    assert machine.sploop_interrupts == (interrupts != "plain") or count < MIN_INTERRUPTED


@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize("pairs", [0, 1, 3, 24, 128])
def test_copy_kernel_copies(pairs: int, interrupts: str | int) -> None:
    """D10.9 (e): ``wnr_copy`` stores each word it loads, two every 2 cycles."""
    pool = Pool()
    src, dst = STATE, STATE + 0x1000
    memory: dict[int, Value] = {src + 4 * i: pool.symbol("src", i) for i in range(260)}
    machine, cycles = run_kernel(
        "wnr_copy", pool, memory, (dst, src, pairs), range(dst, dst + 1040), interrupts=interrupts
    )
    assert machine.stores == {dst + 4 * i: memory[src + 4 * i] for i in range(2 * pairs)}
    assert interrupts != "plain" or cycles == (2 * pairs + COPY_CYCLES if pairs else EMPTY_CALL)
    assert machine.sploop_interrupts == (interrupts != "plain") or pairs < MIN_INTERRUPTED


@pytest.mark.parametrize("image", IMAGES)
def test_the_fft_operands_are_doubleword_aligned(image: str) -> None:
    """LDDW/STDW need 8-byte alignment: the state holding work[] (whose offset wnr.c checks
    at compile time) must be placed at a multiple of 8 in every image."""
    layout = REPO_ROOT / "dsp" / "target" / image / f"{image}.layout"
    assert symbols(layout)["wnr"] % 8 == 0


HALF, MINUS_HALF = 0x3F000000, 0xBF000000  # 0.5f and -0.5f


def real_split(
    pool: Pool, memory: dict[int, Value], run: tuple[int, int, int, int, int], *, inverse: bool
) -> dict[int, Value]:
    """The stores of ``wnr_rpost`` (or, ``inverse``, ``wnr_ipre``) by its C definition
    (wnr_fft.c), for run = (lo, hi, count, tw, tstep)."""
    lo, hi, count, tw, tstep = run
    out: dict[int, Value] = {}

    def mpy(x: Value, y: Value) -> Value:
        return pool.fop("mpysp", x, y)

    def add(x: Value, y: Value) -> Value:
        return pool.fop("addsp", x, y)

    def sub(x: Value, y: Value) -> Value:
        return pool.fop("subsp", x, y)

    for n in range(count):
        a, c, w = lo + 8 * n, hi - 8 * n, tw + 8 * n * tstep
        ar, ai, cr, ci = memory[a], memory[a + 4], memory[c], memory[c + 4]
        wr, wi = memory[w], memory[w + 4]
        if inverse:
            # ei = 0.5 (ai + ci') is computed as 0.5 (ai - ci): IEEE 754 defines x - y as
            # x + (-y), bit for bit (the DSP's XOR for ci' collided with an ADDSP on .L2)
            ei = mpy(HALF, sub(ai, ci))
            ci = pool.xor(ci, SIGN_BIT)
            er = mpy(HALF, add(ar, cr))
            dr, di = sub(ar, cr), sub(ai, ci)
            or_ = mpy(HALF, add(mpy(dr, wr), mpy(di, wi)))
            oi = mpy(HALF, sub(mpy(di, wr), mpy(dr, wi)))
            out[a], out[a + 4] = sub(er, oi), add(ei, or_)
            out[c], out[c + 4] = add(er, oi), sub(or_, ei)
        else:
            er, ei = mpy(HALF, add(ar, cr)), mpy(HALF, sub(ai, ci))
            or_, oi = mpy(HALF, add(ai, ci)), mpy(MINUS_HALF, sub(ar, cr))
            tr = sub(mpy(wr, or_), mpy(wi, oi))
            ti = add(mpy(wr, oi), mpy(wi, or_))
            out[a], out[a + 4] = add(er, tr), add(ei, ti)
            out[c], out[c + 4] = sub(er, tr), pool.xor(sub(ei, ti), SIGN_BIT)
    return out


# (count, tstep): one; a few; FAST (frame 256) and NORMAL (512) as wnr_rfft calls them
SPLITS = ((1, 1), (2, 2), (3, 1), (63, 2), (127, 1))


@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize("inverse", [False, True], ids=["rpost", "ipre"])
@pytest.mark.parametrize("shape", SPLITS, ids=[f"count{s[0]}-tstep{s[1]}" for s in SPLITS])
def test_real_split_kernels_are_the_c_definition(
    shape: tuple[int, int], *, inverse: bool, interrupts: str | int
) -> None:
    """WS10 D10.9 FFT: ``wnr_rpost`` and ``wnr_ipre`` (wnr_fft.c) on symbolic spectra store
    the C definitions' operation graphs, one n every 4 cycles."""
    count, tstep = shape
    pool = Pool()
    buf, table = STATE, BUFFERS
    points = 2 * (count + 1)
    memory: dict[int, Value] = {buf + 4 * i: pool.symbol("z", i) for i in range(2 * points)}
    # distinct concrete twiddle bits, so a wrong table address changes the graph
    memory.update({table + 4 * i: 0x3F000000 + 977 * i for i in range(520)})
    run = (buf + 8, buf + 8 * (points - 1), count, table + 8 * tstep, tstep)
    name = "wnr_ipre" if inverse else "wnr_rpost"
    machine, cycles = run_kernel(
        name, pool, memory, run, range(buf, buf + 8 * points), interrupts=interrupts
    )
    assert machine.stores == real_split(pool, memory, run, inverse=inverse)
    assert interrupts != "plain" or cycles == 4 * count + (IPRE_CYCLES if inverse else RPOST_CYCLES)
    assert machine.sploop_interrupts == (interrupts != "plain") or count < MIN_INTERRUPTED


@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize("points", [2, 4, 8, 128, 256])
def test_bit_reversal_kernel_swaps_each_pair_once(points: int, interrupts: str | int) -> None:
    """WS10 D10.9 FFT: ``wnr_bitrev`` swaps z[i] and z[j], j the log2(points)-bit reversal
    of i, for each i < j, and stores nothing else, one index every 2 cycles."""
    pool = Pool()
    z = STATE
    bits_ = points.bit_length() - 1
    memory: dict[int, Value] = {z + 4 * i: pool.symbol("z", i) for i in range(2 * points)}
    machine, cycles = run_kernel(
        "wnr_bitrev",
        pool,
        memory,
        (z, points, 32 - bits_),
        range(z, z + 8 * points),
        interrupts=interrupts,
    )
    want: dict[int, Value] = {}
    for i in range(points):
        j = int(f"{i:0{bits_}b}"[::-1], 2) if bits_ else 0
        if i < j:
            for k in (0, 4):
                want[z + 8 * i + k], want[z + 8 * j + k] = (
                    memory[z + 8 * j + k],
                    memory[z + 8 * i + k],
                )
    assert machine.stores == want
    assert interrupts != "plain" or cycles == 2 * points + BITREV_CYCLES
    assert machine.sploop_interrupts == (interrupts != "plain") or points < MIN_INTERRUPTED


#: One shape per SPLOOP kernel, long enough to be interrupted at several stage boundaries
EVERY_BOUNDARY = (
    ("wnr_bfly", 16, lambda k: test_butterfly_kernel_is_the_c_definition(
        (16, 1, 1, 16), SIGN_BIT, quarter=True, interrupts=k)),
    ("wnr_wmac", 24, lambda k: test_multiply_add_kernel_is_the_c_definition(
        (24, 1, 1, "add"), k)),
    ("wnr_copy", 24, lambda k: test_copy_kernel_copies(24, k)),
    ("wnr_rpost", 24, lambda k: test_real_split_kernels_are_the_c_definition(
        (24, 1), inverse=False, interrupts=k)),
    ("wnr_ipre", 24, lambda k: test_real_split_kernels_are_the_c_definition(
        (24, 1), inverse=True, interrupts=k)),
    ("wnr_bitrev", 32, lambda k: test_bit_reversal_kernel_swaps_each_pair_once(32, k)),
)  # fmt: skip


@pytest.mark.parametrize(
    ("name", "trips", "check"), EVERY_BOUNDARY, ids=[e[0] for e in EVERY_BOUNDARY]
)
def test_sploop_kernels_survive_an_interrupt_at_every_stage_boundary(
    name: str, trips: int, check: Callable[[int], None]
) -> None:
    """The interrupt audit (NOTES 9.8): each SPLOOP kernel keeps its stores whichever stage
    boundary an interrupt drains it at (``c674x_emu.Machine.sploop_interrupt``)."""
    assert name.startswith("wnr_")
    for boundary in range(trips):  # past the last boundary the machine repeats the last
        check(boundary)


def test_model_breaks_a_value_carried_across_iterations_in_flight() -> None:
    """Positive control for the SPLOOP interrupt model. Each iteration loads x, squares it,
    and stores a6 one cycle after its own MPYSP issues: a6 then still holds the square of
    two iterations back, a value that crosses iterations while a write to it is in flight.
    Uninterrupted, the store of iteration i is x[i-2]^2. An interrupt drains the started
    iterations and lands every write (SPRUFE8B 7.13.4), so the first iteration after the
    pipe-up stores x[i-1]^2: the model must see the difference."""
    rows = (
        "mvc .S2 b0,ilc", "nop 4", "sploop 2",
        "ldw .D1T2 *a4++(4),b5", "nop 5", "mpysp .M1X b5,b5,a6",
        "stw .D2T1 a6,*b4++(4)", "|| spkernel 3,0",
        "nop 4", "b .S2 b3", "nop 5",
    )  # fmt: skip
    text = "\n".join(f"{0x1000 + 4 * i:x}:\t00000000\t{r}" for i, r in enumerate(rows))
    source, sink, trips = 0x2000, 0x3000, 12
    pool = Pool()
    stored: dict[str | int, list[Value]] = {}
    for case in ("plain", 0):
        regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
        regs.update(b0=trips, a4=source, b4=sink, a6=pool.symbol("a6"), b3=RETURN)
        machine = Machine(
            parse_listing(text), pool, regs, lambda a: pool.symbol("x", a),
            lambda a: sink <= a < sink + 4 * trips,
        )  # fmt: skip
        interrupt(machine, case).call(0x1000, RETURN)
        assert machine.sploop_interrupts == (case != "plain")
        stored[case] = [machine.stores[sink + 4 * i] for i in range(trips)]
    x = [pool.symbol("x", source + 4 * i) for i in range(trips)]
    square = [pool.fop("mpysp", v, v) for v in x]
    assert stored["plain"][2:] == square[:-2]
    assert stored[0][1] == square[0]  # boundary 1: one iteration started, then the pipe-up
    assert stored[0][2:] == square[:-2]


@pytest.mark.parametrize("image", IMAGES)
def test_the_twiddle_table_is_doubleword_aligned(image: str) -> None:
    """wnr_rpost and wnr_ipre read twiddle pairs with LDDW: the table must be at a
    multiple of 8 in every image."""
    layout = REPO_ROOT / "dsp" / "target" / image / f"{image}.layout"
    assert symbols(layout)["wnr_tw512"] % 8 == 0


# --------------------------------------------------------------------------- D10.9 (f)
def _header_floats() -> dict[str, float]:
    """The hex-float tunables of dsp/kernels/src/wnr_tables.h (``#define NAME 0x1.8p-1f``)."""
    found = {}
    text = (REPO_ROOT / "dsp" / "kernels" / "src" / "wnr_tables.h").read_text(encoding="utf-8")
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] == "#define" and fields[2].startswith("0x1."):
            found[fields[1]] = float.fromhex(fields[2].removesuffix("f"))
    return found


def f32(value: float) -> float:
    """``value`` rounded to single precision (one rounding of an exact double result of
    two singles, as GCC folds a constant float expression)."""
    rounded: float = struct.unpack("<f", struct.pack("<f", value))[0]
    return rounded


def signed(value: int) -> int:
    """A 32-bit word as a two's-complement integer."""
    value &= MASK32
    return value - (1 << 32) if value >> 31 else value


WNR_BINS_MAX = 257  # wnr.h: noise[], spp[] and prev_g2_snr[] are this long, back to back
_T = _header_floats()
XI_H1 = _T["WNR_XI_H1"]
WIENER = {  # wnr.c's constants as GCC folds them, by name
    "TINY": bits(1e-30),
    "ONE": bits(1.0),
    "TWO": bits(2.0),
    "ZERO": 0,
    "SIGN": SIGN_BIT,
    "RATIO": bits(f32(XI_H1 / f32(1.0 + XI_H1))),
    "ONEXI": bits(f32(1.0 + XI_H1)),
    "SPPS": bits(_T["WNR_SPP_SMOOTH"]),
    "ONE_SPPS": bits(f32(1.0 - _T["WNR_SPP_SMOOTH"])),
    "CAP": bits(_T["WNR_SPP_CAP"]),
    "NS": bits(_T["WNR_NOISE_SMOOTH"]),
    "ONE_NS": bits(f32(1.0 - _T["WNR_NOISE_SMOOTH"])),
    "ALPHA": bits(_T["WNR_ALPHA_DD"]),
    "ONE_ALPHA": bits(f32(1.0 - _T["WNR_ALPHA_DD"])),
    "XIMIN": bits(_T["WNR_XI_MIN"]),
}
TAYLOR = tuple(bits(f32(1.0 / d)) for d in (5040.0, 720.0, 120.0, 24.0, 6.0, 2.0, 1.0, 1.0))
"""expf.c's Taylor coefficients, innermost first: 1/5040 ... 1/2, 1, 1."""
EXPF = {  # dsp/target/rt/expf.c's literals, and its folded constants
    "LOG2E": bits(1.44269504),
    "LN2_HI": 0x3F317200,
    "LN2_LO": 0x35BFBE8E,
    "X_MAX": bits(88.7228394),
    "X_MIN": bits(-103.972084),
    "INF": 0x7F800000,  # pow2(127) * 2.0f
    "P2M64": 0x1F800000,  # pow2(-64)
}


@dataclass(frozen=True)
class Bins:
    """One ``wnr_bins`` call: the arrays' addresses and the scalar arguments (as bits)."""

    work: int
    noise: int
    bins: int
    oversub: Value
    floor: Value
    startup: int
    seen: int
    inverse: int


class Graph:
    """The C definitions' operations on :class:`Pool` values (nodes, or bits when concrete)."""

    def __init__(self, pool: Pool) -> None:
        self.pool = pool

    def mpy(self, a: Value, b: Value) -> Value:
        return self.pool.fop("mpysp", a, b)

    def add(self, a: Value, b: Value) -> Value:
        return self.pool.fop("addsp", a, b)

    def sub(self, a: Value, b: Value) -> Value:
        return self.pool.fop("subsp", a, b)

    def gt(self, a: Value, b: Value) -> Value:
        return self.pool.fop("cmpgtsp", a, b)

    def lt(self, a: Value, b: Value) -> Value:
        return self.pool.fop("cmpltsp", a, b)

    def eq(self, a: Value, b: Value) -> Value:
        return self.pool.fop("cmpeqsp", a, b)

    def ite(self, cond: Value, then: Value, other: Value) -> Value:
        return self.pool.ite(cond, then, other)

    def neg(self, a: Value) -> Value:
        """-a: the sign bit flipped (XOR)."""
        return a ^ SIGN_BIT if isinstance(a, int) else self.pool.xor(a, SIGN_BIT)

    def int_op(self, op: str, a: Value, b: int) -> Value:
        """ADD, SHL, CMPLT or CMPGT of the exponent and a constant."""
        if not isinstance(a, int):
            return self.pool.integer(op, a, b & MASK32)
        x, y = signed(a), signed(b)
        if op == "shl":
            return (a << b) & MASK32
        return {"add": x + y, "cmplt": int(x < y), "cmpgt": int(x > y)}[op] & MASK32

    def recip(self, b: Value) -> Value:
        """1 / b on the C674x (src/wnr_div.h: GCC's RCPSP and two Newton steps)."""
        two = WIENER["TWO"]
        x0 = self.pool.unary("rcpsp", b)
        x1 = self.mpy(x0, self.sub(two, self.mpy(b, x0)))
        return self.mpy(x1, self.sub(two, self.mpy(b, x1)))

    def div(self, a: Value, b: Value) -> Value:
        """WNR_DIV(a, b): a times the reciprocal; GCC folds 1.0f * y to y (exact)."""
        return self.recip(b) if a == WIENER["ONE"] else self.mpy(a, self.recip(b))

    def expf(self, x: Value) -> Value:
        """dsp/target/rt/expf.c."""
        e = EXPF
        kf = self.mpy(x, e["LOG2E"])
        half = bits(0.5)
        rounded = self.ite(self.lt(kf, WIENER["ZERO"]), self.sub(kf, half), self.add(kf, half))
        k = self.pool.unary("sptrunc", rounded)
        fk = self.pool.unary("intsp", k)
        r = self.sub(self.sub(x, self.mpy(fk, e["LN2_HI"])), self.mpy(fk, e["LN2_LO"]))
        p = self.mpy(r, TAYLOR[0])
        for i, c in enumerate(TAYLOR[1:]):
            p = self.add(c, p)
            if i < len(TAYLOR) - 2:
                p = self.mpy(r, p)

        def pow2(bias: int) -> Value:  # the bits of 2^(k + bias - 127)
            return self.int_op("shl", self.int_op("add", k, bias), 23)

        sub = self.mpy(self.mpy(p, pow2(64 + 127)), e["P2M64"])
        ovf = self.mpy(self.mpy(p, pow2(126)), WIENER["TWO"])
        normal = self.mpy(p, pow2(127))
        res = self.ite(
            self.int_op("cmplt", k, -126), sub, self.ite(self.int_op("cmpgt", k, 127), ovf, normal)
        )
        res = self.ite(self.lt(x, e["X_MIN"]), WIENER["ZERO"], res)
        res = self.ite(self.gt(x, e["X_MAX"]), e["INF"], res)
        return self.ite(self.eq(x, x), res, x)


def wiener_bins(pool: Pool, memory: dict[int, Value], run: Bins) -> dict[int, Value]:
    """The stores of ``wnr_bins`` by its C definition (wnr.c, the host build), with the
    DSP's division and the runtime expf."""
    g, w = Graph(pool), WIENER
    out: dict[int, Value] = {}
    spp_at, prev_at = run.noise + 4 * WNR_BINS_MAX, run.noise + 8 * WNR_BINS_MAX
    # inverse != 0 ? sum * inverse : sum * x2(seen + 1), as sum * (one or the other)
    scale = g.ite(g.eq(run.inverse, w["ZERO"]), g.recip(g.add(run.seen, w["ONE"])), run.inverse)
    for k in range(run.bins):
        re, im = memory[run.work + 8 * k], memory[run.work + 8 * k + 4]
        p = g.add(g.mpy(re, re), g.mpy(im, im))
        n = memory[run.noise + 4 * k]
        spp = memory[spp_at + 4 * k]
        if run.startup:
            n = g.mpy(g.add(g.mpy(n, run.seen), p), scale)
        else:
            snr = g.div(p, g.ite(g.gt(n, w["TINY"]), n, w["TINY"]))
            x = g.mpy(g.neg(snr), w["RATIO"])
            denominator = g.add(w["ONE"], g.mpy(w["ONEXI"], g.expf(x)))
            presence = g.ite(g.eq(denominator, w["ONE"]), w["ONE"], g.div(w["ONE"], denominator))
            spp = g.add(g.mpy(w["SPPS"], spp), g.mpy(w["ONE_SPPS"], presence))
            capped = g.ite(g.gt(presence, w["CAP"]), w["CAP"], presence)
            presence = g.ite(g.gt(spp, w["CAP"]), capped, presence)
            expected = g.add(g.mpy(g.sub(w["ONE"], presence), p), g.mpy(presence, n))
            n = g.add(g.mpy(w["NS"], n), g.mpy(w["ONE_NS"], expected))
        out[run.noise + 4 * k] = n
        out[spp_at + 4 * k] = spp  # a start-up frame stores the value it loaded
        n = g.mpy(run.oversub, n)
        n = g.ite(g.lt(n, w["TINY"]), w["TINY"], n)
        gamma = g.div(p, n)
        ml = g.sub(gamma, w["ONE"])
        ml = g.ite(g.lt(ml, w["ZERO"]), w["ZERO"], ml)
        xi = g.add(g.mpy(w["ALPHA"], memory[prev_at + 4 * k]), g.mpy(w["ONE_ALPHA"], ml))
        xi = g.ite(g.lt(xi, w["XIMIN"]), w["XIMIN"], xi)
        gain = g.div(xi, g.add(w["ONE"], xi))
        gain = g.ite(g.lt(gain, run.floor), run.floor, gain)
        out[prev_at + 4 * k] = g.mpy(g.mpy(gain, gain), gamma)
        out[run.work + 8 * k] = g.mpy(re, gain)
        out[run.work + 8 * k + 4] = g.mpy(im, gain)
    return out


BINS_II, BINS_STAGES, BINS_CYCLES = 46, 8, 46  # wnr_bins: 46 (bins + 7) + 46 cycles
POW2_INVERSE = (1.0, 0.5, 0.0, 0.25, 0.0, 0.0, 0.0, 0.125)  # wnr.c, by frames seen
# (bins, startup, frames seen): the steady state and start-up frames (inverse 0 divides by
# seen + 1) for one bin, a few, FAST (129) and NORMAL (257)
BINS_RUNS = tuple(
    (bins, startup, seen)
    for bins in (1, 2, 3, 129, 257)
    for startup, seen in ((0, 8), (1, 0), (1, 2), (1, 7))
) + tuple((3, 1, seen) for seen in (1, 3, 4, 5, 6))


@pytest.mark.parametrize("interrupts", [False, True], ids=["plain", "interrupted"])
@pytest.mark.parametrize(
    "run", BINS_RUNS, ids=[f"bins{r[0]}-startup{r[1]}-seen{r[2]}" for r in BINS_RUNS]
)
def test_per_bin_kernel_is_the_c_definition(run: tuple[int, int, int], *, interrupts: bool) -> None:
    """WS10 D10.9 (f): ``wnr_bins`` (wnr.c), the fused noise tracker and gain with expf
    inlined, on a symbolic spectrum, noise, spp and prev, and symbolic oversub and floor,
    stores the C definition's operation graphs, one bin every 46 cycles.

    The arrays sit where ``wnr_state`` keeps them (history[256], work[514], noise[257],
    spp[257], prev_g2_snr[257], then 15 words of fields), and only that state and the
    image are readable: the software pipeline's loads for bins outside [0, bins) stay
    inside the state, and its stores are exactly the C definition's.

    The loop is not an SPLOOP (an iteration is far longer than the loop buffer), and the
    main loop runs with interrupts enabled, so it must be single-assignment code:
    ``interrupted`` lands every result in flight at every packet boundary outside a
    branch's delay slots, as an interrupt would, and the stores must not change."""
    bins, startup, seen = run
    pool = Pool()
    dsp = Dsp()
    state_words = 256 + 514 + 3 * WNR_BINS_MAX + 15
    work = STATE + 4 * 256
    noise = work + 4 * 514
    spp, prev = noise + 4 * WNR_BINS_MAX, noise + 8 * WNR_BINS_MAX
    memory: dict[int, Value] = {STATE + 4 * i: pool.symbol("st", i) for i in range(state_words)}
    inverse = POW2_INVERSE[seen] if startup else 1.0  # wnr.c passes pow2_inverse[0] then
    call = Bins(work, noise, bins, pool.symbol("oversub"), pool.symbol("floor"), startup,
                bits(float(seen)), bits(inverse))  # fmt: skip
    args = (
        work,
        noise,
        spp,
        prev,
        bins,
        call.oversub,
        call.floor,
        startup,
        call.seen,
        call.inverse,
    )
    regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    regs.update(
        zip(("a4", "b4", "a6", "b6", "a8", "b8", "a10", "b10", "a12", "b12"), args, strict=True)
    )
    regs.update(b15=STACK, b3=RETURN)

    def word(address: int) -> Value:
        if address in memory:
            return memory[address]
        assert CODE_ADDRESS <= address < CODE_ADDRESS + len(dsp.image), hex(address)
        return dsp.word(address)

    frame = range(STACK - 64, STACK)
    writable = range(work, prev + 4 * WNR_BINS_MAX)
    machine = Machine(dsp.packets, pool, dict(regs), word, lambda a: a in writable or a in frame)
    machine.tolerated = dsp.tolerated
    machine.drain = interrupts
    cycles = machine.call(dsp.symbols["wnr_bins"], RETURN)
    stores = {a: v for a, v in machine.stores.items() if a not in frame}
    assert stores == wiener_bins(pool, memory, call)
    assert cycles == BINS_II * (bins + BINS_STAGES - 1) + BINS_CYCLES
    assert all(machine.regs[r] == regs[r] for r in CALLEE_SAVED)


def test_per_bin_kernel_matches_a_concrete_reference() -> None:
    """The same with concrete data (the interpreter's IEEE single precision): every bin of a
    steady-state frame of random spectra, a cross-check of the symbolic proof's reference."""
    pool = Pool(concrete=True)
    dsp = Dsp()
    rng = random.Random(11)  # noqa: S311 - test data
    work = STATE + 4 * 256
    noise = work + 4 * 514
    memory: dict[int, Value] = {work + 4 * i: bits(rng.uniform(-2.0, 2.0)) for i in range(514)}
    memory.update({noise + 4 * i: bits(rng.uniform(0.0, 1e-3)) for i in range(WNR_BINS_MAX)})
    memory.update(
        {noise + 4 * i: bits(rng.uniform(0.0, 1.0)) for i in range(WNR_BINS_MAX, 3 * WNR_BINS_MAX)}
    )
    call = Bins(work, noise, WNR_BINS_MAX, bits(1.7), bits(0.1), 0, bits(8.0), bits(1.0))
    args = (work, noise, noise + 4 * WNR_BINS_MAX, noise + 8 * WNR_BINS_MAX, WNR_BINS_MAX,
            call.oversub, call.floor, 0, call.seen, call.inverse)  # fmt: skip
    regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    regs.update(
        zip(("a4", "b4", "a6", "b6", "a8", "b8", "a10", "b10", "a12", "b12"), args, strict=True)
    )
    regs.update(b15=STACK, b3=RETURN)
    frame = range(STACK - 64, STACK)
    machine = Machine(
        dsp.packets,
        pool,
        dict(regs),
        lambda a: memory.get(a, dsp.word(a)),
        lambda a: a in frame or work <= a < noise + 12 * WNR_BINS_MAX,
    )
    machine.tolerated = dsp.tolerated
    machine.call(dsp.symbols["wnr_bins"], RETURN)
    assert machine.tolerated_seen == dsp.tolerated  # the known-open hazards, and only those
    stores = {a: v for a, v in machine.stores.items() if a not in frame}
    assert stores == wiener_bins(pool, memory, call)
