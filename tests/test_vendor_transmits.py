"""Only registry codes marked **transmits** may reach a keying path (ADR 0012, WS7 D7.8).

What can be checked today, without a firmware patch for the transmitting code:

- **Registry:** every row says ``yes`` or ``no``; ``YW`` is the only ``yes``.
- **Definitions:** a ``no`` code's definition never describes keying; the ``yes`` code's
  definition has a two-step start, a stop form, and maps all twelve ADR 0012 controls.
- **Client:** the client's read and set refuse every form of a transmitting code, and the
  registered reads it may send are all ``no`` codes. The one way ``YW`` reaches a radio is
  the bench entry point (ADR 0015 §4), checked in ``tests/test_cat_yw_bench.py``.
- **Patch sets:** no MAIN patch set writes a keying bit or calls a keying routine, except a
  patch set listed for a ``yes`` code. The scan resolves ``@0x...`` and ``@symbol``
  operands of ``bset``/``bst``/``bnot``/``bist``, byte stores and ``jsr``/``jmp``; it cannot
  follow a pointer register.

What D7.9 adds in firmware: a golden test that a build without ``YW`` keeps every keying
path stock, and interpreter tests that ``patches/swr-sweep/`` reaches the CAT TX request
only through the prepare/start pair.
"""

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from ft991a.cat.denylist import check
from ft991a.cat.errors import DeniedCommandError
from ft991a.cat.vendor import VENDOR_READS
from ft991a.cat.yw import PREPARE, STATUS, STOP, Sweep, page_frame, start_frame

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs/cat").is_dir())
REGISTRY = (ROOT / "docs/cat/vendor-commands.md").read_text(encoding="utf-8")
PATCHES = ROOT / "patches"

#: Bits whose setting keys the transmitter (``analysis/main/f0_facts.md`` §2.2,
#: ``swr_scan.md`` Q2): byte address to the keying bits (``None``: every bit).
KEYING_BITS: dict[int, frozenset[int] | None] = {
    0xFF202E: frozenset({7}),  # CAT TX request (bit 6 is the dispatcher's busy flag)
    0xFF2012: None,  # mic PTT, MOX, CW key-down, voice playback, key line, VOX
    0xFF2013: frozenset({1}),  # second hardware PTT
    0xFF2015: frozenset({1}),  # T.CALL
    0xFFFBA4: None,  # T/R and RF-enable outputs
}
#: Routines that key: the CAT TX and MX handlers.
KEYING_ROUTINES = {0x241BE: "CAT TX handler", 0x22C42: "CAT MX handler"}
KEYING_WORDS = ("TX1", "key the transmitter", "keys the transmitter", "keyed", "carrier")

_BIT_OP = re.compile(
    r"^\s*(bset|bst|bnot|bist)(?:\.b)?\s+#(\d)\s*,\s*@(\w+)(?::\d+)?", re.MULTILINE
)
_STORE = re.compile(r"^\s*mov\.[bwl]\s+[^,\n]+,\s*@(\w+)(?::\d+)?\s*$", re.MULTILINE)
_CALL = re.compile(r"^\s*(jsr|jmp)\s+@(\w+)(?::\d+)?\s*$", re.MULTILINE)


def registry_rows() -> dict[str, tuple[str, str, str]]:
    """Code to (status, transmits, patch set)."""
    part = REGISTRY.split("## Registry", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"^\| `([A-Z]{2})` \| [^|]+ \| [^|]+ \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$",
        part,
        re.MULTILINE,
    )
    return {code: (s.strip(), t.strip(), p.strip()) for code, s, t, p in rows}


def definition(code: str) -> str:
    start = REGISTRY.index(f"### {code}:")
    end = REGISTRY.find("\n### ", start + 1)
    return REGISTRY[start : None if end < 0 else end]


def _resolve(operand: str, symbols: dict[str, int]) -> int | None:
    if operand in symbols:
        return symbols[operand]
    return int(operand, 16) if re.fullmatch(r"0x[0-9a-fA-F]+", operand) else None


def keying_writes(asm: str, symbols: dict[str, int]) -> list[str]:
    """The keying writes and calls in one assembly block."""
    found = []
    for op, bit, target in _BIT_OP.findall(asm):
        address = _resolve(target, symbols)
        if address in KEYING_BITS:
            bits = KEYING_BITS[address]
            if bits is None or int(bit) in bits:
                found.append(f"{op} #{bit} at {address:#x}")
    for target in _STORE.findall(asm):
        address = _resolve(target, symbols)
        if address in KEYING_BITS:
            found.append(f"store to {address:#x}")
    for op, target in _CALL.findall(asm):
        address = _resolve(target, symbols)
        if address in KEYING_ROUTINES:
            found.append(f"{op} to the {KEYING_ROUTINES[address]}")
    return found


def asm_blocks(node: Any) -> list[tuple[str, dict[str, int]]]:  # noqa: ANN401 (TOML tree)
    """Every ``asm`` text in a TOML tree, with the symbols beside it."""
    if isinstance(node, list):
        return [block for item in node for block in asm_blocks(item)]
    if not isinstance(node, dict):
        return []
    blocks = [(node["asm"], dict(node.get("symbols", {})))] if "asm" in node else []
    return blocks + [block for value in node.values() for block in asm_blocks(value)]


