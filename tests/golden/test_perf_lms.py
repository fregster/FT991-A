"""Golden tests for WS10 D10.1 and D10.4 (``patches/perf-lms/``): ``lms()`` rewritten.

D10.1 (``perf-lms.toml``) equals stock. D10.4 (``perf-lms-dnroff.toml``) equals D10.1
while the latched DNR level is non-zero, and otherwise returns ``e_prev`` and writes
nothing (the output bound that follows is checked on the host model in
``lab/tests/test_lab_dnr_skip_while_off.py``).

The proof is translation validation by symbolic execution. The C674x interpreter
(``tests/c674x_emu.py``) runs a routine's objdump listing on symbolic inputs (``x``,
``w``, ``d``, ``mu``, ``leak``, ``beta``, ``e_prev``) at stock's real argument addresses,
building hash-consed operation graphs. :func:`reference` builds the graphs of stock
``lms()`` as described in ``analysis/perf/NOTES.md`` section 2. Identical graphs mean the
same float operations on the same operands in the same order, so every output bit is
equal whatever the hardware's float details.

- **Toolchain only (CI when binutils are built):** the patch set's bytes, disassembled,
  equal :func:`reference` for the real trip counts (128 taps, 48 samples) and for edge
  counts, preserve the callee-saved registers and the five scratch registers that
  ``dnr_process`` keeps across its call (:data:`CALLER_LIVE`), and write nothing else.
- **With firmware:** stock ``lms()`` equals the same :func:`reference`, so the rewrite
  equals stock; and both give bit-identical concrete results on random data.

Cycle counts come from the same model (no memory or cross-path stalls inside the loop).
"""

import functools
import importlib.util
import random
import re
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
    INTERRUPT_CASES,
    MASK32,
    REGISTERS,
    Machine,
    ModelError,
    Pool,
    Value,
    interrupt,
    parse_listing,
)
from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.errors import PatchError
from ft991a.patchset import PatchSet

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "perf-lms" / "perf-lms.toml"
DNROFF = REPO_ROOT / "patches" / "perf-lms" / "perf-lms-dnroff.toml"
IMAGE = ("6c26f7ecb9bb4084fac10af953b5a7c5899422439bbeead16cbadca7b5f54a31", 123_972)
DNROFF_IMAGE = ("7c0039b1a23a67c125ca08ace365574561ef8bfd3d9186436e06c2a100d4e14a", 123_972)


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
LATCHED = 0x1182F5C4  # u16 dnr_level_latched, then u16 prev; A11 holds this at the call
X_WORDS = TAPS + SAMPLES
#: Scratch registers (C6000 ABI) that dnr_process sets before its lms() call and reads after
#: it: the TI compiler kept values there because stock lms() never writes them. Any lms()
#: replacement must leave them alone. The first perf-lms wrote A16, A17, B19 and B20, and
#: lms_entry's NLMS path A2 (issue: DF DNR audio faults); see
#: test_dnr_process_keeps_these_registers_across_the_call.
CALLER_LIVE = ("a2", "a16", "a17", "b19", "b20")


def seeded(seed: int) -> random.Random:
    """Reproducible test data (not cryptographic)."""
    return random.Random(seed)  # noqa: S311


def patch_set(path: Path = SET) -> PatchSet:
    """A committed patch set (D10.1 by default)."""
    return PatchSet.from_bytes(path.read_bytes(), source=path.name)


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
    caller_live: frozenset[str]  # CALLER_LIVE registers changed (names: the values are huge)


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


