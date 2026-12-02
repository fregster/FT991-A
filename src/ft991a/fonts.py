"""The vendored OFL fonts that generated TFT images draw with (ADR 0009).

Each font is pinned by SHA-256. The files live under ``assets/fonts/`` in the repository
(not in the wheel) with their licence; see ``assets/fonts/saira/README.md``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a import glyphs
from ft991a.errors import FormatError

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path


@dataclass(frozen=True)
class FontFile:
    """A pinned font: its name in patch sets, its path under the repository root, its hash."""

    name: str
    path: str
    sha256: str


FONTS: Final = (
    FontFile(
        "saira-italic",
        "assets/fonts/saira/Saira-Italic.ttf",
        "15d791a2fa34e78359162c064cc8c6a123bed7b3c4f3a9ece5614cb6a776f403",
    ),
    FontFile(
        "saira-medium",
        "assets/fonts/saira/Saira-Medium.ttf",
        "ae6f6306d708cffea60df1cf98940ebef1036740d918dc6466d4735048c950d7",
    ),
    FontFile(
        "saira-semicondensed-italic",
        "assets/fonts/saira/SairaSemiCondensed-Italic.ttf",
        "9810606edfea37a104441f0bb096640c53215d7879135510db7903e4ee29d647",
    ),
    FontFile(
        "saira-condensed-italic",
        "assets/fonts/saira/SairaCondensed-Italic.ttf",
        "d8e7229bd960c892ca400217a28a10083c5f2cf6e931b6fe85b4355bac05a2b9",
    ),
)
_BY_NAME: Final = {font.name: font for font in FONTS}


def pinned(name: str) -> FontFile:
    """The pin for font ``name``.

    Raises:
        FormatError: ``name`` is not pinned.
    """
    if name not in _BY_NAME:
        msg = f"font {name!r} is not pinned (known: {', '.join(sorted(_BY_NAME))})"
        raise FormatError(msg)
    return _BY_NAME[name]


def parse(name: str, raw: bytes) -> glyphs.Font:
    """The pinned font ``name`` from ``raw``.

    Raises:
        FormatError: ``name`` is not pinned, or ``raw`` is not the pinned file.
    """
    pin = pinned(name)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != pin.sha256:
        msg = f"{pin.path} has SHA-256 {digest}, not the pinned {pin.sha256}"
        raise FormatError(msg)
    return glyphs.Font.from_bytes(raw)


def load(root: Path, names: Iterable[str]) -> dict[str, glyphs.Font]:
    """Read and check the fonts ``names`` from under the repository ``root``.

    Raises:
        FormatError: a name is not pinned, or a file differs from its pin.
        OSError: a file cannot be read.
    """
    return {
        name: parse(name, (root / pinned(name).path).read_bytes()) for name in sorted(set(names))
    }
