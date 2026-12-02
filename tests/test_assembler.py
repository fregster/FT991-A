"""The assembler driver (``tools/toolchain/assemble.py``) against the real GNU binutils.

Assembler output is checked against the disassembler. These tests skip when the pinned
toolchain is not installed (``tools/toolchain/README.md``); the parts that need no
toolchain always run.
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from builders import patch_set_toml
from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
SCRIPT = REPO_ROOT / "tools" / "toolchain" / "assemble.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ft991a_assemble", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations through sys.modules
    spec.loader.exec_module(module)
    return module


asm = _load()
needs_tic6x = pytest.mark.skipif(not asm.available("tic6x"), reason="tic6x binutils not built")
needs_h8sx = pytest.mark.skipif(not asm.available("h8300-sx"), reason="h8300 binutils not built")
needs_sh2a = pytest.mark.skipif(not asm.available("sh2a"), reason="sh binutils not built")


def test_missing_toolchain_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FT991A_TOOLCHAIN_BIN", str(tmp_path))
    assert asm.bin_dir() == tmp_path
    assert not asm.available("tic6x")
    with pytest.raises(asm.ToolchainMissingError, match="tic6x-elf-as not found"):
        asm.assemble("tic6x", "\tnop\n", 0x11800000)


def test_c674x_disassembly_needs_whole_fetch_packets() -> None:
    with pytest.raises(ValueError, match="whole 32-byte fetch packets"):
        asm.disassemble("tic6x", b"\0" * 8, 0x11800000)
    with pytest.raises(ValueError, match="whole 32-byte fetch packets"):
        asm.disassemble("tic6x", b"\0" * 32, 0x11800004)


@needs_tic6x
def test_c674x_assembles_links_and_disassembles() -> None:
    source = "\tmvk .s1 24000,a0\n\tb .s2 target\n"
    data = asm.assemble("tic6x", source, 0x1180DA00, {"target": 0x11800040})
    assert data[:8].hex() == "28e02e0012c8e40f"
    assert len(data) == 32  # padded to one fetch packet
    listing = asm.disassemble("tic6x", data, 0x1180DA00)
    assert listing[:2] == ["mvk .S1 24000,a0", "b .S2 0x11800040"]
    # The same branch linked elsewhere encodes a different PC-relative displacement.
    assert asm.assemble("tic6x", source, 0x1180DA20, {"target": 0x11800040})[4:8] != data[4:8]


@needs_h8sx
def test_h8sx_matches_stock_instruction_bytes_and_round_trips() -> None:
    # The stock selector instruction at MAIN 0x284E8 (tests/golden/test_stock_tx_limits.py).
    data = asm.assemble("h8300-sx", "\tbtst #7,@0xFF2005:32\n", 0x284E8)
    assert data.hex() == "6a3000ff20057370"
    (text,) = asm.disassemble("h8300-sx", data, 0x284E8)
    assert text == "btst #0x7,@0xff2005:32"
    assert asm.assemble("h8300-sx", f"\t{text}\n", 0x284E8) == data


@needs_h8sx
def test_h8sx_absolute_call_via_symbol() -> None:
    data = asm.assemble("h8300-sx", "\tjsr @hook:24\n\trts\n", 0x3D808, {"hook": 0x284E8})
    assert data.hex() == "5e0284e85470"
    assert asm.disassemble("h8300-sx", data, 0x3D808) == ["jsr @0x284e8:24", "rts"]


@needs_h8sx
def test_snippet_is_a_valid_locked_patch_value(tmp_path: Path) -> None:
    value = asm.snippet("h8300-sx", 0x1000, ["jsr @hook:24", "rts"], ["hook=0x284E8"])
    raw = patch_set_toml(target="main", entries=[(0x1000, "000000000000", "5e0284e85470")])
    raw = raw.replace(b'replacement = "5e0284e85470"', b"replacement = " + value.encode())
    entry = PatchSet.from_bytes(raw).entries[0]
    (assembly,) = entry.assemblies
    assert entry.replacement.hex() == "5e0284e85470"
    assert assembly.symbols == (("hook", 0x284E8),)
    assert assembly.assembler == asm.assembler_version("h8300-sx")
    assert assembly.assembler.startswith("GNU assembler (GNU Binutils) ")

    path = tmp_path / "set.toml"
    path.write_bytes(raw)
    assert asm.check([path]) == 0
    path.write_bytes(raw.replace(b'"5e0284e85470"', b'"5e0284e95470"'))  # both sides tampered
    assert asm.check([path]) == 1


@needs_sh2a
def test_sh2a_matches_stock_instruction_bytes_and_round_trips() -> None:
    # The prologue of the TFT routine at 0x0C002A86 (analysis/tft/display_options.md §12),
    # big-endian, plus SH-2A-only instructions (movi20, rts/n) and a PC-relative branch.
    source = "\tsts.l pr,@-r15\n\tadd #-16,r15\n\tbsr 1f\n\tnop\n1:\tmovi20 #1,r0\n\trts/n\n"
    data = asm.assemble("sh2a", source, 0x0C001174)
    assert data.hex() == "4f227ff0b00000090000" + "0001006b"
    listing = asm.disassemble("sh2a", data, 0x0C001174)
    assert listing[:2] == ["sts.l pr,@-r15", "add #-16,r15"]
    assert listing[2].startswith("bsr 0xc00117c")
    assert listing[3:] == ["nop", "movi20 #1,r0", "rts/n"]


@needs_h8sx
def test_assembler_errors_carry_the_message() -> None:
    with pytest.raises(asm.ToolchainError, match=r"(?s)^h8300-elf-as failed:.*unknown opcode"):
        asm.assemble("h8300-sx", "\tnosuchop r0\n", 0x1000)


@needs_tic6x
@needs_h8sx
def test_command_line(tmp_path: Path) -> None:
    run = [sys.executable, str(SCRIPT)]
    out = subprocess.run(  # noqa: S603 - our own script
        [*run, "snippet", "--arch", "tic6x", "--address", "0x11800000", "nop"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    assert out.startswith('{ arch = "tic6x", asm = "\\tnop\\n", bytes = "00000000')
    path = tmp_path / "set.toml"
    path.write_bytes(patch_set_toml(entries=[(0x1004, "0102", "0a0b")]))
    result = subprocess.run([*run, "check", str(path)], check=False)  # noqa: S603
    assert result.returncode == 0


ASM_SETS = [
    p
    for p in sorted(
        [*(REPO_ROOT / "patches").rglob("*.toml"), *(REPO_ROOT / "tests").rglob("*.toml")]
    )
    if b"assembler" in p.read_bytes()
]


@pytest.mark.parametrize("path", ASM_SETS, ids=str)
def test_committed_asm_values_reassemble(path: Path) -> None:
    patch_set = PatchSet.from_bytes(path.read_bytes())
    arches = {a.arch for e in patch_set.entries for a in e.assemblies}
    arches |= {a.arch for s in patch_set.sections for a in s.assemblies}
    if not all(asm.available(arch) for arch in arches):
        pytest.skip("toolchain not built")
    assert asm.check([path]) == 0


@needs_tic6x
def test_check_covers_section_values(tmp_path: Path) -> None:
    value = asm.snippet("tic6x", 0x1000, ["nop"], [])
    raw = patch_set_toml(regions=[(0x1000, 64)], entries=[], sections=[(0x1000, "PH", None)])
    raw = raw.replace(b'"PH"', value.encode())
    (section,) = PatchSet.from_bytes(raw).sections
    assert len(section.data) == asm.FETCH_PACKET
    path = tmp_path / "set.toml"
    path.write_bytes(raw)
    assert asm.check([path]) == 0
    flipped = bytes([section.data[0] ^ 1]) + section.data[1:]
    path.write_bytes(raw.replace(section.data.hex().encode(), flipped.hex().encode()))
    assert asm.check([path]) == 1


def test_the_build_script_pins_what_the_assembler_uses() -> None:
    script = (SCRIPT.parent / "build-binutils.sh").read_text(encoding="utf-8")
    readme = (SCRIPT.parent / "README.md").read_text(encoding="utf-8")
    pins = dict(re.findall(r"^(BINUTILS_VERSION|BINUTILS_SHA256)=(\S+)$", script, re.MULTILINE))
    assert pins["BINUTILS_VERSION"] == asm.BINUTILS_VERSION
    assert f"`{pins['BINUTILS_SHA256']}`" in readme
    targets = re.search(r"^ALL_TARGETS=\((.*)\)$", script, re.MULTILINE)
    assert targets is not None
    built = set(targets[1].split())
    assert {a.triple for a in asm.ARCH_TOOLS.values()} <= built
    assert built == {"tic6x-elf", "h8300-elf", "sh-elf", "rx-elf", "arm-none-eabi", "xtensa-elf"}


# Issue #140: a .align stricter than the address made the linker pad in front of the code.
ALIGNED = ["mov.l 1f,r1", "mov.l 2f,r0", "jmp @r0", "nop", ".align 2"]
ALIGNED += ["1:\t.long 0x0C001E90", "2:\t.long 0x0C001D90"]


@needs_sh2a
def test_code_that_would_start_with_padding_is_refused(tmp_path: Path) -> None:
    with pytest.raises(asm.PlacementError, match=r"^the code starts at 0xC015A14, not 0xC015A12"):
        asm.snippet("sh2a", 0x0C015A12, ALIGNED, [])
    value = asm.snippet("sh2a", 0x0C015A14, ALIGNED, [])
    assert 'bytes = "d101d002402b0009' in value  # mov.l, mov.l, jmp, nop: no leading padding
    # a committed value with the shifted bytes is refused by check, not passed
    shifted = value.replace("d101d002402b0009", "0000d101d002402b0009")
    data = "0000d101d002402b00090c001e900c001d90"
    raw = patch_set_toml(
        target="display", regions=[(0x0C015A00, 0x100)], entries=[(0x0C015A12, "00" * 18, data)]
    )
    raw = raw.replace(f'replacement = "{data}"'.encode(), b"replacement = " + shifted.encode())
    path = tmp_path / "set.toml"
    path.write_bytes(raw)
    assert asm.check([path]) == 1


def test_the_entry_label_must_be_in_the_symbol_table() -> None:
    assert asm._symbol_address("0c015a14 l       .text\t00000000 __ft991a_entry\n") == 0x0C015A14  # noqa: SLF001
    with pytest.raises(asm.ToolchainError, match="objdump -t lists no __ft991a_entry"):
        asm._symbol_address("0c015a12 l    d  .text\t00000000 .text\n")  # noqa: SLF001
