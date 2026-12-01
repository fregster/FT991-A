import hashlib

import pytest

from ft991a import known_files
from ft991a.known_files import KNOWN_FILES, Kind, KnownFile, Origin


def test_pins_are_unique_lowercase_sha256() -> None:
    hashes = [k.sha256 for k in KNOWN_FILES]
    assert len(set(hashes)) == len(hashes)
    assert all(len(h) == 64 and h == h.lower() and int(h, 16) >= 0 for h in hashes)


def test_exactly_one_stock_baseline_per_firmware_kind() -> None:
    for kind in (Kind.MAIN, Kind.DSP, Kind.DISPLAY):
        stock = [k for k in KNOWN_FILES if k.kind is kind and k.origin is Origin.YAESU]
        assert len(stock) == 1


def test_every_firmware_baseline_has_verified_provenance() -> None:
    for kind in (Kind.MAIN, Kind.DSP, Kind.DISPLAY):
        stock = [k for k in KNOWN_FILES if k.kind is kind and k.origin is Origin.YAESU]
        assert [k.provenance_verified for k in stock] == [True]


def test_unknown_content_is_not_identified() -> None:
    assert known_files.identify(b"not firmware") is None
    assert not known_files.is_stock(b"not firmware", Kind.MAIN)


@pytest.fixture
def fake_pins(monkeypatch: pytest.MonkeyPatch) -> dict[bytes, KnownFile]:
    pins = {
        b"stock-main": KnownFile(
            "", Kind.MAIN, Origin.YAESU, "m", "1", "", provenance_verified=True
        ),
        b"unverified-dsp": KnownFile(
            "", Kind.DSP, Origin.YAESU, "d", "1", "", provenance_verified=False
        ),
        b"modded-main": KnownFile(
            "", Kind.MAIN, Origin.THIRD_PARTY, "m", "1+x", "", provenance_verified=True
        ),
    }
    by_hash = {hashlib.sha256(raw).hexdigest(): known for raw, known in pins.items()}
    monkeypatch.setattr(known_files, "_BY_HASH", by_hash)
    return pins


def test_is_stock_requires_yaesu_origin_and_matching_kind(
    fake_pins: dict[bytes, KnownFile],
) -> None:
    assert known_files.identify(b"stock-main") is fake_pins[b"stock-main"]
    assert known_files.is_stock(b"stock-main", Kind.MAIN)
    assert not known_files.is_stock(b"stock-main", Kind.DSP)
    assert not known_files.is_stock(b"modded-main", Kind.MAIN)


@pytest.mark.usefixtures("fake_pins")
def test_verified_stock_also_requires_verified_provenance() -> None:
    assert known_files.is_verified_stock(b"stock-main", Kind.MAIN)
    assert known_files.is_stock(b"unverified-dsp", Kind.DSP)
    assert not known_files.is_verified_stock(b"unverified-dsp", Kind.DSP)
    assert not known_files.is_verified_stock(b"modded-main", Kind.MAIN)
    assert not known_files.is_verified_stock(b"unknown", Kind.MAIN)
