"""Golden test for WS11 D11.2 (``dsp/target/feat_nlms/``): the NLMS ``lms()`` kernel.

The kernel is new behaviour, so it is proved against the specification the maintainer chose,
``nlms-refined`` (D11.1b: ``lab/ft991a_lab/nlms.py``, module docstring, ``NLMS_REFINED``,
``NlmsDnr._lms`` and ``reciprocals``), not against stock. The smoothed power ``ps`` is an
input and an output of every call (``nlms_power``), and ``K`` is the table entry for the
latched DNR level, which the kernel reads through A11.
The method is WS10 D10.1's (``tests/golden/test_perf_lms.py``): the C674x interpreter
``tests/c674x_emu.py`` runs the assembled kernel's objdump listing on symbolic inputs at
stock's real argument addresses, and :func:`reference` builds the specification's
operation graphs from the same symbols. Identical hash-consed graphs mean the same float
operations on the same operands in the same order.

Three things are added here, for this kernel only (WS10's files are not edited):

- :class:`NlmsMachine` models the instructions the kernel uses beyond D10.1's set
  (``LDDW``, ``LDNDW``, ``STDW``, ``STNDW``, ``RCPSP``, ``SHRU``) and two extra per-cycle
  resource rules (one cross-path read per side, at most four reads of one register);
- :class:`NlmsPool` collapses the kernel's reciprocal sequence (``RCPSP`` and two Newton
  steps ``r·(2 - P·r)``) into one opaque node ``recip(P)``, so the reciprocal is the only
  place where the kernel may differ from the specification's IEEE ``1/x``;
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
LATCHED: Final = 0x1182F5C4  # u16 latched DNR level; A11 at the call (perf-lms README)
# Placement is D11.3's: these are test addresses only (the code refers to absolute
# addresses only through link-time symbols: the scratch, ps and its own K table).
CODE: Final = 0x11840000
SCRATCH: Final = 0x11841000
POWER: Final = 0x11841800  # nlms_power, ps across calls
KTABLE_BYTES: Final = 64  # nlms_ktable, 16 floats after the code
SCRATCH_BYTES: Final = 1472  # m[176] + 48 windows x 4 lanes (s[48] reuses the lanes area)


def f32_bits(value: float | np.floating) -> int:
    """The IEEE single-precision bits of ``value``."""
    return int(np.array(value, dtype=np.float32).view(np.uint32))


def bits_f32(bits: Value) -> np.float32:
    """The float32 whose bits are ``bits`` (a concrete value)."""
    assert isinstance(bits, int)
    return np.float32(struct.unpack("<f", struct.pack("<I", bits & MASK32))[0])


SPEC: Final = nlms.NLMS_REFINED
KTABLE: Final = tuple(f32_bits(SPEC.scale(level)) for level in range(nlms.MAX_LEVEL + 1))
SMOOTH_A, SMOOTH_B = (f32_bits(v) for v in SPEC.smoothing())
CINV: Final = f32_bits(SPEC.cap_inverse())
FLOOR: Final = f32_bits(nlms.FLOOR)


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
    """D10.1's pool plus RCPSP, the reciprocal collapse and ite folding."""

    seed: Callable[[int], int] = rcpsp_truncated
    _levels: dict[int, tuple[int, Value]] = field(default_factory=dict)

    def rcpsp(self, value: Value) -> Value:
        """The RCPSP seed: concrete bits, or a level-0 reciprocal node."""
        if self.concrete and isinstance(value, int):
            return self.seed(value)
        found = self.node("rcpsp", value)
        self._levels[id(found)] = (0, value)
        return found

    def fop(self, op: str, a: Value, b: Value) -> Value:
        """Float operations; ``r·(2 - P·r)`` on a level-k reciprocal of P is level k+1."""
        if op == "mpysp" and isinstance(a, Node) and isinstance(b, Node):
            level = self._levels.get(id(a))
            if level is not None and level[0] < 2:
                k, p = level
                product = self.node("mpysp", p, a)
                if b is self.node("subsp", TWO, product):
                    name = "recip" if k == 1 else "newton1"
                    found = self.node(name, p)
                    self._levels[id(found)] = (k + 1, p)
                    return found
        return super().fop(op, a, b)

    ieee: bool = False
    """Concrete only: the reference's reciprocal is IEEE ``1/x`` instead of the kernel's."""

    def recip(self, value: Value) -> Value:
        """The specification's reciprocal: the opaque node the collapse produces.

        Concrete: IEEE ``1/x`` (with the C674x flush) when :attr:`ieee`, else the kernel's
        sequence ``r0 = seed(P)``, ``r = r·(2 - P·r)`` twice.
        """
        if not (self.concrete and isinstance(value, int)):
            return self.node("recip", value)
        if self.ieee:
            return f32_bits(np.float32(1.0) / _f(value)) if _f(value) != 0 else self.seed(value)
        r: Value = self.seed(value)
        for _ in range(2):
            r = self.fop("mpysp", r, self.fop("subsp", TWO, self.fop("mpysp", value, r)))
        return r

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
_MEM = re.compile(
    r"^\*(?P<pre>\+\+|--|\+|-)?(?P<base>[ab]\d+)(?P<post>\+\+|--)?"
    r"(?:\((?P<bytes>\d+)\)|\[(?P<units>\d+)\])?$"
)
MAX_READS: Final = 4
DOUBLE_WORD: Final = 8


