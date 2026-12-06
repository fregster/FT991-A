"""No SH-2A code of ours puts a PC-relative load in a delay slot (``layout_state2.md`` §23).

The TFT CPU does not run ``mov.w``/``mov.l @(disp,PC)`` or ``mova`` in the slot of a delayed
branch the way the slot's own address would give: the SH-1/SH-2 manuals compute it from the
branch target, the SH-3/SH-4 manuals forbid it (slot illegal instruction), and the stock
compiler never emits it. tft-final's scope tap filter and its New scope frame routine did,
and the display locked up on the radio. Our interpreter now refuses the form
(``tests/sh2a_emu.py``); this test reads every ``sh2a`` source in every patch set, so code
that no emulated test reaches is covered too. No firmware is needed.
"""

import itertools
import re
from pathlib import Path

import pytest

from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
#: Delayed branches (``jsr/n``, ``rts/n`` and ``rtv/n`` have no delay slot).
DELAYED = re.compile(r"^(bra|bsr|braf|bsrf|jmp|jsr|rts|rte|bt/s|bf/s|bt\.s|bf\.s)(?![/\w.])")
#: PC-relative loads: ``mova``, or ``mov.w``/``mov.l`` whose source is a label or address.
PC_RELATIVE = re.compile(r"^(mova\b|mov\.[wl]\s+[^@#\s,][^,]*,\s*r\d+$)")
LABEL = re.compile(r"^[\w.$]+:\s*")


def statements(source: str) -> list[str]:
    """The statements of ``source``, labels and comments removed, one per entry."""
    out = []
    for raw in source.splitlines():
        text = raw.split("!", 1)[0].strip()
        while match := LABEL.match(text):
            text = text[match.end() :]
        if text:
            out.append(" ".join(text.split()))
    return out


def slot_loads(source: str) -> list[tuple[str, str]]:
    """Every (delayed branch, PC-relative load in its slot) pair in ``source``."""
    found = statements(source)
    return [
        (branch, slot)
        for branch, slot in itertools.pairwise(found)
        if DELAYED.match(branch) and PC_RELATIVE.match(slot)
    ]


@pytest.mark.parametrize(
    ("source", "pairs"),
    [
        ("\tbra .-0x98\n\tmov.l 9f+8,r1\n", [("bra .-0x98", "mov.l 9f+8,r1")]),
        ("\tbsr 50f\n1:\tmov.w 2f,r3\n", [("bsr 50f", "mov.w 2f,r3")]),
        ("\tbf/s 4f\n\tmova 9f,r0\n", [("bf/s 4f", "mova 9f,r0")]),
        ("\trts\n\tmov.l 9f,r1 ! comment\n", [("rts", "mov.l 9f,r1")]),
        ("\tjsr/n @r3\n\tmov.l 1f,r1\n", []),  # jsr/n has no slot
        ("\trts/n\n\tmov.l 1f,r1\n", []),
        ("\tbra 5f\n\tmov.l @(4,r1),r0\n", []),  # register-relative
        ("\tbra 5f\n\tmov.l r0,@r1\n", []),
        ("\tbra 5f\n\tmov #1,r0\n", []),
        ("\tmov.l 84f,r1\n\tbra 5f\n\tnop\n", []),
    ],
)
def test_the_scanner_finds_exactly_the_slot_loads(
    source: str, pairs: list[tuple[str, str]]
) -> None:
    assert slot_loads(source) == pairs


def test_no_patch_set_puts_a_pc_relative_load_in_a_delay_slot() -> None:
    paths = sorted((REPO_ROOT / "patches").rglob("*.toml"))
    checked = 0
    bad = []
    for path in paths:
        if path.name.startswith("_"):
            continue
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=path.name)
        items = [a for e in patch_set.entries for a in e.assemblies]
        items += [a for s in patch_set.sections for a in s.assemblies]
        for item in items:
            if item.arch == "sh2a":
                checked += 1
                bad += [(path.name, hex(item.address), *pair) for pair in slot_loads(item.source)]
    assert checked > 50  # the TFT sets' code is all read
    assert bad == []
