"""The documented CAT command set, with frame grammars parsed from the catalogue templates.

The data comes from ``analysis/cat/commands.yaml`` (via the generated ``_catalogue_data``).
A template such as ``"AG P1 P2P2P2;"`` becomes a tuple of :class:`Field` widths, and
:func:`classify` decides whether a frame is a well-formed read or set of a documented
command. Nothing here knows about safety; that is :mod:`ft991a.cat.denylist`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a.cat import _catalogue_data as data
from ft991a.cat.errors import CatalogueError

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True, slots=True)
class Field:
    """One fixed-width (or, if ``width`` is ``None``, variable-width) parameter field."""

    name: str
    width: int | None
    sign: bool = False


@dataclass(frozen=True, slots=True)
class Command:
    """A documented CAT command. A form is ``None`` when the manual has no such form."""

    code: str
    name: str
    set: tuple[Field, ...] | None
    read: tuple[Field, ...] | None
    answer: tuple[Field, ...] | None
    ai: bool


@dataclass(frozen=True, slots=True)
class Frame:
    """A well-formed frame of a documented command."""

    code: str
    params: str
    is_read: bool

    @property
    def text(self) -> str:
        """The frame as sent on the wire."""
        return f"{self.code}{self.params};"


_REPEAT = re.compile(r"(P\d+)(?:\1)*")
_TIMES = re.compile(r"(P\d+)x(\d+)")
_VARIABLE = re.compile(r"(P\d+)\.\.\.")
#: Printable ASCII except ``;``: what the manual allows inside a parameter field.
_CHAR = r"[\x20-\x3a\x3c-\x7e]"


def parse_template(template: str, info_record: tuple[Field, ...]) -> tuple[Field, ...]:
    """Parse a catalogue template (``"IS P1 +/- P2P2P2P2;"``) into its parameter fields."""
    if not template.endswith(";") or len(template) < 3:  # noqa: PLR2004 (code + ';')
        msg = f"template {template!r} does not end with ';'"
        raise CatalogueError(msg)
    fields: list[Field] = []
    for part in template[2:-1].split():
        if part == "<info_record>":
            fields.extend(info_record)
        elif part == "+/-":
            fields.append(Field("sign", 1, sign=True))
        elif match := _VARIABLE.fullmatch(part):
            fields.append(Field(match[1], None))
        elif match := _TIMES.fullmatch(part):
            fields.append(Field(match[1], int(match[2])))
        elif match := _REPEAT.fullmatch(part):
            fields.append(Field(match[1], len(part) // len(match[1])))
        else:
            msg = f"template {template!r}: cannot parse {part!r}"
            raise CatalogueError(msg)
    return tuple(fields)


# Built at import time, at module level: the drift and grammar tests check the result.
_INFO = tuple(Field(_name, _width) for _name, _width in data.INFO_RECORD)
CATALOGUE: Final[Mapping[str, Command]] = {
    code: Command(
        code,
        name,
        None if set_t is None else parse_template(set_t, _INFO),
        None if read_t is None else parse_template(read_t, _INFO),
        None if answer_t is None else parse_template(answer_t, _INFO),
        ai,
    )
    for code, name, set_t, read_t, answer_t, ai in data.COMMANDS
}
MENU_DIGITS: Final[Mapping[str, int | None]] = {n: d for n, _name, d in data.MENU_ITEMS}

#: Value widths of ``DT``'s variable field, by its selector (date, UTC time, offset).
_DT_WIDTHS: Final = {"0": 8, "1": 6, "2": 5}


def variable_width(code: str, params: str) -> int | None:
    """The width of ``code``'s variable field, given the parameters that precede it.

    ``EX`` takes it from the menu table and ``DT`` from its selector. Any other variable
    field (``KM`` text) has no fixed width: ``None``.
    """
    if code == "EX":
        return MENU_DIGITS.get(params[:3])
    if code == "DT":
        return _DT_WIDTHS.get(params[:1])
    return None


def fixed_width(fields: tuple[Field, ...]) -> int:
    """Total width of fields that all have a fixed width."""
    return sum(f.width or 0 for f in fields)


def pattern(code: str, fields: tuple[Field, ...], params: str) -> re.Pattern[str]:
    """Regular expression for the parameters of ``code`` with these fields.

    ``params`` is the parameter text being checked; it resolves the width of a variable
    field (see :func:`variable_width`).
    """
    parts: list[str] = []
    for field in fields:
        if field.sign:
            parts.append("[+-]")
        elif field.width is not None:
            parts.append(f"{_CHAR}{{{field.width}}}")
        elif (width := variable_width(code, params)) is not None:
            parts.append(f"{_CHAR}{{{width}}}")
        else:
            parts.append(f"{_CHAR}*")
    return re.compile("".join(parts))


def matches(code: str, fields: tuple[Field, ...], params: str) -> bool:
    """True if ``params`` has exactly the shape ``fields`` describe."""
    return pattern(code, fields, params).fullmatch(params) is not None


_FRAME: Final = re.compile(rf"([A-Z][A-Z0-9])({_CHAR}*);")


def classify(text: str) -> Frame | None:
    """Parse ``text`` as one read or set frame of a documented command, or return ``None``.

    The two-letter code must be upper case. A frame is a read if it has the read form's
    shape, otherwise a set if it has the set form's shape. ``EX`` must name a menu item
    that exists.
    """
    match = _FRAME.fullmatch(text)
    if match is None:
        return None
    code, params = match[1], match[2]
    command = CATALOGUE.get(code)
    if command is None:
        return None
    if code == "EX" and params[:3] not in MENU_DIGITS:
        return None
    if command.read is not None and matches(code, command.read, params):
        return Frame(code, params, is_read=True)
    if command.set is not None and matches(code, command.set, params):
        return Frame(code, params, is_read=False)
    return None


#: Parameters to send with read forms that take a selector. The catalogue gives these as
#: prose, so they are listed here; a test checks every such read form has an entry.
READ_SELECTORS: Final[Mapping[str, tuple[str, ...]]] = {
    "AG": ("0",),
    "BC": ("0",),
    "BP": ("00", "01"),
    "CN": ("00", "01"),
    "CO": ("00", "01", "02", "03"),
    "CT": ("0",),
    "DT": ("0", "1", "2"),
    "EX": tuple(MENU_DIGITS),
    "GT": ("0",),
    "IS": ("0",),
    "KM": ("1", "2", "3", "4", "5"),
    "LM": ("0",),
    "MD": ("0",),
    "ML": ("0", "1"),
    "MR": tuple(f"{n:03d}" for n in range(1, 118)),
    "MT": tuple(f"{n:03d}" for n in range(1, 118)),
    "NA": ("0",),
    "NB": ("0",),
    "NL": ("0",),
    "NR": ("0",),
    "OS": ("0",),
    "PA": ("0",),
    "PB": ("0",),
    "PR": ("0", "1"),
    "RA": ("0",),
    "RG": ("0",),
    "RI": ("0", "3", "4", "5", "6", "7", "A"),
    "RL": ("0",),
    "RM": tuple(str(n) for n in range(9)),
    "SH": ("0",),
    "SM": ("0",),
    "SQ": ("0",),
}


def read_frames(command: Command) -> tuple[str, ...]:
    """Every read frame the suite sends for ``command`` (none if it has no read form)."""
    if command.read is None:
        return ()
    if not command.read:
        return (f"{command.code};",)
    return tuple(f"{command.code}{s};" for s in READ_SELECTORS[command.code])
