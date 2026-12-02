"""A small cycle-level C674x interpreter for golden tests: the forms DSP leaf routines use.

It runs a GNU objdump listing (``tic6x-elf-objdump -D -EL``, addresses kept) of real or
assembled code, with:

- landing-cycle semantics: an instruction reads its sources in the cycle it issues and its
  result becomes visible after its delay slots (SPRUFE8B: LDW and LDHU 4, MPYSP/ADDSP/SUBSP 3,
  single-cycle 0, address modification 0, branch target after 5);
- compact fetch-packet headers: the PROT bit adds 4 NOP cycles after an execute packet
  that holds a load (SPRUFE8B table 3-14); binutils' `` || nop 5`` decoration is ignored;
- the SPLOOP buffer (SPRUFE8B chapter 7): ILC written at least 4 cycles before an
  unconditional SPLOOP gives the trip count (0 runs nothing), iteration *j* starts
  ``j * ii`` cycles after the first, and post-loop code starts ``fstg * ii + fcyc`` cycles
  into the epilog. Only post-loop code that starts after the epilog is modelled. A branch
  issued before the loop that lands while it runs idles the buffer and continues at the
  target (SPRUFE8B 7.14);
- control registers: MVC reads CSR and IER from :class:`Machine` fields; IDLE is counted
  and then taken to end at once, as when an interrupt is serviced (SPRUFE8B); CALLP is a
  branch whose 5 delay slots are NOPs and which writes the return register;
- per-cycle checks: two instructions on one functional unit, two writes to one register in
  one cycle, two loads or stores on one data path (T1/T2), two registers read over one
  side's cross path (SPRUFE8B 2.4: one source per side per cycle, which several units may
  share), a loop-buffer instruction that
  reads a register over the cross path one cycle after it was written (SPRUFE8B 7.16), a
  branch that lands inside a multi-cycle packet, and anything still in flight at return.

Values are 32-bit integers or hash-consed :class:`Node` objects from a shared
:class:`Pool`, so two runs from the same symbolic inputs can be compared by identity:
identical nodes mean identical operation graphs (same operation, same operand order), so
the outputs are bit-identical under any deterministic float semantics. With
``Pool(concrete=True)`` the float instructions compute IEEE single precision with
C674x denormal handling (a denormal input or result is a signed zero), which is used to
cross-check the model against a plain-Python reference.

Integer arithmetic, addresses, branch conditions and load/store predicates must be
concrete; anything outside the model raises :class:`ModelError`, so a gap cannot pass
silently. Test support only: nothing here runs on a radio.
"""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

MASK32: Final = 0xFFFFFFFF
BRANCH_DELAY: Final = 5
LOAD_DELAY: Final = 4
FLOAT_DELAY: Final = 3
ILC_LATENCY: Final = 4
PROT_STALL: Final = 4
CALLEE_SAVED: Final = tuple(f"a{n}" for n in range(10, 16)) + tuple(f"b{n}" for n in range(10, 16))
REGISTERS: Final = tuple(f"{side}{n}" for side in "ab" for n in range(32))


class ModelError(RuntimeError):
    """The interpreter met something outside its model, or a scheduling rule was broken."""


# --------------------------------------------------------------------------- values
class Node:
    """One hash-consed operation; equal graphs from one :class:`Pool` are the same object."""

    __slots__ = ("args", "op")

    def __init__(self, op: str, args: tuple[Value, ...]) -> None:
        self.op = op
        self.args = args

    def __repr__(self) -> str:
        return f"{self.op}({', '.join(map(repr, self.args))})"


Value = int | Node


@dataclass
class Pool:
    """The hash-consing table, shared by every run whose results are compared."""

    concrete: bool = False
    _table: dict[tuple[object, ...], Node] = field(default_factory=dict)

    def node(self, op: str, *args: Value) -> Node:
        key = (op, *((type(a), a) if isinstance(a, int) else (Node, id(a)) for a in args))
        found = self._table.get(key)
        if found is None:
            found = self._table[key] = Node(op, args)
        return found

    def symbol(self, name: str, index: int = 0) -> Node:
        """An input value: ``name`` is a register or region name, ``index`` a word index."""
        return self.node(f"sym:{name}", index)

    # float operations: concrete bits when both sides are concrete and the pool is concrete
    def fop(self, op: str, a: Value, b: Value) -> Value:
        if self.concrete and isinstance(a, int) and isinstance(b, int):
            return _FLOAT_OPS[op](a, b)
        return self.node(op, a, b)

    def ite(self, cond: Value, then: Value, other: Value) -> Value:
        if isinstance(cond, int):
            return then if cond else other
        return then if then is other else self.node("ite", cond, then, other)


