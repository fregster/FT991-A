r"""Assemble H8SX, SH-2A or C674x instructions with pinned GNU binutils for ``asm`` values.

The build (``ft991a build``) never runs an assembler: the package may not start
processes. Instead, an ``asm`` value in a patch set carries the source **and** the locked
bytes and assembler version. This tool produces those bytes and re-checks them::

    # print an inline TOML value for a patch entry at 0x1180DA00
    uv run python tools/toolchain/assemble.py snippet --arch tic6x --address 0x1180DA00 \
        --symbol target=0x11800040 'mvk .s1 24000,a0' 'b .s2 target'

    # re-assemble every asm value in patch sets and compare with the locked bytes
    uv run python tools/toolchain/assemble.py check patches/*/*.toml

Code is linked at the entry's address (``ld -Ttext``), so PC-relative branches are right.
The first byte of the source must land exactly there: an ``.align`` that raises the
section's alignment above the address's makes the linker pad in front of the code (issue
#140), and the tool refuses that instead of locking bytes that start with padding.
Absolute targets are named symbols (``--symbol``), recorded in the value's ``symbols``
table and passed to the linker; the C674x assembler rejects branches to ``.set`` constants.
On the C674x, ``.text`` is padded to whole 32-byte fetch packets; the padding is part of the
bytes and must fit the patch region.

The toolchain is found in ``$FT991A_TOOLCHAIN_BIN`` or
``~/.cache/ft991a-toolchains/binutils-2.43.1/bin`` (see ``tools/toolchain/README.md``).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a.patchset import ARCHES, PatchSet

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

#: C64x+ code comes in 32-byte fetch packets; the last word may be a compact-format header.
FETCH_PACKET: Final = 32
BINUTILS_VERSION: Final = "2.43.1"
DEFAULT_BIN: Final = (
    Path.home() / ".cache" / "ft991a-toolchains" / f"binutils-{BINUTILS_VERSION}" / "bin"
)


@dataclass(frozen=True, slots=True)
class Arch:
    """How to drive binutils for one patch-set ``arch``."""

    triple: str
    as_flags: tuple[str, ...]
    ld_flags: tuple[str, ...]
    objdump_flags: tuple[str, ...]


ARCH_TOOLS: Final = {
    "tic6x": Arch(
        "tic6x-elf", ("-mlittle-endian", "-march=c674x"), ("-EL",), ("-m", "tic6x", "-EL")
    ),
    "h8300-sx": Arch("h8300-elf", ("-mach=h8300sx",), ("-m", "h8300sxelf"), ("-m", "h8300sx")),
    "sh2a": Arch("sh-elf", ("--isa=sh2a", "-big"), ("-EB",), ("-m", "sh2a", "-EB")),
}
assert set(ARCH_TOOLS) == set(ARCHES)  # noqa: S101 - the package and this tool must agree


class ToolchainMissingError(RuntimeError):
    """The binutils for an arch are not installed."""


def bin_dir() -> Path:
    """Where the pinned binutils live."""
    return Path(os.environ.get("FT991A_TOOLCHAIN_BIN", DEFAULT_BIN))


def tool(arch: str, name: str) -> Path:
    """Path of one binutils program for ``arch`` (for example ``as`` or ``objdump``)."""
    path = bin_dir() / f"{ARCH_TOOLS[arch].triple}-{name}"
    if not path.is_file():
        msg = f"{path} not found: build the toolchain (tools/toolchain/README.md)"
        raise ToolchainMissingError(msg)
    return path


def available(arch: str) -> bool:
    """True if ``as``, ``ld``, ``objcopy`` and ``objdump`` are installed for ``arch``."""
    try:
        for name in ("as", "ld", "objcopy", "objdump"):
            tool(arch, name)
    except ToolchainMissingError:
        return False
    return True


class ToolchainError(RuntimeError):
    """A binutils program failed; the message carries its error output."""


class PlacementError(ValueError):
    """The linker did not place the first byte of the source at the requested address."""


#: A label put before the source to find where the linker placed its first byte.
_ENTRY: Final = "__ft991a_entry"


def _run(*args: str | Path) -> str:
    result = subprocess.run(  # noqa: S603 - fixed argv from our own pinned toolchain
        [str(a) for a in args], check=False, capture_output=True, text=True
    )
    if result.returncode:
        msg = f"{Path(args[0]).name} failed:\n{result.stderr.strip()}"
        raise ToolchainError(msg)
    return result.stdout


def assembler_version(arch: str) -> str:
    """The first line of ``as --version``, as recorded in patch sets and manifests."""
    return _run(tool(arch, "as"), "--version").splitlines()[0]


def assemble(
    arch: str, source: str, address: int, symbols: Mapping[str, int] | None = None
) -> bytes:
    """Assemble ``source`` and link it at ``address``; return the ``.text`` bytes.

    Raises:
        PlacementError: the linker placed the source's first byte after ``address``, so
            the bytes would start with padding (an ``.align`` stricter than the address).
    """
    spec = ARCH_TOOLS[arch]
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        body = source.rstrip("\n")
        (root / "patch.s").write_text(f"{_ENTRY}:\n{body}\n", encoding="utf-8")
        _run(tool(arch, "as"), *spec.as_flags, "-o", root / "patch.o", root / "patch.s")
        _run(
            tool(arch, "ld"),
            *spec.ld_flags,
            f"-Ttext=0x{address:X}",
            "-e",
            f"0x{address:X}",
            *(f"--defsym={name}=0x{value:X}" for name, value in (symbols or {}).items()),
            "-o",
            root / "patch.elf",
            root / "patch.o",
        )
        entry = _symbol_address(_run(tool(arch, "objdump"), "-t", root / "patch.elf"))
        if entry != address:
            msg = (
                f"the code starts at 0x{entry:X}, not 0x{address:X}: an .align is stricter "
                f"than the address, so the linker padded {entry - address} byte(s) in front "
                "of it (align the address, or pad with an explicit nop instead of .align)"
            )
            raise PlacementError(msg)
        _run(
            tool(arch, "objcopy"),
            "-O",
            "binary",
            "-j",
            ".text",
            root / "patch.elf",
            root / "patch.bin",
        )
        return (root / "patch.bin").read_bytes()


def _symbol_address(table: str) -> int:
    """The address of :data:`_ENTRY` in ``objdump -t`` output."""
    for line in table.splitlines():
        fields = line.split()
        if fields and fields[-1] == _ENTRY:
            return int(fields[0], 16)
    msg = f"objdump -t lists no {_ENTRY}"
    raise ToolchainError(msg)


def disassemble(arch: str, data: bytes, address: int) -> list[str]:
    """Disassemble ``data`` as if loaded at ``address``: one ``mnemonic operands`` per line."""
    if arch == "tic6x" and (address % FETCH_PACKET or len(data) % FETCH_PACKET):
        msg = "C674x code disassembles only as whole 32-byte fetch packets (header word last)"
        raise ValueError(msg)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "code.bin"
        path.write_bytes(data)
        listing = _run(
            tool(arch, "objdump"), "-D", "-b", "binary", *ARCH_TOOLS[arch].objdump_flags,
            f"--adjust-vma=0x{address:X}", path,
        )  # fmt: skip
    lines = []
    for line in listing.splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[0].strip().endswith(":"):  # noqa: PLR2004 - addr, bytes, text
            lines.append(" ".join(" ".join(fields[2:]).split()))
    return lines


def snippet(arch: str, address: int, lines: Sequence[str], defsyms: Sequence[str]) -> str:
    """An inline TOML ``asm`` value with locked bytes and assembler version."""
    source = "".join(f"\t{line.strip()}\n" for line in lines)
    symbols = dict(_symbol(d) for d in defsyms)
    data = assemble(arch, source, address, symbols)
    table = ", ".join(f"{name} = 0x{value:X}" for name, value in sorted(symbols.items()))
    return (
        f"{{ arch = {json.dumps(arch)}, asm = {json.dumps(source)}, "
        + (f"symbols = {{ {table} }}, " if symbols else "")
        + f'bytes = "{data.hex()}", assembler = {json.dumps(assembler_version(arch))} }}'
    )


def _symbol(text: str) -> tuple[str, int]:
    name, _, value = text.partition("=")
    return name.strip(), int(value, 0)


def check(paths: Sequence[Path]) -> int:
    """Re-assemble every ``asm`` value in ``paths``; return the number of mismatches."""
    failures = 0
    for path in paths:
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=str(path))
        items = [a for e in patch_set.entries for a in e.assemblies]
        items += [a for s in patch_set.sections for a in s.assemblies]
        for item in items:
            try:
                rebuilt = assemble(item.arch, item.source, item.address, dict(item.symbols))
            except PlacementError as exc:
                failures += 1
                print(f"{path}: 0x{item.address:X} {item.arch}: REFUSED ({exc})")
                continue
            ok = rebuilt == item.data
            failures += not ok
            status = "ok" if ok else f"MISMATCH (assembles to {rebuilt.hex()})"
            print(f"{path}: 0x{item.address:X} {item.arch}: {status}")
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("snippet", help="assemble source lines into a TOML asm value")
    make.add_argument("--arch", choices=sorted(ARCH_TOOLS), required=True)
    make.add_argument("--address", type=lambda text: int(text, 0), required=True)
    make.add_argument("--symbol", action="append", default=[], metavar="NAME=ADDRESS")
    make.add_argument("lines", nargs="+")
    verify = commands.add_parser("check", help="re-assemble asm values in patch sets")
    verify.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.command == "snippet":
        print(snippet(args.arch, args.address, args.lines, args.symbol))
        return 0
    return 1 if check(args.paths) else 0


if __name__ == "__main__":
    sys.exit(main())
