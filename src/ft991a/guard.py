"""Pre-commit guard: refuse to commit firmware images, flashers or decoded dumps.

A ``.gitignore`` alone does not stop ``git add -f`` or a renamed file, so this hook
checks content as well as names. See ``docs/adr/0001-no-vendor-binaries.md``.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a import known_files

if TYPE_CHECKING:
    from collections.abc import Sequence

FORBIDDEN_SUFFIXES: Final = frozenset(
    {".sfl", ".dat", ".exe", ".dll", ".mot", ".srec", ".s19", ".s28", ".s37", ".bin", ".hex"}
    | {".ips", ".bps", ".ups"}
)
#: Binary patch formats: a patch for Yaesu firmware carries Yaesu bytes.
_PATCH_MAGIC: Final = (b"PATCH", b"BPS1", b"UPS1")
#: 512 or more bytes written as hex: firmware or image bytes, not a reviewable change. Image
#: hashes (64 hex digits) and short instruction patches stay well below this.
HEX_RUN_BYTES: Final = 512
_HEX_RUN: Final = re.compile(rb"(?:[0-9A-Fa-f]{2}[ \t]?){%d}" % HEX_RUN_BYTES)
#: Except the ``bytes`` of an assembly record (``{ arch, asm, ..., bytes }`` on one line): that
#: is our own code, and tests/test_assembler.py re-assembles every committed one from its asm.
_ASSEMBLED: Final = re.compile(rb'(\basm = "[^\n]*?\bbytes = ")[0-9A-Fa-f]*"')
MAX_BYTES: Final = 256 * 1024
#: Generated text files that may legitimately exceed MAX_BYTES (content checks still apply).
SIZE_EXEMPT_NAMES: Final = frozenset({"uv.lock"})
_SNIFF_BYTES: Final = 4096


def reasons(path: Path) -> list[str]:
    """Return why ``path`` must not be committed (an empty list means it is fine)."""
    found: list[str] = []
    if path.suffix.lower() in FORBIDDEN_SUFFIXES:
        found.append(f"forbidden file type {path.suffix!r}")
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES and path.name not in SIZE_EXEMPT_NAMES:
        found.append(f"larger than {MAX_BYTES} bytes")
    if known_files.identify(raw) is not None:
        found.append("matches a pinned firmware/tool SHA-256")
    head = raw[:_SNIFF_BYTES]
    if head.startswith(b"MZ"):
        found.append("looks like a Windows executable")
    if head.startswith(b"; **") and b"[CHECK SUM]" in head:
        found.append("looks like a Yaesu .SFL firmware file")
    if _looks_like_dsp_container(raw):
        found.append("looks like a DSP .dat container")
    if head.startswith(_PATCH_MAGIC):
        found.append("looks like an IPS, BPS or UPS binary patch")
    if _HEX_RUN.search(_ASSEMBLED.sub(rb'\1"', raw)):
        found.append(
            f"holds {HEX_RUN_BYTES} or more bytes written as hex (commit image hashes, not bytes)"
        )
    return found


def _looks_like_dsp_container(raw: bytes) -> bool:
    min_container = 16
    if len(raw) < min_container:
        return False
    size = int.from_bytes(raw[0:4], "little")
    stored = int.from_bytes(raw[4:8], "little")
    return size == len(raw) and stored == sum(raw[8:]) & 0xFFFFFFFF


def main(argv: Sequence[str] | None = None) -> int:
    """Check each path given on the command line; return 1 if any must not be committed."""
    paths = sys.argv[1:] if argv is None else list(argv)
    status = 0
    for name in paths:
        path = Path(name)
        if not path.is_file():
            continue
        for reason in reasons(path):
            print(f"{name}: {reason}", file=sys.stderr)
            status = 1
    if status:
        print(
            "Refusing to commit: firmware and flashers never enter this repository "
            "(docs/adr/0001-no-vendor-binaries.md).",
            file=sys.stderr,
        )
    return status