def _to_f(bits: int) -> float:
    exponent = bits >> 23 & 0xFF
    if exponent == 0:  # zero or denormal: a signed zero on the C674x
        return -0.0 if bits >> 31 else 0.0
    return float(struct.unpack("<f", struct.pack("<I", bits & MASK32))[0])


def _to_bits(value: float) -> int:
    if math.isnan(value):
        return 0x7FFFFFFF
    try:
        bits = int(struct.unpack("<I", struct.pack("<f", value))[0])
    except OverflowError:
        bits = 0xFF800000 if value < 0 else 0x7F800000
    if bits >> 23 & 0xFF == 0:  # a denormal result is flushed to a signed zero
        bits &= 0x80000000
    return bits


def _sub_sp(a: int, b: int) -> int:
    fa, fb = _to_f(a), _to_f(b)
    if fa == 0 and fb == 0 and math.copysign(1, fa) != math.copysign(1, fb):
        return _to_bits(fa)  # SUBSP: zeros of opposite signs give the sign of src1
    return _to_bits(fa - fb)


_FLOAT_OPS: Final[dict[str, Callable[[int, int], int]]] = {
    "mpysp": lambda a, b: _to_bits(_to_f(a) * _to_f(b)),
    "addsp": lambda a, b: _to_bits(_to_f(a) + _to_f(b)),
    "subsp": _sub_sp,
    "cmpgtsp": lambda a, b: int(_to_f(a) > _to_f(b)),
    "cmpltsp": lambda a, b: int(_to_f(a) < _to_f(b)),
}


# --------------------------------------------------------------------------- listing
@dataclass(frozen=True)
class Insn:
    """One decoded instruction from the listing."""

    address: int
    parallel: bool
    pred: tuple[str, bool] | None  # (register, negated)
    op: str
    unit: str  # "L1", "S2X", "D1T2", ... or "" for unitless
    operands: tuple[str, ...]
    prot: bool
    text: str

    @property
    def side(self) -> str:
        """The register file of the unit's side: ``a`` for .L1/.S1/.M1/.D1, ``b`` for side 2."""
        if not self.unit:
            return ""
        return "a" if self.unit[1] == "1" else "b"

    @property
    def cross(self) -> bool:
        return self.unit.endswith("X")


@dataclass(frozen=True)
class Packet:
    """One execute packet: instructions that issue in the same cycle."""

    address: int
    insns: tuple[Insn, ...]
    next_address: int

    @property
    def cycles(self) -> int:
        base = 1
        for insn in self.insns:
            if insn.op == "nop":  # NOP n: the packet takes n cycles
                base = max(base, int(insn.operands[0]) if insn.operands else 1)
            elif insn.op == "bnop":  # BNOP target,n: n delay slots are NOPs
                base = max(base, 1 + int(insn.operands[1]))
            elif insn.op == "callp":  # CALLP: its 5 delay slots are implicit NOPs
                base = max(base, 1 + BRANCH_DELAY)
        stall = PROT_STALL if any(i.prot and i.op.startswith("ld") for i in self.insns) else 0
        return base + stall


_LINE = re.compile(r"^\s*([0-9a-f]+):\t([0-9a-f]+)\s*\t(.*)$")
_HEADER = re.compile(r"<fetch packet header 0x([0-9a-f]+)>")
_INSN = re.compile(
    r"^(?P<par>\|\| )?(?:\[(?P<neg>!)?(?P<preg>[ab][0-2])\] )?(?P<op>[a-z0-9]+)"
    r"(?: \.(?P<unit>[LSMD][12](?:T[12])?X?))?(?: (?P<ops>.*))?$"
)


