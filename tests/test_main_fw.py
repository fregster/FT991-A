import pytest
from hypothesis import given
from hypothesis import strategies as st

from builders import SYNTHETIC_PREAMBLE, make_sfl
from ft991a import sfl, srec
from ft991a.errors import ChecksumError, FormatError, PatchError
from ft991a.main_fw import ERASED_BYTE, IMAGE_SIZE, MainFirmware


def _raw(records: list[srec.Record]) -> bytes:
    lines = tuple(srec.format_record(r) for r in records)
    return sfl.encode(sfl.SflFile(SYNTHETIC_PREAMBLE, lines))


HEADER = srec.Record("0", 0, b"HEW")


def test_image_places_records_over_erased_background() -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(0x10, b"\x01\x02"), (0x20, b"\x03")]))
    image = firmware.image()
    assert len(image) == IMAGE_SIZE
    assert image[0x10:0x12] == b"\x01\x02"
    assert image[0x20] == 0x03
    assert image[0x00] == ERASED_BYTE
    assert firmware.read(0x10, 3) == b"\x01\x02\xff"


def test_checksum_is_32bit_byte_sum_over_header_range() -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(0x0, b"\x01\x02")]))
    expected = (0x60000 - 2) * 0xFF + 3
    assert firmware.computed_checksum() == expected
    assert firmware.sfl_file.header_checksum.value == expected


def test_unmodified_file_reencodes_byte_for_byte() -> None:
    raw = make_sfl([(0x100, bytes(range(16))), (0x110, bytes(range(16, 20)))])
    assert MainFirmware.from_bytes(raw).to_bytes() == raw


def test_wrong_header_checksum_is_rejected_unless_disabled() -> None:
    raw = _raw([HEADER, srec.Record("2", 0, b"\x01")])  # header says 00000000
    with pytest.raises(ChecksumError, match="CHECK SUM"):
        MainFirmware.from_bytes(raw)
    assert MainFirmware.from_bytes(raw, verify_checksum=False).read(0, 1) == b"\x01"


def test_patch_spanning_two_records_updates_both_and_checksum() -> None:
    original = MainFirmware.from_bytes(make_sfl([(0x10, b"\xaa" * 4), (0x14, b"\xbb" * 4)]))
    patched = original.patch(0x12, b"\x00\x00\x00\x00")
    assert patched.read(0x10, 8) == b"\xaa\xaa\x00\x00\x00\x00\xbb\xbb"
    assert len(patched.records) == len(original.records)
    reparsed = MainFirmware.from_bytes(patched.to_bytes())
    assert reparsed.read(0x10, 8) == patched.read(0x10, 8)
    assert reparsed.computed_checksum() == original.computed_checksum() - 2 * 0xAA - 2 * 0xBB


def test_patch_ignores_header_record_at_same_address() -> None:
    patched = MainFirmware.from_bytes(make_sfl([(0x0, b"\x11\x22")])).patch(0x0, b"\x33")
    assert patched.records[0] == srec.Record("0", 0, b"HEW     mot")
    assert patched.read(0, 2) == b"\x33\x22"


@pytest.mark.parametrize(
    ("address", "data", "match"),
    [
        (0x10, b"", "empty"),
        (0x12, b"\x00\x00\x00", "not fully covered"),  # runs past the last record
        (0x40, b"\x00", "not fully covered"),  # in the erased gap
    ],
)
def test_patch_refuses_unsafe_writes(address: int, data: bytes, match: str) -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(0x10, b"\xaa" * 4)]))
    with pytest.raises(PatchError, match=match):
        firmware.patch(address, data)


@pytest.mark.parametrize(("address", "length"), [(-1, 1), (0, -1), (IMAGE_SIZE - 1, 2)])
def test_read_rejects_out_of_range(address: int, length: int) -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(0x0, b"\x00")]))
    with pytest.raises(ValueError, match="outside"):
        firmware.read(address, length)


@pytest.mark.parametrize(
    ("records", "match"),
    [
        ([HEADER, srec.Record("8", 0, b"")], "no data records"),
        ([HEADER, srec.Record("2", 0, b"\x00\x00"), srec.Record("2", 1, b"\x00")], "overlap"),
        ([HEADER, srec.Record("2", IMAGE_SIZE - 1, b"\x00\x00")], "beyond"),
    ],
)
def test_layout_violations_are_rejected(records: list[srec.Record], match: str) -> None:
    with pytest.raises(FormatError, match=match):
        MainFirmware.from_bytes(_raw(records), verify_checksum=False)


_chunks = st.dictionaries(
    keys=st.integers(min_value=0, max_value=0x3FFF).map(lambda n: n * 0x20),
    values=st.binary(min_size=1, max_size=32),
    max_size=12,
).map(lambda chunks: sorted(chunks.items()))


@given(
    chunks=_chunks.filter(bool),
    patch_at=st.integers(min_value=0),
    byte=st.binary(min_size=1, max_size=1),
)
def test_property_patch_then_reencode_preserves_everything_else(
    chunks: list[tuple[int, bytes]], patch_at: int, byte: bytes
) -> None:
    original = MainFirmware.from_bytes(make_sfl(chunks))
    address, data = chunks[patch_at % len(chunks)]
    target = address + (patch_at % len(data))
    patched = MainFirmware.from_bytes(original.patch(target, byte).to_bytes())
    before, after = original.image(), patched.image()
    assert after[target : target + 1] == byte
    assert before[:target] == after[:target]
    assert before[target + 1 :] == after[target + 1 :]


def test_read_boundaries_that_must_be_accepted() -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(0x0, b"\x00")]))
    assert firmware.read(0, 0) == b""
    assert firmware.read(IMAGE_SIZE - 1, 1) == b"\xff"


def test_record_ending_exactly_at_image_end_is_accepted() -> None:
    firmware = MainFirmware.from_bytes(make_sfl([(IMAGE_SIZE - 2, b"\x12\x34")]))
    assert firmware.read(IMAGE_SIZE - 2, 2) == b"\x12\x34"