@dataclass
class NlmsMachine(Machine):
    """D10.1's machine plus the instructions and resource rules this kernel needs."""

    packets_since_ilc: int = 0

    def execute(self, work: Iterable[tuple[Packet, int]], *, in_buffer: bool) -> None:
        """Two more per-cycle rules, then D10.1's checks and issue."""
        work = list(work)
        crossings: dict[str, int] = {}
        reads: dict[str, int] = {}
        for packet, _ in work:
            for insn in packet.insns:
                if insn.cross:
                    crossings[insn.side] = crossings.get(insn.side, 0) + 1
                    if crossings[insn.side] > 1:
                        msg = f"0x{insn.address:08X}: two cross-path reads on side {insn.side}"
                        raise ModelError(msg)
                for reg in _sources(insn):
                    reads[reg] = reads.get(reg, 0) + 1
                    if reads[reg] > MAX_READS:
                        msg = f"0x{insn.address:08X}: {reg} read more than {MAX_READS} times"
                        raise ModelError(msg)
        if not in_buffer:
            self.packets_since_ilc += 1
        super().execute(work, in_buffer=in_buffer)

    def issue(self, insn: Insn) -> None:  # noqa: C901 - one dispatch table
        """The added instructions; everything else is D10.1's."""
        op, ops = insn.op, insn.operands
        if op not in {"lddw", "ldndw", "stdw", "stndw", "rcpsp", "shru", "shl", "addk"}:
            if op == "mvc" and ops[1] == "ilc":
                self.packets_since_ilc = 0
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
        if op in {"lddw", "ldndw"}:
            address = self._dw_address(insn, ops[0], aligned=op == "lddw")
            high, low = ops[1].split(":")
            self.schedule(insn, low, self.load(address), LOAD_DELAY)
            self.schedule(insn, high, self.load(address + 4), LOAD_DELAY)
        elif op in {"stdw", "stndw"}:
            high, low = ops[0].split(":")
            address = self._dw_address(insn, ops[1], aligned=op == "stdw")
            self.store(address, self.read(low))
            self.store(address + 4, self.read(high))
        elif op == "rcpsp":
            assert isinstance(self.pool, NlmsPool)
            self.schedule(insn, ops[1], self.pool.rcpsp(self.operand(ops[0])), 0)
        elif op == "shru":
            self.schedule(insn, ops[2], self.integer(ops[0]) >> int(ops[1]), 0)
        elif op == "addk":
            self.schedule(insn, ops[1], (int(ops[0]) + self.integer(ops[1])) & MASK32, 0)
        else:  # shl
            self.schedule(insn, ops[2], (self.integer(ops[0]) << int(ops[1])) & MASK32, 0)

    def _dw_address(self, insn: Insn, text: str, *, aligned: bool) -> int:
        match = _MEM.match(text)
        if match is None:
            msg = f"0x{insn.address:08X}: addressing mode {text!r} is outside the model"
            raise ModelError(msg)
        base = match.group("base")
        offset = int(match.group("bytes") or 0) + DOUBLE_WORD * int(match.group("units") or 0)
        pre, post = match.group("pre"), match.group("post")
        start = self.integer(base)
        if pre in {"+", "++"}:
            address = start + offset
        elif pre in {"-", "--"}:
            address = start - offset
        else:
            address = start
        if pre in {"++", "--"}:
            self.schedule(insn, base, address & MASK32, 0)
        elif post is not None:
            step = offset if post == "++" else -offset
            self.schedule(insn, base, (start + step) & MASK32, 0)
        address &= MASK32
        if address % (DOUBLE_WORD if aligned else 4):
            msg = f"0x{insn.address:08X}: {insn.op} address 0x{address:08X} is misaligned"
            raise ModelError(msg)
        return address

    def sploop(self, packet: Packet) -> int:
        """D10.1's SPLOOP, plus: MVC to ILC is outside the 3 packets before SPLOOP."""
        if self.packets_since_ilc < 3:
            msg = f"0x{packet.address:08X}: MVC to ILC within 3 execute packets of SPLOOP"
            raise ModelError(msg)
        return super().sploop(packet)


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


