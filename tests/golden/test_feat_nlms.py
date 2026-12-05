"""Golden test for WS11 D11.2 (``dsp/target/feat_nlms/``): the NLMS ``lms()`` kernel.

The kernel is new behaviour, so it is proved against its specification, not against
stock: ``lab/ft991a_lab/nlms.py`` with the ``nlms-refined`` variant (D11.1b; module
docstring, ``NlmsDnr.reciprocals`` and ``NlmsDnr._lms``). The method is WS10 D10.1's
(``tests/golden/test_perf_lms.py``): the C674x interpreter ``tests/c674x_emu.py`` runs the
assembled kernel's objdump listing on symbolic inputs at stock's real argument addresses,
and :func:`reference` builds the specification's operation graphs from the same symbols.
Identical hash-consed graphs mean the same float operations on the same operands in the
same order.

Three things are added here, for this kernel only (WS10's files are not edited):

- :class:`NlmsMachine` models what the shared machine lacks for this kernel (``LDNDW``,
  ``STNDW``, a symbolic ``RCPSP``) and one more per-cycle rule (at most four reads of one
  register);
- :class:`NlmsPool` collapses the kernel's reciprocal sequence (``RCPSP``, a Newton step
  ``r·(2 - P·r)`` and a step ``r + r·(1 - P·r)``) into one opaque node ``recip(P)``, so
  the reciprocal is the only place where the kernel may differ from the specification's
  IEEE ``1/x``;
- :class:`NlmsPool` also folds ``ite(c, f(.., a, ..), f(.., b, ..))`` into
  ``f(.., ite(c, a, b), ..)``. This is sound for any deterministic ``f`` and lets the
  kernel select among precomputed results with the clip predicates instead of waiting for
  the clipped value; the clip itself keeps stock's compare-and-move order.

Concrete runs (``NlmsPool(concrete=True)``) compute IEEE single precision with the C674x
denormal flush; there the reciprocal seed is a model of ``RCPSP`` (8 correct mantissa
bits), and the result is compared with ``NlmsDnr._lms`` within a stated tolerance.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import itertools
import re
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np
import pytest

from c674x_emu import (
    CALLEE_SAVED,
    INTERRUPT_CASES,
    LOAD_DELAY,
    MASK32,
    REGISTERS,
    Insn,
    Machine,
    ModelError,
    Node,
    Packet,
    Pool,
    Value,
    interrupt,
    parse_listing,
)
from ft991a_lab import dnr_lms, nlms

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from types import ModuleType

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SOURCE = REPO_ROOT / "dsp" / "target" / "feat_nlms" / "feat_nlms.s"
PINNED = REPO_ROOT / "dsp" / "target" / "feat_nlms" / "feat_nlms.pin"


def _assembler_driver() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_assemble", REPO_ROOT / "tools" / "toolchain" / "assemble.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


asm = _assembler_driver()
needs_tic6x = pytest.mark.skipif(not asm.available("tic6x"), reason="tic6x binutils not built")

# The call at 0x1180DC90 (analysis/perf/NOTES.md 2.1): fixed buffers and trip counts.
X, W, Y_OUT, E_OUT, D = 0x1182FDD8, 0x1182F7D8, 0x1182F9D8, 0x1182FBD8, 0x118301D8
TAPS, SAMPLES = 128, 48
DP = 0x11835E08
MU, LEAK = DP + 404, DP + 400
SP = 0x11835000
RETURN = 0x0BAD0000
PLUS_10, MINUS_10 = 0x41200000, 0xC1200000
TWO: Final = 0x40000000
# Placement is D11.3's: these are test addresses only (the code is position independent
# except for the scratch base, a link-time symbol).
CODE: Final = 0x11840000
SCRATCH: Final = 0x11841000
SCRATCH_BYTES: Final = 2728  # K, ps, MQ[176], lanes of windows 0-3, 52 records
K_ADDR: Final = SCRATCH  # K[level], an input the dispatcher sets
PS_ADDR: Final = SCRATCH + 4  # ps, the smoothed regressor power: input and output


def f32_bits(value: float | np.floating) -> int:
    """The IEEE single-precision bits of ``value``."""
    return int(np.array(value, dtype=np.float32).view(np.uint32))


def bits_f32(bits: Value) -> np.float32:
    """The float32 whose bits are ``bits`` (a concrete value)."""
    assert isinstance(bits, int)
    return np.float32(struct.unpack("<f", struct.pack("<I", bits & MASK32))[0])


SPEC: Final = nlms.NLMS_REFINED
"""The D11.2 specification, adopted by the maintainer (2026-12-02)."""
FLOOR: Final = f32_bits(nlms.FLOOR)
A_COEF, B_COEF = (f32_bits(v) for v in SPEC.smoothing())
CINV: Final = f32_bits(SPEC.cap_inverse())
ONE: Final = 0x3F800000
LEVEL: Final = 10
"""The DNR level whose ``K`` the concrete tests pass."""


# --------------------------------------------------------------------------- reciprocal
def rcpsp_truncated(bits: int) -> int:
    """A model of the RCPSP seed: IEEE ``1/x`` with the mantissa cut to 8 bits.

    SPRUFE8B gives RCPSP's mantissa as correct to 8 binary places; the exact table is not
    published. Zero and denormal inputs give a signed infinity, infinity gives a signed zero.
    """
    value = float(_f(bits))
    if value == 0:
        return (bits & 0x80000000) | 0x7F800000
    exact = f32_bits(1.0 / value)
    return exact & ~((1 << 15) - 1)


def _f(bits: int) -> np.float32:
    exponent = bits >> 23 & 0xFF
    if exponent == 0:
        return np.float32(-0.0 if bits >> 31 else 0.0)
    return bits_f32(bits)


@dataclass
class NlmsPool(Pool):
    """D10.1's pool plus RCPSP, the reciprocal collapse and ite folding.

    The reciprocal is RCPSP, then ``r1 = r0·(2 - P·r0)``, then ``r = r1 + r1·(1 - P·r1)``.
    """

    # A factory, not a plain default: a function stored as a class attribute reads as a
    # method to static analysis (CodeQL py/call/wrong-arguments on every self.seed call).
    seed: Callable[[int], int] = field(default_factory=lambda: rcpsp_truncated)
    _levels: dict[int, tuple[int, Value]] = field(default_factory=dict)

    def rcpsp(self, value: Value) -> Value:
        """The RCPSP seed: concrete bits, or a level-0 reciprocal node."""
        if self.concrete and isinstance(value, int):
            return self.seed(value)
        found = self.node("rcpsp", value)
        self._levels[id(found)] = (0, value)
        return found

    def fop(self, op: str, a: Value, b: Value) -> Value:
        """Float operations, with the two Newton steps on a reciprocal of P collapsed.

        ``mpysp(r0, subsp(2, mpysp(P, r0)))`` on ``r0 = rcpsp(P)`` is ``newton1(P)``;
        ``addsp(r1, mpysp(r1, subsp(1, mpysp(P, r1))))`` on ``r1 = newton1(P)`` is
        ``recip(P)``.
        """
        level = self._levels.get(id(a)) if isinstance(a, Node) and isinstance(b, Node) else None
        if level is not None:
            k, p = level
            if k == 0 and op == "mpysp" and b is self.node("subsp", TWO, self.node("mpysp", p, a)):
                return self._level(self.node("newton1", p), 1, p)
            correction = self.node("mpysp", a, self.node("subsp", ONE, self.node("mpysp", p, a)))
            if k == 1 and op == "addsp" and b is correction:
                return self._level(self.node("recip", p), 2, p)
        return super().fop(op, a, b)

    def _level(self, found: Node, k: int, p: Value) -> Node:
        self._levels[id(found)] = (k, p)
        return found

    ieee: bool = False
    """Concrete only: the reference's reciprocal is IEEE ``1/x`` instead of the kernel's."""

    def recip(self, value: Value) -> Value:
        """The specification's reciprocal: the opaque node the collapse produces.

        Concrete: IEEE ``1/x`` (with the C674x flush) when :attr:`ieee`, else the kernel's
        sequence ``r0 = seed(P)``, ``r1 = r0·(2 - P·r0)``, ``r = r1 + r1·(1 - P·r1)``.
        """
        if not (self.concrete and isinstance(value, int)):
            return self.node("recip", value)
        if self.ieee:
            return f32_bits(np.float32(1.0) / _f(value)) if _f(value) != 0 else self.seed(value)
        r: Value = self.seed(value)
        r = self.fop("mpysp", r, self.fop("subsp", TWO, self.fop("mpysp", value, r)))
        correction = self.fop("mpysp", r, self.fop("subsp", ONE, self.fop("mpysp", value, r)))
        return self.fop("addsp", r, correction)

    def ite(self, cond: Value, then: Value, other: Value) -> Value:
        """``ite(c, f(.., a, ..), f(.., b, ..))`` is ``f(.., ite(c, a, b), ..)``."""
        if (
            not isinstance(cond, int)
            and isinstance(then, Node)
            and isinstance(other, Node)
            and then is not other
            and then.op == other.op
            and not then.op.startswith("sym:")
            and len(then.args) == len(other.args)
        ):
            diff = [
                i for i, (x, y) in enumerate(zip(then.args, other.args, strict=True)) if x is not y
            ]
            if len(diff) == 1:
                (i,) = diff
                args = list(then.args)
                args[i] = self.ite(cond, then.args[i], other.args[i])
                return self.node(then.op, *args)
        return super().ite(cond, then, other)


# --------------------------------------------------------------------------- machine
MAX_READS: Final = 4


@dataclass
class NlmsMachine(Machine):
    """The shared machine plus what it lacks for this kernel: ``LDNDW``, ``STNDW``, a
    symbolic ``RCPSP`` and the register-read rule.

    WS10 is upstreaming these (#152); once ``tests/c674x_emu.py`` has them, this class and
    :func:`_sources` reduce to nothing.
    """

    def execute(self, work: Iterable[tuple[Packet, int]], *, in_buffer: bool) -> None:
        """At most four reads of one register per cycle, then the shared checks and issue."""
        work = list(work)
        reads: dict[str, int] = {}
        for packet, _ in work:
            for insn in packet.insns:
                for reg in _sources(insn):
                    reads[reg] = reads.get(reg, 0) + 1
                    if reads[reg] > MAX_READS:
                        msg = f"0x{insn.address:08X}: {reg} read more than {MAX_READS} times"
                        raise ModelError(msg)
        super().execute(work, in_buffer=in_buffer)

    def issue(self, insn: Insn) -> None:
        """``LDNDW``, ``STNDW`` and ``RCPSP`` (a seed node or seed model); the rest shared."""
        op, ops = insn.op, insn.operands
        if op not in {"ldndw", "stndw", "rcpsp"}:
            super().issue(insn)
            return
        self._symbolic_pred = (None, False)
        if insn.pred is not None:
            value = self.read(insn.pred[0])
            if not isinstance(value, int):
                msg = f"0x{insn.address:08X}: {op} under a symbolic predicate"
                raise ModelError(msg)
            if (value != 0) == insn.pred[1]:
                return
        if op == "rcpsp":
            assert isinstance(self.pool, NlmsPool)
            self.schedule(insn, ops[1], self.pool.rcpsp(self.operand(ops[0])), 0)
            return
        text = ops[0] if op == "ldndw" else ops[1]
        address = self._address(insn, text, scale=8)
        if address % 4:  # the model's memory holds words
            msg = f"0x{insn.address:08X}: {op} address 0x{address:08X} is not word aligned"
            raise ModelError(msg)
        if op == "ldndw":
            high, low = ops[1].split(":")
            self.schedule(insn, low, self.load(address), LOAD_DELAY)
            self.schedule(insn, high, self.load(address + 4), LOAD_DELAY)
        else:
            high, low = ops[0].split(":")
            self.store(address, self.read(low))
            self.store(address + 4, self.read(high))


def _sources(insn: Insn) -> list[str]:
    """Registers an instruction reads (predicate included)."""
    if insn.op in {"nop", "sploop", "spkernel", "b", "bnop"}:
        operands: tuple[str, ...] = insn.operands[:1] if insn.op == "bnop" else ()
    elif insn.op.startswith("st"):
        operands = insn.operands
    elif insn.op.startswith("ld"):
        operands = insn.operands[:1]
    else:
        operands = insn.operands[:-1]
    found = [r for text in operands for r in re.findall(r"\b([ab]\d+)\b", text)]
    if insn.pred is not None:
        found.append(insn.pred[0])
    return found


# --------------------------------------------------------------------------- runs
def source() -> str:
    """The kernel source."""
    return SOURCE.read_text(encoding="utf-8")


def assemble(code: int = CODE, scratch: int = SCRATCH) -> bytes:
    """The kernel's bytes, linked at ``code`` with ``nlms_scratch = scratch``."""
    return bytes(asm.assemble("tic6x", source(), code, {"nlms_scratch": scratch}))


def listing(data: bytes, address: int) -> str:
    """``tic6x-elf-objdump`` output for ``data`` loaded at ``address``."""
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
class Block:
    """One call's inputs: float32 bits, or symbols when ``bits`` is None."""

    x: list[Value]
    w: list[Value]
    d: list[Value]
    mu: Value
    leak: Value
    beta: Value
    e_prev: Value
    k: Value
    ps: Value


def symbolic(pool: Pool, taps: int, samples: int) -> Block:
    """Symbolic inputs for ``taps`` x ``samples``."""
    return Block(
        [pool.symbol("x", i) for i in range(max(taps, 0) + max(samples, 0))],
        [pool.symbol("w", i) for i in range(max(taps, 0))],
        [pool.symbol("d", i) for i in range(max(samples, 0))],
        pool.symbol("mu"), pool.symbol("leak"), pool.symbol("beta"), pool.symbol("e_prev"),
        pool.symbol("K"), pool.symbol("ps"),
    )  # fmt: skip


@dataclass(frozen=True)
class Outcome:
    """What a caller can observe after one call."""

    result: Value
    memory: dict[int, Value]
    callee_saved: dict[str, Value]
    cycles: int
    phases: dict[str, int]


def run(  # noqa: PLR0913 - one call's inputs
    text: str, pool: Pool, taps: int, samples: int, block: Block, *, interrupts: str = "plain"
) -> Outcome:
    """Call the kernel in ``text`` (a listing) as dnr_process calls lms(), with
    ``interrupts`` (a ``c674x_emu.interrupt`` case)."""
    memory: dict[int, Value] = {}
    for base, values in ((X, block.x), (W, block.w), (D, block.d)):
        for index, value in enumerate(values):
            memory[base + 4 * index] = value
    memory[MU], memory[LEAK] = block.mu, block.leak
    memory[K_ADDR], memory[PS_ADDR] = block.k, block.ps
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(
        a4=X, b4=W, a6=D, b6=E_OUT, a8=Y_OUT, b8=block.beta, a10=block.e_prev,
        b10=taps & MASK32, a12=samples & MASK32, b14=DP, b15=SP, b3=RETURN,
    )  # fmt: skip
    initial = dict(regs)
    outputs = (
        {W + 4 * i for i in range(max(taps, 0))}
        | {PS_ADDR}
        | {base + 4 * n for base in (Y_OUT, E_OUT) for n in range(max(samples, 0))}
    )
    scratch = range(SCRATCH, SCRATCH + SCRATCH_BYTES)
    packets = parse_listing(text)
    loops = [a for a, p in sorted(packets.items()) if p.insns[0].op == "sploop"]
    machine = NlmsMachine(
        packets, pool, regs,
        memory=lambda address: memory.get(address, pool.symbol("undef", address)),
        writable=lambda address: address in outputs or address in scratch,
    )  # fmt: skip
    starts: dict[int, int] = {}
    original = machine.sploop

    def timed(packet: Packet) -> int:
        starts.setdefault(packet.address, machine.cycle)
        return original(packet)

    machine.sploop = timed  # type: ignore[method-assign]
    cycles = interrupt(machine, interrupts).call(CODE, RETURN)
    written = {a: v for a, v in machine.stores.items() if a in outputs}
    saved = {
        name: machine.regs[name] for name in CALLEE_SAVED if machine.regs[name] != initial[name]
    }
    marks = [starts.get(a, cycles) for a in loops] + [cycles]
    names = ("setup", "m", "energy", "power", "recip", "samples")
    phases = dict(
        zip(
            names,
            [marks[0], *(b - a for a, b in itertools.pairwise(marks))],
            strict=False,
        )
    )
    return Outcome(machine.regs["a4"], written, saved, cycles, phases)


# --------------------------------------------------------------------------- reference
def clip(pool: Pool, v: Value) -> Value:
    """Stock's clip: ``if v > 10: v = 10``, then ``if v < -10: v = -10``."""
    v = pool.ite(pool.fop("cmpgtsp", v, PLUS_10), PLUS_10, v)
    return pool.ite(pool.fop("cmpltsp", v, MINUS_10), MINUS_10, v)


def lanes(pool: Pool, terms: list[Value]) -> Value:
    """The D11.1 lane order: four sums from +0.0, then ``(l0 + l1) + (l2 + l3)``."""
    acc: list[Value] = [0, 0, 0, 0]
    for i, term in enumerate(terms):
        acc[i % 4] = pool.fop("addsp", acc[i % 4], term)
    return pool.fop("addsp", pool.fop("addsp", acc[0], acc[1]), pool.fop("addsp", acc[2], acc[3]))


def reference(
    pool: NlmsPool, taps: int, samples: int, block: Block
) -> tuple[Value, dict[int, Value]]:
    """The specification (nlms.py ``NlmsDnr._lms``, nlms-refined): return value and writes.

    ``NlmsDnr.reciprocals`` with smoothing: ``p = energy(x_n)``, ``t1 = a·ps``,
    ``t2 = b·p``, ``ps = t1 + t2``, ``pe = max(ps, p·cinv)`` (``max`` keeps ``ps`` unless
    ``p·cinv > ps``), ``s[n] = (beta·K)·recip(pe + FLOOR)``.
    """
    written: dict[int, Value] = {}
    x, w = block.x, list(block.w)
    b = pool.fop("mpysp", block.beta, block.k)
    m = [pool.fop("mpysp", block.mu, v) for v in x]
    s = []
    ps = block.ps
    for n in range(samples):
        p = lanes(pool, [pool.fop("mpysp", v, v) for v in x[n : n + taps]])
        ps = pool.fop("addsp", pool.fop("mpysp", A_COEF, ps), pool.fop("mpysp", B_COEF, p))
        q = pool.fop("mpysp", p, CINV)
        pe = pool.ite(pool.fop("cmpgtsp", q, ps), q, ps)
        s.append(pool.fop("mpysp", b, pool.recip(pool.fop("addsp", pe, FLOOR))))
    if samples > 0:
        written[PS_ADDR] = ps
    e = block.e_prev
    for n in range(samples):
        g1 = pool.fop("mpysp", e, s[n])
        products = []
        for i in range(taps):
            t = pool.fop("addsp", w[i], pool.fop("mpysp", g1, m[n + i]))
            w[i] = pool.fop("mpysp", block.leak, t)
            written[W + 4 * i] = w[i]
            products.append(pool.fop("mpysp", w[i], x[n + i]))
        y = clip(pool, lanes(pool, products))
        written[Y_OUT + 4 * n] = y
        e = clip(pool, pool.fop("subsp", block.d[n], y))
        written[E_OUT + 4 * n] = e
    return e, written


# --------------------------------------------------------------------------- concrete data
def concrete(  # noqa: PLR0913 - the call's inputs
    x: np.ndarray,
    w: np.ndarray,
    d: np.ndarray,
    *,
    leak: float,
    beta: float,
    e_prev: float,
    ps: float = 0.0,
) -> Block:
    """Concrete float32 inputs (as bits); ``mu`` is the model's 4.0, ``K`` is level 10's."""

    def words(values: np.ndarray) -> list[Value]:
        return [int(v) for v in np.asarray(values, dtype=np.float32).view(np.uint32)]

    return Block(
        words(x),
        words(w),
        words(d),
        f32_bits(dnr_lms.MU), f32_bits(leak), f32_bits(beta), f32_bits(e_prev),
        f32_bits(SPEC.scale(LEVEL)), f32_bits(ps),
    )  # fmt: skip


@dataclass(frozen=True)
class Result:
    """What ``NlmsDnr._lms`` produces for one block."""

    y: np.ndarray
    e: np.ndarray
    w: np.ndarray
    last: np.float32
    ps: np.float32


def model(block: Block) -> Result:
    """``NlmsDnr._lms`` (nlms-refined) on the same block."""
    dnr = nlms.NlmsDnr(SPEC)
    dnr.line[:] = [bits_f32(v) for v in block.x]
    dnr.weights[:] = [bits_f32(v) for v in block.w]
    dnr.error_prev = bits_f32(block.e_prev)
    dnr.scale = bits_f32(block.k)
    dnr.power = bits_f32(block.ps)
    desired = np.array([bits_f32(v) for v in block.d], dtype=np.float32)
    y, e = dnr._lms(desired, bits_f32(block.leak), bits_f32(block.beta))  # noqa: SLF001 - the specification
    return Result(y, e, dnr.weights.copy(), dnr.error_prev, dnr.power)


def floats(outcome: Outcome, base: int, count: int) -> np.ndarray:
    """``count`` float32 words the kernel wrote at ``base``."""
    return np.array([bits_f32(outcome.memory[base + 4 * i]) for i in range(count)])


def random_block(rng: np.random.Generator, scale: float = 0.05) -> Block:
    """A random 128 x 48 block at a typical level."""
    return concrete(
        (scale * rng.standard_normal(TAPS + SAMPLES)).astype(np.float32),
        (0.01 * rng.standard_normal(TAPS)).astype(np.float32),
        (scale * rng.standard_normal(SAMPLES)).astype(np.float32),
        leak=float(dnr_lms.FTDX10_LEAK[5]), beta=0.7, e_prev=0.003, ps=128 * scale**2,
    )  # fmt: skip


@functools.cache
def kernel_listing() -> str:
    """The assembled kernel's listing at the test address."""
    return listing(assemble(), CODE)


# --------------------------------------------------------------------------- tests
COUNTS = [(TAPS, SAMPLES), (4, 1), (8, 3), (12, 5), (4, 4), (16, 9), (TAPS, 1), (4, 0), (TAPS, 0)]


@needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_kernel_equals_the_specification(taps: int, samples: int, interrupts: str) -> None:
    """D11.2, and WS10's interrupt audit (analysis/perf/NOTES.md 9.8): the same graphs when
    interrupts land every result in flight between packets and pipe each SPLOOP down and
    up again."""
    pool = NlmsPool()
    block = symbolic(pool, taps, samples)
    outcome = run(kernel_listing(), pool, taps, samples, block, interrupts=interrupts)
    result, written = reference(pool, taps, samples, symbolic(pool, taps, samples))
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}


