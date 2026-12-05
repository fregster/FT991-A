import pytest

from ft991a_lab import morse


def test_table_patterns_are_unique_and_well_formed() -> None:
    patterns = list(morse.ITU_M1677.values())
    assert len(set(patterns)) == len(patterns)
    assert all(set(p) <= {".", "-"} for p in patterns)
    # 26 letters + E acute, 10 figures, 18 punctuation marks and signs.
    assert len(patterns) == 55


def test_known_letters_and_signs() -> None:
    assert morse.ITU_M1677["A"] == ".-"
    assert morse.ITU_M1677["0"] == "-----"
    assert morse.ITU_M1677["<HH>"] == "." * 8
    assert morse.decode("...-.-") == "<SK>"
    assert morse.decode("-...-") == "="
    assert morse.decode("......") is None
    assert morse.decode("." * 8) == "<HH>"


def test_every_pattern_decodes_to_its_token() -> None:
    for token, pattern in morse.ITU_M1677.items():
        assert morse.decode(pattern) == token


def test_tree_index_and_table() -> None:
    assert morse.tree_index("") == 1
    assert morse.tree_index(".") == 2
    assert morse.tree_index("-") == 3
    assert morse.tree_index(".-") == 5
    table = morse.decode_table()
    assert len(table) == morse.TABLE_SIZE
    assert table[5] == "A"
    assert table[0] is None
    assert morse.decode_index(0) is None
    assert morse.decode_index(200) is None
    with pytest.raises(ValueError, match="not a Morse element"):
        morse.tree_index(".x")


def test_dot_seconds() -> None:
    assert morse.dot_seconds(20.0) == pytest.approx(0.06)
    with pytest.raises(ValueError, match="positive"):
        morse.dot_seconds(0.0)


def test_tokens() -> None:
    assert morse.tokens("  cq  de <sk> ") == ["C", "Q", " ", "D", "E", " ", "<SK>"]
    assert morse.tokens("A<AS>B") == ["A", "<AS>", "B"]
    with pytest.raises(ValueError, match="no Morse pattern"):
        morse.tokens("A#")
    with pytest.raises(ValueError, match="no Morse pattern"):
        morse.tokens("<SK")
