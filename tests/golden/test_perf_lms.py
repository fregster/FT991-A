"""Golden test for WS10 D10.1 (``patches/perf-lms/``): the rewritten ``lms()`` equals stock.

The proof is translation validation by symbolic execution. The C674x interpreter
(``tests/c674x_emu.py``) runs a routine's objdump listing on symbolic inputs (``x``,
``w``, ``d``, ``mu``, ``leak``, ``beta``, ``e_prev``) at stock's real argument addresses,
building hash-consed operation graphs. :func:`reference` builds the graphs of stock
``lms()`` as described in ``analysis/perf/NOTES.md`` section 2. Identical graphs mean the
same float operations on the same operands in the same order, so every output bit is
equal whatever the hardware's float details.

- **Toolchain only (CI when binutils are built):** the patch set's bytes, disassembled,
  equal :func:`reference` for the real trip counts (128 taps, 48 samples) and for edge
  counts, preserve the callee-saved registers and write nothing else.
- **With firmware:** stock ``lms()`` equals the same :func:`reference`, so the rewrite
  equals stock; and both give bit-identical concrete results on random data.

Cycle counts come from the same model (no memory or cross-path stalls inside the loop).
"""

import functools
import importlib.util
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
    CALLEE_SAVED,
    MASK32,
    REGISTERS,
    Machine,
    ModelError,
    Pool,
    Value,
    parse_listing,
)
from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import PatchSet

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "perf-lms" / "perf-lms.toml"
IMAGE = ("bab8d0043287eced982863071c1b8e122b5ee311c53946ea601aefd34643ea88", 123_972)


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
needs_tic6x = pytest.mark.skipif(not asm.available("tic6x"), reason="tic6x binutils not built")

LMS = 0x1180D900
STOCK_SPAN = 0x120  # lms() runs on into the fetch packet at 0x1180DA00
# The call at 0x1180DC90 (analysis/perf/NOTES.md 2.1): fixed buffers and trip counts.
X, W, Y_OUT, E_OUT, D = 0x1182FDD8, 0x1182F7D8, 0x1182F9D8, 0x1182FBD8, 0x118301D8
TAPS, SAMPLES = 128, 48
DP = 0x11835E08  # B14, set by c_int00
MU, LEAK = DP + 404, DP + 400
SP = 0x11835000
RETURN = 0x0BAD0000
PLUS_10, MINUS_10 = 0x41200000, 0xC1200000
X_WORDS = TAPS + SAMPLES


def seeded(seed: int) -> random.Random:
    """Reproducible test data (not cryptographic)."""
    return random.Random(seed)  # noqa: S311


def patch_set() -> PatchSet:
    """The committed patch set."""
    return PatchSet.from_bytes(SET.read_bytes(), source=SET.name)


def listing(data: bytes, address: int) -> str:
    """``tic6x-elf-objdump`` output for ``data`` loaded at ``address``, addresses kept."""
    flags = asm.ARCH_TOOLS["tic6x"].objdump_flags
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "code.bin"
        path.write_bytes(data)
        command = [
            str(asm.tool("tic6x", "objdump")), "-D", "-b", "binary", *flags,
            f"--adjust-vma=0x{address:X}", str(path),
        ]  # fmt: skip
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


@dataclass(frozen=True)
class Outcome:
    """What a caller can observe after one call."""

    result: Value
    memory: dict[int, Value]
    callee_saved: dict[str, Value]
    cycles: int


def inputs(pool: Pool, rng: random.Random | None) -> tuple[dict[int, Value], Value, Value]:
    """Memory, beta and e_prev: symbols, or random float32 bits when ``rng`` is given."""

    def value(name: str, index: int = 0) -> Value:
        if rng is None:
            return pool.symbol(name, index)
        return int.from_bytes(struct.pack("<f", rng.uniform(-1.0, 1.0)), "little")

    memory: dict[int, Value] = {}
    for base, name, words in ((X, "x", X_WORDS), (W, "w", TAPS), (D, "d", SAMPLES)):
        for index in range(words):
            memory[base + 4 * index] = value(name, index)
    memory[MU] = value("mu") if rng is None else 0x3A83126F  # 1e-3
    memory[LEAK] = value("leak") if rng is None else 0x3F7FF972  # 0.9999
    return memory, value("beta"), value("e_prev")


