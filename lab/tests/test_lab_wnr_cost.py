from ft991a_lab import wiener as w
from ft991a_lab import wnr_cost as c


def test_fft_cycles_known_value() -> None:
    # 128 butterflies x 4 + 63 inner loops x 10 + 64 bit-reversal steps x 6
    assert c.fft_cycles(64) == 4 * 32 * 6 + 10 * 63 + 6 * 64


def test_spreading_bounds_the_worst_block() -> None:
    worst = [c.estimate(w.layout(512, s)).worst_block for s in (1, 2, 3, 5)]
    assert worst == sorted(worst)
    e = c.estimate(w.layout(512, 1))
    assert e.worst_block >= max(e.steps)
    assert e.worst_fraction < 0.05
    assert e.mean_block < e.worst_block
    assert e.frame_cycles > sum(e.steps)


def test_memory_of_the_all_modes_build() -> None:
    assert c.QUEUE_CAP == 288
    # sizeof with GCC 16.2.0 tic6x -O2 (include/wnr.h); 10,204 B in one object before #95
    assert (c.state_bytes(), c.buffers_bytes()) == (6_224, 1_152)
    assert c.state_bytes() <= c.STATE_BUDGET
    assert c.buffers_bytes() <= c.BUFFERS_BUDGET
    assert c.estimate(w.MODES[0]).state_bytes == 7_376
    assert c.table_bytes() == 4 * (257 + 258 + 30 + 4)
    low, high = c.code_bytes()
    assert c.RTS_BYTES < low < high
    a, b = c.REGIONS
    assert (a.size, b.size) == (13_312, 8_256)
