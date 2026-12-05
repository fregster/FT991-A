"""Golden tests for WS11 D11.3: the NLMS DNR in stage B (``patches/dnr-v2b/dnr-v2b-nlms.toml``).

The set is stage B's no-borrow set with the C built with ``-DDNR_V2B_NLMS``
(``dsp/target/dnr_v2b_nlms``), dnr_process's only ``lms()`` call (0x1180DC90) retargeted to
``lms_entry``, and ``lms_entry`` plus the NLMS kernel (``nlms-refined``, D11.2) written over
the stock DNF's code, which is dead because the same set redirects all three calls into it.

- **CI, without tools or firmware:** the C bytes hash to their pin; every call decodes to
  its stock target and reaches the pinned symbol; the reserves are the NOLOAD state; the
  stock-DNF-code dependency holds; the scratch overlays ``wnr`` and nothing else; and
  everything but the NLMS parts equals stage B's set.
- **With tic6x binutils:** the placed bytes are ``lms_entry.s`` + ``feat_nlms.s`` linked
  with the layout's addresses; ``lms_entry`` reaches the stock ``lms()`` with every
  register but A0 unchanged, and calls the kernel inside a stack frame so that the whole
  NLMS call equals D11.2's specification and hands back every register dnr_process keeps
  across it (``test_perf_lms.CALLER_LIVE``) and every callee-saved one; the kernel, at its
  real address and scratch, equals D11.2's specification;
  and dnr_v2b, run in the C674x interpreter against a double of dnr_process
  (``dnr_process_double.s``: the stock routine's SPLOOPD filters are outside the model),
  switches between Wiener, stage A and NLMS with nothing carried across, zeroes the
  kernel's smoothed power where the model resets it, routes AUTO by
  mode class, and with ID 0x7B at WIENER or LMS equals stage B bit for bit.
- **With firmware:** the set builds on stock DSP V01.12 into its pinned images (alone,
  with ``dnr-v2a-params``, and with each ``perf-lms`` set) and changes nothing undeclared.
"""

import dataclasses
import functools
import hashlib
import importlib.util
import math
import random
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
import test_feat_nlms as feat
from test_perf_lms import CALLER_LIVE
from test_wnr_cycles import OPEN_BINS_HAZARDS

from c674x_emu import (
    CALLEE_SAVED,
    INTERRUPT_CASES,
    REGISTERS,
    Insn,
    Machine,
    Packet,
    Pool,
    Value,
    interrupt,
    parse_listing,
)
from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import Entry, PatchSet
from ft991a_lab import dnr_lms, nlms

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "dnr-v2b" / "dnr-v2b-nlms.toml"
STAGE_B = REPO_ROOT / "patches" / "dnr-v2b" / "dnr-v2b-noborrow.toml"
PARAMS = REPO_ROOT / "patches" / "dnr-v2a" / "dnr-v2a-params.toml"
PERF_LMS = REPO_ROOT / "patches" / "perf-lms"
TARGET = REPO_ROOT / "dsp" / "target" / "dnr_v2b_nlms"
DOUBLE = Path(__file__).with_name("dnr_process_double.s")

CODE_ADDRESS = 0x1181EC00  # the C image (stage B's address)
ENTRY = 0x11806B00  # lms_entry
KTABLE = 0x11806BA0  # nlms_ktable, the two fetch packets after lms_entry's 160 B
KTABLE_BYTES = 64
KERNEL = KTABLE + KTABLE_BYTES  # nlms_lms, last, so it assembles as it does alone
PLACED = 0x720  # lms_entry (160 B) + nlms_ktable (64 B) + the kernel (1,600 B)
LATCHED = 0x1182F5C4  # u16 latched DNR level; A11 at the call [verified, perf NOTES 3.1]
STOCK_LMS = 0x1180D900
LMS_CALL = 0x1180DC90  # dnr_process's only call to lms() [verified, NOTES 8.1]
DNR_PROCESS = 0x1180DA0C
SCRATCH_BYTES = 1472
#: The stock DNF family and the only three calls into it [verified, NOTES 7.4].
FAMILY = (0x11806B00, 0x118077A0)
FAMILY_CALLS = {0x1180928C: 0x118072C0, 0x11804118: 0x11807240, 0x11814FE8: 0x11807240}
#: Call site -> (stock target, symbol it must reach after the patch).
CALLS = {
    0x11809294: (DNR_PROCESS, "dnr_v2b"),
    0x1180928C: (0x118072C0, "dnf_v2b"),
    0x11804118: (0x11807240, "dnf_v2b_int5"),
    0x11814FC0: (0x1180EF84, "params_v2b"),
    0x11814FE8: (0x11807240, "dnf_v2b_reset"),
    LMS_CALL: (STOCK_LMS, "lms_entry"),
}
#: Built on stock V01.12: (SHA-256, size) alone, with dnr-v2a-params, with each perf-lms set.
IMAGE = ("2d2fbb5bb166ab34e9d41a0061a265679745d33171a54601c4a9c7ec16da5a9a", 135_876)
WITH_PARAMS = ("702b56e59e8ec9d9bdf4e33fda4264b9aeecd76b24119f833cac6fb9440e91ce", 135_876)
WITH_PERF = {
    "perf-lms.toml": ("d1bf30f1082a07dbca6a282a4e04756625121e42f0582c315ebb0c6fe7b3c573", 135_876),
    "perf-lms-dnroff.toml": (
        "088ad6f3f36ca1d6ea83a3551dba63ee996a37c958d20035a5c62c93bbb44e04",
        135_876,
    ),
}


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


