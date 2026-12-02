"""Golden test for WS7 D7.2: the vendor CAT command YI (``patches/cat-build-id/``).

The patch set builds on stock MAIN V02.07 into a pinned image, its evidence resolves to
sections tagged verified, and only the declared bytes change. A host model of the stock
dispatcher (linear scan of the code string, then the port-1 and port-2 tables;
``analysis/main/cat_dispatch.md`` section 2) finds YI in slot 9 on both ports, BG nowhere,
and every other code unchanged. The handler's answer text matches the registry entry and
the length it reports.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "cat-build-id" / "cat-build-id.toml"
PIN = ("ba9be8c7b0ad57e8c92e2f2dad14f3efb2b9fe187c68d05c857a9ddf52f66be4", 716_662)

CODES, COUNT = 0x20626, 113  # code string and port-1 scan count
PORT1, PORT2 = 0x20462, 0x2551E  # handler tables (longwords, index order)
HANDLER = 0x3E000
ANSWER = b"YI01CATID001;"


def codes(image: bytes) -> list[str]:
    return [image[CODES + 2 * i : CODES + 2 * i + 2].decode("ascii") for i in range(COUNT)]


def handler(image: bytes, table: int, code: str) -> int:
    """The handler the stock dispatcher calls for ``code`` (first match in the string)."""
    index = codes(image).index(code)
    return int.from_bytes(image[table + 4 * index : table + 4 * index + 4], "big")


@pytest.fixture(scope="module")
def built(firmware_file: Loader) -> tuple[MainFirmware, MainFirmware, PatchSet]:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, [patch_set]) == result  # reproducible
    return MainFirmware.from_bytes(raw), MainFirmware.from_bytes(result.image), patch_set


def test_only_declared_bytes_change(built: tuple[MainFirmware, MainFirmware, PatchSet]) -> None:
    stock, patched, patch_set = built
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    before, after = stock.image(), patched.image()
    changed = {a for a in range(len(before)) if before[a] != after[a]}
    assert changed <= declared
    assert len(declared - changed) < 4


def test_dispatch_finds_yi_on_both_ports(
    built: tuple[MainFirmware, MainFirmware, PatchSet],
) -> None:
    stock, patched = built[0].image(), built[1].image()
    assert "BG" in codes(stock)
    assert "BG" not in codes(patched)
    assert "YI" not in codes(stock)
    assert codes(patched).index("YI") == 9
    assert handler(patched, PORT1, "YI") == handler(patched, PORT2, "YI") == HANDLER
    for code in set(codes(stock)) - {"BG"}:
        assert handler(patched, PORT1, code) == handler(stock, PORT1, code), code
        assert handler(patched, PORT2, code) == handler(stock, PORT2, code), code


def test_answer_matches_registry_and_length(
    built: tuple[MainFirmware, MainFirmware, PatchSet],
) -> None:
    _, patched, patch_set = built
    (section,) = patch_set.sections
    text = ANSWER[2:]
    start = section.data.find(text)
    assert start > 0
    assert section.data.index(b";", start) == start + len(text) - 1  # the copy loop's stop
    length = re.search(rb"\xf8(.)\x5a\x02\x04\x0c", section.data)  # mov.b #n,r0l; jmp @0x2040C
    assert length is not None
    assert length[1][0] == len(ANSWER)
    registry = (REPO_ROOT / "docs" / "cat" / "vendor-commands.md").read_text(encoding="utf-8")
    assert f"| `{text[2:-1].decode()}` | `cat-build-id` revision 1 |" in registry
    assert patched.read(HANDLER, len(section.data)) == section.data