def run(  # noqa: PLR0913 - the call's inputs
    packets: str,
    pool: Pool,
    taps: int,
    samples: int,
    rng: random.Random | None,
    *,
    latch_word: int = 0x0000_0004,
    interrupts: str = "plain",
) -> Outcome:
    """Call the routine in ``packets`` (a listing) as dnr_process does.

    ``latch_word`` is the word at 0x1182F5C4: the latched level in its low half and
    ``prev`` in its high half (level 4, prev 0 by default: DNR on). ``interrupts`` is a
    ``c674x_emu.interrupt`` case.
    """
    memory, beta, e_prev = inputs(pool, rng)
    memory[LATCHED] = latch_word
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(
        a4=X, b4=W, a6=D, b6=E_OUT, a8=Y_OUT, b8=beta, a10=e_prev, a11=LATCHED,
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
    cycles = interrupt(machine, interrupts).call(LMS, RETURN)
    written = {a: v for a, v in machine.stores.items() if a in outputs}
    saved = {
        name: machine.regs[name] for name in CALLEE_SAVED if machine.regs[name] != initial[name]
    }
    live = frozenset(name for name in CALLER_LIVE if machine.regs[name] is not initial[name])
    return Outcome(machine.regs["a4"], written, saved, cycles, live)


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


@pytest.mark.parametrize("path", [SET, DNROFF], ids=["perf-lms", "perf-lms-dnroff"])
def test_evidence_resolves(path: Path) -> None:
    evidence.check(patch_set(path).evidence_links(), REPO_ROOT)


def rewrite(path: Path = SET) -> str:
    (entry,) = patch_set(path).entries
    assert entry.address == LMS
    return listing(entry.replacement, LMS)


@needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_rewrite_equals_the_reference(taps: int, samples: int, interrupts: str) -> None:
    """D10.1, and the interrupt audit (NOTES 9.8): the same graphs when interrupts land
    every result in flight between packets and pipe the tap SPLOOP down and up again."""
    pool = Pool()
    outcome = run(rewrite(), pool, taps, samples, None, interrupts=interrupts)
    result, written = reference(pool, taps, samples, None)
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}
    assert outcome.caller_live == frozenset()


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
    text = rewrite().replace("ldw .D1T1 *a6++(4),a8", "ldw .D1T2 *a6++(4),b30")
    text = text.replace("mpysp .M1 a18,a8,a19", "mpysp .M1X a18,b30,a19")
    assert "b30" in text
    with pytest.raises(ModelError, match="fresh b30 cross-path"):
        run(text, Pool(), 4, 1, None)


@needs_tic6x
def test_model_refuses_two_cross_path_registers_on_one_side() -> None:
    """The first D10.1 schedule read a6 and a8 over 2X in one packet (SPRUFE8B 2.4 allows
    one source per side per cycle); the fix moved ``mv .d2x a8,b20`` (now ``b7``, see
    :data:`CALLER_LIVE`) one packet later."""
    fixed = rewrite()
    assert "|| or .D2X 0,a8,b7" in fixed
    old = fixed.replace("|| or .D1X 0,b8,a9", "|| or .D2X 0,a8,b7", 1)
    with pytest.raises(ModelError, match=r"two cross-path reads on side b \(a6 and a8\)"):
        run(old, Pool(), 4, 1, None)


def stock(firmware_file: Loader) -> str:
    """The listing of stock lms(), from the pinned DSP V01.12."""
    return _stock_listing(firmware_file("AH067_V0112.dat", "V01.12"))


@functools.cache
def _stock_listing(raw: bytes) -> str:
    code = DspFirmware.from_bytes(raw).read(LMS, STOCK_SPAN)
    assert patch_set().entries[0].holds(code[:0x100])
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
    assert outcome.caller_live == frozenset()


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


# --------------------------------------------------------------------------- D10.4
ON_WORDS = [0x0000_0004, 0x0003_FFFF, 0x0000_0001]  # latched != 0 (prev in the high half)
OFF_WORDS = [0x0000_0000, 0x0007_0000]  # latched == 0, whatever prev holds


def rows(text: str) -> list[tuple[int, str]]:
    """(address, instruction text) for each instruction of a listing."""
    found = re.findall(r"^([0-9a-f]{8}):\t\S+ *\t(.+)$", text, flags=re.MULTILINE)
    return [(int(address, 16), insn) for address, insn in found]


def instructions(text: str, sample: int, ret: int) -> list[str]:
    """The instruction texts of an lms() listing, with its two branch targets as labels."""
    names = {f"0x{sample:08x}": "sample", f"0x{ret:08x}": "ret"}
    return [re.sub(r"0x[0-9a-f]{8}", lambda m: names[m[0]], i) for _, i in rows(text)]


