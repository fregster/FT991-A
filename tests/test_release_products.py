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


BUNDLES = [p for p in PRODUCTS if "-bundle" in p.name]
#: Products that ship in no bundle: nothing visible until its menu items 155-157 exist.
NO_BUNDLE = frozenset({"scope-frame"})


def test_release_1_has_a_bundle_per_chip_that_needs_no_other_product() -> None:
    release_1 = {"main-bundle", "dsp-bundle", "tft-bundle"}
    assert {p.name for p in BUNDLES} >= release_1
    first = [p for p in BUNDLES if p.name in release_1]
    assert len({p.target for p in first}) == len(first)
    assert not any(p.requires for p in first)


def test_every_bundle_has_its_own_bench_procedure() -> None:
    for bundle in BUNDLES:
        procedure = "bundle-" + bundle.name.replace("-bundle", "")
        assert procedure in bundle.bench, bundle.name


def test_every_feature_ships_in_a_bundle_of_its_chip() -> None:
    for product in PRODUCTS:
        if product in BUNDLES or product.name in NO_BUNDLE:
            continue
        assert any(
            b.target is product.target
            and set(product.patch_sets) <= set(b.patch_sets)
            and set(product.bench) <= set(b.bench)
            for b in BUNDLES
        ), product.name