@needs_tic6x
def test_the_reciprocal_is_the_only_opaque_operation() -> None:
    pool = NlmsPool()
    outcome = run(kernel_listing(), pool, TAPS, SAMPLES, symbolic(pool, TAPS, SAMPLES))
    seen: set[str] = set()
    stack: list[Value] = [outcome.result, *outcome.memory.values()]
    done: set[int] = set()
    while stack:
        value = stack.pop()
        if isinstance(value, Node) and id(value) not in done:
            done.add(id(value))
            seen.add(value.op.split(":")[0])
            stack.extend(value.args)
    assert seen == {"sym", "mpysp", "addsp", "subsp", "cmpgtsp", "cmpltsp", "ite", "recip"}


@needs_tic6x
def test_kernel_equals_the_specification_in_ieee_arithmetic() -> None:
    rng = np.random.default_rng(1)
    block = random_block(rng)
    outcome = run(kernel_listing(), NlmsPool(concrete=True), TAPS, SAMPLES, block)
    result, written = reference(NlmsPool(concrete=True), TAPS, SAMPLES, block)
    assert (outcome.result, outcome.memory) == (result, written)


def test_the_reference_is_the_model() -> None:
    rng = np.random.default_rng(2)
    block = random_block(rng)
    result, written = reference(NlmsPool(concrete=True, ieee=True), TAPS, SAMPLES, block)
    want = model(block)

    def got(base: int, count: int) -> np.ndarray:
        return np.array([bits_f32(written[base + 4 * i]) for i in range(count)])

    assert np.array_equal(got(Y_OUT, SAMPLES), want.y)
    assert np.array_equal(got(E_OUT, SAMPLES), want.e)
    assert np.array_equal(got(W, TAPS), want.w)
    assert bits_f32(result) == want.last
    assert bits_f32(written[PS_ADDR]) == want.ps


