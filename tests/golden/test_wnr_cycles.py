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
SIGN_BIT = 0x80000000
WMAC_CYCLES, COPY_CYCLES, EMPTY_CALL = 28, 18, 7  # kernel cycles: 2 n + these, or none to do
RPOST_CYCLES, IPRE_CYCLES, BITREV_CYCLES = 42, 39, 19  # 4 n + these (rpost, ipre), 2 n + this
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
    Pin(0, 512, 64, 110_072, 303, 8_413, 9_481, "9fdd1e248dbd77a9"),
    Pin(1, 256, 40, 56_488, 303, 4_661, 5_217, "60131da9814102bf"),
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


@pytest.mark.parametrize("quarter", [False, True], ids=["direct", "quarter"])
@pytest.mark.parametrize("mask", [0, SIGN_BIT], ids=["forward", "inverse"])
@pytest.mark.parametrize("shape", RUNS, ids=[f"count{r[0]}-zstep{r[1]}-tstep{r[2]}" for r in RUNS])
def test_butterfly_kernel_is_the_c_definition(
    shape: tuple[int, int, int, int], mask: int, *, quarter: bool
) -> None:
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
    cycles = machine.call(dsp.symbols["wnr_bfly"], RETURN)
    assert machine.stores == butterflies(pool, memory, run)
    assert cycles == 4 * count + 31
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


def run_kernel(
    name: str, pool: Pool, memory: dict[int, Value], args: tuple[int, ...], writable: range
) -> tuple[Machine, int]:
    """Run the image's kernel ``name`` on ``memory`` (reads outside it fail) with ``args`` in
    A4, B4, A6, ...; check it keeps the callee-saved registers; return it and its cycles."""
    dsp = Dsp()
    regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    regs.update(
        zip(("a4", "b4", "a6", "b6", "a8", "b8", "a10"), (a & MASK32 for a in args), strict=False)
    )
    regs.update(b15=STACK, b3=RETURN)
    machine = Machine(dsp.packets, pool, dict(regs), memory.__getitem__, writable.__contains__)
    cycles = machine.call(dsp.symbols[name], RETURN)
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


@pytest.mark.parametrize(
    "shape", WMAC_RUNS, ids=[f"count{r[0]}-astep{r[1]}-tstep{r[2]}-{r[3]}" for r in WMAC_RUNS]
)
def test_multiply_add_kernel_is_the_c_definition(shape: tuple[int, int, int, str]) -> None:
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
    machine, cycles = run_kernel("wnr_wmac", pool, memory, run, range(dst, dst + 4 * 260))
    assert machine.stores == multiply_adds(pool, memory, run)
    assert cycles == (2 * count + WMAC_CYCLES if count else EMPTY_CALL)


@pytest.mark.parametrize("pairs", [0, 1, 3, 24, 128])
def test_copy_kernel_copies(pairs: int) -> None:
    """D10.9 (e): ``wnr_copy`` stores each word it loads, two every 2 cycles."""
    pool = Pool()
    src, dst = STATE, STATE + 0x1000
    memory: dict[int, Value] = {src + 4 * i: pool.symbol("src", i) for i in range(260)}
    machine, cycles = run_kernel(
        "wnr_copy", pool, memory, (dst, src, pairs), range(dst, dst + 1040)
    )
    assert machine.stores == {dst + 4 * i: memory[src + 4 * i] for i in range(2 * pairs)}
    assert cycles == (2 * pairs + COPY_CYCLES if pairs else EMPTY_CALL)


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
            ci = pool.xor(ci, SIGN_BIT)
            er, ei = mpy(HALF, add(ar, cr)), mpy(HALF, add(ai, ci))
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


@pytest.mark.parametrize("inverse", [False, True], ids=["rpost", "ipre"])
@pytest.mark.parametrize("shape", SPLITS, ids=[f"count{s[0]}-tstep{s[1]}" for s in SPLITS])
def test_real_split_kernels_are_the_c_definition(shape: tuple[int, int], *, inverse: bool) -> None:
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
    machine, cycles = run_kernel(name, pool, memory, run, range(buf, buf + 8 * points))
    assert machine.stores == real_split(pool, memory, run, inverse=inverse)
    assert cycles == 4 * count + (IPRE_CYCLES if inverse else RPOST_CYCLES)


@pytest.mark.parametrize("points", [2, 4, 8, 128, 256])
def test_bit_reversal_kernel_swaps_each_pair_once(points: int) -> None:
    """WS10 D10.9 FFT: ``wnr_bitrev`` swaps z[i] and z[j], j the log2(points)-bit reversal
    of i, for each i < j, and stores nothing else, one index every 2 cycles."""
    pool = Pool()
    z = STATE
    bits_ = points.bit_length() - 1
    memory: dict[int, Value] = {z + 4 * i: pool.symbol("z", i) for i in range(2 * points)}
    machine, cycles = run_kernel(
        "wnr_bitrev", pool, memory, (z, points, 32 - bits_), range(z, z + 8 * points)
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
    assert cycles == 2 * points + BITREV_CYCLES


@pytest.mark.parametrize("image", IMAGES)
def test_the_twiddle_table_is_doubleword_aligned(image: str) -> None:
    """wnr_rpost and wnr_ipre read twiddle pairs with LDDW: the table must be at a
    multiple of 8 in every image."""
    layout = REPO_ROOT / "dsp" / "target" / image / f"{image}.layout"
    assert symbols(layout)["wnr_tw512"] % 8 == 0
