"""Pre-commit guard: refuse to commit firmware images, flashers or decoded dumps.

A ``.gitignore`` alone does not stop ``git add -f`` or a renamed file, so this hook
checks content as well as names. See ``docs/adr/0001-no-vendor-binaries.md``.
"""

from __future__ import annotations

import re
import sys
from functools import partial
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
#: Except the ``bytes`` of an assembly record (``{ arch, asm, ..., bytes }`` on one line) in a
#: patch set (``patches/**/*.toml``): our own code, which tests/test_assembler.py re-assembles
#: from its asm where binutils is installed. The exemption is capped, so a record cannot
#: smuggle a firmware-sized blob past the hex rule where that test is skipped (as in CI).
_ASSEMBLED: Final = re.compile(rb'(\basm = "[^\n]*?\bbytes = ")([0-9A-Fa-f]*)"')
#: The largest assembly record the exemption covers (dnr-v2b-nlms's 1,408 bytes is the largest now).
ASM_BYTES_MAX: Final = 4096
#: And a new section's ``data = "<hex>"`` in a patch set: our own compiled C (ADR 0007), whose
#: bytes ``dsp/target/build.sh`` re-derives against a pinned SHA-256. Capped the same way.
_SECTION_DATA: Final = re.compile(rb'(?m)^(data = ")([0-9A-Fa-f]*)"')
#: The largest section ``data`` exempted (dnr-v2b-canary's 11,748 bytes is the largest now).
SECTION_BYTES_MAX: Final = 32 * 1024
#: ``(pattern, cap in bytes, what)``: the hex a patch set may hold, each kind up to its cap.
_EXEMPT: Final = (
    (_ASSEMBLED, ASM_BYTES_MAX, "an assembly record"),
    (_SECTION_DATA, SECTION_BYTES_MAX, "section data"),
)
#: A patch entry's ``expected`` spells out stock bytes, so it is kept short: a longer one is
#: refused here, before any exemption, in favour of ``expected_sha256`` (their SHA-256).
#: Equal to :data:`ft991a.patchset.EXPECTED_MAX`, which the parser enforces for every form.
EXPECTED_HEX_MAX: Final = 32
_EXPECTED_LINE: Final = re.compile(rb"(?m)^expected[ \t]*=[^\n]*")
_HEX_STRING: Final = re.compile(rb'"([0-9A-Fa-f \t]+)"')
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
    found += _hex_reasons(path, raw)
    return found


def _hex_reasons(path: Path, raw: bytes) -> list[str]:
    found = []
    if _is_patch_set(path):
        found += _expected_reasons(raw)
        for pattern, cap, what in _EXEMPT:
            for match in pattern.finditer(raw):
                size = len(match[2]) // 2
                if size > cap:
                    line = raw.count(b"\n", 0, match.start()) + 1
                    found.append(
                        f"line {line}: {what} of {size} bytes, more than the {cap} the hex "
                        "rule exempts"
                    )
            raw = pattern.sub(partial(_strip, cap), raw)
    if _HEX_RUN.search(raw):
        found.append(
            f"holds {HEX_RUN_BYTES} or more bytes written as hex (commit image hashes, not bytes)"
        )
    return found


def _expected_reasons(raw: bytes) -> list[str]:
    """Refuse an ``expected`` that writes more than EXPECTED_HEX_MAX stock bytes as hex."""
    found = []
    for line in _EXPECTED_LINE.finditer(raw):
        for string in _HEX_STRING.finditer(line[0]):
            size = len(re.sub(rb"[ \t]", b"", string[1])) // 2
            if size > EXPECTED_HEX_MAX:
                number = raw.count(b"\n", 0, line.start()) + 1
                found.append(
                    f"line {number}: expected spells out {size} stock bytes as hex, more than "
                    f"{EXPECTED_HEX_MAX}: give expected_sha256 (their SHA-256) instead"
                )
    return found


def _strip(cap: int, match: re.Match[bytes]) -> bytes:
    """Drop the hex of a record within ``cap`` bytes; keep a larger one for the hex rule."""
    return match[0] if len(match[2]) > 2 * cap else match[1] + b'"'


def _is_patch_set(path: Path) -> bool:
    """A ``.toml`` under ``patches/`` at the repository root (pre-commit passes such paths)."""
    return not path.is_absolute() and path.parts[0] == "patches" and path.suffix == ".toml"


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