# --------------------------------------------------------------------------- the set
def patch_set(path: Path = SET) -> PatchSet:
    """A committed patch set."""
    return PatchSet.from_bytes(path.read_bytes(), source=path.name)


def layout() -> tuple[dict[str, tuple[int, int, str]], dict[str, tuple[int, int]]]:
    """Sections (address, size, kind) and symbols (address, size) of the C image."""
    sections: dict[str, tuple[int, int, str]] = {}
    symbols: dict[str, tuple[int, int]] = {}
    text = (TARGET / "dnr_v2b_nlms.layout").read_text(encoding="utf-8")
    for line in text.splitlines():
        fields = line.split()
        if line.startswith("#"):
            continue
        if fields[0].startswith(".") and fields[3] in {"LOAD", "NOLOAD"}:
            sections[fields[0]] = (int(fields[1], 16), int(fields[2], 16), fields[3])
        else:
            size = 0 if fields[2] == "-" else int(fields[2], 16)
            symbols[fields[0]] = (int(fields[1], 16), size)
    symbols["lms_entry"] = (ENTRY, 0x20)  # placed by the patch set, not by the link script
    return sections, symbols


def address_of(name: str) -> int:
    """A symbol's address from the layout."""
    return layout()[1][name][0]


def callp_target(address: int, word: bytes) -> int:
    """Where a ``callp`` word at ``address`` goes: fetch packet + signed 21-bit offset x 4."""
    value = int.from_bytes(word, "little")
    assert value & 0xF000007E == 0x10000012  # callp .S2 (unit and opcode bits)
    offset = (value >> 7) & 0x1FFFFF
    offset -= (offset & 0x100000) << 1
    return (address & ~0x1F) + 4 * offset


def entries(path: Path = SET) -> dict[int, Entry]:
    """The set's entries by address."""
    return {e.address: e for e in patch_set(path).entries}


def code_section(path: Path = SET) -> bytes:
    """The C image's loaded bytes."""
    (code,) = [s for s in patch_set(path).sections if s.address == CODE_ADDRESS]
    return code.data


def test_code_bytes_are_the_pinned_compiler_output() -> None:
    code = code_section()
    digest, name, size, _, _, at, *_ = (TARGET / "dnr_v2b_nlms.sha256").read_text().split()
    assert (name, int(size), int(at, 16)) == ("dnr_v2b_nlms.bin", len(code), CODE_ADDRESS)
    assert hashlib.sha256(code).hexdigest() == digest


def test_calls_decode_to_stock_and_reach_the_pinned_symbols() -> None:
    _, symbols = layout()
    found = entries()
    assert set(found) == {*CALLS, ENTRY}
    for address, (stock, symbol) in CALLS.items():
        expected = found[address].expected
        assert expected is not None
        assert callp_target(address, expected) == stock
        assert callp_target(address, found[address].replacement) == symbols[symbol][0]
        assert found[address].replacement[0] & 1 == expected[0] & 1  # parallel bit kept
    assert symbols["dnr_v2b"][0] == CODE_ADDRESS


def test_reserves_cover_exactly_the_state() -> None:
    sections, _ = layout()
    state = [(a, a + n) for a, n, kind in sections.values() if kind == "NOLOAD"]
    assert sorted((r.address, r.end) for r in patch_set().reserves) == sorted(state)


def test_the_stock_dnf_code_is_dead_in_this_set() -> None:
    """The placement's dependency: all three calls into the DNF family leave it."""
    found = entries()
    placed = found[ENTRY]
    assert placed.expected is None  # 1,824 stock bytes: pinned by SHA-256
    assert len(placed.replacement) == PLACED
    assert FAMILY[0] <= ENTRY
    assert FAMILY[1] >= ENTRY + PLACED
    for site, stock in FAMILY_CALLS.items():
        expected = found[site].expected
        assert expected is not None
        assert callp_target(site, expected) == stock
        target = callp_target(site, found[site].replacement)
        assert not FAMILY[0] <= target < FAMILY[1]
    assert {r.name for r in patch_set().regions} >= {"stock-dnf-code", "lms-call"}


def test_the_placed_code_is_the_committed_sources() -> None:
    """The assembly record holds lms_entry.s and feat_nlms.s verbatim, linked with the
    layout's addresses (tests/test_assembler.py re-assembles it where binutils exist)."""
    (record,) = entries()[ENTRY].assemblies
    assert record.source == placed_source()
    assert dict(record.symbols) == placed_symbols()
    assert record.address == ENTRY


