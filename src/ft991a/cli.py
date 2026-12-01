"""Command-line interface: ``ft991a identify | verify | extract``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from ft991a import __version__, dsp_fw, known_files, main_fw
from ft991a.errors import Ft991aError

if TYPE_CHECKING:
    from collections.abc import Sequence


def _is_sfl(raw: bytes) -> bool:
    return raw.startswith(b";")


def _identify(path: Path) -> int:
    known = known_files.identify(path.read_bytes())
    if known is None:
        print(f"{path}: unknown (not a pinned file)")
        return 1
    print(f"{path}: {known.origin} {known.kind} {known.name} {known.version} - {known.note}")
    return 0


def _verify(path: Path) -> int:
    raw = path.read_bytes()
    if _is_sfl(raw):
        main = main_fw.MainFirmware.from_bytes(raw)
        roundtrip = main.to_bytes() == raw
        print(f"{path}: MAIN ok, CHECK SUM {main.computed_checksum():08X}, roundtrip {roundtrip}")
    else:
        dsp = dsp_fw.DspFirmware.from_bytes(raw)
        roundtrip = dsp.to_bytes() == raw
        print(
            f"{path}: DSP ok, checksum {dsp_fw.checksum(raw):08X}, "
            f"entry 0x{dsp.entry_point:08X}, {len(dsp.sections)} sections, roundtrip {roundtrip}"
        )
        for section in dsp.sections:
            print(f"  0x{section.load_address:08X}..0x{section.end:08X}  {len(section.data):#x}")
    return 0 if roundtrip else 1


def _extract(path: Path, out: Path) -> int:
    raw = path.read_bytes()
    if _is_sfl(raw):
        out.write_bytes(main_fw.MainFirmware.from_bytes(raw).image())
    else:
        dsp = dsp_fw.DspFirmware.from_bytes(raw)
        flat = bytearray(dsp_fw.L2_END - dsp_fw.L2_START)
        for section in dsp.sections:
            offset = section.load_address - dsp_fw.L2_START
            flat[offset : offset + len(section.data)] = section.data
        out.write_bytes(bytes(flat))
    print(f"wrote {out} (local use only: never commit decoded images)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser (exposed for testing and documentation)."""
    parser = argparse.ArgumentParser(prog="ft991a", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    identify = commands.add_parser("identify", help="identify files by pinned SHA-256")
    identify.add_argument("files", nargs="+", type=Path)

    verify = commands.add_parser(
        "verify", help="validate structure and checksums, and check byte-exact re-encoding"
    )
    verify.add_argument("files", nargs="+", type=Path)

    extract = commands.add_parser(
        "extract", help="write the flat memory image (MAIN: 512 KiB flash; DSP: 256 KiB L2)"
    )
    extract.add_argument("file", type=Path)
    extract.add_argument("out", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit status."""
    args = build_parser().parse_args(argv)
    try:
        if args.command == "extract":
            return _extract(args.file, args.out)
        handler = _identify if args.command == "identify" else _verify
        return max(handler(path) for path in args.files)
    except (Ft991aError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
