import ft991a_lab


def test_block_is_four_milliseconds() -> None:
    assert ft991a_lab.BLOCK_SIZE / ft991a_lab.SAMPLE_RATE_HZ == 0.004