def run(packets: str, pool: Pool, taps: int, samples: int, rng: random.Random | None) -> Outcome:
    """Call the routine in ``packets`` (a listing) as dnr_process does."""
    memory, beta, e_prev = inputs(pool, rng)
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(
        a4=X, b4=W, a6=D, b6=E_OUT, a8=Y_OUT, b8=beta, a10=e_prev,
        b10=taps & MASK32, a12=samples & MASK32, b14=DP, b15=SP, b3=RETURN,
    )  # fmt: skip
    initial = dict(regs)
    outputs = {W + 4 * i for i in range(max(taps, 0))} | {
        base + 4 * n for base in (Y_OUT, E_OUT) for n in range(max(samples, 0))
    }
    stack = range(SP - 16, SP + 8)
    machine = Machine(
        parse_listing(packets), pool, regs,
        memory=lambda address: memory.get(address, pool.symbol("undef", address)),
        writable=lambda address: address in outputs or address in stack,
    )  # fmt: skip
    cycles = machine.call(LMS, RETURN)
    written = {a: v for a, v in machine.stores.items() if a in outputs}
    saved = {
        name: machine.regs[name] for name in CALLEE_SAVED if machine.regs[name] != initial[name]
    }
    return Outcome(machine.regs["a4"], written, saved, cycles)


def reference(
    pool: Pool, taps: int, samples: int, rng: random.Random | None
) -> tuple[Value, dict[int, Value]]:
    """Stock lms() as analysed (NOTES section 2): return value and memory written."""
    memory, beta, e = inputs(pool, rng)
    written: dict[int, Value] = {}
    mu, leak = memory[MU], memory[LEAK]

    def clip(v: Value) -> Value:
        v = pool.ite(pool.fop("cmpgtsp", v, PLUS_10), PLUS_10, v)
        return pool.ite(pool.fop("cmpltsp", v, MINUS_10), MINUS_10, v)

    for n in range(samples):
        g1 = pool.fop("mpysp", beta, e)
        y: Value = 0  # +0.0
        for i in range(taps):
            x = memory[X + 4 * (n + i)]
            w = written.get(W + 4 * i, memory[W + 4 * i])
            t = pool.fop("addsp", w, pool.fop("mpysp", g1, pool.fop("mpysp", mu, x)))
            w = pool.fop("mpysp", leak, t)
            written[W + 4 * i] = w
            y = pool.fop("addsp", pool.fop("mpysp", w, x), y)
        y = clip(y)
        written[Y_OUT + 4 * n] = y
        e = clip(pool.fop("subsp", memory[D + 4 * n], y))
        written[E_OUT + 4 * n] = e
    return e, written


COUNTS = [(TAPS, SAMPLES), (1, 1), (2, 3), (5, 2), (4, 1), (0, 3), (-3, 2), (3, 0), (2, -1)]


def test_evidence_resolves() -> None:
    evidence.check(patch_set().evidence_links(), REPO_ROOT)


def rewrite() -> str:
    (entry,) = patch_set().entries
    assert entry.address == LMS
    return listing(entry.replacement, LMS)


@needs_tic6x
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_rewrite_equals_the_reference(taps: int, samples: int) -> None:
    pool = Pool()
    outcome = run(rewrite(), pool, taps, samples, None)
    result, written = reference(pool, taps, samples, None)
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}


