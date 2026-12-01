import pytest
from hypothesis import given
from hypothesis import strategies as st

from builders import SYNTHETIC_PREAMBLE
from ft991a import sfl
from ft991a.errors import FormatError

HEADER = "S00E000048455720202020206D6F741D"
DATA = "S1130000000006CC0000040000000400000004000E"


def test_key_is_a_permutation_of_1_to_43() -> None:
    assert sorted(sfl.KEY) == list(range(1, 44))


def test_encode_matches_hand_computed_shift() -> None:
    encoded = sfl.encode(sfl.SflFile((), ("S0", "S1")))
    # Line 1: literal "VS", then nothing to shift. Line 2: 'S'+KEY[0], '1'+KEY[1].
    assert encoded == b"VS\r\n" + bytes([ord("S") + 30, ord("1") + 39]) + b"\r\n"


def test_decode_inverts_encode_with_preamble() -> None:
    original = sfl.SflFile(SYNTHETIC_PREAMBLE, (HEADER, DATA, DATA))
    assert sfl.decode(sfl.encode(original)) == original


def test_rolling_index_wraps_and_continues_across_lines() -> None:
    long_line = "S" + "0" * 99  # longer than the key, so k wraps mid-line
    original = sfl.SflFile((), (HEADER, long_line, DATA))
    encoded = sfl.encode(original)
    assert sfl.decode(encoded) == original
    # Re-encoding line 3 alone with k reset to 0 must differ: the index carries over.
    assert encoded.split(b"\r\n")[2] != sfl.encode(sfl.SflFile((), ("S0", DATA))).split(b"\r\n")[1]


@given(
    records=st.lists(
        st.text(alphabet="S0123456789ABCDEF", min_size=1, max_size=80), min_size=1, max_size=20
    )
)
def test_decode_inverts_encode_for_any_srecord_text(records: list[str]) -> None:
    original = sfl.SflFile(SYNTHETIC_PREAMBLE, ("S0" + records[0], *records[1:]))
    assert sfl.decode(sfl.encode(original)) == original


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        (b"VS", "CRLF"),
        (b"; only a comment\r\n\r\n", "no data lines"),
        (b"XX123\r\n", "'VS'"),
        (b"VS\r\n\r\n", "empty data line"),
        (b"VS\xff\r\n", "ASCII"),
    ],
)
def test_decode_rejects_malformed_files(raw: bytes, match: str) -> None:
    with pytest.raises(FormatError, match=match):
        sfl.decode(raw)


@pytest.mark.parametrize(
    ("sfl_file", "match"),
    [
        (sfl.SflFile((), ()), "S0 header"),
        (sfl.SflFile((), ("S1",)), "S0 header"),
        (sfl.SflFile((b"not a comment",), (HEADER,)), "preamble"),
        (sfl.SflFile((), (HEADER, "")), "record 1"),
        (sfl.SflFile((), (HEADER, "S1\r\n")), "record 1"),
        (sfl.SflFile((), (HEADER, "s1")), "record 1"),
    ],
)
def test_encode_rejects_unrepresentable_content(sfl_file: sfl.SflFile, match: str) -> None:
    with pytest.raises(FormatError, match=match):
        sfl.encode(sfl_file)


def test_header_checksum_is_parsed_and_rewritten() -> None:
    original = sfl.SflFile(SYNTHETIC_PREAMBLE, (HEADER,))
    assert original.header_checksum == sfl.HeaderChecksum(0, 0x00000, 0x5FFFF)
    updated = original.with_header_checksum(0x036D3CAE)
    assert updated.header_checksum == sfl.HeaderChecksum(0x036D3CAE, 0x00000, 0x5FFFF)
    assert updated.preamble[2] == b"; ** [CHECK SUM]    036D3CAE(00000-5FFFF) **"
    assert updated.records == original.records


@pytest.mark.parametrize(
    "preamble",
    [(), (SYNTHETIC_PREAMBLE[2], SYNTHETIC_PREAMBLE[2])],
    ids=["missing", "duplicated"],
)
def test_header_checksum_requires_exactly_one_line(preamble: tuple[bytes, ...]) -> None:
    with pytest.raises(FormatError, match="exactly one"):
        _ = sfl.SflFile(preamble, (HEADER,)).header_checksum
    with pytest.raises(FormatError, match="exactly one"):
        sfl.SflFile(preamble, (HEADER,)).with_header_checksum(1)