def assemble(code: int = CODE, scratch: int = SCRATCH, power: int = POWER) -> bytes:
    """The kernel's bytes (code, then the K table), linked at ``code``."""
    symbols = {"nlms_scratch": scratch, "nlms_power": power}
    return bytes(asm.assemble("tic6x", source(), code, symbols))


def code_of(data: bytes) -> bytes:
    """The instructions: the kernel's bytes without the K table at the end."""
    return data[:-KTABLE_BYTES]


def ktable_of(data: bytes) -> tuple[int, ...]:
    """The K table at the end of the kernel's bytes."""
    table = data[-KTABLE_BYTES:]
    return tuple(int.from_bytes(table[i : i + 4], "little") for i in range(0, KTABLE_BYTES, 4))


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
    power: Value  # ps from the previous call
    level: int = 9  # the latched DNR level (u16)


def symbolic(pool: Pool, taps: int, samples: int, level: int = 9) -> Block:
    """Symbolic inputs for ``taps`` x ``samples`` at a concrete ``level``."""
    return Block(
        [pool.symbol("x", i) for i in range(max(taps, 0) + max(samples, 0))],
        [pool.symbol("w", i) for i in range(max(taps, 0))],
        [pool.symbol("d", i) for i in range(max(samples, 0))],
        pool.symbol("mu"), pool.symbol("leak"), pool.symbol("beta"), pool.symbol("e_prev"),
        pool.symbol("ps"), level,
    )  # fmt: skip


@dataclass(frozen=True)
class Outcome:
    """What a caller can observe after one call."""

    result: Value
    memory: dict[int, Value]
    callee_saved: dict[str, Value]
    cycles: int
    phases: dict[str, int]


