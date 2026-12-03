"""Golden test for ``release/products.toml`` (ADR 0008).

Every product builds from its real stock file to the ``output_sha256`` it pins, through a
bundle made by the same code a release uses, and that pin is the image its bench procedure
flashes (the hash appears in the procedure's section 2).
"""

from collections.abc import Callable
from pathlib import Path

import combined_pins
import pytest

from ft991a import build, fonts, known_files, release, tft_generated
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))


def _read(path: str) -> bytes:
    return (ROOT / path).read_bytes()


def _maybe(path: str) -> bytes | None:
    return _read(path) if (ROOT / path).is_file() else None


def _bundle(product: release.Product) -> bytes:
    """The bundle a release of ``product`` ships: the same files, fonts included."""
    files = {path: _read(path) for path in release.bundle_paths([product], _maybe)}
    files[release.MANIFEST_NAME] = release.manifest([product], _read, "0.0.0")
    return release.bundle(files)


@pytest.mark.parametrize("product", PRODUCTS, ids=lambda p: p.name)
def test_product_builds_to_its_pin_from_a_bundle(
    firmware_file: Loader, product: release.Product
) -> None:
    base = PatchSet.from_bytes(_read(product.patch_sets[0])).base
    known = next(k for k in known_files.KNOWN_FILES if k.sha256 == base)
    stock = firmware_file(known.name, known.version)
    result = release.build_product(_bundle(product), product.name, stock)
    assert known_files.sha256(result.image) == product.output_sha256


#: New-layout's pins (``patches/scope-layout/new-layout.md``), which draw with pinned fonts.
NEW_LAYOUT = combined_pins.section("new-layout")


@pytest.mark.parametrize(
    "paths", list(NEW_LAYOUT), ids=lambda paths: "+".join(p.stem for p in paths)
)
def test_generated_images_build_from_the_bundle_alone(
    firmware_file: Loader, paths: tuple[Path, ...]
) -> None:
    """ADR 0010: the bundle carries the pinned fonts, so it needs no repository checkout."""
    product = release.Product(
        "probe",
        "0.0.0",
        "d",
        known_files.Kind.DISPLAY,
        tuple(p.relative_to(ROOT).as_posix() for p in paths),
        NEW_LAYOUT[paths],
        (),
        (),
    )
    bundle = _bundle(product)
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    result = release.build_product(bundle, "probe", stock)
    assert known_files.sha256(result.image) == NEW_LAYOUT[paths]


BUNDLES = PRODUCTS


@pytest.mark.parametrize("product", BUNDLES, ids=lambda p: p.name)
def test_bundle_builds_to_its_pin_in_any_order(
    firmware_file: Loader, product: release.Product
) -> None:
    """``build`` refuses overlapping patch sets, so a bundle that builds has none; the
    reversed order giving the same image shows that no part depends on another's bytes."""
    base = PatchSet.from_bytes(_read(product.patch_sets[0])).base
    known = next(k for k in known_files.KNOWN_FILES if k.sha256 == base)
    stock = firmware_file(known.name, known.version)
    sets = [PatchSet.from_bytes(_read(p), source=p) for p in reversed(product.patch_sets)]
    used = {
        name
        for patch_set in sets
        for image in patch_set.images
        if image.generator is not None
        for name in tft_generated.fonts_used(image.generator)
    }
    image = build.apply_patch_sets(stock, sets, fonts.load(ROOT, sorted(used))).image
    assert known_files.sha256(image) == product.output_sha256
