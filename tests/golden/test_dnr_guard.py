"""Golden tests for the DNR output guard (``patches/dnr-guard``), part of ``dsp-final``.

The guard sits at the audio chain's contour call (0x1180929C), right after the DNR call. It
zeroes any NaN, infinity or ``|x| >= 4.0`` in the block. If it zeroed anything, it resets
dnr_v2b's Wiener, LMS/NLMS and DNF state and counts the event. Then it branches to contour
with every register as at the call.

- **CI, without tools or firmware:** the set is in ``dsp-final`` after the four DF sets,
  and that product pins the image proved here; the call site decodes from contour to the
  guard with the parallel bit kept; the code lies in the stock DNF's code after
  dnr-v2b-nlms's placement, which that set makes dead; the state addresses are
  dnr_v2b_nlms's; and the asm record is ``dnr_guard.s`` verbatim, linked with those
  addresses.
- **With tic6x binutils:** the bytes re-assemble from the source. In the C674x interpreter
  (with and without an interrupt at every packet boundary):

  - NaN, infinities and huge values are zeroed, and the reset and the count are exactly as
    specified;
  - a realistic run of Wiener output (``ft991a_lab.wiener``) and every edge value below 4.0
    pass bit for bit with no state write;
  - every register reaches contour as it was at the call.
- **With firmware:** with the DF sets the build gives the pinned ``dsp-final`` image, which
  differs from the DF sets alone only in the guard's bytes.
"""

import struct
import tomllib
from pathlib import Path

import numpy as np
import pytest
import test_dnr_v2b_nlms as nlms_set

from c674x_emu import INTERRUPT_CASES, REGISTERS, Machine, Pool, Value, interrupt, parse_listing
from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import Entry, PatchSet
from ft991a_lab import signals, wiener

REPO_ROOT = nlms_set.REPO_ROOT
SET = REPO_ROOT / "patches" / "dnr-guard" / "dnr-guard.toml"
SOURCE = REPO_ROOT / "dsp" / "target" / "dnr_guard" / "dnr_guard.s"
DF_SETS = (
    REPO_ROOT / "patches" / "dnr-v2b" / "dnr-v2b-nlms.toml",
    REPO_ROOT / "patches" / "dnr-v2a" / "dnr-v2a-params.toml",
    REPO_ROOT / "patches" / "perf-idle" / "perf-idle.toml",
    REPO_ROOT / "patches" / "perf-lms" / "perf-lms.toml",
)

CALL_SITE = 0x1180929C  # callp contour || addaw (A4 = &buf), right after the DNR call
CONTOUR = 0x11811E8C
GUARD = 0x11807220
GUARD_BYTES = 0x100
GUARD_COUNT = 0x11837CF8
GUARD_MAGIC = 0x11837CFC
MAGIC = 0x47554152
BLOCK = 48
LIMIT_BITS = 0x40800000  # 4.0f

#: The four DF sets without the guard (no product since WS10 kept the guard).
DF_IMAGE = "a38280d7aa317f489e09f189257f081805c3eb9ff993588af09d8c638ec44f19"
#: dsp-final: stock V01.12 + the four DF sets + dnr-guard.
GUARD_IMAGE = ("acdbe8d9e94fd1cd94139ebc8bc267c3bbab1fbd2c8bf936e6580988df5a5319", 135_876)


def patch_set(path: Path = SET) -> PatchSet:
    """A committed patch set."""
    return PatchSet.from_bytes(path.read_bytes(), source=path.name)


def entries() -> dict[int, Entry]:
    """The guard set's entries by address."""
    return {e.address: e for e in patch_set().entries}


def state_symbols() -> dict[str, int]:
    """The link symbols of the guard: dnr_v2b_nlms's state, contour, and the guard's words."""
    return {
        "contour": CONTOUR,
        "dnf_reset_pending": nlms_set.address_of("dnf_reset_pending"),
        "guard_count": GUARD_COUNT,
        "guard_magic": GUARD_MAGIC,
        "in_wiener": nlms_set.address_of("in_wiener"),
        "lms_last": nlms_set.address_of("lms_last"),
    }


# --------------------------------------------------------------------------- the set
def test_the_set_is_in_dsp_final_with_the_df_sets() -> None:
    """Kept after the DF bench (WS10): dsp-final is the DF sets plus the guard, and its pin
    is the image this file proves."""
    guard = patch_set()
    assert guard.name == "dnr-guard"
    products = tomllib.loads((REPO_ROOT / "release" / "products.toml").read_text("utf-8"))
    (final,) = [p for p in products["product"] if p["name"] == "dsp-final"]
    sets = [REPO_ROOT / s for s in final["patch_sets"]]
    assert sets == [*DF_SETS, SET]
    assert final["output_sha256"] == GUARD_IMAGE[0]


