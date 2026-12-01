import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import srec
from ft991a.errors import ChecksumError, FormatError


def test_parse_known_s1_record() -> None:
    record = srec.parse("S1130000000006CC0000040000000400000004000E")
    assert record == srec.Record("1", 0x0000, bytes.fromhex("000006CC000004000000040000000400"))
    assert record.is_data
    assert record.end == 0x10


def test_parse_header_record_is_not_data() -> None:
    record = srec.parse("S00E000048455720202020206D6F741D")
    assert record.data == b"HEW     mot"
    assert not record.is_data


@pytest.mark.parametrize(
    ("line", "match"),
    [
        ("", "not an S-record"),
        ("X1030000FC", "not an S-record"),
        ("S1030000fc", "not an S-record"),  # lower-case hex is rejected
        ("S1030000F", "not an S-record"),  # odd number of hex digits
        ("S403000000FC", "unsupported"),
        ("S1040000FB", "byte count"),
        ("S102000FD", "not an S-record"),
        ("S10200FD", "too short"),
    ],
)
def test_parse_rejects_malformed_lines(line: str, match: str) -> None:
    with pytest.raises(FormatError, match=match):
        srec.parse(line)


def test_parse_rejects_bad_checksum() -> None:
    with pytest.raises(ChecksumError, match="checksum mismatch in 'S1030000FD'"):
        srec.parse("S1030000FD")


@pytest.mark.parametrize(
    ("kind", "address", "data", "match"),
    [
        ("4", 0, b"", "unsupported"),
        ("1", 0x10000, b"", "does not fit"),
        ("1", -1, b"", "does not fit"),
        ("3", 0, bytes(251), "too long"),
    ],
)
def test_record_rejects_unrepresentable_values(
    kind: str, address: int, data: bytes, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        srec.Record(kind, address, data)


@given(
    kind=st.sampled_from(sorted(srec.ADDRESS_BYTES)),
    address=st.integers(min_value=0, max_value=0xFFFF),
    data=st.binary(max_size=200),
)
def test_format_then_parse_roundtrips(kind: str, address: int, data: bytes) -> None:
    record = srec.Record(kind, address, data)
    line = srec.format_record(record)
    assert line == line.upper()
    assert srec.parse(line) == record


def test_largest_payload_fits_exactly() -> None:
    record = srec.Record("3", 0, bytes(250))  # count byte = 4 + 250 + 1 = 255
    assert srec.parse(srec.format_record(record)) == record