def test_the_scratch_overlays_wnr_and_nothing_else() -> None:
    sections, symbols = layout()
    wnr, size = symbols["wnr"]
    assert wnr % 8 == 0
    assert size >= SCRATCH_BYTES
    bss = sections[".bss"]
    assert bss[0] <= wnr
    assert wnr + size <= bss[0] + bss[1]
    for name in ("lms_select", "lms_last", "in_wiener", "dnf_reset_pending", "dnf"):
        start, length = symbols[name]
        assert start + length <= wnr or wnr + size <= start, name


def test_everything_else_is_stage_b() -> None:
    """Same regions, call sites, stock bytes and padding as dnr-v2b-noborrow."""
    nlms, stage_b = patch_set(), patch_set(STAGE_B)
    extra = {"stock-dnf-code", "lms-call"}
    assert [r for r in nlms.regions if r.name not in extra] == list(stage_b.regions)
    old = entries(STAGE_B)
    new = entries()
    assert set(new) - set(old) == {LMS_CALL, ENTRY}
    assert all(new[a].expected == old[a].expected for a in old)
    padding = [s for s in nlms.sections if s.address != CODE_ADDRESS]
    assert padding == [s for s in stage_b.sections if s.address != CODE_ADDRESS]
    assert (nlms.target, nlms.base) == (stage_b.target, stage_b.base)


def test_evidence_resolves() -> None:
    evidence.check(patch_set().evidence_links(), REPO_ROOT)


# --------------------------------------------------------------------------- the tools
def placed_source() -> str:
    """``lms_entry.s``, ``nlms_ktable.s``, then the kernel, as the patch set links them."""
    entry = (TARGET / "lms_entry.s").read_text(encoding="utf-8")
    table = (TARGET / "nlms_ktable.s").read_text(encoding="utf-8")
    return entry + "\n" + table + "\n" + feat.source()


def placed_symbols() -> dict[str, int]:
    """The link symbols the placed code needs, from the layout."""
    return {
        "lms_select": address_of("lms_select"),
        "lms_stock": STOCK_LMS,
        "nlms_scratch": address_of("wnr"),
    }


def ktable() -> tuple[int, ...]:
    """The K table the patch set places between lms_entry and the kernel."""
    table = entries()[ENTRY].replacement[KTABLE - ENTRY : KERNEL - ENTRY]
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


@needs_tic6x
def test_placed_bytes_are_the_sources() -> None:
    placed = entries()[ENTRY].replacement
    assert asm.assemble("tic6x", placed_source(), ENTRY, placed_symbols()) == placed
    # the kernel part is D11.2's source linked alone at its address, byte for byte
    assert placed[KERNEL - ENTRY :] == feat.assemble(KERNEL, address_of("wnr"))
    assert len(placed) == PLACED


def test_the_k_table_is_the_specification() -> None:
    """K[level] = NLMS_REFINED.scale(level) for levels 0..15 (the kernel's K input)."""
    spec = nlms.NLMS_REFINED
    assert ktable() == tuple(feat.f32_bits(spec.scale(lv)) for lv in range(16))


#: Leak A and step B, 17 little-endian float32 each, index = DNR level [verified, NOTES 8.1].
LEAK_TABLE = 0x1181E8A8
STEP_TABLE = 0x1181E8F0
LEVELS = 17


def test_params_give_the_tables_the_kernel_was_specified_on() -> None:
    """The kernel's specification (``nlms-refined``) is built on the FTDX10 leak and step
    tables. ``dnr-v2a-params`` must write exactly those at all 17 levels; every level it
    leaves alone must already hold them in stock."""
    patched = {e.address: e for e in patch_set(PARAMS).entries}
    spec = nlms.NLMS_REFINED.base
    assert spec is dnr_lms.FTDX10_TABLES_UNSCALED
    for base, stock, wanted in (
        (LEAK_TABLE, dnr_lms.STOCK.leak, spec.leak),
        (STEP_TABLE, dnr_lms.STOCK.step, spec.step),
    ):
        assert len(stock) == len(wanted) == LEVELS
        for level in range(LEVELS):
            word = struct.pack("<f", wanted[level])
            entry = patched.get(base + 4 * level)
            if entry is None:
                assert struct.pack("<f", stock[level]) == word, level
            else:
                assert entry.expected == struct.pack("<f", stock[level]), level
                assert entry.replacement == word, level


SP = 0x11835000  # B15 at the call (any 8-aligned address)
FRAME = range(SP - 20, SP + 4)  # lms_entry's six words, *+B15(4..24) after B15 -= 24
#: lms_entry's frame after the push: offset from the new B15 -> the register saved there.
SAVED = {24: "b3", 20: "a2", 16: "a16", 12: "a17", 8: "b19", 4: "b20"}
CALL_CYCLES = 33  # lms_entry to the kernel on the NLMS path


def _placed_words() -> dict[int, int]:
    placed = entries()[ENTRY].replacement
    return {
        ENTRY + i: int.from_bytes(placed[i : i + 4], "little") for i in range(0, len(placed), 4)
    }


