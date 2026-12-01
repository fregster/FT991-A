import math
import struct

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import values
from ft991a.errors import PatchSetError


def test_types_name_their_byte_order() -> None:
    assert set(values.TYPES) == {"f32_le", "f32_be", "u16_le", "u16_be", "u32_le", "u32_be"}
    for name, value_type in values.TYPES.items():
        assert value_type.name == name
        assert value_type.layout.format[0] == ("<" if name.endswith("_le") else ">")
        assert value_type.is_float == name.startswith("f")
        assert value_type.size == int(name[1:3]) // 8


@pytest.mark.parametrize(
    ("type_name", "items", "expected"),
    [
        ("f32_le", [0.9971], "f2417f3f"),
        ("f32_be", [0.9971], "3f7f41f2"),
        ("f32_le", [1, 0.5], "0000803f0000003f"),
        ("u16_le", [0x1234], "3412"),
        ("u16_be", [0x1234, 0xFFFF], "1234ffff"),
        ("u32_le", [24000], "c05d0000"),
        ("u32_be", [0x0002854C], "0002854c"),
        ("u32_be", [0], "00000000"),
    ],
)
def test_encode_known_values(type_name: str, items: list[object], expected: str) -> None:
    assert values.encode(type_name, items).hex() == expected


@pytest.mark.parametrize(
    ("type_name", "items", "match"),
    [
        ("f64_le", [1.0], r"^unknown value type 'f64_le' \(known: f32_le, f32_be, u16_le"),
        ("u16_le", [], "^u16_le needs at least one value$"),
        ("u16_le", [True], "^u16_le value True is not a number$"),
        ("f32_le", [False], "^f32_le value False is not a number$"),
        ("u32_le", ["1"], "^u32_le value '1' is not a number$"),
        ("u32_le", [1.0], r"^u32_le value 1\.0 is not an integer$"),
        ("u16_le", [0x10000], r"^u16_le value 65536 is outside 0\.\.65535$"),
        ("u32_be", [-1], r"^u32_be value -1 is outside 0\.\.4294967295$"),
        ("f32_le", [math.inf], "^f32_le value inf is not finite$"),
        ("f32_be", [math.nan], "^f32_be value nan is not finite$"),
        ("f32_le", [1e39], r"^f32_le value 1e\+39 is out of float32 range$"),
    ],
)
def test_encode_refuses(type_name: str, items: list[object], match: str) -> None:
    with pytest.raises(PatchSetError, match=match):
        values.encode(type_name, items)


def test_encode_accepts_the_edges() -> None:
    assert values.encode("u16_be", [0xFFFF]) == b"\xff\xff"
    assert values.encode("u32_le", [0xFFFFFFFF]) == b"\xff" * 4
    assert values.encode("f32_le", [3.4028234663852886e38]) == b"\xff\xff\x7f\x7f"


@pytest.mark.parametrize(
    ("type_name", "raw"),
    [("u16_le", b""), ("u16_le", b"\x00"), ("u32_be", b"\x00" * 6), ("x", b"\x00")],
)
def test_decode_refuses_partial_values(type_name: str, raw: bytes) -> None:
    with pytest.raises(
        PatchSetError, match=f"^{len(raw)} bytes are not a whole number of {type_name}"
    ):
        values.decode(type_name, raw)


@given(st.sampled_from(["u16_le", "u16_be"]), st.lists(st.integers(0, 0xFFFF), min_size=1))
def test_u16_round_trip(type_name: str, items: list[int]) -> None:
    assert values.decode(type_name, values.encode(type_name, items)) == items


@given(st.sampled_from(["u32_le", "u32_be"]), st.lists(st.integers(0, 0xFFFFFFFF), min_size=1))
def test_u32_round_trip(type_name: str, items: list[int]) -> None:
    assert values.decode(type_name, values.encode(type_name, items)) == items


@given(
    st.sampled_from(["f32_le", "f32_be"]),
    st.lists(st.floats(width=32, allow_nan=False, allow_infinity=False), min_size=1),
)
def test_f32_round_trip_is_exact_for_float32_values(type_name: str, items: list[float]) -> None:
    assert values.decode(type_name, values.encode(type_name, items)) == items


@given(st.floats(-3e38, 3e38))
def test_f32_rounds_to_nearest_float32(number: float) -> None:
    (decoded,) = values.decode("f32_le", values.encode("f32_le", [number]))
    assert decoded == struct.unpack("<f", struct.pack("<f", number))[0]
