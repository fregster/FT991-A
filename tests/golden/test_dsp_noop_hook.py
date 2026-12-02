"""Golden test for WS6's no-op hook patch set (``patches/dsp-noop-hook/``, D6.3).

The hook bytes come from GCC (ADR 0007), which CI does not run. Two checks tie them to the
committed C:

- **CI, without firmware:** the patch set's hook section hashes to the pin that
  ``dsp/target/build.sh noop_hook`` checks locally (``dsp/target/noop_hook/noop_hook.sha256``).
- **With firmware:** the set builds on stock DSP V01.12 into the pinned image (the pin in
  ``patches/dsp-noop-hook/README.md``). Compared with stock, the loaded bytes change only
  at the declared addresses.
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
SET = REPO_ROOT / "patches" / "dsp-noop-hook" / "dsp-noop-hook.toml"
PIN = REPO_ROOT / "dsp" / "target" / "noop_hook" / "noop_hook.sha256"
HOOK_ADDRESS = 0x1181EC00
IMAGE = ("58956bb87205c7a08827ba827cbd64b279f1cedfc983d0ff1355373c1197cc99", 124_288)


def patch_set() -> PatchSet:
    """The committed patch set."""
    return PatchSet.from_bytes(SET.read_bytes(), source=SET.name)


def test_hook_bytes_are_the_pinned_compiler_output() -> None:
    (hook,) = [s for s in patch_set().sections if s.address == HOOK_ADDRESS]
    digest, name, size, _, _, at, *_ = PIN.read_text(encoding="utf-8").split()
    assert (name, int(size), int(at, 16)) == ("noop_hook.bin", len(hook.data), HOOK_ADDRESS)
    assert hashlib.sha256(hook.data).hexdigest() == digest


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
def test_noop_hook_builds_to_the_pinned_image(firmware_file: Loader) -> None:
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
    assert bytes(built[0x11809294 + i] for i in range(4)) == bytes.fromhex("13302b10")
    for section in patch_set().sections:  # section bytes were not loaded before
        assert not any(section.address + i in stock for i in range(len(section.data)))