@needs_tic6x
def test_rewrite_matches_plain_float_arithmetic() -> None:
    pool = Pool(concrete=True)
    outcome = run(rewrite(), pool, TAPS, SAMPLES, seeded(991))
    result, written = reference(pool, TAPS, SAMPLES, seeded(991))
    assert (outcome.result, outcome.memory) == (result, written)
    assert outcome.cycles < 28_000  # stock: about 180k (test_stock_and_rewrite_agree_bit_for_bit)


@needs_tic6x
def test_model_refuses_a_cross_path_read_in_the_loop_buffer() -> None:
    # x lands in b30 and is read over the cross path in its landing cycle (c5)
    text = rewrite().replace("ldw .D1T1 *a16++(4),a17", "ldw .D1T2 *a16++(4),b30")
    text = text.replace("mpysp .M1 a18,a17,a19", "mpysp .M1X a18,b30,a19")
    assert "b30" in text
    with pytest.raises(ModelError, match="fresh b30 cross-path"):
        run(text, Pool(), 4, 1, None)


@needs_tic6x
def test_model_refuses_two_cross_path_registers_on_one_side() -> None:
    """The first D10.1 schedule read a6 and a8 over 2X in one packet (SPRUFE8B 2.4 allows
    one source per side per cycle); the fix moved ``mv .d2x a8,b20`` one packet later."""
    fixed = rewrite()
    assert "|| or .D2X 0,a8,b20" in fixed
    old = fixed.replace("|| or .D1X 0,b8,a9", "|| or .D2X 0,a8,b20", 1)
    with pytest.raises(ModelError, match=r"two cross-path reads on side b \(a6 and a8\)"):
        run(old, Pool(), 4, 1, None)


def stock(firmware_file: Loader) -> str:
    """The listing of stock lms(), from the pinned DSP V01.12."""
    return _stock_listing(firmware_file("AH067_V0112.dat", "V01.12"))


@functools.cache
def _stock_listing(raw: bytes) -> str:
    code = DspFirmware.from_bytes(raw).read(LMS, STOCK_SPAN)
    assert code[:0x100] == patch_set().entries[0].expected
    return listing(code, LMS)


@needs_tic6x
@pytest.mark.firmware
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_stock_equals_the_reference(firmware_file: Loader, taps: int, samples: int) -> None:
    pool = Pool()
    outcome = run(stock(firmware_file), pool, taps, samples, None)
    result, written = reference(pool, taps, samples, None)
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}


@needs_tic6x
@pytest.mark.firmware
def test_stock_and_rewrite_agree_bit_for_bit(firmware_file: Loader) -> None:
    old = run(stock(firmware_file), Pool(concrete=True), TAPS, SAMPLES, seeded(7))
    new = run(rewrite(), Pool(concrete=True), TAPS, SAMPLES, seeded(7))
    assert (old.result, old.memory) == (new.result, new.memory)
    assert old.cycles > 6 * new.cycles


@pytest.mark.firmware
def test_builds_to_the_pinned_image(firmware_file: Loader) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    result = apply_patch_sets(stock_raw, [patch_set()])
    assert (known_files.sha256(result.image), len(result.image)) == IMAGE
    built = DspFirmware.from_bytes(result.image)
    old = DspFirmware.from_bytes(stock_raw)
    assert built.read(LMS + 0x100, 0x20) == old.read(
        LMS + 0x100, 0x20
    )  # dnr_process's packet untouched
    assert [(s.load_address, len(s.data)) for s in built.sections] == [
        (s.load_address, len(s.data)) for s in old.sections
    ]


@pytest.mark.firmware
@pytest.mark.parametrize("other", ["dnr-v2a/dnr-v2a.toml", "dsp-noop-hook/dsp-noop-hook.toml"])
def test_composes_with_the_other_dsp_sets(firmware_file: Loader, other: str) -> None:
    path = REPO_ROOT / "patches" / other
    sets = [PatchSet.from_bytes(path.read_bytes(), source=path.name), patch_set()]
    apply_patch_sets(firmware_file("AH067_V0112.dat", "V01.12"), sets)
