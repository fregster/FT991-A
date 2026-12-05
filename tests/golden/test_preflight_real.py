"""``ft991a preflight`` on real builds: every shipped patch set's image passes.

The TFT waterfall builds (with and without the bench window overlay) pass every check;
check T6 warns, as expected, on literals of 0x00000000 that new palette data decodes to
(``display_options.md`` section 12: such small constants are not refused). A byte changed
in the TFT flash driver, or an image that is not the rebuild, fails.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import preflight
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from ft991a.preflight import Status

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
PATCHES = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir()) / "patches"

CASES = {
    "tft-waterfall": (("TFT_AH067M_V02-00.bin", "V02.00"), ["tft-waterfall/tft-waterfall.toml"]),
    "tft-waterfall+bench-window": (
        ("TFT_AH067M_V02-00.bin", "V02.00"),
        ["tft-waterfall/tft-waterfall.toml", "tft-waterfall/bench-window.toml"],
    ),
    "scope-spans": (("AH067_V0207.SFL", "V02.07"), ["scope-spans/scope-spans.toml"]),
    "dnr-v2a": (("AH067_V0112.dat", "V01.12"), ["dnr-v2a/dnr-v2a.toml"]),
}


def load(paths: list[str]) -> list[PatchSet]:
    return [PatchSet.from_bytes((PATCHES / p).read_bytes(), source=p) for p in paths]


@pytest.mark.parametrize("case", sorted(CASES))
def test_shipped_builds_pass(firmware_file: Loader, case: str) -> None:
    (name, version), paths = CASES[case]
    stock = firmware_file(name, version)
    sets = load(paths)
    result = apply_patch_sets(stock, sets)
    report = preflight.run(result.image, stock, sets, result.manifest)
    assert report.passed
    warned = {c.ident for c in report.checks if c.status is Status.WARN}
    assert warned == ({"T6"} if case.startswith("tft") else set())
    if warned:
        t6 = next(c.detail for c in report.checks if c.ident == "T6")
        # Ramps v2 (2026-12-05) has 14 palette words that decode to such literals.
        assert t6.startswith("14 new, review each: ")
        assert t6.count("loads 0x00000000 (literal at") == 14


def test_tampered_tft_images_fail(firmware_file: Loader) -> None:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = load(CASES["tft-waterfall"][1])
    result = apply_patch_sets(stock, sets)
    driver = 0x2B00
    image = result.image[:driver] + b"\x00" + result.image[driver + 1 :]
    report = preflight.run(image, stock, sets, result.manifest)
    failed = {c.ident for c in report.checks if c.status is Status.FAIL}
    assert failed == {"G2", "G3", "G4", "T3"}
