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