TOLERANCE: Final = 2e-5
"""Kernel vs model, per block: |difference| <= TOLERANCE x the block's peak |value|.

The only intended difference is the reciprocal (RCPSP + two Newton steps is within 1 ulp
of IEEE ``1/x``; see the README), plus the C674x denormal flush, which the model does not
do. The adaptation amplifies a 1-ulp step difference when the step is near its bound:
measured worst 8e-6 of peak ("jump": the cap acting after a 55 dB rise) and 3.6e-6 across
blocks; at most 3e-7 in the other cases. That the reciprocal is the only difference is
proved bit for bit elsewhere (the symbolic and IEEE-arithmetic tests). ``ps`` has no
reciprocal in its chain, so it is compared bit for bit.
"""


def _close(got: np.ndarray, want: np.ndarray) -> bool:
    peak = float(np.max(np.abs(want))) if want.size else 0.0
    return bool(np.max(np.abs(got - want), initial=0.0) <= TOLERANCE * peak + 1e-37)


def _cases() -> list[tuple[str, Block]]:
    rng = np.random.default_rng(11)
    leak = float(dnr_lms.FTDX10_LEAK[5])

    def noise(scale: float, count: int) -> np.ndarray:
        return (scale * rng.standard_normal(count)).astype(np.float32)

    impulse = np.zeros(TAPS + SAMPLES, dtype=np.float32)
    impulse[100] = 1.0
    square = np.where(rng.random(TAPS + SAMPLES) < 0.5, -10.0, 10.0).astype(np.float32)

    def case(  # noqa: PLR0913, PLR0917 - one block's inputs
        x: np.ndarray, w: np.ndarray, d: np.ndarray, beta: float, e_prev: float, ps: float
    ) -> Block:
        return concrete(x, w, d, leak=leak, beta=beta, e_prev=e_prev, ps=ps)

    zeros = np.zeros(TAPS + SAMPLES, dtype=np.float32)
    return [
        ("quiet", case(noise(1e-4, 176), noise(0.01, 128), noise(1e-4, 48), 0.7, 1e-4, 1e-6)),
        ("typical", case(noise(0.05, 176), noise(0.01, 128), noise(0.05, 48), 0.7, 0.003, 0.3)),
        ("loud", case(noise(3.0, 176), noise(0.01, 128), noise(3.0, 48), 1.5, 1.0, 1100.0)),
        ("zeros", case(zeros, zeros[:TAPS], zeros[:SAMPLES], 0.7, 0.0, 0.0)),
        ("impulse", case(impulse, noise(0.01, 128), noise(0.1, 48), 0.7, 0.5, 0.0)),
        ("full scale", case(square, noise(0.1, 128), noise(10.0, 48), 0.7, 5.0, 12800.0)),
        ("clips", case(noise(0.5, 176), noise(0.5, 128), noise(50.0, 48), 0.7, 10.0, 32.0)),
        ("jump", case(noise(0.5, 176), noise(0.01, 128), noise(0.5, 48), 0.7, 0.1, 1e-4)),
        ("decay", case(noise(1e-3, 176), noise(0.01, 128), noise(1e-3, 48), 0.7, 0.01, 50.0)),
        ("denormal", case(noise(1e-39, 176), noise(0.01, 128), noise(0.01, 48), 0.7, 0.003, 0.0)),
    ]


