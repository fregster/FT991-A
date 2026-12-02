"""Generate src/ft991a/cat/_catalogue_data.py from analysis/cat/commands.yaml.

Usage: ``uv run python tools/gen_cat_catalogue.py && uv run ruff format src/ft991a/cat``.

The runtime package stays standard-library only (ADR 0002), so it cannot parse YAML. This
script projects the catalogue onto plain Python literals; ``tests/test_cat_catalogue.py``
fails if the generated module and the YAML ever disagree.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "analysis" / "cat" / "commands.yaml"
TARGET = ROOT / "src" / "ft991a" / "cat" / "_catalogue_data.py"

CommandRow = tuple[str, str, str | None, str | None, str | None, bool]
MenuRow = tuple[str, str, int | None]
InfoRow = tuple[str, int]


def project(document: dict[str, Any]) -> tuple[list[InfoRow], list[CommandRow], list[MenuRow]]:
    """Return the info-record widths, the commands and the menu items from the YAML."""
    info = [(str(f["field"]), int(f["width"])) for f in document["tables"]["info_record"]]
    commands: list[CommandRow] = []
    menu: list[MenuRow] = []
    for entry in document["commands"]:
        commands.append(
            (
                str(entry["code"]),
                str(entry["name"]),
                entry["set"],
                entry["read"],
                entry["answer"],
                bool(entry["ai"]),
            )
        )
        for number, (name, digits, _values) in entry.get("menu_items", {}).items():
            menu.append((str(number), str(name), digits))
    return info, commands, menu


def load_yaml(path: Path) -> dict[str, Any]:
    """Parse ``path`` with PyYAML (a development dependency, loaded only here)."""
    yaml = importlib.import_module("yaml")
    document: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return document


def render(info: list[InfoRow], commands: list[CommandRow], menu: list[MenuRow]) -> str:
    """Python source for the generated module."""
    lines = [
        '"""Generated from analysis/cat/commands.yaml by tools/gen_cat_catalogue.py. Do not edit.',
        "",
        "Rows: INFO_RECORD (field, width); COMMANDS (code, name, set, read, answer, ai);",
        "MENU_ITEMS (number, name, digits). Templates are the catalogue's own notation.",
        '"""',
        "",
        "from typing import Final",
        "",
        "INFO_RECORD: Final[tuple[tuple[str, int], ...]] = (",
        *(f"    {row!r}," for row in info),
        ")",
        "",
        "COMMANDS: Final[",
        "    tuple[tuple[str, str, str | None, str | None, str | None, bool], ...]",
        "] = (",
        *(f"    {row!r}," for row in commands),
        ")",
        "",
        "MENU_ITEMS: Final[tuple[tuple[str, str, int | None], ...]] = (",
        *(f"    {row!r}," for row in menu),
        ")",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    """Regenerate the module."""
    TARGET.write_text(render(*project(load_yaml(SOURCE))), encoding="utf-8")
    print(f"wrote {TARGET.relative_to(ROOT)}; now run: uv run ruff format {TARGET.parent}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
