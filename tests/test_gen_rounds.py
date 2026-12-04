"""The bench-round checklist generator (``tools/bench/gen_rounds.py``).

The committed ``docs/bench/round-*.md`` files must be exactly what the generator writes, so
the checklists can be rebuilt by anyone and never drift from ``TEMPLATE.md`` or
``release/products.toml``.
"""

import importlib.util
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from ft991a import release

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_gen_rounds", REPO_ROOT / "tools" / "bench" / "gen_rounds.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gen = _load()
TEMPLATE = (REPO_ROOT / "docs" / "bench" / "TEMPLATE.md").read_text(encoding="utf-8")
PRODUCTS = {
    p.name: p
    for p in release.load_products(
        (REPO_ROOT / "release" / "products.toml").read_text(encoding="utf-8")
    )
}


def test_the_committed_checklists_are_what_the_generator_writes() -> None:
    files = gen.render(REPO_ROOT)
    bench = REPO_ROOT / "docs" / "bench"
    on_disk = {p.relative_to(REPO_ROOT).as_posix() for p in bench.glob("round-*.md")}
    assert set(files) == on_disk
    for path, text in files.items():
        assert (REPO_ROOT / path).read_text(encoding="utf-8") == text, (
            f"{path} is stale: run `uv run python tools/bench/gen_rounds.py`"
        )


def test_safety_blocks_are_the_template_paragraphs() -> None:
    blocks = gen.safety_blocks(TEMPLATE)
    assert set(blocks) == {
        "General",
        "Receive only",
        "Signal generator protection",
        "Transmit into a dummy load only",
        "Flashing",
    }
    for name, block in blocks.items():
        assert block.startswith(f"**{name}.**")
        assert f"\n{block}\n\n" in TEMPLATE or TEMPLATE.endswith(f"\n{block}\n")
        assert "\n\n" not in block


def test_a_block_may_end_the_template() -> None:
    template = "\n".join(f"\n**{n}.** text {n}." for n in gen.safety_blocks(TEMPLATE))
    assert gen.safety_blocks(template)["Flashing"] == "**Flashing.** text Flashing."


def test_a_missing_block_is_refused() -> None:
    with pytest.raises(ValueError, match=r"no \*\*Flashing\.\*\* safety block"):
        gen.safety_blocks(TEMPLATE.replace("**Flashing.**", "**Flash.**"))


@pytest.mark.parametrize("image", ["MB", "DV", "TB", "MF", "DF", "TF"])
def test_each_image_is_built_and_pinned_from_its_product(image: str) -> None:
    img = getattr(gen, image)
    product = PRODUCTS[img.product]
    row = gen.image_row(img, PRODUCTS)
    assert row.startswith(f"| **{image}** | {img.chip} | ")
    assert f"`uv run ft991a build <stock> {' '.join(product.patch_sets)} -o build-{image}`" in row
    assert row.endswith(f"| `{product.output_sha256}` |")


def test_an_image_needs_its_product() -> None:
    with pytest.raises(ValueError, match=r"image MF: no product 'nope' in release/products\.toml"):
        gen.image_row(replace(gen.MF, product="nope"), PRODUCTS)


def test_an_image_needs_a_product_for_its_chip() -> None:
    with pytest.raises(ValueError, match="image MF: product dsp-final targets dsp"):
        gen.image_row(replace(gen.MF, product="dsp-final"), PRODUCTS)


def test_each_session_has_one_checklist_and_its_safety_blocks() -> None:
    files = gen.render(REPO_ROOT)
    for session in gen.SESSIONS:
        text = files[f"docs/bench/{session.ident}.md"]
        transmit = "**Transmit into a dummy load only.**" in text
        assert transmit is session.tx
        assert ("**Receive only.**" in text) is not session.tx
        assert ("**Receive and transmit.**" in text) is (
            session.tx and "**Signal generator protection.**" in text
        )


def _copy_inputs(root: Path) -> None:
    for path in ("docs/bench/TEMPLATE.md", "release/products.toml"):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / path, root / path)


def test_main_writes_then_checks_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _copy_inputs(tmp_path)
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
    assert "stale: docs/bench/round-a-stock.md" in capsys.readouterr().out
    assert not (tmp_path / "docs/bench/round-a-stock.md").exists()
    assert gen.main(["--root", str(tmp_path)]) == 0
    assert "wrote: docs/bench/round-c-main.md" in capsys.readouterr().out
    assert gen.main(["--check", "--root", str(tmp_path)]) == 0
    assert gen.main(["--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_check_names_a_hand_edited_checklist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _copy_inputs(tmp_path)
    gen.main(["--root", str(tmp_path)])
    capsys.readouterr()
    edited = tmp_path / "docs/bench/round-b-dsp.md"
    edited.write_text(edited.read_text(encoding="utf-8") + "extra\n", encoding="utf-8")
    assert gen.main(["--check", "--root", str(tmp_path)]) == 1
    assert capsys.readouterr().out == "stale: docs/bench/round-b-dsp.md\n"
