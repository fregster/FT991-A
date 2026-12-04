import zlib

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import sfl2
from ft991a.errors import ChecksumError, FormatError
from ft991a.known_files import Model
from ft991a.sfl import KEY
from ft991a.sfl2 import SALTS, Salt, Sfl2File

HEADER = b"".join(f"*  line {i}".ljust(62).encode() + b"\r\n" for i in range(8))
FTDX10, FTX1, SPA1, FTDX101 = SALTS


def sample(tag: str = "MC", body: bytes = b"S00E0000\r\nS9030000FC\r\n") -> Sfl2File:
    return Sfl2File(HEADER, tag, body)


def test_salts_are_data_per_model() -> None:
    assert [s.model for s in SALTS] == [Model.FTDX10, Model.FTX1, Model.SPA1, Model.FTDX101]
    assert FTDX10.value == bytes.fromhex("a6ec9e13")
    assert FTDX101.value == bytes.fromhex("0437d495")
    assert FTX1.value == bytes.fromhex("8f93c635")
    assert SPA1.value == bytes.fromhex("c86d6186")
    assert FTDX10.tags == {"MC", "PC", "ID", "SR", "AD"}
    assert FTDX101.tags == {"MC", "PC", "MD", "SR", "AD"}
    assert FTX1.tags == {"MC", "PC", "ID", "SR"}
    assert SPA1.tags == {"CR"}
    assert all(s.evidence.startswith("analysis/") and ".md#" in s.evidence for s in SALTS)


def test_id_line_layout() -> None:
    line = sfl2.id_line("MC", 738986, 0xDEE1F62A)
    assert line == b"MC              738986          DEE1F62A                      \r\n"
    assert len(line) == sfl2.LINE == 64
    assert sfl2.HEADER_SIZE == 0x200
    assert sfl2.BODY_OFFSET == 0x240


def test_the_crc_is_written_without_leading_zeros() -> None:
    line = sfl2.id_line("MD", 139036, 0x01A3A902)
    assert line == b"MD              139036          1A3A902                       \r\n"
    assert sfl2.parse_id_line(HEADER + line) == ("MD", 139036, 0x01A3A902)
    padded = b"MD              139036          01A3A902".ljust(62) + b"\r\n"
    with pytest.raises(FormatError, match="16/16/30-column layout"):
        sfl2.parse_id_line(HEADER + padded)


def test_crc_is_crc32_of_the_encoded_body_then_the_salt() -> None:
    assert sfl2.crc(b"abc", b"\x01\x02\x03\x04") == zlib.crc32(b"abc\x01\x02\x03\x04")
    assert sfl2.crc(b"", b"") == 0


def test_the_body_is_shifted_by_the_rolling_key() -> None:
    raw = sfl2.encode(sample(body=bytes(2 * len(KEY) + 1)), FTX1)
    assert raw[: sfl2.HEADER_SIZE] == HEADER
    assert raw[sfl2.BODY_OFFSET :] == bytes(KEY) * 2 + bytes(KEY[:1])
    plain = bytes(range(256))
    raw = sfl2.encode(sample(body=plain), FTX1)
    body = raw[sfl2.BODY_OFFSET :]
    assert body == bytes((p + KEY[i % len(KEY)]) & 0xFF for i, p in enumerate(plain))
    assert raw[sfl2.HEADER_SIZE : sfl2.BODY_OFFSET] == sfl2.id_line(
        "MC", sfl2.BODY_OFFSET + 256, zlib.crc32(body + FTX1.value)
    )


@given(
    body=st.binary(max_size=400),
    pick=st.sampled_from([(s, t) for s in SALTS for t in sorted(s.tags)]),
)
def test_round_trip(body: bytes, pick: tuple[Salt, str]) -> None:
    salt, tag = pick
    sfl = sample(tag, body)
    raw = sfl2.encode(sfl, salt)
    assert len(raw) == sfl2.BODY_OFFSET + len(body)
    assert sfl2.parse_id_line(raw)[:2] == (tag, len(raw))
    assert sfl2.decode(raw, salt) == sfl
    assert sfl2.encode(sfl2.decode(raw, salt), salt) == raw
    assert sfl2.salt_for(raw) is salt


