"""Golden test for WS4's DNR v2 stage A patch sets (``patches/dnr-v2a/``, issue #24).

Each set builds on stock DSP V01.12 into a pinned image. Its evidence resolves to sections
tagged verified. Compared with stock, the loaded bytes change only at the addresses the set
declares (``[[patch]]`` entries and ``[[section]]`` bytes). The pins are the ones in
``patches/dnr-v2a/README.md``. A set added to the directory without a pin fails here.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = REPO_ROOT / "patches" / "dnr-v2a"

#: patch-set file -> (output SHA-256, output size)
PINS = {
    "dnr-v2a.toml": (
        "f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072",
        124_192,
    ),
    "dnr-v2a-params.toml": (
        "e94e94af4ada224e817149d81390bb21fac99155cc2d7ea716ccb64e4f5ac9ac",
        123_972,
    ),
}


def loaded(firmware: DspFirmware) -> dict[int, int]:
    """Every loaded address and its byte."""
    return {
        section.load_address + offset: byte
        for section in firmware.sections
        for offset, byte in enumerate(section.data)
    }


def test_every_set_is_pinned() -> None:
    assert sorted(p.name for p in SETS.glob("*.toml")) == sorted(PINS)


@pytest.mark.parametrize("name", sorted(PINS))
def test_dnr_v2a_builds_to_the_pinned_image(firmware_file: Loader, name: str) -> None:
    patch_set = PatchSet.from_bytes((SETS / name).read_bytes(), source=name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    result = apply_patch_sets(stock_raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PINS[name]
    assert apply_patch_sets(stock_raw, [patch_set]) == result  # reproducible

    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    stock = loaded(DspFirmware.from_bytes(stock_raw))
    built = loaded(DspFirmware.from_bytes(result.image))
    differs = {a for a in stock.keys() | built.keys() if stock.get(a) != built.get(a)}
    assert differs <= declared
    for entry in patch_set.entries:  # each entry changes its word (some bytes may stay equal)
        assert any(entry.address + i in differs for i in range(len(entry.replacement)))
    for section in patch_set.sections:  # section bytes were not loaded before
        assert not any(section.address + i in stock for i in range(len(section.data)))