def transmitting_patch_dirs() -> set[str]:
    rows = registry_rows().values()
    return {re.sub(r"`|/.*", "", p.split("patches/")[1]) for _, t, p in rows if t == "yes"}


# --------------------------------------------------------------------------- registry


def test_every_row_says_whether_it_transmits() -> None:
    rows = registry_rows()
    assert set(rows) == {"YI", "YN", "YL", "YP", "YX", "YS", "YW"}
    assert {t for _, t, _ in rows.values()} == {"yes", "no"}
    assert [code for code, (_, t, _) in rows.items() if t == "yes"] == ["YW"]


def test_a_transmitting_code_starts_reserved_or_proposed() -> None:
    for status, transmits, _ in registry_rows().values():
        if transmits == "yes":
            assert status.split()[0] in {"reserved", "proposed", "released"}


@pytest.mark.parametrize("code", [c for c, (_, t, _) in registry_rows().items() if t == "no"])
def test_a_non_transmitting_definition_never_describes_keying(code: str) -> None:
    text = definition(code)
    assert not [word for word in KEYING_WORDS if word in text]


def test_the_transmitting_definition_meets_adr_0012() -> None:
    text = definition("YW")
    assert "prepare" in text
    assert "token" in text
    assert "stop" in text
    controls = text.split("#### ADR 0012 controls", 1)[1]
    numbers = re.findall(r"^\| (\d+) \|", controls, re.MULTILINE)
    assert numbers == [str(n) for n in range(1, 13)]


def test_the_vocabulary_catches_keying() -> None:
    assert [w for w in KEYING_WORDS if w in definition("YW")]


# --------------------------------------------------------------------------- client


@pytest.mark.parametrize(
    "frame",
    [
        PREPARE,
        STATUS,
        STOP,
        page_frame(0),
        start_frame(Sweep(1234, 14_100_000, 100_000, 11, "5")),
    ],
)
def test_the_client_cannot_send_a_transmitting_code(frame: str) -> None:
    with pytest.raises(DeniedCommandError):
        check(frame)


def test_client_reads_are_non_transmitting_codes() -> None:
    rows = registry_rows()
    assert all(rows[code][1] == "no" for code in VENDOR_READS)


# --------------------------------------------------------------------------- patch sets


def test_no_patch_set_keys_unless_its_code_transmits() -> None:
    allowed = transmitting_patch_dirs()
    assert allowed == {"swr-sweep"}
    blocks = 0
    offenders = []
    for toml in sorted(PATCHES.glob("*/*.toml")):
        data = tomllib.loads(toml.read_text(encoding="utf-8"))
        if data.get("target") != "main":
            continue
        for asm, symbols in asm_blocks(data):
            blocks += 1
            if toml.parent.name not in allowed:
                offenders += [f"{toml.parent.name}: {w}" for w in keying_writes(asm, symbols)]
    assert blocks > 20  # the scan saw the MAIN patch sets
    assert offenders == []


@pytest.mark.parametrize(
    ("asm", "symbols", "found"),
    [
        ("\tbset #7,@0xFF202E:32\n", {}, ["bset #7 at 0xff202e"]),
        ("\tbset\t#7,@req:32\n", {"req": 0xFF202E}, ["bset #7 at 0xff202e"]),
        ("\tbset #6,@0xFF202E:32\n", {}, []),  # the dispatcher's busy flag
        ("\tbclr #7,@0xFF202E:32\n", {}, []),  # unkeying is not keying
        ("\tbst #6,@0xFF2012:32\n", {}, ["bst #6 at 0xff2012"]),
        ("\tbnot #2,@port\n", {"port": 0xFFFBA4}, ["bnot #2 at 0xfffba4"]),
        ("\tbist #1,@0xFF2013:32\n", {}, ["bist #1 at 0xff2013"]),
        ("\tbset #0,@0xFF2013:32\n", {}, []),
        ("\tbset #1,@0xFF2015:32\n", {}, ["bset #1 at 0xff2015"]),
        ("\tbset #1,@er2\n", {}, []),  # a pointer register: not followed
        ("\tmov.b r0l,@0xFF2012:32\n", {}, ["store to 0xff2012"]),
        ("\tmov.b @0xFF2012:32,r0l\n", {}, []),  # a read
        ("\tjsr @0x241BE:24\n", {}, ["jsr to the CAT TX handler"]),
        ("\tjmp @mx\n", {"mx": 0x22C42}, ["jmp to the CAT MX handler"]),
        ("\tjsr @0x2040C:24\n", {}, []),
    ],
)
def test_the_patch_scan(asm: str, symbols: dict[str, int], found: list[str]) -> None:
    assert keying_writes(asm, symbols) == found


def test_asm_blocks_walks_the_tree() -> None:
    tree = {"a": [{"asm": "x", "symbols": {"s": 1}}, 3], "b": {"c": {"asm": "y"}}}
    assert asm_blocks(tree) == [("x", {"s": 1}), ("y", {})]