def test_the_call_site_goes_from_contour_to_the_guard() -> None:
    site = entries()[CALL_SITE]
    assert site.expected is not None
    assert nlms_set.callp_target(CALL_SITE, site.expected) == CONTOUR
    assert nlms_set.callp_target(CALL_SITE, site.replacement) == GUARD
    assert site.replacement[0] & 1 == site.expected[0] & 1 == 1  # the addaw stays parallel
    # nothing between the DNR's return and this call: the DNR call is the word before it,
    # in the same fetch packet, and the guard set leaves it to dnr-v2b
    dnr_call = nlms_set.entries()[CALL_SITE - 8]
    assert dnr_call.expected is not None
    assert nlms_set.callp_target(CALL_SITE - 8, dnr_call.expected) == nlms_set.DNR_PROCESS
    assert CALL_SITE - 8 not in entries()


def test_the_code_is_dead_stock_dnf_code_after_the_nlms_placement() -> None:
    code = entries()[GUARD]
    assert code.expected is None  # 256 stock bytes, pinned by SHA-256
    assert len(code.replacement) == GUARD_BYTES
    assert nlms_set.ENTRY + nlms_set.PLACED == GUARD
    assert nlms_set.FAMILY[1] >= GUARD + GUARD_BYTES
    found = nlms_set.entries()
    for site in nlms_set.FAMILY_CALLS:  # dnr-v2b-nlms takes all three calls out of the family
        target = nlms_set.callp_target(site, found[site].replacement)
        assert not nlms_set.FAMILY[0] <= target < nlms_set.FAMILY[1]


def test_the_state_is_dnr_v2b_nlms_and_the_counter_is_free() -> None:
    sections, _ = nlms_set.layout()
    bss_start, bss_size, _ = sections[".bss"]
    (reserve,) = patch_set().reserves
    assert (reserve.address, reserve.end) == (GUARD_COUNT, GUARD_MAGIC + 4)
    assert bss_start + bss_size <= GUARD_COUNT
    assert GUARD_MAGIC + 4 <= 0x11838000  # region B ends at 0x11837FFF
    for path in DF_SETS:
        for other in patch_set(path).reserves:
            assert other.end <= reserve.address or reserve.end <= other.address


def test_the_placed_code_is_the_committed_source() -> None:
    (record,) = entries()[GUARD].assemblies
    assert record.source == SOURCE.read_text(encoding="utf-8")
    assert dict(record.symbols) == state_symbols()
    assert record.address == GUARD


def test_evidence_resolves() -> None:
    evidence.check(patch_set().evidence_links(), REPO_ROOT)


def test_the_readme_records_the_image() -> None:
    readme = (SET.parent / "README.md").read_text(encoding="utf-8")
    assert GUARD_IMAGE[0] in readme
    assert "dsp-final" in readme  # kept for release since the WS10 DF fix
    assert tomllib.loads(SET.read_text(encoding="utf-8"))["target"] == "dsp"


@nlms_set.needs_tic6x
def test_the_bytes_are_the_source() -> None:
    placed = entries()[GUARD].replacement
    asm = nlms_set.asm
    assert asm.assemble("tic6x", SOURCE.read_text(encoding="utf-8"), GUARD, state_symbols()) == (
        placed
    )


# --------------------------------------------------------------------------- the interpreter
SP = 0x11835000  # B15 at the call (8-aligned)
BUF = 0x11A30000
FRAME = range(SP - 36, SP)  # nine words at *+B15(4..36) after B15 -= 40
STATE = ("in_wiener", "lms_last", "dnf_reset_pending")


def _bits(value: float) -> int:
    return int(struct.unpack("<I", struct.pack("<f", value))[0])


def _run(
    block: list[int], interrupts: str, magic: int = 0x12345678, count: int = 0xDEADBEEF
) -> tuple[Machine, dict[str, Value]]:
    """Run the guard on ``block`` (48 words of float bits) until it reaches contour."""
    pool = Pool()
    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    regs.update(a4=BUF, b15=SP)
    initial = dict(regs)
    symbols = state_symbols()
    memory: dict[int, Value] = {BUF + 4 * n: word for n, word in enumerate(block)}
    memory.update({GUARD_MAGIC: magic, GUARD_COUNT: count})
    memory.update({symbols[name]: pool.symbol(name) for name in STATE})
    writable = set(memory) | set(FRAME)
    machine = Machine(
        parse_listing(nlms_set.listing(entries()[GUARD].replacement, GUARD)),
        pool,
        regs,
        memory=lambda address: memory.get(address, pool.symbol("undef", address)),
        writable=lambda address: address in writable,
    )
    interrupt(machine, interrupts).call(GUARD, CONTOUR)
    return machine, initial


def _out(machine: Machine, block: list[int]) -> list[Value]:
    return [machine.stores.get(BUF + 4 * n, block[n]) for n in range(BLOCK)]


def _registers_as_at_the_call(machine: Machine, initial: dict[str, Value]) -> bool:
    return all(machine.regs[n] is initial[n] or machine.regs[n] == initial[n] for n in REGISTERS)


