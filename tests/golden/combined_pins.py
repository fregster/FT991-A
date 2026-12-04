"""Read ``combined_pins.toml``: the one place every combined-image pin lives.

Each golden test that pins images built from several patch sets takes its section from
here, so pull requests that move different pins touch different lines.
"""

import tomllib
from pathlib import Path

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
FILE = Path(__file__).with_name("combined_pins.toml")
SEPARATOR = " + "


def raw() -> dict[str, dict[str, str]]:
    """The file as written: section -> key -> SHA-256."""
    return tomllib.loads(FILE.read_text(encoding="utf-8"))


def paths(key: str) -> tuple[Path, ...]:
    """The patch-set files a key names, in build order."""
    return tuple(REPO_ROOT / "patches" / f"{name}.toml" for name in key.split(SEPARATOR))


def section(name: str) -> dict[tuple[Path, ...], str]:
    """One test's pins: patch-set files built together -> output SHA-256."""
    return {paths(key): sha for key, sha in raw()[name].items()}
