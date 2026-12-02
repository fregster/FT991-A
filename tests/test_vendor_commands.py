"""Collision test for the vendor CAT registry (ADR 0006, ``docs/cat/vendor-commands.md``).

Every registered vendor code must be two upper-case letters with a Y or W prefix, listed
once, and clear of:

* every code in the FT-991A MAIN V02-07 dispatch table: the documented commands in
  ``analysis/cat/commands.yaml`` plus the stubs and undocumented handlers in
  ``analysis/cat/NOTES.md`` section 3;
* the FTDX10 MAIN V01-15 firmware table additions (``analysis/main/cat_dispatch.md`` §6);
* the command lists of the newer radios' CAT manuals checked for ADR 0006.
"""

import re
from pathlib import Path

import pytest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs").is_dir())
REGISTRY = ROOT / "docs" / "cat" / "vendor-commands.md"
CATALOGUE = ROOT / "analysis" / "cat" / "commands.yaml"

#: FT-991A V02-07 codes that the manual does not document (``analysis/cat/NOTES.md`` §3).
FT991A_STUBS = [
    "AN",
    "BG",
    "DP",
    "DS",
    "EM",
    "EN",
    "FK",
    "FR",
    "KC",
    "MK",
    "RF",
    "RO",
    "SF",
    "VF",
    "VS",
]
FT991A_UNDOCUMENTED = ["PE", "VE", "SP", "JP", "ZZ", "E0", "E8"]
#: Codes the FTDX10 V01-15 firmware table adds to the FT-991A set (cat_dispatch.md §6).
FTDX10_FIRMWARE_EXTRA = [
    "AO",
    "AV",
    "BM",
    "CF",
    "EO",
    "FD",
    "FN",
    "KT",
    "MB",
    "SS",
    "ST",
    "SY",
    "VT",
]
#: Command lists of the CAT manuals checked on 2026-12-02 (ADR 0006, Context).
MANUALS = {
    "FTDX101MP/D 2308-L": (
        "AB AC AG AI AM AN AO AV BA BC BD BI BM BP BS BU BY CH CN CO CS CT DA DN DT ED EM "
        "EN EU EX FA FB FN FR FS FT GT ID IF IS KM KP KR KS KY LK LM MA MB MC MD MG ML MR "
        "MS MT MW MX NA NB NL NR OI OS PA PB PC PL PR PS QI QR QS RA RC RD RF RG RI RL RM "
        "RS RT RU SC SD SF SH SM SQ SS ST SV SY TX UL UP VD VG VM VS VT VX XT ZI"
    ),
    "FT-710 2306-C": (
        "AB AC AG AI AM AO AS AV BA BC BD BI BM BP BS BU CF CH CN CO CS CT DA DN DT EX FA "
        "FB FN FT GP GT ID IF IS KM KP KR KS KY LK LM MA MB MC MD MG ML MR MS MT MW MX NA "
        "NB NL NR OI OS PA PB PC PL PR PS QI QR RA RG RI RL RM SC SD SF SH SM SQ SS ST SV "
        "TS TX UP VD VE VG VM VS VX XT ZI"
    ),
    "FTX-1 2508-C": (
        "AB AC AG AI AM AO BA BC BD BI BM BP BS BU CF CH CN CO CS CT DA DN DT EO EX FA FB "
        "FN FR FT GP GT ID IF IS KM KP KR KS KY LK LM MA MB MC MD MG ML MR MS MT MW MX MZ "
        "NA NL OI OS PA PB PC PL PR PS QI QR RA RG RI RL RM SC SD SF SH SM SQ SS ST SV TS "
        "TX UP VD VE VG VM VS VX ZI"
    ),
    "FTDX10 2308-F": (
        "AB AC AG AI AM AO AV BA BC BD BI BM BP BS BU BY CF CH CN CO CS CT DA DN DT ED EM "
        "EN EU EX FA FB FN FT GT ID IF IS KM KP KR KS KY LK LM MA MB MC MD MG ML MR MS MT "
        "MW MX NA NB NL NR OI OS PA PB PC PL PR PS QI QR QS RA RC RD RF RG RI RL RM RS RT "
        "RU SC SD SF SH SM SQ SS ST SV TS TX UL UP VD VG VM VS VX XT ZI"
    ),
    "FT-891 1909-C": (
        "AB AC AG AI AM BA BC BD BI BP BS BU BY CF CH CN CO CS CT DA DN ED EK EU EX FA FB "
        "FS GT ID IF IS KM KP KR KS KY LK LM MA MC MD MG ML MR MS MT MW MX NA NB NL NR OI "
        "OS PA PB PC PL PR PS QI QR QS RA RC RD RG RI RL RM RS RU SC SD SH SM SQ ST SV TS "
        "TX UL UP VD VG VM VX ZI"
    ),
    "FTDX5000 (2010)": (
        "AB AC AG AI AM AN BA BC BD BI BP BS BU BY CA CH CN CO CS CT DA DN DP DS ED EU EX "
        "FA FB FR FS FT GT ID IF IS KM KP KR KS KY LK LM MA MC MD MG MK ML MR MS MW MX NA "
        "NB NL NR OI OS PA PB PC PL PR PS QI QR QS RA RC RD RF RG RI RL RM RO RS RT RU SC "
        "SD SF SH SM SQ SV TS TX UL UP VD VF VG VM VS VX XT ZI"
    ),
}
MANUAL_COUNTS = {
    "FTDX101MP/D 2308-L": 105,
    "FT-710 2306-C": 92,
    "FTX-1 2508-C": 90,
    "FTDX10 2308-F": 102,
    "FT-891 1909-C": 89,
    "FTDX5000 (2010)": 99,
}
_ROW_RE = re.compile(r"^\| `([^`]*)` \|", re.MULTILINE)


