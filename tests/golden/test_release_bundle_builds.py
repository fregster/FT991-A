"""Golden test for ``release/products.toml`` (ADR 0008).

Every product builds from its real stock file to the ``output_sha256`` it pins, through a
bundle made by the same code a release uses, and that pin is the image its bench procedure
flashes (the hash appears in the procedure's section 2).
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import known_files, release
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))


def _read(path: str) -> bytes:
    return (ROOT / path).read_bytes()


@pytest.mark.parametrize("product", PRODUCTS, ids=lambda p: p.name)
def test_product_builds_to_its_pin_from_a_bundle(
    firmware_file: Loader, product: release.Product
) -> None:
    base = PatchSet.from_bytes(_read(product.patch_sets[0])).base
    known = next(k for k in known_files.KNOWN_FILES if k.sha256 == base)
    stock = firmware_file(known.name, known.version)
    files = {path: _read(path) for path in product.patch_sets}
    files[release.MANIFEST_NAME] = release.manifest([product], _read, "0.0.0")
    result = release.build_product(release.bundle(files), product.name, stock)
    assert known_files.sha256(result.image) == product.output_sha256
