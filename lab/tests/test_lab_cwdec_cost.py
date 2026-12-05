from ft991a_lab import cwdec_cost as c


def test_stage_cycles_add_up() -> None:
    stage = c.Stage("x", mac=1, flop=2, sqrt=1, div=1, butterfly=1, calls=1)
    assert stage.cycles(c.NOMINAL) == 2 + 4 + 30 + 30 + 4 + 20


def test_block_estimates_fit_the_budget() -> None:
    typical, worst = c.block_cycles(c.NOMINAL)
    assert 0 < typical < worst <= 6000
    serial_typical, serial_worst = c.block_cycles(c.SERIAL)
    assert serial_typical > typical
    assert serial_worst > worst
    assert serial_worst <= 10_000  # G15 as set: the serial basis
    assert c.setting_change_cycles() > 0


def test_memory_layouts() -> None:
    assert c.state_bytes() == sum(i.size for i in c.state_layout())
    assert c.state_bytes() <= 1536
    assert c.constant_bytes() == sum(i.size for i in c.constant_layout())
