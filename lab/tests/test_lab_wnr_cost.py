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
    assert c.table_bytes(512) == 4 * (512 + 256 + 258 + 30)
