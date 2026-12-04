"""Unit tests for the C674x interpreter's resource rules and instructions (tests/c674x_emu.py).

Each test runs a few hand-written execute packets. A listing line is ``addr:<TAB>word<TAB>text``
as GNU objdump prints it; the words are not decoded, so they are zero here.
"""

import pytest

from c674x_emu import MASK32, REGISTERS, Machine, ModelError, Pool, parse_listing

BASE = 0x1000
DATA = 0x2000


def listing(*packets: str) -> str:
    """One string per execute packet, its instructions separated by ``" | "``."""
    lines = []
    address = BASE
    for packet in packets:
        for i, text in enumerate(packet.split(" | ")):
            prefix = "|| " if i else ""
            lines.append(f"{address:08x}:\t00000000 \t{prefix}{text}")
            address += 4
    return "\n".join(lines)


def run(*packets: str, regs: dict[str, int] | None = None) -> Machine:
    """Run the packets once, from the first to the end; return the machine."""
    text = listing(*packets)
    parsed = parse_listing(text)
    end = BASE + 4 * sum(len(p.split(" | ")) for p in packets)
    start = dict.fromkeys(REGISTERS, 0)
    start.update(regs or {})
    machine = Machine(
        parsed,
        Pool(concrete=True),
        dict(start),
        lambda a: (a * 3) & MASK32,
        lambda a: DATA <= a < DATA + 0x100,
    )
    machine.call(BASE, end)
    return machine


def test_unit_side_is_the_register_file() -> None:
    packets = parse_listing(listing("mpysp .M1X a1,b2,a3 | add .L2X b4,a5,b6"))
    one, two = packets[BASE].insns
    assert (one.side, one.cross, two.side, two.cross) == ("a", True, "b", True)


@pytest.mark.parametrize(
    ("writer", "reader"),
    [("add .L2 b1,1,b2", "add .L1X a1,b2,a3"), ("add .L1 a1,1,a2", "add .L2X b1,a2,b3")],
    ids=["side 1 reads B", "side 2 reads A"],
)
def test_a_fresh_cross_path_read_stalls_on_both_sides(writer: str, reader: str) -> None:
    assert run(writer, reader).stalls == 1
    assert run(writer, "nop 1", reader).stalls == 0


def test_one_cross_path_register_per_side_per_cycle() -> None:
    run("add .L1X a1,b2,a3 | add .S2X b1,a2,b3")  # one per side
    run("add .L1X a1,b2,a3 | add .S1X a4,b2,a6")  # one register, two units on side a
    with pytest.raises(ModelError, match=r"two cross-path reads on side a \(b2 and b5\)"):
        run("add .L1X a1,b2,a3 | add .S1X a4,b5,a6")


def test_at_most_four_reads_of_one_register() -> None:
    four = "add .L1 a1,a1,a2 | add .S1 a1,a1,a3"
    run(four)
    with pytest.raises(ModelError, match="a1 read more than 4 times"):
        run(four + " | add .D1 a1,1,a4")
    # reads as a condition do not count (stock lms() conditions seven instructions on a0)
    run(
        "[a1] mvk .L1 0,a2 | [a1] mvk .S1 0,a3 | [a1] mvk .D1 0,a4 | [a1] mvk .L2 0,b2"
        " | [a1] mvk .S2 0,b3 | [a1] mvk .D2 0,b4"
    )


def test_doubleword_loads_and_stores() -> None:
    machine = run(
        "lddw .D1T1 *a4++[a5],a1:a0 | ldndw .D2T2 *+b4(4),b1:b0",
        "nop 4",
        "stdw .D1T1 a1:a0,*a6 | stndw .D2T2 b1:b0,*+b6(4)",
        regs={"a4": DATA, "a5": 2, "b4": DATA, "a6": DATA + 0x10, "b6": DATA + 0x20},
    )
    assert machine.regs["a4"] == DATA + 16  # post-increment by a5 doublewords
    assert (machine.stores[DATA + 0x10], machine.stores[DATA + 0x14]) == (
        (DATA * 3) & MASK32,
        ((DATA + 4) * 3) & MASK32,
    )
    assert machine.stores[DATA + 0x24] == ((DATA + 4) * 3) & MASK32  # unaligned pair
    with pytest.raises(ModelError, match="not aligned"):
        run("lddw .D1T1 *a4,a1:a0", "nop 4", regs={"a4": DATA + 4})
    with pytest.raises(ModelError, match="not aligned"):
        run("stdw .D1T1 a1:a0,*a4", regs={"a4": DATA + 4})


def test_bit_reversal() -> None:
    machine = run("bitr .M1 a1,a2", "mv .L1 a2,a3", "mv .L1 a2,a4", regs={"a1": 0x0000_0003})
    # one delay slot: the next packet still reads the old a2, the one after the result
    assert (machine.regs["a3"], machine.regs["a4"]) == (0, 0xC000_0000)


def test_xor_of_a_symbolic_value_and_a_mask_is_one_node() -> None:
    pool = Pool(concrete=False)
    x = pool.symbol("a4", 0)
    assert pool.xor(0x8000_0000, x) is pool.xor(x, 0x8000_0000)
    with pytest.raises(ModelError, match="xor of two symbolic values"):
        pool.xor(x, pool.symbol("a4", 1))
