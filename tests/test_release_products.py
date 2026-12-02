"""``release/products.toml`` loads, and nothing but missing bench logs keeps it from release."""

from pathlib import Path

from ft991a import release

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))


def _read(path: str) -> bytes | None:
    file = ROOT / path
    return file.read_bytes() if file.is_file() else None


def test_products_are_listed() -> None:
    assert {p.name for p in PRODUCTS} >= {"dnr-v2a", "scope-spans", "tft-waterfall"}


def test_every_product_names_a_bench_procedure_whose_section_2_pins_its_image() -> None:
    for product in PRODUCTS:
        assert product.bench, product.name
        pinned = "".join((ROOT / f"docs/bench/{b}.md").read_text("utf-8") for b in product.bench)
        assert product.output_sha256 in pinned, product.name


def test_only_bench_logs_are_missing() -> None:
    logs = {p.name: p.read_text("utf-8") for p in (ROOT / "docs/bench/logs").glob("*.md")}
    for problem in release.problems(PRODUCTS, _read, logs):
        assert "no bench log of" in problem, problem


def test_documents_exist() -> None:
    for document in release.DOCUMENTS:
        assert (ROOT / document).is_file(), document


def test_each_chip_has_a_bundle_holding_every_feature_of_that_chip() -> None:
    bundles = {p.target: p for p in PRODUCTS if p.name.endswith("-bundle")}
    assert {p.name for p in bundles.values()} == {"main-bundle", "dsp-bundle", "tft-bundle"}
    for product in PRODUCTS:
        if product.name.endswith("-bundle") or product.name == "dnr-v2a":  # v2a: the fallback
            continue
        bundle = bundles[product.target]
        assert set(product.patch_sets) <= set(bundle.patch_sets), product.name
        assert set(product.bench) <= set(bundle.bench), product.name
        assert f"bundle-{bundle.name.removesuffix('-bundle')}" in bundle.bench
