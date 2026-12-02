"""Golden test for WS6's DNR v2b patch set (``patches/dnr-v2b/``, stage B, not for release).

The code bytes come from GCC (ADR 0007), which CI does not run. These checks tie the
patch set to the committed C and to its pinned symbol map:

- **CI, without firmware:** the code section hashes to the pin that
  ``dsp/target/build.sh dnr_v2b`` checks locally; every retargeted ``callp`` reaches the
  symbol the layout file names; and every reservation is exactly the NOLOAD state the
  layout file lists.
- **With firmware:** the set builds on stock DSP V01.12 into the pinned image, alone and
  with ``dnr-v2a-params.toml``, and differs from stock only at declared addresses.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import PatchSet

Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "dnr-v2b" / "dnr-v2b.toml"
PARAMS = REPO_ROOT / "patches" / "dnr-v2a" / "dnr-v2a-params.toml"
TARGET = REPO_ROOT / "dsp" / "target" / "dnr_v2b"
CODE_ADDRESS = 0x1181EC00
IMAGE = ("213b6d73aef617be944e6822f27dd15271568e6b3af45756bb31b5d64eac9074", 135_516)
IMAGE_WITH_PARAMS = ("4d9498c58131276f6bd233e9d4523321a341845121333b64620b0ce49fa98487", 135_516)
#: Call site -> symbol it must call after the patch.
CALLS = {
    0x11809294: "dnr_v2b",
    0x1180928C: "dnf_v2b",
    0x11804118: "dnf_v2b_reset",
    0x11814FE8: "dnf_v2b_reset",
}


def patch_set() -> PatchSet:
    """The committed patch set."""
    return PatchSet.from_bytes(SET.read_bytes(), source=SET.name)


def layout() -> tuple[dict[str, tuple[int, int, str]], dict[str, int]]:
    """Sections (address, size, kind) and symbol addresses from ``dnr_v2b.layout``."""
    sections: dict[str, tuple[int, int, str]] = {}
    symbols: dict[str, int] = {}
    for line in (TARGET / "dnr_v2b.layout").read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if line.startswith("#"):
            continue
        if fields[0].startswith(".") and fields[3] in {"LOAD", "NOLOAD"}:
            sections[fields[0]] = (int(fields[1], 16), int(fields[2], 16), fields[3])
        else:
            symbols[fields[0]] = int(fields[1], 16)
    return sections, symbols


def callp_target(address: int, word: bytes) -> int:
    """Where a ``callp`` word at ``address`` goes: fetch packet + signed 21-bit offset x 4."""
    value = int.from_bytes(word, "little")
    assert value & 0xF000007E == 0x10000012  # callp .S2 (unit and opcode bits)
    offset = (value >> 7) & 0x1FFFFF
    offset -= (offset & 0x100000) << 1
    return (address & ~0x1F) + 4 * offset


def test_code_bytes_are_the_pinned_compiler_output() -> None:
    (code,) = [s for s in patch_set().sections if s.address == CODE_ADDRESS]
    digest, name, size, _, _, at, *_ = (TARGET / "dnr_v2b.sha256").read_text("utf-8").split()
    assert (name, int(size), int(at, 16)) == ("dnr_v2b.bin", len(code.data), CODE_ADDRESS)
    assert hashlib.sha256(code.data).hexdigest() == digest


def test_calls_reach_the_pinned_symbols() -> None:
    _, symbols = layout()
    entries = {e.address: e for e in patch_set().entries}
    assert set(entries) == set(CALLS)
    for address, symbol in CALLS.items():
        assert callp_target(address, entries[address].replacement) == symbols[symbol]
        # the parallel bit is the stock instruction's
        assert entries[address].replacement[0] & 1 == entries[address].expected[0] & 1
    assert symbols["dnr_v2b"] == CODE_ADDRESS


def test_stock_words_decode_to_the_stock_targets() -> None:
    stock = {0x11809294: 0x1180DA0C, 0x1180928C: 0x118072C0}
    stock |= {0x11804118: 0x11807240, 0x11814FE8: 0x11807240}
    for entry in patch_set().entries:
        assert callp_target(entry.address, entry.expected) == stock[entry.address]


def test_reserves_cover_exactly_the_noload_state() -> None:
    sections, _ = layout()
    state = sorted((a, a + n) for a, n, kind in sections.values() if kind == "NOLOAD")
    reserved = sorted((r.address, r.end) for r in patch_set().reserves)
    merged: list[tuple[int, int]] = []
    for start, end in reserved:  # the Wiener state is split at 0x11822000 into two
        if merged and merged[-1][1] == start:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    assert merged == state


def test_evidence_resolves() -> None:
    evidence.check(patch_set().evidence_links(), REPO_ROOT)


def loaded(firmware: DspFirmware) -> dict[int, int]:
    """Every loaded address and its byte."""
    return {
        section.load_address + offset: byte
        for section in firmware.sections
        for offset, byte in enumerate(section.data)
    }


@pytest.mark.firmware
def test_dnr_v2b_builds_to_the_pinned_image(firmware_file: Loader) -> None:
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    result = apply_patch_sets(stock_raw, [patch_set()])
    assert (known_files.sha256(result.image), len(result.image)) == IMAGE
    assert apply_patch_sets(stock_raw, [patch_set()]) == result  # reproducible

    declared = {e.address + i for e in patch_set().entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set().sections for i in range(len(s.data))}
    stock = loaded(DspFirmware.from_bytes(stock_raw))
    built = loaded(DspFirmware.from_bytes(result.image))
    differs = {a for a in stock.keys() | built.keys() if stock.get(a) != built.get(a)}
    assert differs <= declared

    params = PatchSet.from_bytes(PARAMS.read_bytes(), source=PARAMS.name)
    both = apply_patch_sets(stock_raw, [patch_set(), params])
    assert (known_files.sha256(both.image), len(both.image)) == IMAGE_WITH_PARAMS