def _lms_entry(
    select: int, level: int, interrupts: str = "plain"
) -> tuple[feat.NlmsMachine, dict[str, Value], int]:
    """Run lms_entry with ``lms_select = select`` and ``level`` latched (and
    ``interrupts``, a ``c674x_emu.interrupt`` case); return the machine, the initial
    registers and the cycles to the target."""
    pool = Pool()
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(a11=LATCHED, b15=SP)
    initial = dict(regs)
    flag = address_of("lms_select")
    placed = entries()[ENTRY].replacement
    image = _placed_words()

    def memory(address: int) -> Value:
        if address == flag:
            return select
        if address == LATCHED:
            return level & 0xFFFF  # prev, the upper half, is 0
        return image.get(address, pool.symbol("mem", address))

    machine = feat.NlmsMachine(
        parse_listing(listing(placed[: KTABLE - ENTRY], ENTRY)),
        pool,
        regs,
        memory=memory,
        writable=lambda a: a == address_of("wnr") or a in FRAME,
    )
    cycles = interrupt(machine, interrupts).call(ENTRY, STOCK_LMS if select == 0 else KERNEL)
    return machine, initial, cycles


@needs_tic6x
@pytest.mark.parametrize("interrupts", ["plain", "first"])
def test_lms_entry_reaches_the_stock_lms_with_every_register_kept(interrupts: str) -> None:
    machine, initial, cycles = _lms_entry(0, 9, interrupts)
    assert cycles == 13
    changed = {n for n in REGISTERS if machine.regs[n] is not initial[n]}
    assert changed == {"a0"}  # every target writes A0 before reading it (lms_entry.s)
    assert machine.stores == {}


ARGUMENTS = ("a4", "b4", "a6", "b6", "a8", "b8", "a10", "b10", "a11", "a12", "b14")


@needs_tic6x
@pytest.mark.parametrize("interrupts", ["plain", "first"])
@pytest.mark.parametrize("level", [*range(16), 16, 999, 0x7FFF, 0xFFFF])
def test_lms_entry_sets_k_for_the_latched_level(level: int, interrupts: str) -> None:
    """The kernel's K input (nlms_scratch+0) is K[min(level, 15)], as process_block clamps;
    the kernel is entered with every argument kept, B3 pointing back into lms_entry, and
    B3, A2, A16, A17, B19 and B20 saved in a 24-byte frame. The same with an interrupt at
    every packet boundary (NOTES 9.8)."""
    machine, initial, cycles = _lms_entry(1, level, interrupts)
    assert cycles == CALL_CYCLES
    frame = {SP - 24 + offset: initial[name] for offset, name in SAVED.items()}
    assert machine.stores == {address_of("wnr"): ktable()[min(level, 15)], **frame}
    assert all(machine.regs[n] is initial[n] for n in ARGUMENTS)
    assert machine.regs["b15"] == SP - 24
    assert ENTRY < concrete(machine.regs["b3"]) < KTABLE  # the restore, in lms_entry
    changed = {n for n in REGISTERS if machine.regs[n] is not initial[n]}
    assert changed <= {"a0", "a1", "a2", "a3", "b0", "b3", "b15"}


def _nlms_call(
    taps: int, samples: int, level: int, interrupts: str
) -> tuple[feat.NlmsPool, Value, dict[int, Value], dict[str, Value], dict[str, Value]]:
    """dnr_process's call on the NLMS path, lms_entry through the kernel and back: the
    pool, the result (A4), the outputs written, and the registers before and after."""
    pool = feat.NlmsPool()
    block = feat.symbolic(pool, taps, samples)
    scratch = address_of("wnr")
    memory: dict[int, Value] = dict(_placed_words())
    for base, values in ((feat.X, block.x), (feat.W, block.w), (feat.D, block.d)):
        for index, value in enumerate(values):
            memory[base + 4 * index] = value
    memory[feat.MU], memory[feat.LEAK] = block.mu, block.leak
    memory[scratch + 4] = block.ps
    memory[address_of("lms_select")] = 1
    memory[LATCHED] = level & 0xFFFF
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(
        a4=feat.X, b4=feat.W, a6=feat.D, b6=feat.E_OUT, a8=feat.Y_OUT, b8=block.beta,
        a10=block.e_prev, a11=LATCHED, b10=taps, a12=samples, b14=feat.DP, b15=SP,
        b3=feat.RETURN,
    )  # fmt: skip
    initial = dict(regs)
    outputs = (
        {feat.W + 4 * i for i in range(taps)}
        | {scratch + 4}
        | {base + 4 * n for base in (feat.Y_OUT, feat.E_OUT) for n in range(samples)}
    )
    placed = entries()[ENTRY].replacement
    text = listing(placed[: KTABLE - ENTRY], ENTRY) + listing(placed[KERNEL - ENTRY :], KERNEL)
    machine = feat.NlmsMachine(
        parse_listing(text), pool, regs,
        memory=lambda address: memory.get(address, pool.symbol("undef", address)),
        writable=lambda a: (
            a in outputs or a in FRAME or scratch <= a < scratch + feat.SCRATCH_BYTES
        ),
    )  # fmt: skip
    interrupt(machine, interrupts).call(ENTRY, feat.RETURN)
    written = {a: v for a, v in machine.stores.items() if a in outputs}
    return pool, machine.regs["a4"], written, initial, machine.regs


@needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize(("taps", "samples", "level"), [(128, 48, 4), (4, 1, 15), (4, 0, 1)])
def test_the_nlms_call_hands_back_what_dnr_process_keeps(
    monkeypatch: pytest.MonkeyPatch, taps: int, samples: int, level: int, interrupts: str
) -> None:
    """The whole NLMS call equals the specification with K = K[level] and returns with
    every register dnr_process keeps across it (A2, A16, A17, B19 and B20,
    ``test_perf_lms.CALLER_LIVE``), the callee-saved ones, B3 and B15 as they were. Before
    the fix the kernel wrote all five, and dnr_process then shifted its delay line, stored
    e_prev, reset the weights and read y through stale pointers (the DF DNR audio faults)."""
    monkeypatch.setattr(feat, "PS_ADDR", address_of("wnr") + 4)  # where reference() writes ps
    pool, result, written, before, after = _nlms_call(taps, samples, level, interrupts)
    block = dataclasses.replace(feat.symbolic(pool, taps, samples), k=ktable()[min(level, 15)])
    want, want_written = feat.reference(pool, taps, samples, block)
    assert result is want
    assert written.keys() == want_written.keys()
    assert all(written[a] is want_written[a] for a in want_written)
    kept = (*CALLER_LIVE, *CALLEE_SAVED, "b3")
    assert [n for n in kept if after[n] != before[n]] == []  # names only: the values are huge


@needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize(("taps", "samples"), [(128, 48), (4, 1), (4, 0)])
def test_the_placed_kernel_equals_the_specification(
    monkeypatch: pytest.MonkeyPatch, taps: int, samples: int, interrupts: str
) -> None:
    """The kernel as dsp-final places it, plain and under every interrupt case (NOTES 9.8)."""
    monkeypatch.setattr(feat, "CODE", KERNEL)
    monkeypatch.setattr(feat, "SCRATCH", address_of("wnr"))
    monkeypatch.setattr(feat, "K_ADDR", address_of("wnr"))
    monkeypatch.setattr(feat, "PS_ADDR", address_of("wnr") + 4)
    kernel = entries()[ENTRY].replacement[KERNEL - ENTRY :]
    pool = feat.NlmsPool()
    block = feat.symbolic(pool, taps, samples)
    outcome = feat.run(listing(kernel, KERNEL), pool, taps, samples, block, interrupts=interrupts)
    result, written = feat.reference(pool, taps, samples, feat.symbolic(pool, taps, samples))
    assert outcome.result is result
    assert outcome.memory.keys() == written.keys()
    assert all(outcome.memory[a] is written[a] for a in written)
    assert outcome.callee_saved == {}


# --------------------------------------------------------------------------- dnr_v2b runs
BLOCK = 48
BUF, STACK, RETURN = 0x11A30000, 0x11A3FFF0, 0x0BADF00C
DP = 0x11835E08  # B14
MU, LEAK = DP + 404, DP + 400
BETA = 0x3A83126F  # 0.001f, the double's beta
WEIGHTS, E_PREV = 0x1182F7D8, 0x1182F5BC
ID_LEVEL, ID_CLASS, ID_ALGO, ID_RESPONSE = 0x45, 0x7A, 0x7B, 0x7C
AUTO, WIENER, LMS, NLMS = 0, 1, 2, 3
VOICE, CW, DATA = 1, 2, 3


class ChainMachine(feat.NlmsMachine):
    """D11.2's machine for the whole chain: our C, the double, lms() and the kernel."""

    def issue(self, insn: Insn) -> None:
        """Shifts and ADDK as the shared interpreter has them (GCC shifts by a register)."""
        if insn.op in {"shru", "shl", "addk"}:
            Machine.issue(self, insn)
            return
        super().issue(insn)


@functools.cache
def _code(nlms: bool) -> tuple[dict[int, Packet], dict[int, int], frozenset[int]]:  # noqa: FBT001
    """Packets and loaded words of the chain: our C, the double, lms() and, for NLMS, the
    placed code. lms() is D10.1's rewrite, proven equal to stock (test_perf_lms.py)."""
    path = SET if nlms else STAGE_B
    image = code_section(path)
    (lms,) = patch_set(PERF_LMS / "perf-lms.toml").entries
    double = asm.assemble(
        "tic6x",
        DOUBLE.read_text(encoding="utf-8"),
        DNR_PROCESS & ~0x1F,
        {"lms_call": ENTRY if nlms else STOCK_LMS, "BETA": BETA},
    )
    pieces = [(CODE_ADDRESS, image), (STOCK_LMS, lms.replacement), (DNR_PROCESS & ~0x1F, double)]
    placed = entries()[ENTRY].replacement
    if nlms:  # the code around the K table, which is data
        pieces += [(ENTRY, placed[: KTABLE - ENTRY]), (KERNEL, placed[KERNEL - ENTRY :])]
    text = []
    words: dict[int, int] = {}
    code_words: set[int] = set()
    for address, data in pieces:
        code = data[: _text_size(path)] if address == CODE_ADDRESS else data
        text.append(listing(code, address))
        code_words.update(range(address, address + len(code), 4))
        for i in range(0, len(data), 4):
            words[address + i] = int.from_bytes(data[i : i + 4], "little")
    if nlms:
        for i, k in enumerate(ktable()):
            words[KTABLE + 4 * i] = k
    return parse_listing("\n".join(text)), words, frozenset(code_words)