def run(  # noqa: PLR0913 - the call's inputs
    text: str,
    pool: Pool,
    taps: int,
    samples: int,
    block: Block,
    *,
    image: tuple[int, bytes] | None = None,
) -> Outcome:
    """Call the kernel in ``text`` (a listing) as dnr_process calls lms().

    ``image`` is the loaded kernel (address, bytes), for its K table; by default the
    assembled source at the test address.
    """
    base, data = image if image is not None else (CODE, kernel_bytes())
    memory: dict[int, Value] = {
        base + i: int.from_bytes(data[i : i + 4], "little") for i in range(0, len(data), 4)
    }
    for base, values in ((X, block.x), (W, block.w), (D, block.d)):
        for index, value in enumerate(values):
            memory[base + 4 * index] = value
    memory[MU], memory[LEAK] = block.mu, block.leak
    memory[POWER] = block.power
    memory[LATCHED] = block.level & 0xFFFF  # the u16 above it (prev) reads as 0
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(
        a4=X, b4=W, a6=D, b6=E_OUT, a8=Y_OUT, b8=block.beta, a10=block.e_prev, a11=LATCHED,
        b10=taps & MASK32, a12=samples & MASK32, b14=DP, b15=SP, b3=RETURN,
    )  # fmt: skip
    initial = dict(regs)
    outputs = {W + 4 * i for i in range(max(taps, 0))} | {
        base + 4 * n for base in (Y_OUT, E_OUT) for n in range(max(samples, 0))
    }
    outputs.add(POWER)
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
    cycles = machine.call(CODE, RETURN)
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
    """nlms-refined (nlms.py ``NlmsDnr._lms``, ``reciprocals``): return value and memory written.

    Operand order follows the kernel's instructions (each operation is commutative in IEEE,
    so the order changes no bit): ``t2 = b·p``, ``q = (1/C)·p``, ``t1 = a·ps``,
    ``ps = t1 + t2``, ``pe = ite(q > ps, q, ps)``, which is ``max(ps, q)`` as Python takes it.
    """
    written: dict[int, Value] = {}
    x, w = block.x, list(block.w)
    b = pool.fop("mpysp", block.beta, KTABLE[min(block.level & 0xFFFF, nlms.MAX_LEVEL)])
    m = [pool.fop("mpysp", block.mu, v) for v in x]
    s = []
    ps = block.power
    for n in range(samples):
        p = lanes(pool, [pool.fop("mpysp", v, v) for v in x[n : n + taps]])
        t2 = pool.fop("mpysp", SMOOTH_B, p)
        q = pool.fop("mpysp", CINV, p)
        ps = pool.fop("addsp", pool.fop("mpysp", SMOOTH_A, ps), t2)
        pe = pool.ite(pool.fop("cmpgtsp", q, ps), q, ps)
        s.append(pool.fop("mpysp", b, pool.recip(pool.fop("addsp", pe, FLOOR))))
    if samples > 0:
        written[POWER] = ps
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
    power: float = 0.0,
    level: int = 9,
) -> Block:
    """Concrete float32 inputs (as bits); ``mu`` is the model's 4.0."""

    def words(values: np.ndarray) -> list[Value]:
        return [int(v) for v in np.asarray(values, dtype=np.float32).view(np.uint32)]

    return Block(
        words(x),
        words(w),
        words(d),
        f32_bits(dnr_lms.MU), f32_bits(leak), f32_bits(beta), f32_bits(e_prev),
        f32_bits(power), level,
    )  # fmt: skip


def model(block: Block) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.float32, np.float32]:
    """``NlmsDnr._lms`` (nlms-refined) on the same block: y, e, w, the returned e and ps."""
    dnr = nlms.NlmsDnr(SPEC)
    dnr.scale = SPEC.scale(min(block.level & 0xFFFF, nlms.MAX_LEVEL))  # as process_block
    dnr.power = bits_f32(block.power)
    dnr.line[:] = [bits_f32(v) for v in block.x]
    dnr.weights[:] = [bits_f32(v) for v in block.w]
    dnr.error_prev = bits_f32(block.e_prev)
    desired = np.array([bits_f32(v) for v in block.d], dtype=np.float32)
    y, e = dnr._lms(desired, bits_f32(block.leak), bits_f32(block.beta))  # noqa: SLF001 - the specification
    return y, e, dnr.weights.copy(), dnr.error_prev, dnr.power