@needs_tic6x
@pytest.mark.parametrize(("name", "block"), _cases(), ids=[name for name, _ in _cases()])
def test_kernel_matches_the_model_within_the_tolerance(name: str, block: Block) -> None:
    outcome = run(kernel_listing(), NlmsPool(concrete=True), TAPS, SAMPLES, block)
    want = model(block)
    assert _close(floats(outcome, Y_OUT, SAMPLES), want.y), name
    assert _close(floats(outcome, E_OUT, SAMPLES), want.e), name
    assert _close(floats(outcome, W, TAPS), want.w), name
    assert _close(np.array([bits_f32(outcome.result)]), np.array([want.last])), name
    assert bits_f32(outcome.memory[PS_ADDR]) == want.ps, name


@needs_tic6x
def test_kernel_follows_the_model_across_blocks() -> None:
    """Weights, e_prev and ps carried from block to block, by the kernel and by the model.

    The input steps from quiet to loud and back, so the cap (``p·cinv > ps``) and the
    smoothing both act; each block's outputs stay within the tolerance of the model's.
    """
    rng = np.random.default_rng(5)
    leak, beta = float(dnr_lms.FTDX10_LEAK[5]), 0.7
    dnr = nlms.NlmsDnr(SPEC)
    dnr.scale = np.float32(SPEC.scale(LEVEL))
    w = np.zeros(TAPS, dtype=np.float32)
    e_prev, ps = 0.0, 0.0
    line = np.zeros(TAPS + SAMPLES, dtype=np.float32)
    for level in (1e-3, 1e-3, 0.3, 0.3, 0.3, 1e-3):
        line = np.concatenate((line[SAMPLES:], (level * rng.standard_normal(SAMPLES))))
        line = line.astype(np.float32)
        d = (level * rng.standard_normal(SAMPLES)).astype(np.float32)
        block = concrete(line, w, d, leak=leak, beta=beta, e_prev=e_prev, ps=ps)
        outcome = run(kernel_listing(), NlmsPool(concrete=True), TAPS, SAMPLES, block)
        dnr.line[:] = line
        y, e = dnr._lms(d, np.float32(leak), np.float32(beta))  # noqa: SLF001 - the specification
        assert _close(floats(outcome, Y_OUT, SAMPLES), y)
        assert _close(floats(outcome, E_OUT, SAMPLES), e)
        w = floats(outcome, W, TAPS).astype(np.float32)
        assert _close(w, dnr.weights)
        e_prev = float(bits_f32(outcome.result))
        ps = float(bits_f32(outcome.memory[PS_ADDR]))
        assert ps == dnr.power