BAD = {
    "nan": 0x7FC00000,
    "-nan": 0xFFC00000,
    "snan": 0x7F800001,
    "inf": 0x7F800000,
    "-inf": 0xFF800000,
    "1e30": _bits(1e30),
    "-1e30": _bits(-1e30),
    "4.0": _bits(4.0),
    "-4.0": _bits(-4.0),
    "max": 0x7F7FFFFF,
}


@nlms_set.needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
@pytest.mark.parametrize("bad", sorted(BAD))
def test_bad_samples_are_zeroed_and_the_state_reset(bad: str, interrupts: str) -> None:
    rng = np.random.default_rng(7)
    block = [_bits(float(v)) for v in rng.normal(0, 0.05, BLOCK).astype(np.float32)]
    positions = (0, 17, 47)
    for n in positions:
        block[n] = BAD[bad]
    machine, initial = _run(block, interrupts)
    expected = [0 if n in positions else block[n] for n in range(BLOCK)]
    assert _out(machine, block) == expected
    symbols = state_symbols()
    state = {a: v for a, v in machine.stores.items() if not BUF <= a < BUF + 4 * BLOCK}
    state = {a: v for a, v in state.items() if a not in FRAME}
    assert state == {
        symbols["in_wiener"]: 0,
        symbols["lms_last"]: 2,
        symbols["dnf_reset_pending"]: 1,
        GUARD_MAGIC: MAGIC,  # first event since power-on: the count starts valid at 1
        GUARD_COUNT: 1,
    }
    assert _registers_as_at_the_call(machine, initial)


@nlms_set.needs_tic6x
@pytest.mark.parametrize("interrupts", ["plain", "first"])
def test_a_valid_count_is_incremented(interrupts: str) -> None:
    block = [0] * BLOCK
    block[5] = BAD["nan"]
    machine, initial = _run(block, interrupts, magic=MAGIC, count=41)
    assert machine.stores[GUARD_COUNT] == 42
    assert GUARD_MAGIC not in machine.stores
    assert _out(machine, block) == [0] * BLOCK
    assert _registers_as_at_the_call(machine, initial)


EDGES = [
    0,
    0x80000000,  # -0.0
    0x00000001,  # the smallest denormal
    0x807FFFFF,  # the largest negative denormal
    0x00800000,  # the smallest normal
    _bits(3.9999998),  # the largest float below 4.0
    _bits(-3.9999998),
    _bits(1.0),
    _bits(-0.9),
    _bits(1e-30),
]


def _transparent(block: list[int], interrupts: str) -> None:
    machine, initial = _run(block, interrupts)
    assert _out(machine, block) == block  # bit for bit
    assert {a for a in machine.stores if not BUF <= a < BUF + 4 * BLOCK} <= set(FRAME)
    assert _registers_as_at_the_call(machine, initial)


@nlms_set.needs_tic6x
@pytest.mark.parametrize("interrupts", INTERRUPT_CASES)
def test_edge_values_below_four_pass_bit_for_bit(interrupts: str) -> None:
    block = (EDGES * 5)[:BLOCK]
    _transparent(block, interrupts)


@nlms_set.needs_tic6x
def test_a_realistic_wiener_run_passes_bit_for_bit() -> None:
    """One second (250 blocks) of the Wiener model's output on noise plus a tone at the
    chain's levels, at DNR level 1 and at 15: the guard changes no bit and writes no state,
    so the image's audio equals DF's."""
    duration = 1.0
    noise = signals.white_noise(duration, seed=3, fs=12_000) * 0.02
    tone = signals.tone(duration, 700.0, amplitude=0.05, fs=12_000)
    for level in (1, 15):
        out = wiener.WienerNr().process((noise + tone).astype(np.float32), level)
        blocks = out[: len(out) // BLOCK * BLOCK].reshape(-1, BLOCK)
        assert len(blocks) == 250
        for index, values in enumerate(blocks):
            block = [_bits(float(v)) for v in values]
            _transparent(block, "first" if index % 50 == 0 else "plain")


# --------------------------------------------------------------------------- firmware
@pytest.mark.firmware
def test_builds_with_the_df_sets_to_the_pinned_final_image(
    firmware_file: nlms_set.Loader,
) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    df_sets = [patch_set(path) for path in DF_SETS]
    df = apply_patch_sets(stock_raw, df_sets)
    assert known_files.sha256(df.image) == DF_IMAGE
    built = apply_patch_sets(stock_raw, [*df_sets, patch_set()])
    assert (known_files.sha256(built.image), len(built.image)) == GUARD_IMAGE
    before = nlms_set.loaded(DspFirmware.from_bytes(df.image))
    after = nlms_set.loaded(DspFirmware.from_bytes(built.image))
    changed = {a for a in before.keys() | after.keys() if before.get(a) != after.get(a)}
    declared = {e.address + i for e in patch_set().entries for i in range(len(e.replacement))}
    assert changed <= declared
    assert {a for a in changed if a < GUARD or a >= GUARD + GUARD_BYTES} <= set(
        range(CALL_SITE, CALL_SITE + 4)
    )
