"""Check that every ``[[section]]`` hex ``data`` in the patch sets is code we rebuilt.

The guard lets a patch set carry its new sections' bytes as hex (``src/ft991a/guard.py``).
This check closes the gap that leaves: a section's bytes must come from our own source,
rebuilt in the same run. Each section whose ``data`` is a hex string (an ``asm`` value is
re-assembled by ``assemble.py check`` instead) must be one of:

* **rebuilt**: byte for byte the ``.bin`` that ``dsp/target/build.sh`` just built for an
  image under ``dsp/target/``, at that image's load address, with the SHA-256, size and
  address of the image's committed pin (``<image>/<image>.sha256``);
* **zero fill**: every byte zero (padding up to an alignment boundary);
* **a short table**: at most :data:`SHORT_TABLE` bytes (pointer words, a descriptor),
  small enough to review by eye in the patch set's diff.

Anything else fails: a section of non-zero bytes that no committed source rebuilds to.

    uv run python tools/toolchain/check_sections.py patches/**/*.toml

Run ``dsp/target/build.sh <image>`` for every image first (the ``rebuild`` workflow does);
the built ``.bin`` files are read from ``build/dsp-target/<image>/``.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a.patchset import PatchSet

if TYPE_CHECKING:
    from collections.abc import Sequence

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
#: The largest non-zero section accepted without a source that rebuilds it.
SHORT_TABLE: Final = 64
_PIN: Final = re.compile(
    r"^(?P<sha256>[0-9a-f]{64})  (?P<name>\S+)\.bin  (?P<size>\d+) bytes at "
    r"(?P<address>0x[0-9a-f]+)  gcc \S+ binutils \S+$"
)


@dataclass(frozen=True, slots=True)
class Image:
    """A ``dsp/target`` image: its pin, and the bytes this run built (``None``: not built)."""

    name: str
    sha256: str
    size: int
    address: int
    built: bytes | None


def images(sources: Path, build: Path) -> list[Image]:
    """Every pinned image under ``sources``, with its built bytes from ``build`` if present.

    Raises:
        ValueError: a pin file is not one line in the format ``build.sh`` writes.
    """
    found = []
    for pin in sorted(sources.glob("*/*.sha256")):
        name = pin.parent.name
        if pin.stem != name:
            continue
        match = _PIN.fullmatch(pin.read_text(encoding="utf-8").strip())
        if match is None or match["name"] != name:
            msg = f"{pin}: not a build.sh pin line"
            raise ValueError(msg)
        binary = build / name / f"{name}.bin"
        found.append(
            Image(
                name=name,
                sha256=match["sha256"],
                size=int(match["size"]),
                address=int(match["address"], 16),
                built=binary.read_bytes() if binary.is_file() else None,
            )
        )
    return found


def verdict(address: int, data: bytes, known: Sequence[Image]) -> tuple[bool, str]:
    """Whether a section of ``data`` at ``address`` is accepted, and why."""
    digest = hashlib.sha256(data).hexdigest()
    for image in known:
        if (image.sha256, image.size, image.address) != (digest, len(data), address):
            continue
        if image.built is None:
            return False, f"matches the {image.name} pin, but {image.name} was not built"
        if image.built != data:
            return False, f"matches the {image.name} pin, but the rebuilt bytes differ"
        return True, f"rebuilt from dsp/target/{image.name} (sha256 {digest})"
    if not any(data):
        return True, "zero fill"
    if len(data) <= SHORT_TABLE:
        return True, f"short table, reviewed in the diff: {data.hex()}"
    return False, f"{len(data)} bytes (sha256 {digest}) that no dsp/target image rebuilds to"


def check(paths: Sequence[Path], known: Sequence[Image]) -> int:
    """Print a verdict for every hex section in ``paths``; return the number refused."""
    failures = 0
    for path in paths:
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=str(path))
        for section in patch_set.sections:
            if section.assemblies:
                continue  # an asm value: assemble.py check re-assembles it
            ok, why = verdict(section.address, section.data, known)
            failures += not ok
            print(f"{path}: section 0x{section.address:X}: {'ok' if ok else 'REFUSED'}: {why}")
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("paths", nargs="+", type=Path, help="patch-set TOML files")
    parser.add_argument("--sources", type=Path, default=REPO_ROOT / "dsp" / "target")
    parser.add_argument("--build", type=Path, default=REPO_ROOT / "build" / "dsp-target")
    args = parser.parse_args(argv)
    failures = check(args.paths, images(args.sources, args.build))
    if failures:
        print(f"{failures} section(s) refused", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
