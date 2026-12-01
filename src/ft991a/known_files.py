"""SHA-256 pins for the firmware files this project knows about.

Builds only ever start from a file listed here with ``origin == "yaesu"``. The repository
contains none of these files; developers download the official release themselves.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Kind(StrEnum):
    """What a known file is."""

    MAIN = "main"
    DSP = "dsp"
    UPDATER = "updater"


class Origin(StrEnum):
    """Who published a known file."""

    YAESU = "yaesu"
    THIRD_PARTY = "third-party"


@dataclass(frozen=True, slots=True)
class KnownFile:
    """A firmware or tool file identified by its SHA-256."""

    sha256: str
    kind: Kind
    origin: Origin
    name: str
    version: str
    note: str


KNOWN_FILES: Final[tuple[KnownFile, ...]] = (
    KnownFile(
        "17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd",
        Kind.MAIN, Origin.YAESU, "AH067_V0207.SFL", "V02.07",
        "Official MAIN firmware, 2024-06-14 (FT-991A_MAIN_V0207_2406).",
    ),
    KnownFile(
        "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5",
        Kind.DSP, Origin.YAESU, "AH067_V0112.dat", "V01.12",
        "Official DSP firmware.",
    ),
    KnownFile(
        "039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24",
        Kind.UPDATER, Origin.YAESU, "YFSW024.exe", "024",
        "Official MAIN firmware updater shipped with V02.07.",
    ),
    KnownFile(
        "8bcd3940fcaa838097c02ee2d06f38c0684a3ce84492025aaa32216336e93095",
        Kind.MAIN, Origin.THIRD_PARTY, "AH067_V0207.SFL", "V02.07+txunlock",
        "Third-party 'FULL TX UNLOCK' (30-50 MHz and 54-56 MHz TX). Not used by this project.",
    ),
    KnownFile(
        "4d600ac2170b7104d1b1ff29d57c11fcd09fc8923377ef9405c3df28b1a58136",
        Kind.DSP, Origin.THIRD_PARTY, "AH067_V0112.dat", "V01.12+dnr-retune",
        "Third-party 'DNR NEWGEN BACKPORT': 9 DNR coefficients retuned, no code change.",
    ),
)  # fmt: skip

_BY_HASH: Final = {known.sha256: known for known in KNOWN_FILES}


def sha256(raw: bytes) -> str:
    """Lower-case hex SHA-256 of ``raw``."""
    return hashlib.sha256(raw).hexdigest()


def identify(raw: bytes) -> KnownFile | None:
    """Return the :class:`KnownFile` matching ``raw``, or ``None`` if it is not pinned."""
    return _BY_HASH.get(sha256(raw))


def is_stock(raw: bytes, kind: Kind) -> bool:
    """True if ``raw`` is an official Yaesu file of the given kind."""
    known = identify(raw)
    return known is not None and known.kind is kind and known.origin is Origin.YAESU
