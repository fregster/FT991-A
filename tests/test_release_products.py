"""``release/products.toml`` loads, and nothing but missing bench logs keeps it from release."""

from pathlib import Path

from ft991a import release

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "release").is_dir())
PRODUCTS = release.load_products((ROOT / "release" / "products.toml").read_text("utf-8"))


def _read(path: str) -> bytes | None:
    file = ROOT / path
    return file.read_bytes() if file.is_file() else None


def test_products_are_listed() -> None:
    assert {p.name for p in PRODUCTS} == {
        "main-bundle",
        "dsp-bundle",
        "tft-bundle",
        "main-final",
        "dsp-final",
        "tft-final",
    }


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


RELEASE_1 = frozenset({"main-bundle", "dsp-bundle", "tft-bundle"})
EXT_TX = "patches/ext-tx/ext-tx-core.toml"


def test_one_product_per_chip_in_each_configuration() -> None:
    for names in (RELEASE_1, {p.name for p in PRODUCTS} - RELEASE_1):
        chosen = [p for p in PRODUCTS if p.name in names]
        assert len({p.target for p in chosen}) == len(chosen) == 3


def test_release_1_needs_no_other_product() -> None:
    assert not any(p.requires for p in PRODUCTS if p.name in RELEASE_1)


def test_every_product_is_gated_on_the_stock_baseline_and_its_round_checklist() -> None:
    for product in PRODUCTS:
        config = "b" if product.name in RELEASE_1 else "c"
        chip = {"main": "main", "dsp": "dsp", "display": "tft"}[product.target.value]
        assert product.bench == ("round-a-stock", f"round-{config}-{chip}"), product.name


def test_extended_tx_ships_only_with_a_tft_product() -> None:
    for product in PRODUCTS:
        if EXT_TX in product.patch_sets:
            required = [p for p in PRODUCTS if p.name in product.requires]
            assert any(p.target.value == "display" for p in required), product.name
