import pytest

from ft991a_lab import cw_metrics as m
from ft991a_lab import morse


def test_normalise() -> None:
    assert m.normalise([" ", "A", " ", " ", "B", " "]) == ["A", " ", "B"]
    assert m.normalise([]) == []


def test_edit_distance_known_answers() -> None:
    assert m.edit_distance("KITTEN", "SITTING") == 3
    assert m.edit_distance("", "ABC") == 3
    assert m.edit_distance("ABC", "") == 3
    assert m.edit_distance("ABC", "ABC") == 0


def test_alignment_paths() -> None:
    assert m.alignment("ABC", "ABC") == [(0, 0), (1, 1), (2, 2)]
    assert m.alignment("ABC", "AXC") == [(0, 0), (2, 2)]
    assert m.alignment("ABC", "AC") == [(0, 0), (2, 1)]
    assert m.alignment("AC", "ABC") == [(0, 0), (1, 2)]
    assert m.alignment("", "A") == []


def test_cer_and_wer() -> None:
    ref = morse.tokens("CQ DE AB1C")
    assert m.cer(ref, ref) == 0.0
    hyp = morse.tokens("CQ DE AB1")
    assert m.cer(ref, hyp) == pytest.approx(1 / 10)
    assert m.wer(ref, hyp) == pytest.approx(1 / 3)
    assert m.words([" ", "A", " ", "B", "C"]) == [("A",), ("B", "C")]
    with pytest.raises(ValueError, match="empty"):
        m.cer([" "], ["A"])
    with pytest.raises(ValueError, match="no words"):
        m.wer([], ["A"])


def test_pooled_counts() -> None:
    a = m.char_counts(morse.tokens("AB"), morse.tokens("A"))
    b = m.char_counts(morse.tokens("CDEF"), morse.tokens("CDEF"))
    assert m.pooled_rate([a, b]) == pytest.approx(1 / 6)
    w = m.word_counts(morse.tokens("AB CD"), morse.tokens("AB"))
    assert (w.errors, w.length) == (1, 2)
    with pytest.raises(ValueError, match="nothing"):
        m.pooled_rate([])


def test_false_per_minute() -> None:
    assert m.false_per_minute(["E", " ", "T"], 120.0) == 1.0
    with pytest.raises(ValueError, match="positive"):
        m.false_per_minute([], 0.0)


def test_acquisition() -> None:
    ref = morse.tokens("E AB CD")
    starts = [1.0, 2.0, 2.5, 4.0, 4.5]
    # The one-letter word does not count, so acquisition is at "AB".
    assert m.acquisition(ref, starts, morse.tokens("E AB CD")) == m.Acquisition(1, 1.0)
    got = m.acquisition(ref, starts, morse.tokens("E AX CD"))
    assert got == m.Acquisition(3, 3.0)
    assert m.acquisition(ref, starts, morse.tokens("T")) is None


def test_latencies() -> None:
    ref = morse.tokens("AB C")
    ends = [1.0, 2.0, 3.0]
    hyp = [" ", "A", "B", " ", " ", "C", " "]
    emits = [0.5, 1.2, 2.3, 2.6, 2.7, 3.4, 3.9]
    assert m.latencies(ref, ends, hyp, emits) == pytest.approx([0.2, 0.3, 0.4])
    assert m.latencies(ref, ends, [], []) == []


def test_wpm_error() -> None:
    assert m.wpm_error(22.0, 20.0) == pytest.approx(0.1)