def floats(outcome: Outcome, base: int, count: int) -> np.ndarray:
    """``count`` float32 words the kernel wrote at ``base``."""
    return np.array([bits_f32(outcome.memory[base + 4 * i]) for i in range(count)])


def random_block(rng: np.random.Generator, scale: float = 0.05, level: int = 9) -> Block:
    """A random 128 x 48 block at a typical input level, with a ps from earlier blocks."""
    return concrete(
        (scale * rng.standard_normal(TAPS + SAMPLES)).astype(np.float32),
        (0.01 * rng.standard_normal(TAPS)).astype(np.float32),
        (scale * rng.standard_normal(SAMPLES)).astype(np.float32),
        leak=float(dnr_lms.FTDX10_LEAK[5]), beta=0.7, e_prev=0.003,
        power=float(TAPS * scale * scale), level=level,
    )  # fmt: skip


@functools.cache
def kernel_bytes() -> bytes:
    """The assembled kernel at the test address."""
    return assemble()


@functools.cache
def kernel_listing() -> str:
    """The assembled kernel's listing at the test address."""
    return listing(code_of(kernel_bytes()), CODE)


# --------------------------------------------------------------------------- tests
COUNTS = [(TAPS, SAMPLES), (4, 1), (8, 3), (12, 5), (4, 4), (16, 9), (TAPS, 1), (4, 0), (TAPS, 0)]
#: Latched levels: every table entry, and values the stock code can latch above 15.
LEVELS = [*range(nlms.MAX_LEVEL + 1), 16, 999, 0xFFFF]


@needs_tic6x
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_kernel_equals_the_specification(taps: int, samples: int) -> None:
    pool = NlmsPool()
    outcome = run(kernel_listing(), pool, taps, samples, symbolic(pool, taps, samples))
    result, written = reference(pool, taps, samples, symbolic(pool, taps, samples))
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}


def test_the_k_table_is_the_specification() -> None:
    """The constants in the source: K per level, a, b, 1/C and FLOOR."""
    text = source()
    words = [
        int(w, 16)
        for line in text.splitlines()
        if ".word" in line
        for w in line.split(".word")[1].split(",")
    ]
    assert tuple(words) == KTABLE
    for value in (SMOOTH_A, SMOOTH_B, CINV, FLOOR):
        assert f"0x{value:08x}" in text


@needs_tic6x
@pytest.mark.parametrize("level", LEVELS)
def test_k_is_the_table_entry_for_the_latched_level(level: int) -> None:
    pool = NlmsPool()
    outcome = run(kernel_listing(), pool, 4, 2, symbolic(pool, 4, 2, level))
    result, written = reference(pool, 4, 2, symbolic(pool, 4, 2, level))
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
    y, e, w, last, power = model(block)

    def got(base: int, count: int) -> np.ndarray:
        return np.array([bits_f32(written[base + 4 * i]) for i in range(count)])

    assert np.array_equal(got(Y_OUT, SAMPLES), y)
    assert np.array_equal(got(E_OUT, SAMPLES), e)
    assert np.array_equal(got(W, TAPS), w)
    assert bits_f32(result) == last
    assert bits_f32(written[POWER]) == power