def _text_size(path: Path) -> int:
    """Bytes of ``.text`` at the start of an image's code section."""
    name = "dnr_v2b_nlms" if path == SET else "dnr_v2b_noborrow"
    layout_file = REPO_ROOT / "dsp" / "target" / name / f"{name}.layout"
    for line in layout_file.read_text(encoding="utf-8").splitlines():
        if line.startswith(".text "):
            return int(line.split()[2], 16)
    raise AssertionError(layout_file)  # pragma: no cover - the build always writes .text


def concrete(value: Value) -> int:
    """A value of a concrete run (every one is an integer)."""
    assert isinstance(value, int)
    return value


def bits(value: float) -> int:
    """A float's single-precision bits."""
    return int.from_bytes(struct.pack("<f", value), "little")


def bits_float(word: int) -> float:
    """The float32 whose bits are ``word``."""
    return float(struct.unpack("<f", word.to_bytes(4, "little"))[0])


def signal(blocks: int, seed: int = 7) -> list[list[int]]:
    """A tone in noise, as blocks of float bits: deterministic test data."""
    rng = random.Random(seed)  # noqa: S311 - test data
    samples = [
        bits(0.3 * math.sin(2 * math.pi * 700 * t / 12000) + 0.05 * rng.uniform(-1, 1))
        for t in range(blocks * BLOCK)
    ]
    return [samples[i : i + BLOCK] for i in range(0, len(samples), BLOCK)]


class Chain:
    """dnr_v2b and everything it calls, with memory that persists across blocks."""

    def __init__(self, *, nlms: bool) -> None:
        self.packets, self.image, self.code = _code(nlms=nlms)
        self.written: dict[int, int] = {MU: bits(4.0), LEAK: bits(0.999)}
        self.set_params(level=8, mode_class=CW, algo=LMS)
        self.set_param(ID_RESPONSE, 1)  # 256-point frames: the cheaper Wiener mode
        self.cycles = 0

    def word(self, address: int) -> int:
        """Written, else loaded, else zero."""
        return self.written.get(address, self.image.get(address, 0))

    def set_param(self, ident: int, value: int) -> None:
        """MAIN's write of ``value`` to ID ``ident`` (0x1183200C + 2 id)."""
        address = 0x1183200C + 2 * ident
        shift = 8 * (address & 3)
        word = self.word(address & ~3) & ~(0xFFFF << shift)
        self.written[address & ~3] = word | (value & 0xFFFF) << shift

    def set_params(self, *, level: int, mode_class: int, algo: int) -> None:
        """The three IDs the path depends on."""
        self.set_param(ID_LEVEL, level)
        self.set_param(ID_CLASS, mode_class)
        self.set_param(ID_ALGO, algo)

    def block(self, samples: list[int]) -> list[int]:
        """One dnr_v2b call on ``samples``; return the block it leaves."""
        for i, sample in enumerate(samples):
            self.written[BUF + 4 * i] = sample
        regs: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
        regs.update(a4=BUF, b15=STACK, b3=RETURN, b14=DP)
        code = self.code
        machine = ChainMachine(
            self.packets,
            feat.NlmsPool(concrete=True),
            regs,
            self.word,
            lambda a: a not in code,  # code is read-only; data, constants and RAM are not
        )
        bins = address_of("wnr_bins")  # WS10 DF: its three known-open write hazards
        machine.tolerated = frozenset(bins + offset for offset in OPEN_BINS_HAZARDS)
        self.cycles = machine.call(CODE_ADDRESS, RETURN, limit=20_000_000)
        self.written.update({a: concrete(v) for a, v in machine.stores.items()})
        return [self.written[BUF + 4 * i] for i in range(BLOCK)]

    def run(self, blocks: list[list[int]]) -> list[list[int]]:
        """Several blocks."""
        return [self.block(b) for b in blocks]

    def words(self, start: int, count: int) -> list[int]:
        """``count`` words of memory from ``start``."""
        return [self.word(start + 4 * i) for i in range(count)]

    def fill(self, start: int, count: int, seed: int) -> None:
        """Junk over ``count`` words."""
        rng = random.Random(seed)  # noqa: S311 - test data
        for i in range(count):
            self.written[start + 4 * i] = rng.getrandbits(32) & 0x7F7FFFFF