@needs_tic6x
def test_cycles_per_block() -> None:
    pool = NlmsPool()
    outcome = run(kernel_listing(), pool, TAPS, SAMPLES, symbolic(pool, TAPS, SAMPLES))
    assert outcome.cycles == sum(outcome.phases.values())
    assert outcome.cycles <= 11_800  # gate 40k; stock 180k; D10.1 26.8k (README table)
    assert outcome.phases["samples"] <= 48 * 236


@needs_tic6x
def test_bytes_are_pinned() -> None:
    sha, size, *_ = PINNED.read_text(encoding="ascii").split()
    data = assemble()
    assert (hashlib.sha256(data).hexdigest(), len(data)) == (sha, int(size))


def _tiny(*body: str) -> None:
    """Run a few hand-written packets (objdump format) on the extended machine."""
    text = "\n".join(f"{CODE + 4 * i:8x}:\t00000000 \t{line}" for i, line in enumerate(body))
    pool = NlmsPool()
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(b3=RETURN, b0=2)
    machine = NlmsMachine(
        parse_listing(text), pool, regs,
        memory=lambda address: pool.symbol("undef", address), writable=lambda _: True,
    )  # fmt: skip
    machine.call(CODE, RETURN)


def test_model_accepts_one_cross_path_read_per_side() -> None:
    _tiny("mv .L1X b4,a19", "|| mv .L2X a4,b19", "bnop .S2 b3,5")


