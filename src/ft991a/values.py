"""Typed values for patch entries: numbers to bytes in an explicit byte order.

The DSP (TI C674x) is little-endian and the MAIN CPU (Renesas H8SX) is big-endian, so
every type names its byte order; there is no default. A value is one number or a list of
numbers, encoded back to back.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a.errors import PatchSetError

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(frozen=True, slots=True)
class ValueType:
    """One typed encoding: a ``struct`` format with explicit byte order."""

    name: str
    layout: struct.Struct
    is_float: bool

    @property
    def size(self) -> int:
        """Bytes per value."""
        return self.layout.size


TYPES: Final[dict[str, ValueType]] = {
    t.name: t
    for t in (
        ValueType("f32_le", struct.Struct("<f"), is_float=True),
        ValueType("f32_be", struct.Struct(">f"), is_float=True),
        ValueType("u16_le", struct.Struct("<H"), is_float=False),
        ValueType("u16_be", struct.Struct(">H"), is_float=False),
        ValueType("u32_le", struct.Struct("<I"), is_float=False),
        ValueType("u32_be", struct.Struct(">I"), is_float=False),
    )
}


def encode(type_name: str, values: Sequence[object]) -> bytes:
    """Encode ``values`` as ``type_name``, back to back.

    Integers must fit the unsigned width. Floats must be finite and within float32 range;
    they are rounded to the nearest float32. Integers are accepted where floats are
    expected (``1`` means ``1.0``); booleans never are.

    Raises:
        PatchSetError: unknown type, empty list, or a value of the wrong kind or range.
    """
    value_type = TYPES.get(type_name)
    if value_type is None:
        msg = f"unknown value type {type_name!r} (known: {', '.join(TYPES)})"
        raise PatchSetError(msg)
    if not values:
        msg = f"{type_name} needs at least one value"
        raise PatchSetError(msg)
    return b"".join(_encode_one(value_type, value) for value in values)


def decode(type_name: str, raw: bytes) -> list[float] | list[int]:
    """Decode ``raw`` as a list of ``type_name`` values (the inverse of :func:`encode`).

    Raises:
        PatchSetError: unknown type, or ``raw`` is not a whole number of values.
    """
    value_type = TYPES.get(type_name)
    if value_type is None or not raw or len(raw) % value_type.size:
        msg = f"{len(raw)} bytes are not a whole number of {type_name} values"
        raise PatchSetError(msg)
    return [item[0] for item in value_type.layout.iter_unpack(raw)]


def _encode_one(value_type: ValueType, value: object) -> bytes:
    if isinstance(value, bool) or not isinstance(value, int | float):
        msg = f"{value_type.name} value {value!r} is not a number"
        raise PatchSetError(msg)
    if value_type.is_float:
        if not math.isfinite(value):
            msg = f"{value_type.name} value {value!r} is not finite"
            raise PatchSetError(msg)
        try:
            return value_type.layout.pack(value)
        except OverflowError as exc:
            msg = f"{value_type.name} value {value!r} is out of float32 range"
            raise PatchSetError(msg) from exc
    if not isinstance(value, int):
        msg = f"{value_type.name} value {value!r} is not an integer"
        raise PatchSetError(msg)
    limit = 1 << (8 * value_type.size)
    if not 0 <= value < limit:
        msg = f"{value_type.name} value {value} is outside 0..{limit - 1}"
        raise PatchSetError(msg)
    return value_type.layout.pack(value)