@needs_tic6x
def test_dnroff_is_perf_lms_plus_the_skip() -> None:
    old, new = (
        instructions(rewrite(), 0x1180D940, 0x1180D9F4),
        instructions(rewrite(DNROFF), 0x1180D944, 0x1180D9F8),
    )
    added = ["|| ldhu .D1T2 *+a11(0),b1", "[!b1] b .S1 ret"]
    assert old.count("nop 1") == 2  # the packet before SPLOOP, and the final padding word
    assert "nop 1" not in new
    assert [i for i in new if i not in added] == [i for i in old if i != "nop 1"]
    assert len(patch_set(DNROFF).entries[0].replacement) == 0x100
    assert patch_set(DNROFF).entries[0].expected_digest == patch_set().entries[0].expected_digest


@needs_tic6x
@pytest.mark.parametrize("interrupts", ["plain", "last"])
@pytest.mark.parametrize("word", ON_WORDS)
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_dnroff_equals_the_reference_while_on(
    taps: int, samples: int, word: int, interrupts: str
) -> None:
    pool = Pool()
    outcome = run(
        rewrite(DNROFF), pool, taps, samples, None, latch_word=word, interrupts=interrupts
    )
    result, written = reference(pool, taps, samples, None)
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}
    assert outcome.caller_live == frozenset()


@needs_tic6x
@pytest.mark.parametrize("word", OFF_WORDS)
@pytest.mark.parametrize(("taps", "samples"), COUNTS)
def test_dnroff_returns_e_prev_and_writes_nothing_while_off(
    taps: int, samples: int, word: int
) -> None:
    pool = Pool()
    outcome = run(rewrite(DNROFF), pool, taps, samples, None, latch_word=word)
    assert outcome.result is pool.symbol("e_prev")
    assert outcome.memory == {}
    assert outcome.callee_saved == {}
    assert outcome.caller_live == frozenset()
    assert outcome.cycles < 40  # perf-lms: about 26,800; stock: about 180,000


@needs_tic6x
def test_dnroff_matches_perf_lms_bit_for_bit_and_cycle_for_cycle_while_on() -> None:
    old = run(rewrite(), Pool(concrete=True), TAPS, SAMPLES, seeded(5))
    new = run(rewrite(DNROFF), Pool(concrete=True), TAPS, SAMPLES, seeded(5))
    assert (old.result, old.memory, old.cycles) == (new.result, new.memory, new.cycles)


@needs_tic6x
def test_dnroff_reads_only_the_latch() -> None:
    pool = Pool()
    text = rewrite(DNROFF).replace("*+a11(0),b1", "*+a11(4),b1")  # the next word is symbolic
    with pytest.raises(ModelError, match="halfword load"):
        run(text, pool, 4, 1, None)


A11_WRITE = re.compile(r"(?:,|\s)(?:a11|a1[01]:a1[01]|a1[12]:a1[12])$|a11\+\+|\+\+a11|--a11|a11--")
DNR_PROCESS, CALL = 0x1180DA0C, 0x1180DC90
BIQUAD, BIQUAD_END = 0x11811AA8, 0x11811BD8  # returns with b a2 at 0x11811BD4


