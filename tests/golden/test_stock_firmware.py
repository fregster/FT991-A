"""Golden tests against the real stock (and known third-party) firmware.

These need the files locally (they are never committed). Point ``FT991A_FIRMWARE_DIR`` at
the directory holding the official downloads; otherwise every test here is skipped.
The expected values are the ones verified during the initial reverse engineering.
"""

import json
import struct
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import known_files
from ft991a.build import apply_patch_sets
from ft991a.dsp_fw import DspFirmware
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]


def test_stock_main_checksum_and_byte_exact_roundtrip(firmware_file: Loader) -> None:
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    firmware = MainFirmware.from_bytes(raw)
    assert firmware.computed_checksum() == 0x036D3CAE
    assert firmware.to_bytes() == raw
    assert firmware.read(0, 4) == b"\x00\x00\x06\xcc"  # reset vector


def test_stock_dsp_layout_and_byte_exact_roundtrip(firmware_file: Loader) -> None:
    raw = firmware_file("AH067_V0112.dat", "V01.12")
    firmware = DspFirmware.from_bytes(raw)
    assert firmware.entry_point == 0x11816DE0
    assert len(firmware.sections) == 8
    assert firmware.to_bytes() == raw


def test_stock_dnr_tables_match_documented_values(firmware_file: Loader) -> None:
    firmware = DspFirmware.from_bytes(firmware_file("AH067_V0112.dat", "V01.12"))
    leak = struct.unpack("<16f", firmware.read(0x1181E8A8, 64))
    step = struct.unpack("<16f", firmware.read(0x1181E8F0, 64))
    assert leak[1] == pytest.approx(0.9971)  # DNR level 1
    assert leak[15] == pytest.approx(0.9991)
    assert step[1] == pytest.approx(0.82)
    assert step[15] == pytest.approx(0.04)


def test_rebuilding_third_party_tx_unlock_from_stock_is_exact(firmware_file: Loader) -> None:
    """Proves the patch engine and encoder by recreating a known modified file from stock.

    This re-derives an existing third-party file purely as an end-to-end check. The project's
    own extended TX is a separate, opt-in menu item (docs/PROGRAM.md, Phase 4).
    """
    stock = MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07"))
    modded_raw = firmware_file("AH067_V0207.SFL", "V02.07+txunlock")
    modded = MainFirmware.from_bytes(modded_raw)
    diff = [a for a, (x, y) in enumerate(zip(stock.image(), modded.image(), strict=True)) if x != y]
    rebuilt = stock
    for address in diff:
        rebuilt = rebuilt.patch(address, modded.read(address, 1))
    assert rebuilt.to_bytes() == modded_raw


def test_rebuilding_third_party_dnr_retune_from_stock_is_exact(firmware_file: Loader) -> None:
    stock = DspFirmware.from_bytes(firmware_file("AH067_V0112.dat", "V01.12"))
    modded_raw = firmware_file("AH067_V0112.dat", "V01.12+dnr-retune")
    modded = DspFirmware.from_bytes(modded_raw)
    rebuilt = stock
    for old, new in zip(stock.sections, modded.sections, strict=True):
        assert old.load_address == new.load_address
        for offset, (x, y) in enumerate(zip(old.data, new.data, strict=True)):
            if x != y:
                rebuilt = rebuilt.patch(old.load_address + offset, bytes([y]))
    assert rebuilt.to_bytes() == modded_raw


def test_build_rebuilds_third_party_dnr_retune_from_a_patch_set(firmware_file: Loader) -> None:
    """The D1.1 gate: ``ft991a build`` reproduces a known modified file from a patch set."""
    reference = Path(__file__).parent / "patchsets" / "third-party-dnr-retune.toml"
    patch_set = PatchSet.from_bytes(reference.read_bytes())
    stock = firmware_file("AH067_V0112.dat", "V01.12")
    result = apply_patch_sets(stock, [patch_set])
    assert result.image == firmware_file("AH067_V0112.dat", "V01.12+dnr-retune")
    assert result.name == "AH067_V0112.dat"
    assert apply_patch_sets(stock, [patch_set]) == result  # reproducible
    manifest = json.loads(result.manifest)
    assert manifest["base"]["sha256"] == known_files.sha256(stock)
    assert manifest["output"]["sha256"] == known_files.sha256(result.image)


def test_stock_dsp_with_a_new_section_in_free_l2_reparses(firmware_file: Loader) -> None:
    """The D1.3 gate: stock plus one section in an unused L2 range survives a round trip.

    0x1181EB24..0x11821FFF is a gap no section loads and nothing references
    (analysis/dsp/NOTES.md section 7, inferred free). This test only proves the container;
    whether the range is safe at run time is WS2's call.
    """
    raw = firmware_file("AH067_V0112.dat", "V01.12")
    stock = DspFirmware.from_bytes(raw)
    added = stock.add_section(0x1181EB40, b"\x00" * 0x100)
    rebuilt = added.to_bytes()
    reparsed = DspFirmware.from_bytes(rebuilt)
    assert reparsed == added
    assert reparsed.sections[:-1] == stock.sections
    assert reparsed.entry_point == stock.entry_point
    assert len(rebuilt) == len(raw) + 8 + 0x100
    assert rebuilt[8 : len(raw) - 4] == raw[8:-4]  # stock sections serialised unchanged


GROW_SET = """
format = 1
name = "grow-record-test"
description = "Golden test only: grow the 0x1181EAC4 record into the free gap (issue #24)."
target = "dsp"
base = "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5"

[[region]]
name = "gap"
start = 0x1181EB24
size = 0xE4
evidence = "analysis/dsp/NOTES.md#71-layout-of-l2-0x118000000x1183ffff-256-kb"

[[section]]
address = 0x1181EB24
extends = 0x1181EAC4
data = "{data}"
reason = "test payload in place of WS4's wrapper"
evidence = "analysis/dsp/NOTES.md#71-layout-of-l2-0x118000000x1183ffff-256-kb"
"""


def test_build_grows_the_last_const_record_into_free_l2(firmware_file: Loader) -> None:
    """Issue #24: a [[section]] that extends record 0x1181EAC4, as WS4's DNR v2a wrapper needs."""
    stock_raw = firmware_file("AH067_V0112.dat", "V01.12")
    payload = bytes(28) + bytes(range(200))  # 28 zero bytes, then 0xC8 bytes of "code"
    patch_set = PatchSet.from_bytes(GROW_SET.replace("{data}", payload.hex()).encode())
    result = apply_patch_sets(stock_raw, [patch_set])
    stock, built = DspFirmware.from_bytes(stock_raw), DspFirmware.from_bytes(result.image)
    assert len(result.image) == len(stock_raw) + len(payload)
    assert [s.load_address for s in built.sections] == [s.load_address for s in stock.sections]
    for old, new in zip(stock.sections, built.sections, strict=True):
        if old.load_address == 0x1181EAC4:
            assert new.data == old.data + payload
        else:
            assert new == old
    (record,) = json.loads(result.manifest)["sections"]
    assert record["record"] == "0x1181EAC4"
    assert record["record_size"] == [0x60, 0x60 + len(payload)]
    assert apply_patch_sets(stock_raw, [patch_set]) == result  # reproducible
