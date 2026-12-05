"""Golden tests for WS10 D10.2 (``patches/perf-idle/``): IDLE while the DSP waits.

The receive task 0x11804A84 returns at once when the block flag is 0, so the main loop
spins. ``perf-idle.toml`` sends that early exit through two dead alignment pads, which IDLE
when no UART byte is waiting, interrupts are on and INT5 is enabled. Then they take the
stock restore tail. The C674x interpreter (``tests/c674x_emu.py``) runs the patched code
for every combination of those inputs. With firmware, the tests also run the patched entry
packet, show that the pads are dead in stock, and pin the builds.
"""

import functools
import importlib.util
import re
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from c674x_emu import (
    CALLEE_SAVED,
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
from ft991a.patchset import PatchSet

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "perf-idle" / "perf-idle.toml"
OTHER = REPO_ROOT / "patches"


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

ENTRY_PACKET, AFTER_SAVE, BRANCH, BUSY_PATH = 0x11804A80, 0x11804A88, 0x11804A98, 0x11804AA0
PAD1, PAD2 = 0x11804CC0, 0x1180FC20  # fetch packets: stock tail callp, then 28 zero bytes
RESTORE = 0x11817240  # register-restore tail helper; returns through the restored B3
FLAG, COUNT_WORD = 0x11825C9C, 0x1183336C  # u16 block flag; u16 write index, u16 rx count
B3, A13 = "b3", "a13"
CSR_OTHER = 0x1400_0100  # CPU ID, revision and other bits, which must not be read as GIE
IER_OTHER = 0x0000_C041  # NMI, INT6 (UART) and others, which must not be read as NMIE or INT5
TEXT_START, DATA_START = 0x11802000, 0x118172E0
ALIAS = 0x11000000  # local L2 alias 0x008xxxxx = global - 0x11000000
PADS = ((PAD1 + 4, PAD1 + 0x20), (PAD2 + 4, PAD2 + 0x20))
IMAGES = {
    "perf-idle": ("43fc4efb3f7a6d00d64343e189c21fa0d14315d8b2514d2490ac08644a34329c", 123_972),
    "perf-idle+perf-lms": (
        "e5d7a36d04b57ba0fa39b9f595b29a0d11b658f7b788b26907edf79b055aef17",
        123_972,
    ),
    "perf-idle+perf-lms-dnroff": (
        "b3e2a431da566d44b410c791f86363e6c6f13fc6d70a320d445a25362f680049",
        123_972,
    ),
}


def patch_set(path: Path = SET) -> PatchSet:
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


def replacement(address: int) -> bytes:
    return next(e.replacement for e in patch_set().entries if e.address == address)


def pads() -> list[str]:
    """The listings of both patched pad packets."""
    return [listing(replacement(PAD1), PAD1), listing(replacement(PAD2), PAD2)]


def run(  # noqa: PLR0913 - one call's inputs
    texts: list[str],
    entry: int,
    stop: int,
    *,
    flag: int,
    count: int,
    gie: int,
    nmie: int,
    int5: int,
    interrupts: str = "plain",
) -> Machine:
    """Run the listings ``texts`` from ``entry`` until control reaches ``stop``, with
    ``interrupts`` (a ``c674x_emu.interrupt`` case)."""
    pool = Pool()
    words = {FLAG: flag, COUNT_WORD: count << 16 | 0x0005}

    def memory(address: int) -> Value:
        if address not in words:
            msg = f"read of 0x{address:08X} outside the inputs"
            raise ModelError(msg)
        return words[address]

    regs: dict[str, Value] = {name: pool.symbol(name) for name in REGISTERS}
    packets = {a: p for text in texts for a, p in parse_listing(text).items()}
    machine = Machine(
        packets, pool, regs, memory=memory, writable=lambda _: False,
        csr=CSR_OTHER | gie, ier=IER_OTHER | nmie << 1 | int5 << 5,
    )  # fmt: skip
    interrupt(machine, interrupts).call(entry, stop)
    return machine


def untouched(machine: Machine, names: tuple[str, ...]) -> bool:
    return all(machine.regs[n] is machine.pool.symbol(n) for n in names)


CASES = [
    (count, gie, nmie, int5)
    for count in (0, 1, 17, 0xFFFF)
    for gie in (0, 1)
    for nmie in (0, 1)
    for int5 in (0, 1)
]
INPUTS = ("count", "gie", "nmie", "int5")


def test_evidence_resolves() -> None:
    evidence.check(patch_set().evidence_links(), REPO_ROOT)


def test_pads_keep_the_stock_tail_calls() -> None:
    for entry in patch_set().entries:
        if entry.address in {PAD1, PAD2}:
            assert entry.expected is not None  # spelled out: 32 bytes, at the cap
            assert entry.replacement[:4] == entry.expected[:4]  # the tail callp, re-emitted
            assert entry.expected[4:] == bytes(28)
            assert len(entry.replacement) == 0x20


@needs_tic6x
@pytest.mark.parametrize("interrupts", ["plain", "first"])
@pytest.mark.parametrize(INPUTS, CASES)
def test_idles_exactly_when_nothing_waits(
    count: int, gie: int, nmie: int, int5: int, interrupts: str
) -> None:
    """The same decisions with every result landed at each packet boundary (NOTES 9.8)."""
    machine = run(
        pads(), PAD1 + 4, RESTORE, flag=0, count=count, gie=gie, nmie=nmie, int5=int5,
        interrupts=interrupts,
    )  # fmt: skip
    assert machine.idles == int(count == 0 and gie == 1 and nmie == 1 and int5 == 1)
    assert machine.stores == {}
    assert untouched(machine, (*CALLEE_SAVED, B3, "b15", "a4", "b4", "a6", "b6"))
    assert machine.cycle < 30  # every path; IDLE itself is counted as ending at once


@needs_tic6x
def test_pads_read_only_the_receive_count() -> None:
    texts = [t.replace("mvk .S1 13166,a5", "mvk .S1 13170,a5") for t in pads()]  # next word
    with pytest.raises(ModelError, match="outside the inputs"):
        run(texts, PAD1 + 4, RESTORE, flag=0, count=0, gie=1, nmie=1, int5=1)


# --------------------------------------------------------------------------- firmware
@functools.cache
def _stock(raw: bytes) -> DspFirmware:
    return DspFirmware.from_bytes(raw)


def stock(firmware_file: Loader) -> DspFirmware:
    return _stock(firmware_file("AH067_V0112.dat", "V01.12"))


def built(firmware_file: Loader, *names: str) -> bytes:
    return _built(firmware_file("AH067_V0112.dat", "V01.12"), names)


@functools.cache
def _built(raw: bytes, names: tuple[str, ...]) -> bytes:
    sets = [patch_set()] + [patch_set(OTHER / n.split("-dnroff")[0] / f"{n}.toml") for n in names]
    return apply_patch_sets(raw, sets).image


@needs_tic6x
@pytest.mark.firmware
@pytest.mark.parametrize(INPUTS, CASES)
@pytest.mark.parametrize("flag", [0, 1, 0x00010000])  # the u16 flag is the low half
def test_receive_task_entry_in_the_built_image(  # noqa: PLR0913, PLR0917 - one case's inputs
    firmware_file: Loader, flag: int, count: int, gie: int, nmie: int, int5: int
) -> None:
    image = DspFirmware.from_bytes(built(firmware_file))
    texts = [listing(image.read(ENTRY_PACKET, 0x40), ENTRY_PACKET)]  # and 0x11804AA0's packet
    texts += [listing(image.read(a, 0x20), a) for a in (PAD1, PAD2)]
    assert "[!a0] bnop .S1 0x11804cc4,5" in texts[0]
    stop = RESTORE if flag & 0xFFFF == 0 else BUSY_PATH
    machine = run(texts, AFTER_SAVE, stop, flag=flag, count=count, gie=gie, nmie=nmie, int5=int5)
    waiting = flag & 0xFFFF == 0 and count == 0 and gie == 1 and nmie == 1 and int5 == 1
    assert machine.idles == int(waiting)
    assert machine.stores == {}
    assert machine.regs[A13] is machine.pool.symbol(B3)  # stock: mv b3,a13
    assert untouched(machine, (*(r for r in CALLEE_SAVED if r != A13), B3, "b15"))
    if stop == BUSY_PATH:  # the block-processing path starts exactly as in stock
        assert machine.regs["a4"] == FLAG
        assert machine.regs["a0"] == flag & 0xFFFF


def _code_rows(text: str) -> list[tuple[int, str]]:
    found = re.findall(r"^([0-9a-f]{8}):\t\S+ *\t(.+)$", text, flags=re.MULTILINE)
    return [(int(a, 16), re.sub(r"^\|\| |^\[!?[ab]\d\] ", "", t)) for a, t in found]


def _in_pad(value: int) -> bool:
    return any(lo <= value < hi or lo - ALIAS <= value < hi - ALIAS for lo, hi in PADS)


@needs_tic6x
@pytest.mark.firmware
def test_pads_are_dead_in_stock(firmware_file: Loader) -> None:
    """Port of analysis/dsp/scripts/gap_scan.py to the two pads (NOTES 7.4 method)."""
    fw = stock(firmware_file)
    for base in (PAD1, PAD2):
        packet = fw.read(base, 0x20)
        assert packet[4:] == bytes(28)  # zero words, and no compact header at the end
        assert re.search(r"\tcallp \.S1 0x11817240,a3$", listing(packet, base), re.MULTILINE)
    helper = listing(fw.read(RESTORE, 0x20), RESTORE)
    assert "a3" not in helper
    assert "lddw .D2T2 *++b15(8),b3:b2" in helper
    assert "bnop .S2 b3,0" in helper
    # 1. every 32-bit value at every byte offset of every data record
    for section in fw.sections:
        if section.load_address >= DATA_START:
            data = section.data
            hits = [
                i for i in range(len(data) - 3) if _in_pad(struct.unpack_from("<I", data, i)[0])
            ]
            assert hits == [], f"record 0x{section.load_address:08X} holds a pad address"
    # 2. code: direct targets, MVK(L)/MVKH pairs and lone MVKH over vectors and .text
    code = [(s.load_address, s.data) for s in fw.sections if s.load_address < DATA_START]
    assert sorted(a for a, _ in code) == [TEXT_START, TEXT_START + 0x200]  # vectors, .text
    low: dict[str, int] = {}
    lone: list[int] = []
    seen_targets: set[int] = set()
    formed: set[int] = set()
    rows = [row for address, data in code for row in _code_rows(listing(data, address))]
    for address, insn in rows:
        target = re.search(r"\b(?:callp|bnop|b|bdec|bpos|addkpc) \.\S+ 0x([0-9a-f]+)", insn)
        if target is not None:
            seen_targets.add(int(target[1], 16))
            assert not _in_pad(int(target[1], 16)), f"0x{address:08X} {insn}"
        pair = re.match(r"mvk(l?) \.\S+ (-?\d+),([ab]\d+)", insn)
        if pair is not None:
            low[pair[3]] = int(pair[2]) & 0xFFFF
            continue
        high = re.match(r"mvkl?h \.\S+ (-?\d+),([ab]\d+)", insn)
        if high is not None:
            top = (int(high[1]) & 0xFFFFFFFF) & 0xFFFF0000
            if high[2] in low:
                formed.add(top | low[high[2]])
                assert not _in_pad(top | low[high[2]]), f"0x{address:08X} {insn}"
            elif top in {0x11800000, 0x00800000}:
                lone.append(address)
    assert lone == []
    assert {PAD1, PAD2 + 0x20} <= seen_targets  # it sees the stock exit and the next function
    assert {FLAG, COUNT_WORD + 2} <= formed  # and the addresses the patch relies on


NEEDS_DNROFF = pytest.mark.skipif(
    not (OTHER / "perf-lms" / "perf-lms-dnroff.toml").is_file(),
    reason="perf-lms-dnroff is a separate PR; this pin applies once both sets are merged",
)


@pytest.mark.firmware
@pytest.mark.parametrize(
    "names",
    [(), ("perf-lms",), pytest.param(("perf-lms-dnroff",), marks=NEEDS_DNROFF)],
)
def test_builds_to_the_pinned_images(firmware_file: Loader, names: tuple[str, ...]) -> None:
    image = built(firmware_file, *names)
    key = "+".join(("perf-idle", *names))
    assert (known_files.sha256(image), len(image)) == IMAGES[key]
    old, new = stock(firmware_file), DspFirmware.from_bytes(image)
    assert [(s.load_address, len(s.data)) for s in new.sections] == [
        (s.load_address, len(s.data)) for s in old.sections
    ]  # no record added or grown


@pytest.mark.firmware
@pytest.mark.parametrize("other", ["dnr-v2a/dnr-v2a.toml", "dsp-noop-hook/dsp-noop-hook.toml"])
def test_composes_with_the_other_dsp_sets(firmware_file: Loader, other: str) -> None:
    path = OTHER / other
    sets = [PatchSet.from_bytes(path.read_bytes(), source=path.name), patch_set()]
    apply_patch_sets(firmware_file("AH067_V0112.dat", "V01.12"), sets)


MAIN_LOOP = 0x11815040
CLOBBERED = ("a1", "a5", "b0", "b1")  # the pads write these (and B2, which RESTORE reloads)


@needs_tic6x
@pytest.mark.firmware
def test_the_way_back_to_the_main_loop_ignores_the_clobbered_registers(
    firmware_file: Loader,
) -> None:
    """RESTORE and the main-loop packet name none of them; RESTORE reloads B2 (lddw b3:b2)."""
    fw = stock(firmware_file)
    for base in (RESTORE, MAIN_LOOP):
        names = set(re.findall(r"\b[ab]\d+\b", listing(fw.read(base, 0x20), base)))
        assert names.isdisjoint(CLOBBERED), (hex(base), names & set(CLOBBERED))
    assert "lddw .D2T2 *++b15(8),b3:b2" in listing(fw.read(RESTORE, 0x20), RESTORE)