def lms_state(chain: Chain) -> list[int]:
    """The weights, the previous error and the xl line: the stock DNR state lms() uses."""
    return chain.words(WEIGHTS, 128) + chain.words(E_PREV, 1) + chain.words(0x1182FDD8, 176)


@needs_tic6x
def test_wiener_after_nlms_starts_clean() -> None:
    """Blocks of NLMS scribble over wnr; the next Wiener blocks equal a fresh start."""
    data = signal(14)
    chain = Chain(nlms=True)
    chain.set_params(level=8, mode_class=VOICE, algo=WIENER)
    chain.run(data[:4])
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.run(data[4:7])
    scratch = chain.words(address_of("wnr"), SCRATCH_BYTES // 4)
    chain.set_params(level=8, mode_class=VOICE, algo=WIENER)
    after = chain.run(data[7:])
    fresh = Chain(nlms=True)
    fresh.set_params(level=8, mode_class=VOICE, algo=WIENER)
    assert after == fresh.run(data[7:])
    assert scratch != Chain(nlms=True).words(address_of("wnr"), SCRATCH_BYTES // 4)


@needs_tic6x
def test_nlms_ignores_what_wiener_left_in_its_scratch() -> None:
    """NLMS after Wiener, or after junk in wnr, equals NLMS straight on."""
    data = signal(10)
    straight = Chain(nlms=True)
    straight.set_params(level=8, mode_class=CW, algo=NLMS)
    want = straight.run(data[:3]) + straight.run(data[7:])

    switched = Chain(nlms=True)
    switched.set_params(level=8, mode_class=CW, algo=NLMS)
    got = switched.run(data[:3])
    switched.set_params(level=8, mode_class=VOICE, algo=WIENER)
    switched.run(data[3:7])
    switched.fill(address_of("wnr"), SCRATCH_BYTES // 4, seed=3)
    switched.set_params(level=8, mode_class=CW, algo=NLMS)
    got += switched.run(data[7:])
    assert got == want
    assert lms_state(switched) == lms_state(straight)


@needs_tic6x
def test_changing_kernel_clears_the_weights() -> None:
    """After NLMS, stage A starts from zero weights and error (and the other way round)."""
    data = signal(8)
    chain = Chain(nlms=True)
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.run(data[:3])
    assert any(chain.words(WEIGHTS, 128))
    cleared = Chain(nlms=True)
    cleared.written = dict(chain.written)
    for address in [*range(WEIGHTS, WEIGHTS + 512, 4), E_PREV]:
        cleared.written[address] = 0
    cleared.written[address_of("lms_last")] = 0
    kept = Chain(nlms=True)
    kept.written = dict(chain.written)
    kept.written[address_of("lms_last")] = 0  # the same state, but no reset
    for each in (chain, cleared, kept):
        each.set_params(level=8, mode_class=CW, algo=LMS)
    got = chain.run(data[3:6])
    assert got == cleared.run(data[3:6])
    assert got != kept.run(data[3:6])
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.block(data[6])
    assert chain.words(E_PREV, 1) != [0]


def power(chain: Chain) -> int:
    """``nlms_power``, the kernel's ps, as bits."""
    return chain.word(address_of("nlms_power"))


@needs_tic6x
def test_ps_survives_wiener_blocks_that_overwrite_the_scratch() -> None:
    """The kernel's ps lives at nlms_scratch+4, inside wnr. Wiener blocks between NLMS
    blocks overwrite it there, but dnr_v2b restores it from nlms_power, so NLMS resumes
    exactly as if the Wiener blocks had not happened. (Wiener does not touch the stock DNR
    state, nor the line, which only dnr_process moves.)"""
    data = signal(12)
    chain = Chain(nlms=True)
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.run(data[:3])
    kept = power(chain)
    assert kept != 0
    straight = Chain(nlms=True)
    straight.written = dict(chain.written)
    chain.set_params(level=8, mode_class=VOICE, algo=AUTO)  # Wiener
    chain.run(data[3:11])
    assert chain.word(address_of("wnr") + 4) != kept  # Wiener overwrote the scratch's ps
    assert power(chain) == kept
    chain.set_params(level=8, mode_class=CW, algo=AUTO)  # NLMS again
    after = chain.block(data[11])
    straight.set_params(level=8, mode_class=CW, algo=AUTO)
    assert after == straight.block(data[11])
    assert power(chain) == power(straight)
    assert lms_state(chain) == lms_state(straight)


@needs_tic6x
def test_nlms_power_is_zeroed_where_the_model_resets_it() -> None:
    """ps is carried across NLMS blocks and zeroed, as by ``NlmsDnr._full_reset``, after
    stock's OFF->ON reset and whenever the weights are cleared for a kernel change."""
    data = signal(9)
    junk = bits(1.0e30)
    chain = Chain(nlms=True)
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.block(data[0])  # prev starts at 0: this block is OFF->ON, as on the radio
    assert power(chain) == 0
    chain.run(data[1:3])
    assert power(chain) != 0  # carried, no reset
    chain.set_params(level=0, mode_class=CW, algo=NLMS)  # DNR off: stage A, a bypass
    chain.block(data[3])
    assert power(chain) == 0  # a kernel change: cleared with the weights
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.written[address_of("nlms_power")] = junk  # whatever: the OFF->ON block zeroes it
    chain.block(data[4])
    assert power(chain) == 0
    chain.block(data[5])
    assert power(chain) != 0
    chain.set_params(level=8, mode_class=CW, algo=LMS)  # a kernel change, no OFF->ON
    chain.block(data[6])
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.written[address_of("nlms_power")] = junk  # cleared with the weights before the call
    chain.block(data[7])
    assert 0 < bits_float(power(chain)) < 1.0


@needs_tic6x
# 48 emulated chain blocks: about 60 s on an idle PC once the write-port check (SPRUFE8B
# 3.8.12) runs on every instruction, so the default 60 s limit failed it under load.
@pytest.mark.timeout(240)
def test_explicit_wiener_and_lms_equal_stage_b() -> None:
    """With ID 0x7B at WIENER or LMS, any switching, level or class: stage B bit for bit."""
    rng = random.Random(11)  # noqa: S311 - test data
    data = signal(24, seed=5)
    nlms, stage_b = Chain(nlms=True), Chain(nlms=False)
    for samples in data:
        algo = rng.choice((WIENER, LMS, LMS))
        params = {"level": rng.choice((0, 3, 8, 15)), "mode_class": rng.choice((0, 1, 2, 3))}
        nlms.set_params(algo=algo, **params)
        stage_b.set_params(algo=algo, **params)
        assert nlms.block(samples) == stage_b.block(samples)
        assert lms_state(nlms) == lms_state(stage_b)


@needs_tic6x
@pytest.mark.parametrize(
    ("mode_class", "algo"), [(VOICE, WIENER), (CW, NLMS), (DATA, NLMS), (0, LMS)]
)
def test_auto_routes_by_mode_class(mode_class: int, algo: int) -> None:
    """AUTO: Wiener for voice, NLMS for CW and data, stage A until the class arrives."""
    data = signal(5)
    auto, explicit = Chain(nlms=True), Chain(nlms=True)
    auto.set_params(level=8, mode_class=mode_class, algo=AUTO)
    explicit.set_params(level=8, mode_class=mode_class, algo=algo)
    assert auto.run(data) == explicit.run(data)
    assert lms_state(auto) == lms_state(explicit)


@needs_tic6x
def test_nlms_with_dnr_off_runs_stage_a() -> None:
    """Level 0 with NLMS chosen: stage A's bypass, as stage B with LMS."""
    data = signal(4)
    nlms, stage_b = Chain(nlms=True), Chain(nlms=False)
    nlms.set_params(level=0, mode_class=CW, algo=NLMS)
    stage_b.set_params(level=0, mode_class=CW, algo=LMS)
    assert nlms.run(data) == stage_b.run(data) == data
    assert lms_state(nlms) == lms_state(stage_b)


@needs_tic6x
def test_an_nlms_block_costs_less_than_a_wiener_frame() -> None:
    """NLMS replaces lms() in non-Wiener blocks only, so the worst block is still Wiener's.

    With the double for dnr_process (not stock's cost): an NLMS block is 16,150 cycles and
    a stage-A block, with D10.1's lms(), 30,827."""
    data = signal(1)
    chain = Chain(nlms=True)
    chain.set_params(level=8, mode_class=CW, algo=NLMS)
    chain.block(data[0])
    nlms = chain.cycles
    chain.set_params(level=8, mode_class=CW, algo=LMS)
    chain.block(data[0])
    assert (nlms, chain.cycles) == (16_150, 30_827)
    assert nlms < 103_646  # D10.9's 256-point Wiener frame block (test_wnr_cycles.py)


# --------------------------------------------------------------------------- firmware
def loaded(firmware: DspFirmware) -> dict[int, int]:
    """Every loaded address and its byte."""
    return {
        section.load_address + offset: byte
        for section in firmware.sections
        for offset, byte in enumerate(section.data)
    }


@pytest.mark.firmware
def test_builds_to_the_pinned_images(firmware_file: Loader) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    nlms = patch_set()
    result = apply_patch_sets(stock_raw, [nlms])
    assert (known_files.sha256(result.image), len(result.image)) == IMAGE
    declared = {e.address + i for e in nlms.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in nlms.sections for i in range(len(s.data))}
    stock = loaded(DspFirmware.from_bytes(stock_raw))
    built = loaded(DspFirmware.from_bytes(result.image))
    assert {a for a in stock.keys() | built.keys() if stock.get(a) != built.get(a)} <= declared
    both = apply_patch_sets(stock_raw, [nlms, patch_set(PARAMS)])
    assert (known_files.sha256(both.image), len(both.image)) == WITH_PARAMS
    for name, pin in WITH_PERF.items():
        image = apply_patch_sets(stock_raw, [nlms, patch_set(PERF_LMS / name)]).image
        assert (known_files.sha256(image), len(image)) == pin
