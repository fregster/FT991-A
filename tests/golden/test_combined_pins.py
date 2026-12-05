"""``combined_pins.toml``: its shape, and agreement with ``release/products.toml``.

The file is the one place combined-image pins live. One line per build, sorted, keeps
pull requests that move different pins from touching the same line. A product in
``release/products.toml`` pins its own image (WS9's file, read by the release tooling);
where both files pin the same set of patch sets (in any order), the two pins must agree.
"""

import re
from pathlib import Path

import combined_pins

from ft991a import release

HERE = Path(__file__).parent
PIN_LINE = re.compile(r'"[^"]+" = "[0-9a-f]{64}"')
SECTION_LINE = re.compile(r"\[[a-z0-9-]+\]")


def _lines() -> list[str]:
    text = combined_pins.FILE.read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def test_every_line_is_a_section_or_one_pin() -> None:
    bad = [x for x in _lines() if not (PIN_LINE.fullmatch(x) or SECTION_LINE.fullmatch(x))]
    assert bad == []


def test_sections_and_keys_are_sorted() -> None:
    table = combined_pins.raw()
    assert list(table) == sorted(table)
    for name, pins in table.items():
        assert list(pins) == sorted(pins), name


def test_every_key_names_existing_patch_sets() -> None:
    missing = [
        path
        for pins in combined_pins.raw().values()
        for key in pins
        for path in combined_pins.paths(key)
        if not path.is_file()
    ]
    assert missing == []


def test_a_build_pinned_twice_has_one_pin() -> None:
    seen: dict[str, str] = {}
    for pins in combined_pins.raw().values():
        for key, sha in pins.items():
            assert seen.setdefault(key, sha) == sha, key


def test_every_section_is_read_by_a_test() -> None:
    sources = "".join(p.read_text(encoding="utf-8") for p in HERE.glob("test_*.py"))
    unread = [n for n in combined_pins.raw() if f'combined_pins.section("{n}")' not in sources]
    assert unread == []


def test_products_agree_with_the_combined_pins() -> None:
    products_toml = combined_pins.REPO_ROOT / "release" / "products.toml"
    products = release.load_products(products_toml.read_text(encoding="utf-8"))
    # build refuses overlapping sets, so the set of patch sets fixes the image, not the order
    pinned = {
        frozenset(paths): sha
        for name in combined_pins.raw()
        for paths, sha in combined_pins.section(name).items()
    }
    root = combined_pins.REPO_ROOT
    shared = {
        p.name: (p.output_sha256, pinned[key])
        for p in products
        if (key := frozenset(root / path for path in p.patch_sets)) in pinned
    }
    assert "tft-final" in shared  # the check bites
    assert [name for name, (ours, theirs) in shared.items() if ours != theirs] == []
