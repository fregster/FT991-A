"""CW decoder metrics (WS5 D5.6).

Text is compared as token sequences (:func:`ft991a_lab.morse.tokens`): a letter, figure,
punctuation mark or procedure sign is one token, and a word gap is one space token.

- **Character error rate (CER):** Levenshtein distance (substitutions, insertions,
  deletions, each cost 1) between the reference and decoded tokens, spaces included,
  divided by the number of reference tokens. Pooled over several runs it is the summed
  distance over the summed reference length (:func:`pooled_rate`).
- **Word error rate (WER):** the same over words (a word is the token run between spaces).
- **False characters per minute:** decoded non-space tokens per minute of a signal that
  has no CW in it (noise only, or a carrier only).
- **Acquisition:** the first reference word (two tokens or more, so a lucky ``E`` or
  ``T`` does not count) that the alignment matches token for token. Reported as the
  number of reference characters keyed before it and the time its first key-down comes
  after the first key-down of the text. ``None`` if no word is ever decoded.
- **WPM error:** the decoder's speed estimate against the character speed sent,
  ``estimate / true - 1``.
- **Latency:** for each correctly decoded character, the time from its last key-up to
  the decoder emitting it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

SPACE = " "


def normalise(seq: Sequence[str]) -> list[str]:
    """Collapse runs of spaces to one and drop leading and trailing spaces."""
    out: list[str] = []
    for token in seq:
        if token == SPACE and (not out or out[-1] == SPACE):
            continue
        out.append(token)
    if out and out[-1] == SPACE:
        out.pop()
    return out


def _table(ref: Sequence[object], hyp: Sequence[object]) -> list[list[int]]:
    rows = [list(range(len(hyp) + 1))]
    for i, r in enumerate(ref, 1):
        row = [i]
        prev = rows[-1]
        for j, h in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (r != h)))
        rows.append(row)
    return rows


def edit_distance(ref: Sequence[object], hyp: Sequence[object]) -> int:
    """Levenshtein distance between two sequences."""
    return _table(ref, hyp)[-1][-1]


def alignment(ref: Sequence[object], hyp: Sequence[object]) -> list[tuple[int, int]]:
    """Index pairs ``(i, j)`` where ``ref[i] == hyp[j]`` on one minimum-distance path.

    Ties prefer a match, then a deletion, then an insertion, which keeps the path
    deterministic.
    """
    rows = _table(ref, hyp)
    pairs: list[tuple[int, int]] = []
    i, j = len(ref), len(hyp)
    while i and j:
        if ref[i - 1] == hyp[j - 1] and rows[i][j] == rows[i - 1][j - 1]:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif rows[i][j] == rows[i - 1][j - 1] + 1:
            i, j = i - 1, j - 1
        elif rows[i][j] == rows[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def cer(ref: Sequence[str], hyp: Sequence[str]) -> float:
    """Character error rate of ``hyp`` against a non-empty ``ref``."""
    r, h = normalise(ref), normalise(hyp)
    if not r:
        msg = "the reference is empty"
        raise ValueError(msg)
    return edit_distance(r, h) / len(r)


def words(seq: Sequence[str]) -> list[tuple[str, ...]]:
    """The words of a token sequence."""
    out: list[tuple[str, ...]] = []
    current: list[str] = []
    for token in [*normalise(seq), SPACE]:
        if token == SPACE:
            if current:
                out.append(tuple(current))
            current = []
        else:
            current.append(token)
    return out


def wer(ref: Sequence[str], hyp: Sequence[str]) -> float:
    """Word error rate of ``hyp`` against a ``ref`` with at least one word."""
    r = words(ref)
    if not r:
        msg = "the reference has no words"
        raise ValueError(msg)
    return edit_distance(r, words(hyp)) / len(r)


@dataclass(frozen=True)
class Counts:
    """Edit distance and reference length, for pooling rates over runs."""

    errors: int
    length: int


def char_counts(ref: Sequence[str], hyp: Sequence[str]) -> Counts:
    """CER numerator and denominator."""
    r = normalise(ref)
    return Counts(edit_distance(r, normalise(hyp)), len(r))


def word_counts(ref: Sequence[str], hyp: Sequence[str]) -> Counts:
    """WER numerator and denominator."""
    r = words(ref)
    return Counts(edit_distance(r, words(hyp)), len(r))


def pooled_rate(counts: Sequence[Counts]) -> float:
    """Summed errors over summed length."""
    length = sum(c.length for c in counts)
    if not length:
        msg = "nothing to pool"
        raise ValueError(msg)
    return sum(c.errors for c in counts) / length


def false_per_minute(hyp: Sequence[str], duration_s: float) -> float:
    """Decoded non-space tokens per minute on a signal with no CW."""
    if duration_s <= 0.0:
        msg = f"duration must be positive, got {duration_s}"
        raise ValueError(msg)
    return sum(1 for t in hyp if t != SPACE) * 60.0 / duration_s


@dataclass(frozen=True)
class Acquisition:
    """Where decoding first succeeds (see the module docstring)."""

    chars_before: int
    seconds: float


def acquisition(
    ref: Sequence[str],
    char_starts: Sequence[float],
    hyp: Sequence[str],
) -> Acquisition | None:
    """First correctly decoded word of two or more tokens.

    ``char_starts`` gives the first key-down time of each non-space reference token, in
    order. ``ref`` must already be normalised (as :func:`ft991a_lab.morse.tokens` gives).
    """
    matched = {i for i, _ in alignment(ref, normalise(hyp))}
    char_index = 0
    word: list[int] = []
    word_first_char = 0
    for i, token in enumerate([*ref, SPACE]):
        if token != SPACE:
            if not word:
                word_first_char = char_index
            word.append(i)
            char_index += 1
            continue
        if len(word) >= 2 and all(k in matched for k in word):  # noqa: PLR2004 (see docstring)
            seconds = char_starts[word_first_char] - char_starts[0]
            return Acquisition(word_first_char, seconds)
        word = []
    return None


def latencies(
    ref: Sequence[str],
    char_ends: Sequence[float],
    hyp: Sequence[str],
    emit_times: Sequence[float],
) -> list[float]:
    """Emission time minus last key-up, for every correctly decoded character.

    ``ref`` is normalised; ``hyp`` and ``emit_times`` are the decoder's raw output
    (spaces allowed) and are aligned after normalising.
    """
    kept: list[int] = []
    for j, token in enumerate(hyp):
        if token == SPACE and (not kept or hyp[kept[-1]] == SPACE):
            continue
        kept.append(j)
    if kept and hyp[kept[-1]] == SPACE:
        kept.pop()
    norm_hyp = [hyp[j] for j in kept]
    end_of: dict[int, float] = {}
    char_index = 0
    for i, token in enumerate(ref):
        if token != SPACE:
            end_of[i] = char_ends[char_index]
            char_index += 1
    return [emit_times[kept[j]] - end_of[i] for i, j in alignment(ref, norm_hyp) if ref[i] != SPACE]


def wpm_error(estimate: float, true_wpm: float) -> float:
    """Relative error of a speed estimate."""
    return estimate / true_wpm - 1.0
