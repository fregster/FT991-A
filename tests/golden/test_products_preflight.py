"""``ft991a preflight`` on every product in ``release/products.toml``.

Preflight is a bench-gate item: each image a release offers must pass every check
(warnings allowed) before anyone flashes it. Every product is built from its real stock
file exactly as listed, with the pinned fonts its ``[[generated]]`` images draw with.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import fonts, known_files, preflight, release
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))


@pytest.mark.parametrize("product", PRODUCTS, ids=lambda p: p.name)
def test_every_product_passes_preflight(firmware_file: Loader, product: release.Product) -> None:
    sets = [PatchSet.from_bytes((ROOT / p).read_bytes(), source=p) for p in product.patch_sets]
    known = next(k for k in known_files.KNOWN_FILES if k.sha256 == sets[0].base)
    stock = firmware_file(known.name, known.version)
    loaded = fonts.load(ROOT, [f.name for f in release.fonts_used(sets)])
    result = apply_patch_sets(stock, sets, loaded)
    assert known_files.sha256(result.image) == product.output_sha256
    report = preflight.run(result.image, stock, sets, result.manifest, loaded)
    failed = [f"{c.ident}: {c.detail}" for c in report.checks if c.status is preflight.Status.FAIL]
    assert failed == []
    assert report.passed