TOLERANCE: Final = 5e-6
"""Kernel vs model, per block: |difference| <= TOLERANCE x the block's peak |value|.

The only intended difference is the reciprocal (RCPSP + Newton is within 2 ulp of IEEE
``1/x``; see the README), plus the C674x denormal flush, which the model does not do.
``test_kernel_equals_the_reference_on_every_case`` shows it is the only one: with the
kernel's reciprocal, every case here is bit-exact. Measured: below 3e-7 on every case
except "level jump", 2.1e-6: there ``ps`` lags a 60 dB rise in input power,
``pe = p/C`` sets the step, and 31 samples of large steps amplify the ulp difference.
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

    def case(  # noqa: PLR0913, PLR0917 - one block's inputs, in the table's column order
        x: np.ndarray, w: np.ndarray, d: np.ndarray, beta: float, e_prev: float,
        power: float, level: int,
    ) -> Block:  # fmt: skip
        return concrete(x, w, d, leak=leak, beta=beta, e_prev=e_prev, power=power, level=level)

    zeros = np.zeros(TAPS + SAMPLES, dtype=np.float32)
    return [
        ("quiet", case(noise(1e-4, 176), noise(0.01, 128), noise(1e-4, 48), 0.7, 1e-4, 1e-6, 1)),
        ("typical", case(noise(0.05, 176), noise(0.01, 128), noise(0.05, 48), 0.7, 0.003, 0.3, 9)),
        ("loud", case(noise(3.0, 176), noise(0.01, 128), noise(3.0, 48), 1.5, 1.0, 1e3, 15)),
        ("zeros", case(zeros, zeros[:TAPS], zeros[:SAMPLES], 0.7, 0.0, 0.0, 8)),
        ("impulse", case(impulse, noise(0.01, 128), noise(0.1, 48), 0.7, 0.5, 1e-4, 12)),
        ("full scale", case(square, noise(0.1, 128), noise(10.0, 48), 0.7, 5.0, 12800.0, 14)),
        ("clips", case(noise(0.5, 176), noise(0.5, 128), noise(50.0, 48), 0.7, 10.0, 32.0, 6)),
        (
            "denormal",
            case(noise(1e-39, 176), noise(0.01, 128), noise(0.01, 48), 0.7, 0.003, 0.0, 3),
        ),
        ("level jump", case(noise(1.0, 176), noise(0.01, 128), noise(1.0, 48), 0.7, 0.1, 1e-4, 10)),
    ]


@needs_tic6x
@pytest.mark.parametrize(("name", "block"), _cases(), ids=[name for name, _ in _cases()])
def test_kernel_equals_the_reference_on_every_case(name: str, block: Block) -> None:
    outcome = run(kernel_listing(), NlmsPool(concrete=True), TAPS, SAMPLES, block)
    result, written = reference(NlmsPool(concrete=True), TAPS, SAMPLES, block)
    assert (outcome.result, outcome.memory) == (result, written), name


@needs_tic6x
@pytest.mark.parametrize(("name", "block"), _cases(), ids=[name for name, _ in _cases()])
def test_kernel_matches_the_model_within_the_tolerance(name: str, block: Block) -> None:
    outcome = run(kernel_listing(), NlmsPool(concrete=True), TAPS, SAMPLES, block)
    y, e, w, last, power = model(block)
    assert _close(floats(outcome, Y_OUT, SAMPLES), y), name
    assert _close(floats(outcome, E_OUT, SAMPLES), e), name
    assert _close(floats(outcome, W, TAPS), w), name
    assert _close(np.array([bits_f32(outcome.result)]), np.array([last])), name
    assert bits_f32(outcome.memory[POWER]) == power, name  # no reciprocal in ps: exact


@needs_tic6x
def test_cycles_per_block() -> None:
    pool = NlmsPool()
    outcome = run(kernel_listing(), pool, TAPS, SAMPLES, symbolic(pool, TAPS, SAMPLES))
    assert outcome.cycles == sum(outcome.phases.values())
    assert outcome.cycles <= 14_000  # gate 40k; stock 180k; D10.1 26.8k (README table)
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


def test_model_refuses_ilc_in_the_three_packets_before_sploop() -> None:
    with pytest.raises(ModelError, match="within 3 execute packets"):
        _tiny("mvc .S2 b0,ilc", "nop 5", "sploop 1", "spkernel 0,0", "bnop .S2 b3,5")


@needs_tic6x
def test_model_refuses_a_misaligned_double_word() -> None:
    pool = NlmsPool()
    with pytest.raises(ModelError, match="misaligned"):
        run(listing(code_of(assemble(scratch=SCRATCH + 4)), CODE), pool, 4, 1, symbolic(pool, 4, 1))
