import struct

import pytest
from hypothesis import given
from hypothesis import strategies as st

from builders import make_dat, seal_dat
from ft991a import dsp_fw
from ft991a.dsp_fw import L2_START, MAX_FILE_SIZE, DspFirmware, Section
from ft991a.errors import ChecksumError, FormatError, PatchError

ENTRY = L2_START + 0x2000
CODE = (L2_START + 0x2000, bytes(range(32)))
TABLE = (L2_START + 0x8000, struct.pack("<4f", 0.25, 0.5, 0.75, 1.0))


def test_parse_reads_header_and_sections() -> None:
    raw = make_dat(ENTRY, [CODE, TABLE])
    firmware = DspFirmware.from_bytes(raw)
    assert firmware.entry_point == ENTRY
    assert firmware.sections == (Section(*CODE), Section(*TABLE))
    assert dsp_fw.checksum(raw) == int.from_bytes(raw[4:8], "little")


def test_unmodified_container_reencodes_byte_for_byte() -> None:
    raw = make_dat(ENTRY, [CODE, TABLE])
    assert DspFirmware.from_bytes(raw).to_bytes() == raw


def test_patch_updates_one_float_and_the_checksum() -> None:
    firmware = DspFirmware.from_bytes(make_dat(ENTRY, [CODE, TABLE]))
    patched = firmware.patch(TABLE[0] + 4, struct.pack("<f", 0.9))
    assert struct.unpack("<4f", patched.read(TABLE[0], 16))[1] == pytest.approx(0.9)
    raw = patched.to_bytes()
    assert DspFirmware.from_bytes(raw) == patched  # checksum recomputed and valid
    assert patched.read(CODE[0], 32) == firmware.read(CODE[0], 32)


@pytest.mark.parametrize(
    ("raw", "error", "match"),
    [
        (b"\x00" * 15, FormatError, "too short"),
        (make_dat(ENTRY, [CODE]) + b"\x00", FormatError, "header size"),
        (
            make_dat(ENTRY, [CODE])[:8] + b"\x01" + make_dat(ENTRY, [CODE])[9:],
            ChecksumError,
            "stored checksum",
        ),
        (
            seal_dat(struct.pack("<III", ENTRY, 4, CODE[0]) + b"\x01\x02\x03\x04"),
            FormatError,
            "without a terminator",
        ),
        (
            seal_dat(
                struct.pack("<III", ENTRY, 4, CODE[0]) + b"\x01" * 4 + b"\x05\x00\x00\x00\x00"
            ),
            FormatError,
            "truncated section header",
        ),
        (
            seal_dat(struct.pack("<III", ENTRY, 64, CODE[0]) + b"\x01" * 8),
            FormatError,
            "past end of file",
        ),
        (
            seal_dat(struct.pack("<III", ENTRY, 4, CODE[0]) + b"\x01" * 4 + b"\x00" * 6),
            FormatError,
            "trailing bytes",
        ),
        (seal_dat(struct.pack("<I", ENTRY) + b"\x00" * 4), FormatError, "no sections"),
        (make_dat(ENTRY, [(0x10000000, b"\x00")]), FormatError, "outside L2"),
        (make_dat(ENTRY, [CODE, (CODE[0] + 8, b"\x00")]), FormatError, "overlap"),
        (make_dat(L2_START, [CODE]), FormatError, "entry point"),
    ],
)
def test_malformed_containers_are_rejected(raw: bytes, error: type[Exception], match: str) -> None:
    with pytest.raises(error, match=match):
        DspFirmware.from_bytes(raw)


def test_validate_rejects_empty_section() -> None:
    firmware = DspFirmware(ENTRY, (Section(*CODE), Section(TABLE[0], b"")))
    with pytest.raises(FormatError, match="empty or outside"):
        firmware.validate()


def test_to_bytes_enforces_flasher_size_limit() -> None:
    overhead = 24  # size, checksum, entry, one section header, terminator
    big = DspFirmware(L2_START, (Section(L2_START, bytes(MAX_FILE_SIZE - overhead)),))
    assert len(big.to_bytes()) == MAX_FILE_SIZE
    too_big = DspFirmware(L2_START, (Section(L2_START, bytes(MAX_FILE_SIZE - overhead + 1)),))
    with pytest.raises(FormatError, match="at most"):
        too_big.to_bytes()


@pytest.mark.parametrize(
    ("address", "data", "match"),
    [
        (CODE[0], b"", "empty"),
        (CODE[0] + 30, b"\x00\x00\x00", "single section"),
        (L2_START, b"\x00", "single section"),
    ],
)
def test_patch_refuses_unsafe_writes(address: int, data: bytes, match: str) -> None:
    firmware = DspFirmware.from_bytes(make_dat(ENTRY, [CODE, TABLE]))
    with pytest.raises(PatchError, match=match):
        firmware.patch(address, data)


def test_read_outside_sections_is_rejected() -> None:
    firmware = DspFirmware.from_bytes(make_dat(ENTRY, [CODE]))
    with pytest.raises(ValueError, match="single section"):
        firmware.read(CODE[0] + 30, 4)


_sections = st.dictionaries(
    keys=st.integers(min_value=0, max_value=0x3F).map(lambda n: L2_START + n * 0x1000),
    values=st.binary(min_size=1, max_size=0x100),
    min_size=1,
    max_size=8,
).map(lambda sections: sorted(sections.items()))


@given(sections=_sections)
def test_property_build_parse_roundtrip(sections: list[tuple[int, bytes]]) -> None:
    raw = make_dat(sections[0][0], sections)
    firmware = DspFirmware.from_bytes(raw)
    assert firmware.to_bytes() == raw
    for address, data in sections:
        assert firmware.read(address, len(data)) == data


def test_boundaries_that_must_be_accepted() -> None:
    top = (dsp_fw.L2_END - 4, b"\x01\x02\x03\x04")  # ends exactly at the top of L2
    adjacent = (CODE[0] + len(CODE[1]), b"\x05")  # starts exactly where CODE ends
    firmware = DspFirmware.from_bytes(make_dat(ENTRY, [CODE, adjacent, top]))
    assert firmware.read(*top[:1], 4) == top[1]
    whole = firmware.patch(CODE[0], b"\xff" * 32)  # exactly the full section
    assert whole.read(CODE[0], 32) == b"\xff" * 32
    assert len(whole.sections[0].data) == 32  # overwrite, never insert


def test_entry_point_one_past_section_end_is_rejected() -> None:
    with pytest.raises(FormatError, match="entry point"):
        DspFirmware.from_bytes(make_dat(CODE[0] + len(CODE[1]), [CODE]))


def test_patch_preserves_section_length() -> None:
    firmware = DspFirmware.from_bytes(make_dat(ENTRY, [CODE, TABLE]))
    patched = firmware.patch(TABLE[0] + 4, b"\x00\x00\x00\x00")
    assert [len(s.data) for s in patched.sections] == [len(s.data) for s in firmware.sections]


def test_section_header_with_exactly_eight_bytes_left_is_read_not_truncated() -> None:
    raw = seal_dat(struct.pack("<IIII", ENTRY, 4, CODE[0], 0x11) + struct.pack("<II", 1, CODE[0]))
    with pytest.raises(FormatError, match="past end of file"):
        DspFirmware.from_bytes(raw)


def test_trailing_byte_count_is_reported_exactly() -> None:
    raw = seal_dat(struct.pack("<III", ENTRY, 4, CODE[0]) + b"\x01" * 4 + b"\x00" * 6)
    with pytest.raises(FormatError, match=r"^2 trailing bytes"):
        DspFirmware.from_bytes(raw)
