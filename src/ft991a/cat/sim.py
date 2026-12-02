"""A simulated FT-991A CAT port, built from the catalogue, for testing without a radio.

It behaves like the firmware's dispatcher as far as ``analysis/main/cat_dispatch.md``
describes it: one answer per read, no answer to a set, ``?;`` for anything it does not
accept. It knows nothing about the deny-list, so tests can prove that denied frames never
reach it (:attr:`SimulatedRadio.received`).
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Final

from ft991a.cat.catalogue import CATALOGUE, Command, classify, fixed_width, read_frames
from ft991a.cat.catalogue import variable_width as _variable_width

if TYPE_CHECKING:
    from collections.abc import Mapping

#: Realistic answers for a few frames; everything else is filled with zeros.
DEFAULT_ANSWERS: Final[Mapping[str, str]] = {
    "ID;": "ID0670;",
    "FA;": "FA014200000;",
    "FB;": "FB007100000;",
    "MD0;": "MD02;",
    "KM1;": "KM1CQ TEST;",
}


def default_answer(command: Command, read_frame: str) -> str:
    """A well-formed answer to ``read_frame``: the selector echoed, every field zero-filled."""
    if command.answer is None:
        return "?;"
    selector = read_frame[2:-1]
    out = [command.code, selector]
    consumed = 0
    for field in command.answer:
        if consumed < len(selector):
            consumed += field.width or 0
            continue
        width = field.width or _variable_width(command.code, selector) or 1
        out.append("+" if field.sign else "0" * width)
    return "".join(out) + ";"


def _set_to_answer(code: str, params: str) -> str:
    """How a set changes the answer to the matching read."""
    if code == "FT":  # set 2/3 selects the TX VFO; the answer reports 0/1
        return {"2": "0", "3": "1"}.get(params, params)
    return params


class SimulatedRadio:
    """A :class:`ft991a.cat.transport.Channel` that answers like a stock radio.

    Args:
        answers: replace the answer to some read frames (``{"FA;": "FA014074000;"}``). A
            vendor read (``{"YI;": "YI01CATID001;"}``) answers only if given here, as on a
            project build; otherwise it answers ``?;`` like a stock radio.
        faults: raw bytes to send instead of the answer to some frames (``b""`` for
            silence, ``b"?;"`` for a rejection, anything else for a malformed answer).
    """

    def __init__(
        self,
        *,
        answers: Mapping[str, str] | None = None,
        faults: Mapping[str, bytes] | None = None,
    ) -> None:
        """Start with every read answered by :func:`default_answer` or ``answers``."""
        self.state: dict[str, str] = {}
        for command in CATALOGUE.values():
            for frame in read_frames(command):
                self.state[frame] = DEFAULT_ANSWERS.get(frame) or default_answer(command, frame)
        self.state.update(answers or {})
        self.faults = dict(faults or {})
        self.received: list[bytes] = []
        self.closed = False
        self._pending: deque[bytes] = deque()

    def write(self, data: bytes) -> None:
        """Take one frame from the PC and queue the radio's answer, if any."""
        self.received.append(data)
        text = data.decode("ascii", errors="replace")
        if text in self.faults:
            if self.faults[text]:
                self._pending.append(self.faults[text])
            return
        answer = self._process(text)
        if answer:
            self._pending.append(answer.encode("ascii"))

    def read_frame(self, timeout_s: float) -> bytes:  # noqa: ARG002 (answers are immediate)
        """Return the next queued answer, or ``b""`` (a time-out) if there is none."""
        return self._pending.popleft() if self._pending else b""

    def close(self) -> None:
        """Mark the link closed."""
        self.closed = True

    def _process(self, text: str) -> str:
        if text in self.state:  # a read with a known answer, including a vendor read
            return self.state[text]
        frame = classify(text)
        if frame is None:
            return "?;"
        if frame.is_read:
            return "?;"
        command = CATALOGUE[frame.code]
        if command.read is None:
            return ""  # an action with no state to read back
        key = f"{frame.code}{frame.params[: fixed_width(command.read)]};"
        if key not in self.state:
            return "?;"
        self.state[key] = f"{frame.code}{_set_to_answer(frame.code, frame.params)};"
        return ""