def test_model_refuses_two_cross_path_reads_on_one_side() -> None:
    with pytest.raises(ModelError, match="two cross-path reads"):
        _tiny("mv .L1X b4,a19", "|| mv .S1X b5,a20", "bnop .S2 b3,5")


def test_model_refuses_five_reads_of_one_register() -> None:
    with pytest.raises(ModelError, match="read more than 4 times"):
        _tiny(
            "mv .L1 a4,a19", "|| mv .S1 a4,a20", "|| mv .D1 a4,a21", "|| mv .L2X a4,b19",
            "|| mpysp .M1 a4,a6,a22", "nop 3", "bnop .S2 b3,5",
        )  # fmt: skip


def test_model_refuses_a_fresh_cross_path_read_from_side_a() -> None:
    """D10.1's rule, with the unit side read correctly (``.L1X`` reads the B file)."""
    _tiny("mv .L2 b4,b19", "mv .L1X b19,a19", "bnop .S2 b3,5")  # one stall, allowed outside
    with pytest.raises(ModelError, match="fresh b19"):
        _tiny(
            "mvc .S2 b0,ilc",
            "nop 1",
            "nop 1",
            "nop 2",
            "sploop 1",
            "mv .L2 b4,b19",
            "spkernel 1,0",
            "|| mv .L1X b19,a19",
            "bnop .S2 b3,5",
        )


@needs_tic6x
def test_model_refuses_a_misaligned_double_word() -> None:
    pool = NlmsPool()
    with pytest.raises(ModelError, match="not aligned"):
        run(listing(assemble(scratch=SCRATCH + 4), CODE), pool, 4, 1, symbolic(pool, 4, 1))
