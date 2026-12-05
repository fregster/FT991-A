"""A simulated FT-991A CAT port, built from the catalogue, for testing without a radio.

It behaves like the firmware's dispatcher as far as ``analysis/main/cat_dispatch.md``
describes it: one answer per read, no answer to a set, ``?;`` for anything it does not
accept. It knows nothing about the deny-list, so tests can prove that denied frames never
reach it (:attr:`SimulatedRadio.received`).
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Final, override

from ft991a.cat.catalogue import CATALOGUE, Command, classify, fixed_width, read_frames
from ft991a.cat.catalogue import variable_width as _variable_width

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    #: A load on the antenna socket: frequency in Hz to (``RM5`` PO, ``RM6`` SWR, ``RI0`` flag).
    Load = Callable[[int], tuple[int, int, bool]]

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


def dip_load(centre_hz: int, width_hz: int, *, po: int = 120) -> Load:
    """A model antenna: best match at ``centre_hz``, ``RM6`` rising with the square of the offset.

    ``RM6`` is 10 at the centre and reaches 255 (over range, high-SWR flag set) at
    ``width_hz`` away from it. ``RM5`` is ``po`` everywhere.
    """

    def load(freq_hz: int) -> tuple[int, int, bool]:
        swr = min(255, 10 + round(245 * ((freq_hz - centre_hz) / width_hz) ** 2))
        return po, swr, swr == 255  # noqa: PLR2004 (the top of the meter scale)

    return load


class TxSimulatedRadio(SimulatedRadio):
    """A :class:`SimulatedRadio` that can transmit, for the SWR scan (WS9 D9.5).

    It models the stock behaviour the scan depends on (WS3 SWR-scan note, PR #240):

    - ``TX1;`` keys and ``TX0;`` unkeys; ``TX;`` answers 0, 1, or 2 (another source is
      transmitting, which ``TX0;`` does not clear).
    - ``FA`` sets are refused (``?;``) while transmitting, as the stock TX gate does.
    - ``RM5;``, ``RM6;`` and ``RI0;`` answer 0 in receive. In transmit each ``RM5;`` read
      takes a new sample, which the following ``RM6;`` and ``RI0;`` report. The first
      ``settle_reads`` samples after keying are still 0 (stale meters); after that
      ``load`` gives the values for the VFO-A frequency.
    - ``IF;`` is built from the current VFO-A frequency, mode, clarifiers, ``vfo_state``
      and ``shift``.
    - With ``power_limit``, a ``PC`` set above it is clamped, as the radio clamps AM power.

    Args:
        load: the load model (default: a flat good match, ``RM5`` 120, ``RM6`` 20).
        settle_reads: ``RM5;`` reads that still answer 0 after each key-up.
        on_key: called after every ``TX1;`` with the radio and the key count, so a test can
            inject faults or state changes at a given point.
        power_limit: highest ``PC`` value the radio accepts.
        vfo_state: ``IF`` P7 (``0`` VFO, ``1`` memory, ...).
        shift: ``IF`` P10 (``0`` simplex, ``1`` plus, ``2`` minus).
        answers: as for :class:`SimulatedRadio`.
        faults: as for :class:`SimulatedRadio`.
    """

    def __init__(  # noqa: PLR0913 (each argument is one modelled behaviour)
        self,
        *,
        load: Load | None = None,
        settle_reads: int = 1,
        on_key: Callable[[TxSimulatedRadio, int], None] | None = None,
        power_limit: int | None = None,
        vfo_state: str = "0",
        shift: str = "0",
        answers: Mapping[str, str] | None = None,
        faults: Mapping[str, bytes] | None = None,
    ) -> None:
        """Start in receive, on VFO-A, at 50 W, TX TOT 1 min; see the class docstring."""
        defaults = {"PC;": "PC050;", "EX036;": "EX03601;"}  # TX TOT 1 min
        super().__init__(answers={**defaults, **(answers or {})}, faults=faults)
        self.load: Load = load or (lambda _freq_hz: (120, 20, False))
        self.settle_reads = settle_reads
        self.on_key = on_key
        self.power_limit = power_limit
        self.vfo_state = vfo_state
        self.shift = shift
        self.tx = "0"
        self.keys = 0
        self._meter_reads: int  # set at every key-up
        self._sample: tuple[int, int, bool] | None

    @override
    def _process(self, text: str) -> str:
        if text in {"TX;", "TX0;", "TX1;"}:
            return self._transmit(text)
        if text.startswith("FA") and text != "FA;" and self.tx != "0":
            return "?;"
        if text == "IF;":
            return self._info()
        if text in {"RM5;", "RM6;", "RI0;"}:
            return self._meter(text)
        if text.startswith("PC") and self.power_limit is not None and text[2:-1].isdigit():
            text = f"PC{min(int(text[2:-1]), self.power_limit):03d};"
        return super()._process(text)

    def _transmit(self, text: str) -> str:
        if text == "TX;":
            return f"TX{self.tx};"
        if text == "TX0;":
            if self.tx == "1":  # another source (TX2) is not CAT's to clear
                self.tx = "0"
            return ""
        self.tx = "1"
        self.keys += 1
        self._meter_reads = 0
        self._sample = None
        if self.on_key is not None:
            self.on_key(self, self.keys)
        return ""

    def _meter(self, text: str) -> str:
        po, swr, high = 0, 0, False
        if self.tx == "1":
            if text == "RM5;":  # one sample per RM5 read; RM6 and RI0 report it
                self._meter_reads += 1
                fresh = self._meter_reads > self.settle_reads
                self._sample = self.load(self._freq_hz()) if fresh else None
            po, swr, high = (po, swr, high) if self._sample is None else self._sample
        value = {"RM5;": f"RM5{po:03d}", "RM6;": f"RM6{swr:03d}", "RI0;": f"RI0{int(high)}"}
        return value[text] + ";"

    def _freq_hz(self) -> int:
        return int(self.state["FA;"].removeprefix("FA").removesuffix(";"))

    def _info(self) -> str:
        freq = self.state["FA;"][2:-1]
        mode = self.state["MD0;"][3]
        rit, xit = self.state["RT;"][2], self.state["XT;"][2]
        return f"IF000{freq}+0000{rit}{xit}{mode}{self.vfo_state}000{self.shift};"


class VirtualClock:
    """A clock that only moves when something sleeps: simulated scans run at once."""

    def __init__(self) -> None:
        """Start at zero."""
        self.now = 0.0

    def __call__(self) -> float:
        """The current virtual time in seconds."""
        return self.now

    def sleep(self, seconds: float) -> None:
        """Move the clock on by ``seconds`` without waiting."""
        self.now += seconds