@needs_tic6x
@pytest.mark.firmware
def test_a11_holds_the_latch_address_at_the_call(firmware_file: Loader) -> None:
    """NOTES 3.3: A11 = 0x1182F5C4 from 0x1180DA14 to the call; the biquad keeps it."""
    image = DspFirmware.from_bytes(firmware_file("AH067_V0112.dat", "V01.12"))
    packet = DNR_PROCESS & ~0x1F  # objdump needs the whole fetch packet for its header
    end = (CALL | 0x1F) + 1  # through the call's own fetch packet
    text = listing(image.read(packet, end - packet), packet)
    body = "\n".join(insn for address, insn in rows(text) if DNR_PROCESS <= address <= CALL)
    writes = [
        insn
        for insn in body.splitlines()
        if not insn.lstrip("| ").startswith("st") and A11_WRITE.search(insn)
    ]
    assert writes == ["mvk .S1 -2620,a11", "mvkh .S1 293732352,a11"]
    assert LATCHED == (293732352 & 0xFFFF0000) | (-2620 & 0xFFFF)
    calls = re.findall(r"callp \.S\d 0x([0-9a-f]+)", body)
    assert [int(c, 16) for c in calls] == [0x11817260] + [BIQUAD] * 6 + [LMS]
    assert body.index("callp .S1 0x11817260") < body.index("mvk .S1 -2620,a11")
    targets = [int(t, 16) for t in re.findall(r"\bb(?:nop)? \.S\d 0x([0-9a-f]+)", body)]
    assert all(DNR_PROCESS < t <= CALL for t in targets)  # no exit and re-entry before the call
    helper = listing(image.read(BIQUAD, BIQUAD_END - BIQUAD), BIQUAD)
    assert "a11" not in helper
    assert "callp" not in helper


DNR_PROCESS_END = 0x1180DE78  # one past dnr_process's last packet (analysis/dsp/NOTES.md 8.1)
REGISTER = re.compile(r"\b([ab](?:3[01]|[12]?\d))\b")


def named(text: str, start: int, end: int) -> list[tuple[int, str, set[str]]]:
    """(address, instruction, registers it names) for the rows of ``text`` in [start, end)."""
    return [(a, i, set(REGISTER.findall(i))) for a, i in rows(text) if start <= a < end]


@needs_tic6x
@pytest.mark.firmware
def test_dnr_process_keeps_these_registers_across_the_call(firmware_file: Loader) -> None:
    """:data:`CALLER_LIVE` from the firmware: the registers dnr_process names that stock
    lms() never names, other than the callee-saved ones, are A2, A16, A17, B19, B20 and B21.
    The first five are set before the call and read after it; B21 is written first after
    it. So stock lms() hands those five back unchanged, and a replacement must too."""
    image = DspFirmware.from_bytes(firmware_file("AH067_V0112.dat", "V01.12"))
    packet = DNR_PROCESS & ~0x1F
    text = listing(image.read(packet, DNR_PROCESS_END - packet), packet)
    body = named(text, DNR_PROCESS, DNR_PROCESS_END)
    lms_regs = set().union(*(r for _, _, r in named(stock(firmware_file), LMS, LMS + 0x100)))
    outside = set().union(*(r for _, _, r in body)) - lms_regs - set(CALLEE_SAVED)
    assert outside == {*CALLER_LIVE, "b21"}
    before = set().union(*(r for a, _, r in body if a < CALL))
    after = [(i, r) for a, i, r in body if a > CALL]
    assert set(CALLER_LIVE) <= before
    for name in CALLER_LIVE:
        first = next(i for i, r in after if name in r)
        assert not first.endswith(f",{name}"), (name, first)  # read, not written
    assert next(i for i, r in after if "b21" in r) == "or .L2 0,b20,b21"  # written first


@pytest.mark.firmware
def test_dnroff_builds_to_the_pinned_image(firmware_file: Loader) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    result = apply_patch_sets(stock_raw, [patch_set(DNROFF)])
    assert (known_files.sha256(result.image), len(result.image)) == DNROFF_IMAGE


@pytest.mark.firmware
@pytest.mark.parametrize("other", ["dnr-v2a/dnr-v2a.toml", "dsp-noop-hook/dsp-noop-hook.toml"])
def test_dnroff_composes_with_the_other_dsp_sets(firmware_file: Loader, other: str) -> None:
    path = REPO_ROOT / "patches" / other
    sets = [PatchSet.from_bytes(path.read_bytes(), source=path.name), patch_set(DNROFF)]
    apply_patch_sets(firmware_file("AH067_V0112.dat", "V01.12"), sets)


@pytest.mark.firmware
def test_dnroff_and_perf_lms_are_alternatives(firmware_file: Loader) -> None:
    with pytest.raises(PatchError, match="overlaps"):
        apply_patch_sets(
            firmware_file("AH067_V0112.dat", "V01.12"), [patch_set(), patch_set(DNROFF)]
        )