def parse_listing(text: str) -> dict[int, Packet]:
    """Execute packets by address from an objdump listing (``addr:<TAB>bytes<TAB>text``)."""
    raw: list[tuple[int, str]] = []
    prot_packets: set[int] = set()
    for line in text.splitlines():
        match = _LINE.match(line)
        if match is None:
            continue
        address, body = int(match.group(1), 16), match.group(3).strip()
        header = _HEADER.search(body)
        if header is not None:
            if int(header.group(1), 16) >> 20 & 1:
                prot_packets.add(address & ~0x1F)
            continue
        raw.append((address, body.removesuffix(" || nop 5")))
    insns = [_decode(address, body, address & ~0x1F in prot_packets) for address, body in raw]
    packets: dict[int, Packet] = {}
    group: list[Insn] = []
    for index, insn in enumerate(insns):
        if insn.parallel and not group:
            msg = f"0x{insn.address:08X}: parallel bar with no packet start"
            raise ModelError(msg)
        group.append(insn)
        following = insns[index + 1] if index + 1 < len(insns) else None
        if following is None or not following.parallel:
            end = following.address if following is not None else insn.address + 4
            packets[group[0].address] = Packet(group[0].address, tuple(group), end)
            group = []
    return packets


def _decode(address: int, body: str, prot: bool) -> Insn:  # noqa: FBT001
    match = _INSN.match(body)
    if match is None:
        msg = f"0x{address:08X}: cannot decode {body!r}"
        raise ModelError(msg)
    preg = match.group("preg")
    pred = (preg, match.group("neg") == "!") if preg else None
    ops = tuple(o.strip() for o in match.group("ops").split(",")) if match.group("ops") else ()
    return Insn(
        address, match.group("par") is not None, pred, match.group("op"),
        match.group("unit") or "", ops, prot, body,
    )  # fmt: skip


# --------------------------------------------------------------------------- machine
_MEM = re.compile(
    r"^\*(?P<pre>\+\+|--|\+|-)?(?P<base>[ab]\d+)(?P<post>\+\+|--)?"
    r"(?:\((?P<bytes>\d+)\)|\[(?P<words>\d+)\])?$"
)


@dataclass
class _Write:
    visible: int
    target: str  # register name, "ilc", or "pc"
    value: Value
    cond: Value | None  # a symbolic predicate (None: unconditional)
    negated: bool  # [!p]: the write happens when p is false
    issued: int


