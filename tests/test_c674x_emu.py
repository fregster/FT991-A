"""Unit tests for the C674x interpreter's resource rules and instructions (tests/c674x_emu.py).

Each test runs a few hand-written execute packets. A listing line is ``addr:<TAB>word<TAB>text``
as GNU objdump prints it; the words are not decoded, so they are zero here.
"""

import pytest

from c674x_emu import MASK32, REGISTERS, Machine, ModelError, Pool, Value, parse_listing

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
        "lddw .D1T1 *a4++[a5],a1:a0",
        "ldndw .D2T2 *+b4(4),b1:b0",  # a nonaligned access is alone in its cycle
        "nop 4",
        "stdw .D1T1 a1:a0,*a6",
        "stndw .D2T2 b1:b0,*+b6(4)",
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


def test_intspu_converts_an_unsigned_word() -> None:
    machine = run("intspu .L1 a1,a2", "nop 3", "mv .L1 a2,a3", regs={"a1": 0xFFFF_FFFF})
    assert machine.regs["a3"] == 0x4F80_0000  # 2^32, rounded to single precision


def test_symbolic_integer_operations_have_one_form_per_meaning() -> None:
    pool = Pool(concrete=False)
    k = pool.symbol("k")
    assert pool.integer("add", 127, k) is pool.integer("add", k, 127)
    assert pool.integer("cmpgt", k, 127) is pool.integer("cmplt", 127, k)
    assert pool.unary("rcpsp", k) is pool.node("rcpsp", k)
    assert pool.unary("intsp", 3) == 0x4040_0000  # a concrete source is computed
    with pytest.raises(ModelError, match="shl of two symbolic values"):
        pool.integer("shl", k, pool.symbol("n"))


def test_an_inlined_exponent_runs_on_symbolic_values() -> None:
    """expf's exponent path: SPTRUNC, INTSP, ADD, SHL, CMPLT and CMPGT of a symbolic value
    give nodes, and a MV under the compare a select."""
    pool = Pool(concrete=False)
    x = pool.symbol("x")
    start: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    start.update(a1=x, a5=127, b5=127, a7=7)
    text = listing(
        "sptrunc .L1 a1,a2",
        "nop 3",
        "intsp .L1 a2,a9 | add .S1 a2,a5,a3 | cmpgt .L2X b5,a2,b0",
        "shl .S1 a3,23,a4 | cmplt .L1 a2,a5,a0",
        "[a0] mv .L1 a7,a8 | [!b0] mv .S1 a7,a6",
        "nop 3",
    )
    machine = Machine(parse_listing(text), pool, start, lambda _: 0, lambda _: False)
    machine.call(BASE, BASE + 4 * 10)
    k = pool.node("sptrunc", x)
    assert machine.regs["a9"] is pool.node("intsp", k)
    assert machine.regs["a4"] is pool.node("shl", pool.node("add", k, 127), 23)
    assert machine.regs["a8"] is pool.ite(pool.node("cmplt", k, 127), 7, 0)
    # CMPGT 127,k is CMPLT k,127: the same node as a0's
    assert machine.regs["a6"] is pool.ite(pool.node("cmplt", k, 127), 0, 7)


def test_an_interrupt_lands_every_result_in_flight() -> None:
    """drain: a packet boundary outside a branch's delay slots completes everything in
    flight, so code that reads a register's old value after issuing a write to it (multiple
    assignment) sees the new value, and single-assignment code is unchanged."""
    packets = ("ldw .D1T1 *a4,a1", "mv .L1 a1,a2", "nop 3", "mv .L1 a1,a3")
    data = {"a4": DATA, "a1": 5}
    plain = run(*packets, regs=data)
    assert (plain.regs["a2"], plain.regs["a3"]) == (5, (DATA * 3) & MASK32)
    text = listing(*packets)
    start: dict[str, Value] = dict.fromkeys(REGISTERS, 0)
    start.update(data)
    machine = Machine(
        parse_listing(text), Pool(concrete=True), start, lambda a: (a * 3) & MASK32, lambda _: False
    )
    machine.drain = True
    machine.call(BASE, BASE + 4 * len(packets))
    assert machine.regs["a2"] == machine.regs["a3"] == (DATA * 3) & MASK32


def test_no_single_cycle_write_through_a_unit_three_cycles_after_a_four_cycle_one() -> None:
    """SPRUFE8B 3.8.12 (WS10 DF): an ADDSP issued on cycle I writes through its unit on
    cycle I + 3, so a single-cycle instruction there on that unit is a write hazard."""
    addsp = "addsp .L1 a1,a2,a3"
    run(addsp, "nop 1", "nop 1", "mv .S1 a4,a5", "nop 4")  # another unit
    run(addsp, "nop 1", "nop 1", "nop 1", "mv .L1 a4,a5", "nop 4")  # one cycle later
    run(addsp, "nop 1", "nop 1", "addsp .L1 a4,a5,a6", "nop 4")  # two 4-cycle writes 3 cycles apart
    run(addsp, "nop 1", "nop 1", "mvc .S2 b1,ilc | mv .L2 b4,b5", "nop 4")  # MVC: control register
    with pytest.raises(ModelError, match=r"write the register file through \.L1 in cycle 3"):
        run(addsp, "nop 1", "nop 1", "mv .L1 a4,a5")
    with pytest.raises(ModelError, match=r"through \.S2 in cycle 3 \(SPRUFE8B 3.8.12"):
        run("subsp .S2 b1,b2,b3", "nop 2", "mvk .S2 0,b4", "nop 4")


def test_a_tolerated_write_hazard_is_recorded_not_raised() -> None:
    text = listing("addsp .L1 a1,a2,a3", "nop 2", "mv .L1 a4,a5", "nop 4")
    end = BASE + 16
    machine = Machine(
        parse_listing(text),
        Pool(concrete=True),
        dict.fromkeys(REGISTERS, 0),
        lambda _: 0,
        lambda _: False,
    )
    machine.tolerated = frozenset({BASE + 8})
    machine.call(BASE, end)
    assert machine.tolerated_seen == {BASE + 8}


def test_a_nonaligned_access_is_alone_in_its_cycle() -> None:
    """SPRUFE8B 3.8.5: "No other memory access may be used in parallel with a nonaligned
    memory access" (WS10 DF: the NLMS tap loop paired LDNDW and STNDW)."""
    run("ldndw .D1T1 *a8,a1:a0", "nop 4", regs={"a8": DATA})
    run("lddw .D1T1 *a8,a1:a0 | lddw .D2T2 *b8,b1:b0", "nop 4", regs={"a8": DATA, "b8": DATA + 8})
    with pytest.raises(ModelError, match="nonaligned"):
        run("ldndw .D1T1 *a8,a1:a0 | ldw .D2T2 *b8,b1", regs={"a8": DATA, "b8": DATA})
    with pytest.raises(ModelError, match="nonaligned"):
        run("ldndw .D1T1 *a8,a1:a0 | stndw .D2T2 b1:b0,*b8", regs={"a8": DATA, "b8": DATA + 16})