def registry_codes() -> list[str]:
    """The codes in the Registry table, in file order."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("## Registry")
    end = text.index("\n## ", start + 1)
    return _ROW_RE.findall(text[start:end])


def documented_codes() -> list[str]:
    return re.findall(r"^  - code: (\S+)$", CATALOGUE.read_text(encoding="utf-8"), re.MULTILINE)


def test_reference_lists_are_complete() -> None:
    documented = documented_codes()
    assert len(documented) == len(set(documented)) == 91
    firmware = set(documented) | set(FT991A_STUBS) | set(FT991A_UNDOCUMENTED)
    assert len(firmware) == 113  # the V02-07 dispatch table (cat_dispatch.md §5)
    for manual, codes in MANUALS.items():
        assert len(set(codes.split())) == MANUAL_COUNTS[manual], manual


def test_registry_has_entries() -> None:
    assert registry_codes()[:1] == ["YI"]


@pytest.mark.parametrize("code", registry_codes())
def test_vendor_code_is_well_formed_and_free(code: str) -> None:
    assert re.fullmatch(r"[YW][A-Z]", code), "two upper-case letters, Y or W prefix (ADR 0006)"
    taken = {
        "FT-991A documented": set(documented_codes()),
        "FT-991A stub": set(FT991A_STUBS),
        "FT-991A undocumented": set(FT991A_UNDOCUMENTED),
        "FTDX10 firmware": set(FTDX10_FIRMWARE_EXTRA),
    } | {manual: set(codes.split()) for manual, codes in MANUALS.items()}
    clashes = [source for source, codes in taken.items() if code in codes]
    assert not clashes, f"{code} collides with {clashes}"


def test_registry_codes_are_unique() -> None:
    codes = registry_codes()
    assert len(codes) == len(set(codes))


def test_no_reference_list_uses_the_vendor_prefixes() -> None:
    every = set(documented_codes()) | set(FT991A_STUBS) | set(FT991A_UNDOCUMENTED)
    every |= set(FTDX10_FIRMWARE_EXTRA)
    for codes in MANUALS.values():
        every |= set(codes.split())
    assert not {c for c in every if c[0] in "YW"}
