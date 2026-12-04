"""Every pinned FTDX10, FTDX101 and FTX-1 file validates and re-encodes byte for byte (WS1 D1.5).

The salt each file validates with must be the one for its product, its tag must match its
pinned kind, and the decoded payload must be what ``analysis/ftdx10/NOTES.md`` §1,
``analysis/ftdx101/NOTES.md`` §1 and ``analysis/ftx1/NOTES.md`` §1 describe for that tag.
"""

from collections.abc import Callable

import pytest

from ft991a import sfl2
from ft991a.known_files import KNOWN_FILES, Kind, KnownFile, Model

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
OTHER = [k for k in KNOWN_FILES if k.model is not Model.FT991A]
TAG_KIND = {
    "MC": Kind.MAIN,
    "ID": Kind.DSP,
    "MD": Kind.DSP,
    "PC": Kind.DISPLAY,
    "SR": Kind.SDR,
    "AD": Kind.AF_CPU,
    "CR": Kind.ACCESSORY,
}

#: The C674x DSP images, booted from a TI AIS script ("TIPA") after a 12-byte Yaesu prefix.
AIS_IMAGES = {(Model.FTDX10, "ID"), (Model.FTDX101, "MD"), (Model.FTDX101, "AD")}


@pytest.mark.parametrize("known", OTHER, ids=[k.name for k in OTHER])
def test_every_pinned_file_validates_and_round_trips(
    firmware_file: Loader, known: KnownFile
) -> None:
    raw = firmware_file(known.name, known.version)
    salt = sfl2.salt_for(raw)
    assert salt.model == known.model
    decoded = sfl2.decode(raw, salt)
    assert TAG_KIND[decoded.tag] is known.kind
    assert sfl2.encode(decoded, salt) == raw
    assert f"[FIRM VERSION] : {known.version.replace('.', '-')}".encode() in decoded.header
    if (known.model, decoded.tag) in AIS_IMAGES:
        assert decoded.body[0x0C:0x10] == b"TIPA"
    elif decoded.tag in {"MC", "AD", "CR"}:
        assert decoded.body.startswith(b"S0")
        assert decoded.body.endswith(b"\r\n")
    elif decoded.tag == "SR":
        assert bytes.fromhex(decoded.body.decode("ascii").strip())[4:8] == b"\xff" * 4
