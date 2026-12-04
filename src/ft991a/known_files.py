"""SHA-256 pins for the firmware files this project knows about.

Builds only ever start from an FT-991A file listed here with ``origin == "yaesu"``
**and** ``provenance_verified``: its hash has been matched against a file downloaded
directly from Yaesu. Files of other radios (``model``) are pinned for analysis only. The
repository contains none of these files; developers download the official releases
themselves.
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
    DISPLAY = "display"
    UPDATER = "updater"
    #: FPGA configuration (the ``SR`` file of the FTDX10, FTDX101 and FTX-1).
    SDR = "sdr"
    #: The audio processor (``AD``): the FTDX10's Renesas RX AF CPU, the FTDX101's C674x AF DSP.
    AF_CPU = "af-cpu"
    #: The controller of an accessory such as the SPA-1 amplifier (``CR``).
    ACCESSORY = "accessory"


class Model(StrEnum):
    """The product a known file belongs to. Only FT-991A files can be build bases."""

    FT991A = "FT-991A"
    FTDX10 = "FTDX10"
    FTDX101 = "FTDX101"
    FTX1 = "FTX-1"
    SPA1 = "SPA-1"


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
    provenance_verified: bool
    model: Model = Model.FT991A


KNOWN_FILES: Final[tuple[KnownFile, ...]] = (
    KnownFile(
        "17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd",
        Kind.MAIN, Origin.YAESU, "AH067_V0207.SFL", "V02.07",
        "Official MAIN firmware, 2024-06-14 (FT-991A_MAIN_V0207_2406).",
        provenance_verified=True,
    ),
    KnownFile(
        "56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5",
        Kind.DSP, Origin.YAESU, "AH067_V0112.dat", "V01.12",
        "Official DSP firmware (yaesu.com 'FT-991A DSP Firmware Version 01-12.zip').",
        provenance_verified=True,
    ),
    KnownFile(
        "039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24",
        Kind.UPDATER, Origin.YAESU, "YFSW024.exe", "024",
        "Official MAIN firmware updater shipped with V02.07.",
        provenance_verified=True,
    ),
    KnownFile(
        "07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95",
        Kind.UPDATER, Origin.YAESU, "FW-DSP.exe", "2.1.0.3",
        "Official DSP firmware updater shipped with DSP V01.12.",
        provenance_verified=True,
    ),
    KnownFile(
        "7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4",
        Kind.DISPLAY, Origin.YAESU, "TFT_AH067M_V02-00.bin", "V02.00",
        "Official TFT (touch display) firmware (yaesu.com 'FT-991A_TFW_V0200.zip').",
        provenance_verified=True,
    ),
    KnownFile(
        "56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a",
        Kind.UPDATER, Origin.YAESU, "TFW.exe", "V02.00",
        "Official TFT firmware updater shipped with TFT V02.00.",
        provenance_verified=True,
    ),
    KnownFile(
        "8bcd3940fcaa838097c02ee2d06f38c0684a3ce84492025aaa32216336e93095",
        Kind.MAIN, Origin.THIRD_PARTY, "AH067_V0207.SFL", "V02.07+txunlock",
        "Third-party 'FULL TX UNLOCK': always-on 30-50 MHz and 54-56 MHz TX. Reference only;"
        " the project's extended TX is an opt-in menu item instead (docs/PROGRAM.md).",
        provenance_verified=True,
    ),
    KnownFile(
        "4d600ac2170b7104d1b1ff29d57c11fcd09fc8923377ef9405c3df28b1a58136",
        Kind.DSP, Origin.THIRD_PARTY, "AH067_V0112.dat", "V01.12+dnr-retune",
        "Third-party 'DNR NEWGEN BACKPORT': the FTDX10 IFDSP V01.20 DNR tables, copied with three "
        "entries missed and without the FTDX10's -10 dB DNR input scaling; no code change.",
        provenance_verified=True,
    ),
    KnownFile(
        "6d04cc11a1f5531212be85da2238d47767920d6a3d11365907f58404466202eb",
        Kind.MAIN, Origin.YAESU, "FTDX10_MAIN_V0115.SFL", "V01.15",
        "FTDX10 MAIN CPU firmware (Renesas H8SX S-records)."
        " From Yaesu's FTDX10 update of 2024-02; analysis only.",
        provenance_verified=False, model=Model.FTDX10,
    ),
    KnownFile(
        "9475d929979c006dacea54e09d63800ccc66da85c46f67bc9d873c273a2de678",
        Kind.DSP, Origin.YAESU, "FTDX10_IFDSP_V0120.SFL", "V01.20",
        "FTDX10 IF DSP firmware (TI C674x, AIS boot image), the FT-991A DSP code base."
        " From Yaesu's FTDX10 update of 2024-02; analysis only.",
        provenance_verified=False, model=Model.FTDX10,
    ),
    KnownFile(
        "6692d93e285705bc4d4c32c6f0ab75104b0fa0cc91cde3f818696160f8c68222",
        Kind.DISPLAY, Origin.YAESU, "FTDX10_DISPLAY_V0106.SFL", "V01.06",
        "FTDX10 panel CPU firmware (ARM)."
        " From Yaesu's FTDX10 update of 2024-02; analysis only.",
        provenance_verified=False, model=Model.FTDX10,
    ),
    KnownFile(
        "63bc8a5f30554754106ffe7b8cbc803933fc854406e5bf3f1fa00764c319de11",
        Kind.AF_CPU, Origin.YAESU, "FTDX10_AFCPU_V0100.SFL", "V01.00",
        "FTDX10 AF CPU firmware (Renesas RX)."
        " From Yaesu's FTDX10 update of 2024-02; analysis only.",
        provenance_verified=False, model=Model.FTDX10,
    ),
    KnownFile(
        "57c7765edeb738588938ef194507786b5f1b89df4a7476d029067cda866c43fa",
        Kind.SDR, Origin.YAESU, "FTDX10_SDR_V0100.SFL", "V01.00",
        "FTDX10 SDR FPGA configuration (Xilinx XC7A50T)."
        " From Yaesu's FTDX10 update of 2024-02; analysis only.",
        provenance_verified=False, model=Model.FTDX10,
    ),
    KnownFile(
        "222e2c8062350d3227654f0d4d9bf057fe71dd34387607ed4e9117ed2c6bf2cb",
        Kind.MAIN, Origin.YAESU, "FTDX101_MAIN_V0128.SFL", "V01.28",
        "FTDX101 MAIN CPU firmware (S-records)."
        " From Yaesu's FTDX101 update of 2025-11; analysis only.",
        provenance_verified=False, model=Model.FTDX101,
    ),
    KnownFile(
        "8da1fec4d4b02c4968a5c9d46546de7b5d27404e4522a6232dc1c2bd51f9de56",
        Kind.DSP, Origin.YAESU, "FTDX101_IFDSP_V0120.SFL", "V01.20",
        "FTDX101 IF DSP firmware (TI C674x); its body is byte-identical to FTDX10 IFDSP V01.20."
        " From Yaesu's FTDX101 update of 2025-11; analysis only.",
        provenance_verified=False, model=Model.FTDX101,
    ),
    KnownFile(
        "ccb489d0334e42876f7d0370386bf98f822061aad1eb9021c4285d9e9570713f",
        Kind.AF_CPU, Origin.YAESU, "FTDX101_AFDSP_V0100.SFL", "V01.00",
        "FTDX101 AF DSP firmware (TI C674x, AIS boot image)."
        " From Yaesu's FTDX101 update of 2025-11; analysis only.",
        provenance_verified=False, model=Model.FTDX101,
    ),
    KnownFile(
        "e147323278267cd87d46d3e19bf0ff415a379e87606fd06be819dd262cca88c4",
        Kind.DISPLAY, Origin.YAESU, "FTDX101_DISPLAY_V0151.SFL", "V01.51",
        "FTDX101 panel CPU firmware (ARM), runs the SD-card update."
        " From Yaesu's FTDX101 update of 2025-11; analysis only.",
        provenance_verified=False, model=Model.FTDX101,
    ),
    KnownFile(
        "1b18fb0988de0750b5e045b77eca24a3ba2d488d0acc7e7cfd8c75009f1682d5",
        Kind.SDR, Origin.YAESU, "FTDX101_SDR_V0208.SFL", "V02.08",
        "FTDX101 SDR FPGA configuration (Xilinx XC7A50T)."
        " From Yaesu's FTDX101 update of 2025-11; analysis only.",
        provenance_verified=False, model=Model.FTDX101,
    ),
    KnownFile(
        "de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c",
        Kind.MAIN, Origin.YAESU, "FTX-1_MAIN_V0113.SFL", "V01.13",
        "FTX-1 MAIN CPU firmware (Renesas RX)."
        " From Yaesu's FTX-1 update of 2026-08-28; analysis only.",
        provenance_verified=False, model=Model.FTX1,
    ),
    KnownFile(
        "477afb2ae9f8d04ed5c7f1036eb7f84e23c98593edc9458db14be6351335f3e0",
        Kind.DSP, Origin.YAESU, "FTX-1_IFDSP_V0110.SFL", "V01.10",
        "FTX-1 IF DSP firmware (NXP RT600: Cortex-M33 and HiFi4)."
        " From Yaesu's FTX-1 update of 2026-08-28; analysis only.",
        provenance_verified=False, model=Model.FTX1,
    ),
    KnownFile(
        "962fda27ae2f0a0deedb039b868a545ef0f6736b686c266e19f231dbe3973bba",
        Kind.DISPLAY, Origin.YAESU, "FTX-1_DISPLAY_V0110.SFL", "V01.10",
        "FTX-1 display CPU firmware (ARM Cortex-A9), runs the SD-card update."
        " From Yaesu's FTX-1 update of 2026-08-28; analysis only.",
        provenance_verified=False, model=Model.FTX1,
    ),
    KnownFile(
        "9fdb649314b6509e06386d2d5d85223043cad41f8f54e7991a97f1424327aa77",
        Kind.SDR, Origin.YAESU, "FTX-1_SDR_V0106.SFL", "V01.06",
        "FTX-1 SDR FPGA configuration (Xilinx bitstream)."
        " From Yaesu's FTX-1 update of 2026-08-28; analysis only.",
        provenance_verified=False, model=Model.FTX1,
    ),
    KnownFile(
        "5133a71231607819f3622b26d555edb54127b08fe16fa152b8c4c11d660c7a98",
        Kind.ACCESSORY, Origin.YAESU, "SPA-1_CTRL_V0114.SFL", "V01.14",
        "SPA-1 amplifier control CPU firmware (shipped with the FTX-1)."
        " From Yaesu's FTX-1 update of 2026-08-28; analysis only.",
        provenance_verified=False, model=Model.SPA1,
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
    """True if ``raw`` is a pinned Yaesu FT-991A file of this kind (provenance aside)."""
    known = identify(raw)
    return (
        known is not None
        and known.kind is kind
        and known.origin is Origin.YAESU
        and known.model is Model.FT991A
    )


def is_verified_stock(raw: bytes, kind: Kind) -> bool:
    """True if ``raw`` is a Yaesu file of the given kind whose provenance has been verified."""
    known = identify(raw)
    return is_stock(raw, kind) and known is not None and known.provenance_verified
