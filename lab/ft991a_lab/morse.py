"""International Morse code, written from Recommendation ITU-R M.1677-1 (10/2009).

The table below was typed from the Recommendation (Part 1, section 1: letters, figures,
punctuation and miscellaneous signs) and nothing else. No firmware table was read or
copied (``CLAUDE.md`` rule 5; ``analysis/dsp/cw_decode.md`` §8).

Representation:

- A pattern is a string of ``.`` (dot) and ``-`` (dash).
- A *token* is what one pattern means. Letters, figures and punctuation are their own
  character. The miscellaneous signs that have no character of their own are written in
  angle brackets with their usual two-letter name: ``<SN>`` understood, ``<HH>`` error,
  ``<AS>`` wait, ``<SK>`` end of work, ``<KA>`` starting signal. The cross (``+``, also
  the end-of-message sign AR) and the double hyphen (``=``, also BT) keep their
  characters. Invitation to transmit is the letter ``K``. The multiplication sign is the
  letter ``X`` and is not listed separately.
- Text is a string of tokens and single spaces between words, for example
  ``"CQ DE G0ABC <SK>"``.

Timing (Part 1, section 2): a dash is three dots; the space between the elements of one
character is one dot, between characters three dots and between words seven dots.

**Tree decoding.** :func:`tree_index` numbers a pattern as a node of the binary Morse
tree in heap order: start at 1, and for each element go to ``2 i`` (dot) or ``2 i + 1``
(dash). Every pattern up to six elements has an index below 128, so a 128-entry table
decodes it with one lookup (:func:`decode_table`, the layout the C kernel will use). The
error sign (eight dots, index 256) is handled on its own.
"""

from __future__ import annotations

from typing import Final

ITU_M1677: Final[dict[str, str]] = {
    # 1.1.1 Letters
    "A": ".-",
    "B": "-...",
    "C": "-.-.",
    "D": "-..",
    "E": ".",
    "É": "..-..",  # accented e (E with acute)
    "F": "..-.",
    "G": "--.",
    "H": "....",
    "I": "..",
    "J": ".---",
    "K": "-.-",
    "L": ".-..",
    "M": "--",
    "N": "-.",
    "O": "---",
    "P": ".--.",
    "Q": "--.-",
    "R": ".-.",
    "S": "...",
    "T": "-",
    "U": "..-",
    "V": "...-",
    "W": ".--",
    "X": "-..-",
    "Y": "-.--",
    "Z": "--..",
    # 1.1.2 Figures
    "1": ".----",
    "2": "..---",
    "3": "...--",
    "4": "....-",
    "5": ".....",
    "6": "-....",
    "7": "--...",
    "8": "---..",
    "9": "----.",
    "0": "-----",
    # 1.1.3 Punctuation marks and miscellaneous signs
    ".": ".-.-.-",
    ",": "--..--",
    ":": "---...",
    "?": "..--..",
    "'": ".----.",
    "-": "-....-",
    "/": "-..-.",
    "(": "-.--.",
    ")": "-.--.-",
    '"': ".-..-.",
    "=": "-...-",
    "<SN>": "...-.",
    "<HH>": "........",
    "+": ".-.-.",
    "<AS>": ".-...",
    "<SK>": "...-.-",
    "<KA>": "-.-.-",
    "@": ".--.-.",
}
"""Token to pattern, in the order of the Recommendation."""

DASH_UNITS: Final = 3
ELEMENT_GAP_UNITS: Final = 1
CHAR_GAP_UNITS: Final = 3
WORD_GAP_UNITS: Final = 7
PARIS_UNITS: Final = 50
"""Units in the word PARIS with its word gap: the standard for words per minute."""
TABLE_SIZE: Final = 128
"""Entries in the tree lookup table: every pattern of up to six elements."""
ERROR_SIGN: Final = "<HH>"
WORD_SPACE: Final = " "
"""The token between words."""
_ERROR_INDEX: Final = 1 << 8


def dot_seconds(wpm: float) -> float:
    """Length of one dot at ``wpm`` words per minute (PARIS): ``1.2 / wpm`` seconds."""
    if wpm <= 0.0:
        msg = f"words per minute must be positive, got {wpm}"
        raise ValueError(msg)
    return 60.0 / (PARIS_UNITS * wpm)


def tokens(text: str) -> list[str]:
    """Split text into tokens and single spaces.

    Runs of whitespace become one space; leading and trailing spaces are dropped. Letters
    are upper-cased. Raises ``ValueError`` on a token that has no pattern.
    """
    out: list[str] = []
    for word_index, word in enumerate(text.upper().split()):
        if word_index:
            out.append(" ")
        i = 0
        while i < len(word):
            if word[i] == "<":
                end = word.find(">", i)
                token = word[i : end + 1] if end > i else word[i:]
                i = end + 1 if end > i else len(word)
            else:
                token = word[i]
                i += 1
            if token not in ITU_M1677:
                msg = f"no Morse pattern for {token!r}"
                raise ValueError(msg)
            out.append(token)
    return out


def tree_index(pattern: str) -> int:
    """Heap-order index of ``pattern`` in the binary Morse tree (the root is 1)."""
    index = 1
    for element in pattern:
        if element not in ".-":
            msg = f"not a Morse element: {element!r}"
            raise ValueError(msg)
        index = 2 * index + (element == "-")
    return index


def decode_table() -> tuple[str | None, ...]:
    """The 128-entry tree lookup table: index to token, ``None`` where nothing is defined."""
    table: list[str | None] = [None] * TABLE_SIZE
    for token, pattern in ITU_M1677.items():
        index = tree_index(pattern)
        if index < TABLE_SIZE:
            table[index] = token
    return tuple(table)


_TABLE: Final = decode_table()


def decode_index(index: int) -> str | None:
    """Token for a tree index, or ``None`` for an undefined pattern (including index 0)."""
    if index == _ERROR_INDEX:
        return ERROR_SIGN
    if 0 < index < TABLE_SIZE:
        return _TABLE[index]
    return None


def decode(pattern: str) -> str | None:
    """Token for a dot/dash pattern, or ``None`` if the Recommendation defines none."""
    return decode_index(tree_index(pattern))