@dataclass
class Machine:
    """One call of one routine: registers, word memory and the in-flight writes."""

    packets: dict[int, Packet]
    pool: Pool
    regs: dict[str, Value]
    memory: Callable[[int], Value]  # initial contents by address
    writable: Callable[[int], bool]
    stores: dict[int, Value] = field(default_factory=dict)
    pending: list[_Write] = field(default_factory=list)
    landed_at: dict[str, int] = field(default_factory=dict)
    cycle: int = 0
    stalls: int = 0
    ilc: int | None = None
    ilc_written: int | None = None
    branch: tuple[int, int] | None = None  # (cycle the target issues, target)
    csr: int = 0  # read by MVC; bit 0 is GIE
    ier: int = 0  # read by MVC; bit n enables INTn
    idles: int = 0  # IDLE instructions executed (each taken to end at an interrupt)
    _symbolic_pred: tuple[Value | None, bool] = (None, False)

    # ------------------------------------------------------------------ state
    def load(self, address: int) -> Value:
        if address % 4:
            msg = f"unaligned word load 0x{address:08X}"
            raise ModelError(msg)
        return self.stores[address] if address in self.stores else self.memory(address)

    def store(self, address: int, value: Value) -> None:
        if address % 4 or not self.writable(address):
            msg = f"store to 0x{address:08X} outside the writable regions"
            raise ModelError(msg)
        self.stores[address] = value

    def read(self, name: str) -> Value:
        return self.regs[name]

    def concrete(self, name: str) -> int:
        value = self.regs[name]
        if not isinstance(value, int):
            msg = f"{name} must be concrete here, is {value!r}"
            raise ModelError(msg)
        return value

    def land(self, cycle: int) -> None:
        due = sorted(
            (w for w in self.pending if w.visible <= cycle), key=lambda w: (w.visible, w.issued)
        )
        self.pending = [w for w in self.pending if w.visible > cycle]
        seen: dict[tuple[str, int], int] = {}
        for write in due:
            key = (write.target, write.visible)
            if key in seen:
                msg = f"two writes to {write.target} land in cycle {write.visible}"
                raise ModelError(msg)
            seen[key] = 1
            if write.target == "ilc":
                self.ilc = int(write.value)  # type: ignore[arg-type]
                continue
            old = self.regs[write.target]
            if write.cond is None:
                value = write.value
            elif write.negated:
                value = self.pool.ite(write.cond, old, write.value)
            else:
                value = self.pool.ite(write.cond, write.value, old)
            self.regs[write.target] = value
            self.landed_at[write.target] = write.visible

    def schedule(self, insn: Insn, target: str, value: Value, delay: int) -> None:
        """Queue a register write that becomes visible after ``delay`` delay slots."""
        if target not in self.regs and target != "ilc":
            msg = f"0x{insn.address:08X}: unknown register {target}"
            raise ModelError(msg)
        cond, negated = self._symbolic_pred
        self.pending.append(
            _Write(self.cycle + 1 + delay, target, value, cond, negated, self.cycle)
        )

    # ------------------------------------------------------------- operands
    def operand(self, text: str) -> Value:
        if re.fullmatch(r"-?\d+", text):
            return int(text) & MASK32
        if text in self.regs:
            return self.read(text)
        msg = f"unsupported operand {text!r}"
        raise ModelError(msg)

    def integer(self, text: str) -> int:
        value = self.operand(text)
        if not isinstance(value, int):
            msg = f"integer operand {text} is symbolic: {value!r}"
            raise ModelError(msg)
        return value

    # ------------------------------------------------------------------ run
    def call(self, entry: int, return_address: int, limit: int = 2_000_000) -> int:
        """Run from ``entry`` until control reaches ``return_address``; return the cycles."""
        pc = entry
        while True:
            if self.branch is not None and self.cycle >= self.branch[0]:
                if self.cycle != self.branch[0]:
                    msg = f"branch to 0x{self.branch[1]:08X} lands inside a multi-cycle packet"
                    raise ModelError(msg)
                pc = self.branch[1]
                self.branch = None
            if pc == return_address:
                self.land(self.cycle)
                if self.pending:
                    msg = f"writes still in flight at return: {self.pending}"
                    raise ModelError(msg)
                return self.cycle + self.stalls
            if self.cycle > limit:
                msg = "cycle limit reached"
                raise ModelError(msg)
            packet = self.packets.get(pc)
            if packet is None:
                msg = f"no execute packet at 0x{pc:08X}"
                raise ModelError(msg)
            if packet.insns[0].op == "sploop":
                pc = self.sploop(packet)
                continue
            self.land(self.cycle)
            self.execute([(packet, self.cycle)], in_buffer=False)
            self.cycle += packet.cycles
            pc = packet.next_address

    def execute(self, work: Iterable[tuple[Packet, int]], *, in_buffer: bool) -> None:
        """Issue every instruction of ``work`` (all in the current cycle)."""
        units: set[str] = set()
        paths: set[str] = set()
        crossings: dict[str, str] = {}
        for packet, _ in work:
            for insn in packet.insns:
                _check_cross_path(insn, crossings)
                if insn.unit:
                    unit = insn.unit[:2]
                    if unit in units:
                        msg = f"0x{insn.address:08X}: unit {unit} used twice in cycle {self.cycle}"
                        raise ModelError(msg)
                    units.add(unit)
                    if "T" in insn.unit:
                        path = insn.unit[2:4]
                        if path in paths:
                            msg = f"0x{insn.address:08X}: data path {path} used twice in one cycle"
                            raise ModelError(msg)
                        paths.add(path)
                self.cross_check(insn, in_buffer=in_buffer)
                self.issue(insn)

    def cross_check(self, insn: Insn, *, in_buffer: bool) -> None:
        if not insn.cross:
            return
        other = "b" if insn.side == "a" else "a"
        for text in insn.operands:
            for reg in re.findall(r"\b([ab]\d+)\b", text):
                if reg.startswith(other) and self.landed_at.get(reg) == self.cycle:
                    if in_buffer:
                        msg = f"0x{insn.address:08X}: loop buffer reads fresh {reg} cross-path"
                        raise ModelError(msg)
                    self.stalls += 1

    def issue(self, insn: Insn) -> None:  # noqa: C901, PLR0912, PLR0915 - one dispatch table
        op, ops = insn.op, insn.operands
        self._symbolic_pred = (None, False)
        if insn.pred is not None:
            reg, negated = insn.pred
            value = self.read(reg)
            if isinstance(value, int):
                if (value != 0) == negated:
                    return
            elif op in {"or", "mv", "mvk"}:
                self._symbolic_pred = (value, negated)
            else:
                msg = f"0x{insn.address:08X}: {op} under a symbolic predicate"
                raise ModelError(msg)
        if op in {"nop", "spkernel", "sploop"}:
            return
        if op in {"mv", "or"} and (len(ops) == 2 or ops[0] == "0"):
            self.schedule(insn, ops[-1], self.operand(ops[-2]), 0)
        elif op == "or":
            self.schedule(insn, ops[2], self.integer(ops[0]) | self.integer(ops[1]), 0)
        elif op == "add":
            value = (self.integer(ops[0]) + self.integer(ops[1])) & MASK32
            self.schedule(insn, ops[2], value, 0)
        elif op == "sub":
            value = (self.integer(ops[0]) - self.integer(ops[1])) & MASK32
            self.schedule(insn, ops[2], value, 0)
        elif op == "mvk":
            self.schedule(insn, ops[1], int(ops[0]) & MASK32, 0)
        elif op == "mvkh":
            low = self.integer(ops[1]) & 0xFFFF
            self.schedule(insn, ops[1], (int(ops[0]) & 0xFFFF0000) | low, 0)
        elif op == "set":
            lo, hi = int(ops[1]), int(ops[2])
            mask = ((1 << (hi - lo + 1)) - 1) << lo
            self.schedule(insn, ops[3], self.integer(ops[0]) | mask, 0)
        elif op in {"cmplt", "cmpgt", "cmpeq"}:
            a, b = _signed(self.integer(ops[0])), _signed(self.integer(ops[1]))
            result = {"cmplt": a < b, "cmpgt": a > b, "cmpeq": a == b}[op]
            self.schedule(insn, ops[2], int(result), 0)
        elif op in {"mpysp", "addsp", "subsp"}:
            value = self.pool.fop(op, self.operand(ops[0]), self.operand(ops[1]))
            self.schedule(insn, ops[2], value, FLOAT_DELAY)
        elif op in {"cmpgtsp", "cmpltsp"}:
            value = self.pool.fop(op, self.operand(ops[0]), self.operand(ops[1]))
            self.schedule(insn, ops[2], value, 0)
        elif op == "ldw":
            address = self._address(insn, ops[0])
            self.schedule(insn, ops[1], self.load(address), LOAD_DELAY)
        elif op == "ldhu":
            address = self._address(insn, ops[0], scale=2)
            self.schedule(insn, ops[1], self.load_half(insn, address), LOAD_DELAY)
        elif op == "stw":
            self.store(self._address(insn, ops[1]), self.operand(ops[0]))
        elif op in {"b", "bnop"}:
            target = int(ops[0], 16) if ops[0].startswith("0x") else self.integer(ops[0])
            self.issue_branch(insn, target)
        elif op == "and":
            self.schedule(insn, ops[2], self.integer(ops[0]) & self.integer(ops[1]), 0)
        elif op == "extu":  # EXTU src,csta,cstb,dst: (src << csta) >> cstb, unsigned
            shifted = (self.integer(ops[0]) << int(ops[1])) & MASK32
            self.schedule(insn, ops[3], shifted >> int(ops[2]), 0)
        elif op == "mvc" and ops[0] in {"csr", "ier"}:
            self.schedule(insn, ops[1], self.csr if ops[0] == "csr" else self.ier, 0)
        elif op == "idle":  # SPRUFE8B: a NOP that ends when an interrupt is serviced
            self.idles += 1
        elif op == "callp":  # CALLP target,ret: ret = the next execute packet (one-word packet)
            self.schedule(insn, ops[1], insn.address + 4, 0)
            self.issue_branch(insn, int(ops[0], 16))
        elif op == "mvc" and ops[1] == "ilc":
            self.ilc_written = self.cycle
            self.schedule(insn, "ilc", self.integer(ops[0]), ILC_LATENCY - 1)
        else:
            msg = f"0x{insn.address:08X}: {insn.text!r} is outside the model"
            raise ModelError(msg)

    def issue_branch(self, insn: Insn, target: int) -> None:
        if self.branch is not None:
            msg = f"0x{insn.address:08X}: branch issued while another is pending"
            raise ModelError(msg)
        self.branch = (self.cycle + 1 + BRANCH_DELAY, target)

    def load_half(self, insn: Insn, address: int) -> int:
        """An unsigned halfword (little-endian); the word holding it must be concrete."""
        word = self.load(address & ~3)
        if address % 2 or not isinstance(word, int):
            msg = f"0x{insn.address:08X}: halfword load at 0x{address:08X} is outside the model"
            raise ModelError(msg)
        return (word >> (8 * (address & 2))) & 0xFFFF

    def _address(self, insn: Insn, text: str, scale: int = 4) -> int:
        match = _MEM.match(text)
        if match is None:
            msg = f"0x{insn.address:08X}: addressing mode {text!r} is outside the model"
            raise ModelError(msg)
        base = match.group("base")
        offset = int(match.group("bytes") or 0) + scale * int(match.group("words") or 0)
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
        elif post == "++":
            self.schedule(insn, base, (start + offset) & MASK32, 0)
        elif post == "--":
            self.schedule(insn, base, (start - offset) & MASK32, 0)
        return address & MASK32

    # --------------------------------------------------------------- SPLOOP
    def sploop(self, packet: Packet) -> int:  # noqa: C901, PLR0912, PLR0915 - one rule check per branch
        """Run an unconditional SPLOOP; return the address of the post-loop code."""
        insn = packet.insns[0]
        if insn.pred is not None or len(packet.insns) != 1:
            msg = f"0x{insn.address:08X}: only a lone, unconditional SPLOOP is modelled"
            raise ModelError(msg)
        self.land(self.cycle)
        if self.ilc_written is None or self.cycle - self.ilc_written < ILC_LATENCY:
            msg = (
                f"0x{insn.address:08X}: ILC not written at least {ILC_LATENCY} cycles before SPLOOP"
            )
            raise ModelError(msg)
        trips = self.ilc
        if trips is None or trips > 0x7FFFFFFF:
            msg = f"0x{insn.address:08X}: ILC {trips} is not a sensible trip count"
            raise ModelError(msg)
        ii = int(insn.operands[0])
        body: list[tuple[Packet, int]] = []
        offset, address = 0, packet.next_address
        while True:
            part = self.packets[address]
            if any(i.op in {"b", "bnop", "mvc", "callp", "sploop"} for i in part.insns):
                msg = f"0x{address:08X}: instruction not allowed in an SPLOOP body"
                raise ModelError(msg)
            if any(i.prot for i in part.insns):
                msg = (
                    f"0x{address:08X}: protected-mode packet in an SPLOOP body is outside the model"
                )
                raise ModelError(msg)
            body.append((part, offset))
            offset += part.cycles
            address = part.next_address
            kernel = next((i for i in part.insns if i.op == "spkernel"), None)
            if kernel is not None:
                break
        dynlen = offset
        fstg, fcyc = (int(v) for v in kernel.operands) if kernel.operands else (0, 0)
        delay = fstg * ii + fcyc
        if trips and delay < dynlen - ii:
            msg = f"0x{kernel.address:08X}: post-loop code inside the epilog is not modelled"
            raise ModelError(msg)
        start = self.cycle + 1
        end = start + trips * ii + delay if trips else start + -(-dynlen // ii) * ii
        # SPRUFE8B 7.14: a branch taken while the buffer is active idles the buffer and
        # execution continues at the target (example 7-16 branches around a loop this way).
        taken = self.branch if self.branch is not None and self.branch[0] < end else None
        timeline: dict[int, list[tuple[Packet, int]]] = {}
        for iteration in range(trips):
            for part, at in body:
                timeline.setdefault(start + iteration * ii + at, []).append((part, iteration))
        for cycle in sorted(timeline):
            if taken is not None and cycle >= taken[0]:
                break
            self.cycle = cycle
            self.land(cycle)
            self.execute([(part, cycle) for part, _ in timeline[cycle]], in_buffer=True)
        self.ilc = 0
        if taken is not None:
            self.branch = None
            self.cycle = taken[0]
            return taken[1]
        self.cycle = end
        return address


def _check_cross_path(insn: Insn, crossings: dict[str, str]) -> None:
    """SPRUFE8B 2.4: each side reads at most one register from the other side per cycle;
    several of its units may read that same register."""
    if not insn.cross:
        return
    for text in insn.operands[:-1]:
        for reg in re.findall(r"\b([ab]\d+)\b", text):
            if reg[0] != insn.side and crossings.setdefault(insn.side, reg) != reg:
                msg = (
                    f"0x{insn.address:08X}: two cross-path reads on side {insn.side} "
                    f"({crossings[insn.side]} and {reg})"
                )
                raise ModelError(msg)


def _signed(value: int) -> int:
    return value - (1 << 32) if value & 0x80000000 else value
