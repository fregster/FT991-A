"""Golden tests for WS6's DNR v2b patch sets (``patches/dnr-v2b/``, stage B, not for release).

Three sets share one C file (``dsp/target/dnr_v2b/dnr_v2b.c``) and differ in placement:

- ``dnr-v2b-noborrow``: WS2's two cleared regions only (the recommended bench image);
- ``dnr-v2b``: the Wiener core state in the stock DNF's RAM (WS2 #60: safe to borrow once
  all three calls into the stock DNF are redirected);
- ``dnr-v2b-canary``: the no-borrow image built with a canary over the stock DNF's RAM
  (bench only).

The code bytes come from GCC (ADR 0007), which CI does not run. These checks tie each set to
the committed C and to its pinned symbol map:

- **CI, without firmware:** the code section hashes to the pin that
  ``dsp/target/build.sh <image>`` checks locally; every retargeted ``callp`` decodes to its
  stock target before and reaches the symbol the layout file names after; the INT5 entry is
  the interrupt-context leaf the build checks; and every reservation is exactly the NOLOAD
  state the layout file lists (plus the canary range in the canary set).
- **With firmware:** each set builds on stock DSP V01.12 into its pinned image, alone and
  with ``dnr-v2a-params.toml``, and differs from stock only at declared addresses.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import PatchSet

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = REPO_ROOT / "patches" / "dnr-v2b"
PARAMS = REPO_ROOT / "patches" / "dnr-v2a" / "dnr-v2a-params.toml"
CODE_ADDRESS = 0x1181EC00
STOCK_DNF_RAM = (0x11822000, 0x11825C78)  # analysis/dsp/NOTES.md 7.4
#: Call site -> (stock target, symbol it must call after the patch). NOTES 7.4 and 12.3.
CALLS = {
    0x11809294: (0x1180DA0C, "dnr_v2b"),  # DNR call site in audio_chain
    0x1180928C: (0x118072C0, "dnf_v2b"),  # DNF call site in audio_chain
    0x11804118: (0x11807240, "dnf_v2b_int5"),  # INT5 path: stock DNF init
    0x11814FC0: (0x1180EF84, "params_v2b"),  # start-up: parameter initialiser
    0x11814FE8: (0x11807240, "dnf_v2b_reset"),  # start-up: stock DNF init
}
INT5_ENTRY_MAX = 0x20  # dnf_v2b_int5: one store and a return (the build checks the leaf)


@dataclass(frozen=True)
class Image:
    """One patch set, its build directory and its pinned results."""

    toml: str
    target: str
    borrow: bool
    canary: bool
    image: tuple[str, int]
    with_params: tuple[str, int]

    def patch_set(self) -> PatchSet:
        """The committed patch set."""
        path = SETS / self.toml
        return PatchSet.from_bytes(path.read_bytes(), source=path.name)

    def dir(self) -> Path:
        """``dsp/target/<target>``."""
        return REPO_ROOT / "dsp" / "target" / self.target


IMAGES = (
    Image(
        "dnr-v2b-noborrow.toml",
        "dnr_v2b_noborrow",
        borrow=False,
        canary=False,
        image=("ff8a3f5644ce04b01e614c280d9b0465c2504515743208b45ac4d79fdc8133e6", 135_748),
        with_params=("97a55e27fe1a2dc41e0a1712c5311b99c8313e8a5037d2c01cf3563781a78ee5", 135_748),
    ),
    Image(
        "dnr-v2b.toml",
        "dnr_v2b",
        borrow=True,
        canary=False,
        image=("b862dac313e7239bb7c25c7359fc2b2b12d1459bad80a9f79502a3245c43608c", 135_748),
        with_params=("01498515bec34671cf5313793393cade8a0a204b6fb06b05a0ea924349e469f2", 135_748),
    ),
    Image(
        "dnr-v2b-canary.toml",
        "dnr_v2b_canary",
        borrow=False,
        canary=True,
        image=("a813099df50054902b922b31a16323574f2f4079619ffaf5dddb4b65d00ea29d", 136_292),
        with_params=("6fc24e5409928d98a1228c7e23b350677184157f0f93016d4877d987b842ae46", 136_292),
    ),
)
BY_NAME = pytest.mark.parametrize("img", IMAGES, ids=[i.target for i in IMAGES])


def layout(img: Image) -> tuple[dict[str, tuple[int, int, str]], dict[str, tuple[int, int]]]:
    """Sections (address, size, kind) and symbols (address, size; 0 if none) from the layout."""
    sections: dict[str, tuple[int, int, str]] = {}
    symbols: dict[str, tuple[int, int]] = {}
    text = (img.dir() / f"{img.target}.layout").read_text(encoding="utf-8")
    for line in text.splitlines():
        fields = line.split()
        if line.startswith("#"):
            continue
        if fields[0].startswith(".") and fields[3] in {"LOAD", "NOLOAD"}:
            sections[fields[0]] = (int(fields[1], 16), int(fields[2], 16), fields[3])
        else:
            size = 0 if fields[2] == "-" else int(fields[2], 16)
            symbols[fields[0]] = (int(fields[1], 16), size)
    return sections, symbols


def callp_target(address: int, word: bytes) -> int:
    """Where a ``callp`` word at ``address`` goes: fetch packet + signed 21-bit offset x 4."""
    value = int.from_bytes(word, "little")
    assert value & 0xF000007E == 0x10000012  # callp .S2 (unit and opcode bits)
    offset = (value >> 7) & 0x1FFFFF
    offset -= (offset & 0x100000) << 1
    return (address & ~0x1F) + 4 * offset


def overlaps(span: tuple[int, int], other: tuple[int, int]) -> bool:
    """Whether two half-open ranges share a byte."""
    return span[0] < other[1] and other[0] < span[1]


@BY_NAME
def test_code_bytes_are_the_pinned_compiler_output(img: Image) -> None:
    (code,) = [s for s in img.patch_set().sections if s.address == CODE_ADDRESS]
    pin = (img.dir() / f"{img.target}.sha256").read_text("utf-8").split()
    digest, name, size, _, _, at, *_ = pin
    assert (name, int(size), int(at, 16)) == (f"{img.target}.bin", len(code.data), CODE_ADDRESS)
    assert hashlib.sha256(code.data).hexdigest() == digest


@BY_NAME
def test_calls_decode_to_stock_and_reach_the_pinned_symbols(img: Image) -> None:
    _, symbols = layout(img)
    entries = {e.address: e for e in img.patch_set().entries}
    assert set(entries) == set(CALLS)
    for address, (stock, symbol) in CALLS.items():
        expected = entries[address].expected
        assert expected is not None  # one call instruction: spelled out, not hashed
        assert callp_target(address, expected) == stock
        assert callp_target(address, entries[address].replacement) == symbols[symbol][0]
        # the parallel bit is the stock instruction's
        assert entries[address].replacement[0] & 1 == expected[0] & 1
    assert symbols["dnr_v2b"][0] == CODE_ADDRESS


@BY_NAME
def test_int5_entry_is_the_checked_leaf(img: Image) -> None:
    _, symbols = layout(img)
    isr = (img.dir() / "isr").read_text(encoding="utf-8").split("\n")
    assert "dnf_v2b_int5" in [line.split("#")[0].strip() for line in isr]
    assert 0 < symbols["dnf_v2b_int5"][1] <= INT5_ENTRY_MAX


@BY_NAME
def test_reserves_cover_exactly_the_state(img: Image) -> None:
    sections, _ = layout(img)
    state = [(a, a + n) for a, n, kind in sections.values() if kind == "NOLOAD"]
    if img.canary:
        state.append(STOCK_DNF_RAM)
    reserved = [(r.address, r.end) for r in img.patch_set().reserves]
    assert sorted(reserved) == sorted(state)


@BY_NAME
def test_stock_dnf_ram_is_used_only_as_declared(img: Image) -> None:
    sections, _ = layout(img)
    regions = {r.name for r in img.patch_set().regions}
    wnr = sections.get(".far.wnr")
    if img.borrow:
        assert wnr is not None
        assert STOCK_DNF_RAM[0] <= wnr[0]
        assert wnr[0] + wnr[1] <= STOCK_DNF_RAM[1]
    else:
        assert wnr is None  # the core state is in .bss, in region B
        noload = [(a, a + n) for a, n, kind in sections.values() if kind == "NOLOAD"]
        assert not any(overlaps(s, STOCK_DNF_RAM) for s in noload)
    assert ("stock-dnf-ram" in regions) == (img.borrow or img.canary)


@BY_NAME
def test_evidence_resolves(img: Image) -> None:
    evidence.check(img.patch_set().evidence_links(), REPO_ROOT)


def loaded(firmware: DspFirmware) -> dict[int, int]:
    """Every loaded address and its byte."""
    return {
        section.load_address + offset: byte
        for section in firmware.sections
        for offset, byte in enumerate(section.data)
    }


@pytest.mark.firmware
@BY_NAME
def test_dnr_v2b_builds_to_the_pinned_image(img: Image, firmware_file: Loader) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    patch_set = img.patch_set()
    result = apply_patch_sets(stock_raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == img.image
    assert apply_patch_sets(stock_raw, [patch_set]) == result  # reproducible

    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    stock = loaded(DspFirmware.from_bytes(stock_raw))
    built = loaded(DspFirmware.from_bytes(result.image))
    differs = {a for a in stock.keys() | built.keys() if stock.get(a) != built.get(a)}
    assert differs <= declared

    params = PatchSet.from_bytes(PARAMS.read_bytes(), source=PARAMS.name)
    both = apply_patch_sets(stock_raw, [patch_set, params])
    assert (known_files.sha256(both.image), len(both.image)) == img.with_params