def test_the_salt_is_found_from_the_tag_and_crc() -> None:
    raw = sfl2.encode(sample("CR"), SPA1)
    assert sfl2.salt_for(raw) is SPA1
    ftdx10 = sfl2.encode(sample("AD"), FTDX10)
    assert sfl2.salt_for(ftdx10) is FTDX10
    resealed = ftdx10[: sfl2.HEADER_SIZE] + sfl2.id_line("AD", len(ftdx10), 0)
    with pytest.raises(
        ChecksumError, match=r"^no known salt gives the stored CRC 00000000 for tag AD$"
    ):
        sfl2.salt_for(resealed + ftdx10[sfl2.BODY_OFFSET :])
    wrong_tag = ftdx10[: sfl2.HEADER_SIZE] + b"CR" + ftdx10[sfl2.HEADER_SIZE + 2 :]
    with pytest.raises(ChecksumError, match=r"for tag CR$"):
        sfl2.salt_for(wrong_tag)


def test_decode_refusals() -> None:
    raw = sfl2.encode(sample(), FTX1)
    with pytest.raises(FormatError, match=r"^a newer .SFL file has at least 576 bytes, not 575$"):
        sfl2.decode(raw[:575], FTX1)
    grown = raw + b"x"
    with pytest.raises(FormatError, match=f"^the ID line says {len(raw)} bytes, but the file has"):
        sfl2.decode(grown, FTX1)
    with pytest.raises(FormatError, match=r"^tag MC is not a SPA-1 file tag \(CR\)$"):
        sfl2.decode(raw, SPA1)
    accessory = sfl2.encode(sample("CR"), SPA1)
    with pytest.raises(FormatError, match=r"^tag CR is not a FTX-1 file tag \(ID, MC, PC, SR\)$"):
        sfl2.decode(accessory, FTX1)
    with pytest.raises(
        ChecksumError, match=r"^stored CRC [0-9A-F]{8} != computed [0-9A-F]{8} \(FTDX10 salt\)$"
    ):
        sfl2.decode(raw, FTDX10)
    flipped = raw[:-1] + bytes([raw[-1] ^ 1])
    with pytest.raises(ChecksumError):
        sfl2.decode(flipped, FTX1)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (b"mc" + b" " * 60 + b"\r\n", "is not 'TAG SIZE CRC'"),
        (b"MC 12 0000000g".ljust(62) + b"\r\n", "is not 'TAG SIZE CRC'"),
        (b"MC              1               0000000A".ljust(62) + b"\n\n", "is not 'TAG SIZE CRC'"),
        (b"MC              1               0000000a".ljust(62) + b"\r\n", "is not 'TAG SIZE CRC'"),
        (b"MC 1 0000000A".ljust(62) + b"\r\n", "is not in the 16/16/30-column layout"),
        (b"MC               1              0000000A".ljust(62) + b"\r\n", "is not in the 16/16/30"),
        (
            b"MC              1               0000000A".ljust(61) + b"\r\n\r",
            "is not 'TAG SIZE CRC'",
        ),
    ],
)
def test_malformed_id_lines(line: bytes, message: str) -> None:
    assert len(line) == 64
    with pytest.raises(FormatError, match=message):
        sfl2.parse_id_line(HEADER + line)


def test_the_header_and_tag_must_fit_the_layout() -> None:
    with pytest.raises(
        FormatError, match=r"^the header must be 8 lines of 64 bytes, each ending in CRLF$"
    ):
        Sfl2File(HEADER[:-64], "MC", b"")
    with pytest.raises(FormatError, match="the header must be 8 lines"):
        Sfl2File(HEADER + b"x" * 64, "MC", b"")
    with pytest.raises(FormatError, match="the header must be 8 lines"):
        Sfl2File(HEADER[:-2] + b"\n\n", "MC", b"")
    with pytest.raises(FormatError, match="the header must be 8 lines"):
        Sfl2File(HEADER[:62] + b"\n\n" + HEADER[64:], "MC", b"")
    for tag in ("mc", "M", "MCX", "M1"):
        with pytest.raises(FormatError, match=f"^tag {tag!r} must be two upper-case letters$"):
            Sfl2File(HEADER, tag, b"")


def test_encode_refuses_a_tag_the_salt_does_not_cover() -> None:
    with pytest.raises(FormatError, match=r"^tag AD is not a FTX-1 file tag \(ID, MC, PC, SR\)$"):
        sfl2.encode(sample("AD"), FTX1)
