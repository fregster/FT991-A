"""Symbol tables: named, hashed address ranges in a pinned stock image.

``re/symbols/{main,dsp}.toml`` record what the reverse engineering has found: a name,
address, size and kind for each function, table or variable, the SHA-256 of its stock
bytes, an evidence tag and a note. The format is ``re/schema/symbols.md`` (with the JSON
Schema beside it). Drift tests re-hash every symbol against the stock image, so a fact
that patches rely on is machine-checked rather than remembered.

Parsing is strict, like :mod:`ft991a.patchset`. Comparison against an image takes a
``read(address, length)`` callable, so this module does not depend on the firmware models.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from ft991a import known_files
from ft991a.errors import FormatError

if TYPE_CHECKING:
    from collections.abc import Callable

FORMAT_VERSION: Final = 1
ADDRESS_LIMIT: Final = 1 << 32
_NAME_RE: Final = re.compile(r"[a-z_][a-z0-9_]*")
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")
_TOP_KEYS: Final = frozenset({"format", "target", "base", "symbol"})
_SYMBOL_KEYS: Final = frozenset({"name", "address", "size", "kind", "evidence", "note"})
_TARGETS: Final = (known_files.Kind.MAIN, known_files.Kind.DSP)


class SymbolKind(StrEnum):
    """What a symbol is. Variables live in RAM, so they have no stock bytes to hash."""

    CODE = "code"
    DATA = "data"
    VARIABLE = "variable"


class Evidence(StrEnum):
    """The evidence tags of ``CLAUDE.md`` rule 6."""

    VERIFIED = "verified"
    INFERRED = "inferred"
    UNVERIFIED = "unverified"


@dataclass(frozen=True, slots=True)
class Symbol:
    """One named address range. ``sha256`` is ``None`` exactly for variables."""

    name: str
    address: int
    size: int
    kind: SymbolKind
    sha256: str | None
    evidence: Evidence
    note: str

    @property
    def end(self) -> int:
        """One past the last address of the symbol."""
        return self.address + self.size


@dataclass(frozen=True, slots=True)
class SymbolTable:
    """A parsed symbol file for one stock image."""

    target: known_files.Kind
    base: str
    symbols: tuple[Symbol, ...]

    @classmethod
    def from_bytes(cls, raw: bytes, source: str = "<symbols>") -> SymbolTable:
        """Parse and validate a symbol file.

        Raises:
            FormatError: malformed file, unknown or missing keys, duplicate names, or
                overlapping hashed symbols.
        """
        try:
            doc = tomllib.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            msg = f"{source}: not valid UTF-8 TOML: {exc}"
            raise FormatError(msg) from exc
        _check_keys(doc, _TOP_KEYS, frozenset(), source)
        if doc["format"] != FORMAT_VERSION or isinstance(doc["format"], bool):
            msg = f"{source}: format must be {FORMAT_VERSION}, not {doc['format']!r}"
            raise FormatError(msg)
        target = _text(doc, "target", source)
        if target not in _TARGETS:
            msg = f"{source}: target must be one of {', '.join(_TARGETS)}, not {target!r}"
            raise FormatError(msg)
        base = _text(doc, "base", source)
        pinned = {k.sha256: k for k in known_files.KNOWN_FILES}.get(base)
        if (
            pinned is None
            or pinned.origin is not known_files.Origin.YAESU
            or pinned.model is not known_files.Model.FT991A
            or pinned.kind != target
        ):
            msg = f"{source}: base {base} is not a pinned Yaesu FT-991A {target} file"
            raise FormatError(msg)
        tables = doc["symbol"]
        if not isinstance(tables, list) or not all(isinstance(t, dict) for t in tables):
            msg = f"{source}: symbol must be an array of tables ([[symbol]])"
            raise FormatError(msg)
        symbols = tuple(_symbol(t, f"{source}: symbol[{i}]") for i, t in enumerate(tables))
        _check_unique_and_disjoint(symbols, source)
        return cls(known_files.Kind(target), base, symbols)

    def drift(self, read: Callable[[int, int], bytes]) -> list[str]:
        """Re-hash every non-variable symbol through ``read``; describe each mismatch.

        An empty list means every symbol still matches. A range ``read`` cannot serve
        (it raises :class:`ValueError`) is reported as drift too.
        """
        problems = []
        for symbol in self.symbols:
            if symbol.sha256 is None:
                continue
            try:
                actual = hashlib.sha256(read(symbol.address, symbol.size)).hexdigest()
            except ValueError as exc:
                problems.append(f"{symbol.name} 0x{symbol.address:X}+{symbol.size}: {exc}")
                continue
            if actual != symbol.sha256:
                problems.append(
                    f"{symbol.name} 0x{symbol.address:X}+{symbol.size}: "
                    f"sha256 is {actual}, table says {symbol.sha256}"
                )
        return problems


def _symbol(table: dict[str, object], where: str) -> Symbol:
    _check_keys(table, _SYMBOL_KEYS, frozenset({"sha256"}), where)
    name = _text(table, "name", where)
    if not _NAME_RE.fullmatch(name):
        msg = f"{where}: name {name!r} must be lower-case letters, digits and underscores"
        raise FormatError(msg)
    address = _integer(table, "address", where)
    size = _integer(table, "size", where)
    if address < 0 or size < 1 or address + size > ADDRESS_LIMIT:
        msg = f"{where}: {address:#x}+{size} is not a non-empty 32-bit address range"
        raise FormatError(msg)
    kind = _choice(table, "kind", SymbolKind, where)
    evidence = _choice(table, "evidence", Evidence, where)
    sha256 = table.get("sha256")
    if kind is SymbolKind.VARIABLE:
        if sha256 is not None:
            msg = f"{where}: a variable has no stock bytes, so no sha256"
            raise FormatError(msg)
    elif not isinstance(sha256, str) or not _SHA256_RE.fullmatch(sha256):
        msg = f"{where}: a {kind} needs sha256, the lower-case hex SHA-256 of its stock bytes"
        raise FormatError(msg)
    return Symbol(name, address, size, kind, sha256, evidence, _text(table, "note", where))


def _check_unique_and_disjoint(symbols: tuple[Symbol, ...], source: str) -> None:
    seen: set[str] = set()
    for symbol in symbols:
        if symbol.name in seen:
            msg = f"{source}: symbol {symbol.name!r} is defined twice"
            raise FormatError(msg)
        seen.add(symbol.name)
    ordered = sorted(symbols, key=lambda s: (s.address, s.end))
    for index, symbol in enumerate(ordered):
        for later in ordered[index + 1 :]:
            if later.address >= symbol.end:
                break
            msg = f"{source}: symbols {symbol.name!r} and {later.name!r} overlap"
            raise FormatError(msg)


def _check_keys(
    table: dict[str, object], required: frozenset[str], optional: frozenset[str], where: str
) -> None:
    unknown = sorted(set(table) - required - optional)
    if unknown:
        msg = f"{where}: unknown key(s) {', '.join(unknown)}"
        raise FormatError(msg)
    missing = sorted(required - set(table))
    if missing:
        msg = f"{where}: missing key(s) {', '.join(missing)}"
        raise FormatError(msg)


def _text(table: dict[str, object], key: str, where: str) -> str:
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        msg = f"{where}: {key} must be a non-empty string"
        raise FormatError(msg)
    return value


def _integer(table: dict[str, object], key: str, where: str) -> int:
    value = table[key]
    if not isinstance(value, int) or isinstance(value, bool):
        msg = f"{where}: {key} must be an integer"
        raise FormatError(msg)
    return value


def _choice[E: StrEnum](table: dict[str, object], key: str, enum: type[E], where: str) -> E:
    value = _text(table, key, where)
    try:
        return enum(value)
    except ValueError as exc:
        msg = f"{where}: {key} must be one of {', '.join(enum)}, not {value!r}"
        raise FormatError(msg) from exc
