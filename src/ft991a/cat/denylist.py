"""The hard deny-list: frames the CAT transport never sends, whoever asks.

It is code, not configuration. :class:`ft991a.cat.transport.CatClient` calls :func:`check`
on every frame before writing it, and nothing in the package offers a way round it.

What is refused:

- **Service codes** that ``analysis/cat/NOTES.md`` §3 marks DANGEROUS or potentially
  dangerous: ``SP`` (radio ID, raw EEPROM, calibration), ``JP`` (region), ``ZZ``
  (test/factory mode), ``E0`` and ``E8`` (bulk settings and EEPROM transfer). Every form,
  in any letter case, with any parameters.
- **Anything undocumented**: only the 91 commands in the official CAT manual are allowed.
  That excludes the stubs and the undocumented handlers (``PE``, ``VE``) as well.
- **Vendor commands other than their plain read**: the project's registered vendor codes
  (:data:`ft991a.cat.vendor.VENDOR_READS`, ADR 0006) may be sent only as ``YI;`` or
  ``YX;``. Every set or parameter form, and every reserved code, is refused.
- **Identity and calibration** inside documented commands: menu 087 RADIO ID and menu
  039 REF FREQ ADJ (the reference-oscillator trim), every form.
- **Region and transmit permission**: setting menu 149 EMERGENCY FREQ TX.
- **Transmit**: ``TX`` and ``MX`` sets other than 0 (off), ``AC`` set with P3 = 2 (start
  tuning, which transmits), ``KY`` (CW message playback) and ``PB`` sets other than 0
  (voice message playback).
- **The control link itself**: ``PS`` sets (power) and setting menus 031 to 033 (CAT rate,
  time-out and RTS), which would cut the session off or switch the radio off.
- Malformed frames: anything that is not exactly one well-formed read or set of a
  documented command (see :func:`ft991a.cat.catalogue.classify`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from ft991a.cat.catalogue import CATALOGUE, Frame, classify
from ft991a.cat.errors import DeniedCommandError, MalformedFrameError
from ft991a.cat.vendor import VENDOR_READS, read_frame

#: Codes refused in every form. Keep in step with ``analysis/cat/NOTES.md`` §3 (a test checks).
DENIED_CODES: Final = {
    "SP": "service/programming command: radio ID, raw EEPROM, calibration (NOTES §3)",
    "JP": "writes the region/option configuration word (NOTES §3)",
    "ZZ": "test/factory-mode entry (NOTES §3)",
    "E0": "bulk settings block transfer (NOTES §3)",
    "E8": "bulk EEPROM transfer (NOTES §3)",
}

#: Longest frame the radio's receive record holds (0x3C bytes, ``analysis/main/cat_dispatch.md``).
MAX_FRAME: Final = 59


@dataclass(frozen=True, slots=True)
class Rule:
    """A refusal inside a documented command.

    It applies to frames of ``code`` (sets only, unless ``sets_only`` is false) and then:
    if ``items`` is given, to those ``EX`` menu items; otherwise, if ``position`` is given,
    when the parameter there is not ``allowed`` (or, with ``allowed`` empty, is
    ``denied``); otherwise always.
    """

    code: str
    reason: str
    sets_only: bool = True
    items: frozenset[str] = frozenset()
    position: int | None = None
    allowed: str = ""
    denied: str = ""

    def applies(self, frame: Frame) -> bool:
        """True if this rule refuses ``frame``."""
        if frame.code != self.code or (self.sets_only and frame.is_read):
            return False
        if self.items:
            return frame.params[:3] in self.items
        if self.position is None:
            return True
        value = frame.params[self.position]
        return value != self.allowed if self.allowed else value == self.denied


RULES: Final[tuple[Rule, ...]] = (
    Rule("EX", "menu 087 RADIO ID: identity", sets_only=False, items=frozenset({"087"})),
    Rule("EX", "menu 039 REF FREQ ADJ: calibration", sets_only=False, items=frozenset({"039"})),
    Rule("EX", "menu 149 EMERGENCY FREQ TX: transmit permission", items=frozenset({"149"})),
    Rule("EX", "menus 031-033: the CAT link", items=frozenset({"031", "032", "033"})),
    Rule("TX", "keys the transmitter", position=0, allowed="0"),
    Rule("MX", "keys the transmitter (MOX)", position=0, allowed="0"),
    Rule("AC", "starts the tuner, which transmits", position=2, denied="2"),
    Rule("KY", "plays a CW message, which transmits"),
    Rule("PB", "plays a voice message, which transmits", position=1, allowed="0"),
    Rule("PS", "switches the radio on or off"),
)


def check(text: str) -> Frame:
    """Return the parsed frame if it may be sent; raise if it may not.

    Raises:
        DeniedCommandError: the frame is deny-listed or undocumented.
        MalformedFrameError: the frame is not one well-formed documented read or set.
    """
    code = text[:2].upper()
    if code in DENIED_CODES:
        msg = f"{text!r} refused: {code} is deny-listed ({DENIED_CODES[code]})"
        raise DeniedCommandError(msg)
    if code in VENDOR_READS:
        if text != read_frame(code):
            msg = f"{text!r} refused: vendor code {code} is sent only as {read_frame(code)}"
            raise DeniedCommandError(msg)
        return Frame(code, "", is_read=True)
    if code not in CATALOGUE:
        msg = f"{text!r} refused: {code} is not a documented command"
        raise DeniedCommandError(msg)
    frame = classify(text) if len(text) <= MAX_FRAME else None
    if frame is None:
        msg = f"{text!r} refused: not a well-formed read or set of {code}"
        raise MalformedFrameError(msg)
    for rule in RULES:
        if rule.applies(frame):
            msg = f"{text!r} refused: {rule.reason}"
            raise DeniedCommandError(msg)
    return frame


def is_allowed(text: str) -> bool:
    """True if :func:`check` would let ``text`` through."""
    try:
        check(text)
    except (DeniedCommandError, MalformedFrameError):
        return False
    return True
