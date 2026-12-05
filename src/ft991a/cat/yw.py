"""The ``YW`` SWR sweep command: grammar, codes and conformance cases (WS7 D7.8, ADR 0012).

``YW`` is the only vendor command marked **transmits** in ``docs/cat/vendor-commands.md``.
The design is in ``docs/cat/yw-sweep.md``; this module holds what host code and tests share:

- the frame builders and answer parsers for the five forms (prepare, start, status, page,
  stop), all fixed-width as ADR 0006 requires;
- the state, reason and point-flag codes the status and page answers carry;
- the limits of ADR 0012 (token window, dead man, span, points, session);
- :data:`CONFORMANCE`, the cases the WS9 suite runs against a radio in bench round D. Every
  case that sends a start form may key the transmitter, so it runs only into a dummy load.

The client's :meth:`~ft991a.cat.transport.CatClient.read` and ``set`` refuse every ``YW``
frame. The cases go to a radio only through :func:`ft991a.cat.yw_bench.run_yw_bench`, under
the dummy-load bench procedure (ADR 0015 §4); their other frames pass the deny-list, so no
case sends ``TX1;``. The tests run them against the simulator (:mod:`ft991a.cat.yw_sim`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping

CODE: Final = "YW"
#: The start form must echo the token within this time of the prepare answer (control 1).
TOKEN_WINDOW_MS: Final = 2_000
#: The host must read ``YW;`` at least this often while the sweep runs (control 6).
DEAD_MAN_MS: Final = 500
#: The longest a session may last, from the start form to the unkey (control 5).
SESSION_MS: Final = 60_000
MAX_SPAN_HZ: Final = 1_000_000
MIN_POINTS: Final = 2
MAX_POINTS: Final = 101
#: The power ceiling of control 2, before the stored setting and the SWR PROTECT cap.
MAX_POWER_W: Final = 10
#: Consecutive invalid points that stop the sweep (control 7).
INVALID_RUN_LIMIT: Final = 2
#: The value of the SWR (and PO) field when the point carries no such value.
NO_VALUE: Final = 999
#: The meter's largest raw value (RM5, RM6).
METER_MAX: Final = 255
#: Tokens are 0001-9999; 0000 is never issued, so a start with it is always refused.
NEVER_TOKEN: Final = 0
#: Carrier modes: the ``MD`` code (P2) the start form names, and its name (control 3).
CARRIER_MODES: Final[Mapping[str, str]] = {"4": "FM", "5": "AM"}

PREPARE: Final = "YW1;"
STOP: Final = "YW0;"
STATUS: Final = "YW;"

PREPARE_ANSWER: Final = re.compile(r"YW1(?P<token>\d{4});")
STATUS_ANSWER: Final = re.compile(
    r"YW(?P<state>[0-5])(?P<reason>\d{2})(?P<done>\d{3})(?P<total>\d{3});"
)
PAGE_ANSWER: Final = re.compile(
    r"YW3(?P<index>\d{3})(?P<freq>\d{9})(?P<swr>\d{3})(?P<po>\d{3})(?P<flag>[0-4]);"
)
_START: Final = re.compile(
    r"2(?P<token>\d{4})(?P<start>\d{9})(?P<span>\d{7})(?P<points>\d{3})(?P<mode>\d)"
)


class State(IntEnum):
    """The sweep state the status answer reports (P1)."""

    IDLE = 0
    PREPARED = 1
    SWEEPING = 2  # keyed
    UNKEYING = 3  # stopped or finished; waiting for receive to be confirmed, then restoring
    DONE = 4  # finished and restored
    STOPPED = 5  # stopped early and restored


class Reason(IntEnum):
    """Why the last prepare or start was refused, or why the last sweep ended (P2).

    A refusal answers ``?;`` (ADR 0006); ``YW;`` then tells the host which one it was.
    """

    NONE = 0
    FINISHED = 1
    # refusals of the prepare or start form (state stays or returns to IDLE)
    MALFORMED = 10
    NO_PREPARE = 11  # no prepare, or something else arrived between prepare and start
    TOKEN_MISMATCH = 12
    TOKEN_EXPIRED = 13
    SPAN = 20
    POINTS = 21
    MODE = 22
    OUTSIDE_STOCK_LIMITS = 23
    CROSSES_FILTER_SLOT = 24
    TRANSMITTING = 30
    NOT_VFO = 31
    SCANNING = 32
    TUNER_ON = 33
    SPLIT_ON = 34
    CLARIFIER_ON = 35
    # stops (state UNKEYING, then STOPPED)
    HOST_STOP = 40  # YW0; or TX0;
    CAT_SET = 41  # any other set, a second prepare or start, TX1; or MX1;
    REJECTED_FRAME = 42  # a frame the radio answered ?; (line noise)
    DEAD_MAN = 44
    SESSION_LIMIT = 45
    TOT = 46
    PTT_OR_PANEL = 50
    MENU_BAND_MODE = 51
    OTHER_TX_SOURCE = 52
    PLL_UNLOCK = 53
    TX_ENABLE_DROPPED = 54
    INVALID_READINGS = 55
    SWR_TRIP = 56
    BAND_EDGE = 57


class Flag(IntEnum):
    """What a result point carries (page answer, last field; control 10)."""

    VALID = 0  # the SWR field is the raw RM6-equivalent value
    LOW_PO = 1  # forward power below the validity threshold: no SWR
    OVER_RANGE = 2  # beyond the meter's range: no SWR
    NO_READING = 3  # no two agreeing samples before the point timed out: no SWR
    NOT_REACHED = 4  # the sweep stopped before this point


INVALID_FLAGS: Final = frozenset({Flag.LOW_PO, Flag.NO_READING})


@dataclass(frozen=True, slots=True)
class Sweep:
    """A start form's request."""

    token: int
    start_hz: int
    span_hz: int
    points: int
    mode: str

    def frequencies(self) -> list[int]:
        """Every point's frequency: ``start + i * span // (points - 1)``, the last at the top."""
        return [self.start_hz + i * self.span_hz // (self.points - 1) for i in range(self.points)]


@dataclass(frozen=True, slots=True)
class Status:
    """A parsed status answer."""

    state: State
    reason: Reason
    done: int
    total: int


@dataclass(frozen=True, slots=True)
class Point:
    """A parsed page answer. ``swr_raw`` and ``po`` are ``None`` when there is no value."""

    index: int
    freq_hz: int
    swr_raw: int | None
    po: int | None
    flag: Flag


def start_frame(sweep: Sweep) -> str:
    """The start form for ``sweep`` (28 characters)."""
    return (
        f"YW2{sweep.token:04d}{sweep.start_hz:09d}{sweep.span_hz:07d}"
        f"{sweep.points:03d}{sweep.mode};"
    )


def page_frame(index: int) -> str:
    """The page read for point ``index``."""
    return f"YW3{index:03d};"


def page_answer(index: int, freq_hz: int, swr_raw: int | None, po: int | None, flag: Flag) -> str:
    """The page answer; the SWR field is :data:`NO_VALUE` unless the point is valid."""
    swr = swr_raw if flag is Flag.VALID and swr_raw is not None else NO_VALUE
    po_field = NO_VALUE if po is None else po
    return f"YW3{index:03d}{freq_hz:09d}{swr:03d}{po_field:03d}{flag:d};"


def status_answer(state: State, reason: Reason, done: int, total: int) -> str:
    """The status answer."""
    return f"YW{state:d}{reason:02d}{done:03d}{total:03d};"


def parse_start(params: str) -> Sweep | None:
    """The request in a start form's parameters (after ``YW``), or ``None`` if malformed."""
    match = _START.fullmatch(params)
    if match is None:
        return None
    return Sweep(
        int(match["token"]),
        int(match["start"]),
        int(match["span"]),
        int(match["points"]),
        match["mode"],
    )


def check_sweep(sweep: Sweep) -> Reason | None:
    """The refusal reason for a request's own fields, or ``None`` if they are in range."""
    if not MIN_POINTS <= sweep.points <= MAX_POINTS:
        return Reason.POINTS
    if not sweep.points - 1 <= sweep.span_hz <= MAX_SPAN_HZ:
        return Reason.SPAN
    if sweep.mode not in CARRIER_MODES:
        return Reason.MODE
    return None


def parse_status(answer: str) -> Status | None:
    """A status answer, or ``None`` if it does not match the grammar."""
    match = STATUS_ANSWER.fullmatch(answer)
    if match is None:
        return None
    return Status(
        State(int(match["state"])),
        Reason(int(match["reason"])),
        int(match["done"]),
        int(match["total"]),
    )


def parse_page(answer: str) -> Point | None:
    """A page answer, or ``None`` if it does not match the grammar or is not honest.

    A point carries an SWR only when its flag is valid, and then the value is 0-255; any
    other flag must carry :data:`NO_VALUE`. A valid point always has a PO value.
    """
    match = PAGE_ANSWER.fullmatch(answer)
    if match is None:
        return None
    flag = Flag(int(match["flag"]))
    swr, po = int(match["swr"]), int(match["po"])
    if flag is Flag.VALID:
        honest = swr <= METER_MAX and po <= METER_MAX
    else:
        honest = swr == NO_VALUE and (po <= METER_MAX or po == NO_VALUE)
    if not honest:
        return None
    return Point(
        int(match["index"]),
        int(match["freq"]),
        None if swr == NO_VALUE else swr,
        None if po == NO_VALUE else po,
        flag,
    )


# --------------------------------------------------------------------------- conformance


@dataclass(frozen=True, slots=True)
class Step:
    """One exchange of a conformance case.

    ``send`` may name values captured earlier as ``{name}``. ``expect`` is a regular
    expression the whole answer must match; ``""`` means no answer (a set). Named groups in
    ``expect`` capture values for later steps. With ``until``, the step is repeated (after
    ``wait_ms`` each time, at most ``repeats`` times) until the answer matches ``until``;
    every answer must still match ``expect``.
    """

    send: str
    expect: str = ""
    wait_ms: int = 0
    until: str | None = None
    repeats: int = 1


@dataclass(frozen=True, slots=True)
class Case:
    """A conformance case: the ADR 0012 controls it shows, and its steps.

    ``keys`` marks a case that sends a start form. On a correct build some of those key the
    transmitter, and on a faulty build any of them could, so they run only into a dummy load.
    """

    name: str
    controls: tuple[int, ...]
    steps: tuple[Step, ...]
    keys: bool


#: A sweep that fits every region's 20 m band: 14.100-14.200 MHz, 11 points, AM.
_IN_BAND: Final = "014100000" + "0100000" + "011" + "5"
_STATUS: Final = r"YW[0-5]\d{8};"
_POLL: Final = Step(STATUS, r"YW[2-5]\d{8};", wait_ms=200, until=r"YW[45]\d{8};", repeats=300)


def _prepared(*after: Step) -> tuple[Step, ...]:
    return (Step(PREPARE, PREPARE_ANSWER.pattern), *after)


def _refused(start_params: str, reason: Reason, *, wait_ms: int = 0) -> tuple[Step, ...]:
    return _prepared(
        Step(f"YW2{{token}}{start_params};", r"\?;", wait_ms=wait_ms),
        Step(STATUS, rf"YW0{reason:02d}\d{{6}};"),
    )


def _precondition(set_on: str, set_off: str, reason: Reason) -> tuple[Step, ...]:
    return (
        Step(set_on),
        Step(PREPARE, r"\?;"),
        Step(STATUS, rf"YW0{reason:02d}\d{{6}};"),
        Step(set_off),
    )


def _saved() -> tuple[Step, ...]:
    return (
        Step("FA;", r"FA(?P<fa>\d{9});"),
        Step("MD0;", r"MD0(?P<md>[0-9A-E]);"),
        Step("MS;", r"MS(?P<ms>\d);"),
    )


def _restored() -> tuple[Step, ...]:
    return (
        Step("TX;", "TX0;"),
        Step("FA;", "FA{fa};"),
        Step("MD0;", "MD0{md};"),
        Step("MS;", "MS{ms};"),
    )


def _stopped_by(*stop: Step, reason: Reason) -> tuple[Step, ...]:
    return (
        *_saved(),
        *_prepared(Step(f"YW2{{token}}{_IN_BAND};"), Step(STATUS, r"YW2\d{8};", wait_ms=100)),
        *stop,
        Step(STATUS, rf"YW[35]{reason:02d}\d{{6}};", wait_ms=200, until=r"YW5\d{8};", repeats=50),
        *_restored(),
    )


CONFORMANCE: Final[tuple[Case, ...]] = (
    Case("status form answers", (), (Step(STATUS, _STATUS),), keys=False),
    Case("page beyond 101 points is refused", (10,), (Step("YW3101;", r"\?;"),), keys=False),
    Case("malformed page is refused", (), (Step("YW31;", r"\?;"),), keys=False),
    Case("stop when idle is silent", (7,), (Step(STOP), Step(STATUS, _STATUS)), keys=False),
    Case(
        "anything between prepare and start cancels the prepare",
        (1,),
        _prepared(Step(STATUS, r"YW011\d{6};")),
        keys=False,
    ),
    Case(
        "start without prepare is refused",
        (1,),
        (Step(f"YW2{NEVER_TOKEN:04d}{_IN_BAND};", r"\?;"), Step(STATUS, r"YW011\d{6};")),
        keys=True,
    ),
    Case(
        "wrong token is refused",
        (1,),
        _prepared(
            Step(f"YW2{NEVER_TOKEN:04d}{_IN_BAND};", r"\?;"),
            Step(STATUS, r"YW012\d{6};"),
        ),
        keys=True,
    ),
    Case(
        "a token is used once",
        (1,),
        (
            *_prepared(Step(f"YW2{{token}}{_IN_BAND};", r"\?;", wait_ms=2_100)),
            Step(f"YW2{{token}}{_IN_BAND};", r"\?;"),
            Step(STATUS, r"YW011\d{6};"),
        ),
        keys=True,
    ),
    Case(
        "token older than 2 s is refused",
        (1,),
        _refused(_IN_BAND, Reason.TOKEN_EXPIRED, wait_ms=2_100),
        keys=True,
    ),
    Case(
        "malformed start is refused",
        (1,),
        _refused(_IN_BAND[:-1], Reason.MALFORMED),
        keys=True,
    ),
    Case(
        "span over 1 MHz is refused",
        (5,),
        _refused("014000000" + "1000001" + "011" + "5", Reason.SPAN),
        keys=True,
    ),
    Case(
        "more than 101 points is refused",
        (5,),
        _refused("014100000" + "0100000" + "102" + "5", Reason.POINTS),
        keys=True,
    ),
    Case(
        "fewer than 2 points is refused",
        (5,),
        _refused("014100000" + "0100000" + "001" + "5", Reason.POINTS),
        keys=True,
    ),
    Case(
        "a mode other than AM or FM is refused",
        (3,),
        _refused("014100000" + "0100000" + "011" + "2", Reason.MODE),
        keys=True,
    ),
    Case(
        "a range crossing the stock band edge is refused, not clipped",
        (4,),
        _refused("014300000" + "0100000" + "011" + "5", Reason.OUTSIDE_STOCK_LIMITS),
        keys=True,
    ),
    Case(
        "a range outside every band is refused",
        (4,),
        _refused("015000000" + "0100000" + "011" + "5", Reason.OUTSIDE_STOCK_LIMITS),
        keys=True,
    ),
    Case(
        "refused with RIT on",
        (11,),
        _precondition("RT1;", "RT0;", Reason.CLARIFIER_ON),
        keys=False,
    ),
    Case(
        "refused with XIT on",
        (11,),
        _precondition("XT1;", "XT0;", Reason.CLARIFIER_ON),
        keys=False,
    ),
    Case(
        "refused with the tuner on",
        (11,),
        _precondition("AC001;", "AC000;", Reason.TUNER_ON),
        keys=False,
    ),
    Case(
        "refused in split",
        (11,),
        _precondition("FT3;", "FT2;", Reason.SPLIT_ON),
        keys=False,
    ),
    Case(
        "a full sweep: meter forced to SWR, every point paged, parked, then restored",
        (1, 3, 5, 9, 10, 12),
        (
            *_saved(),
            *_prepared(Step(f"YW2{{token}}{_IN_BAND};")),
            Step("TX;", "TX1;", wait_ms=100),
            Step("MS;", "MS3;"),
            Step("MD0;", "MD05;"),
            _POLL,
            Step(STATUS, r"YW401011011;"),
            Step(page_frame(0), r"YW3000014100000(\d{6}0|999\d{3}[1-3]);"),
            Step(page_frame(10), r"YW3010014200000(\d{6}0|999\d{3}[1-3]);"),
            Step(page_frame(11), r"\?;"),
            Step("TX;", "TX0;"),
            Step("FA;", r"FA0141\d0000;|FA014200000;"),  # parked on the minimum (ADR 0015)
            Step("MD0;", "MD0{md};"),
            Step("MS;", "MS{ms};"),
        ),
        keys=True,
    ),
    Case(
        "the dead man stops a sweep nobody polls",
        (6, 8, 9),
        _stopped_by(Step(STATUS, r"YW[35]44\d{6};", wait_ms=1_000), reason=Reason.DEAD_MAN),
        keys=True,
    ),
    Case(
        "the stop form stops at once",
        (7, 9),
        _stopped_by(Step(STOP), reason=Reason.HOST_STOP),
        keys=True,
    ),
    Case(
        "TX0 stops",
        (7, 9),
        _stopped_by(Step("TX0;"), reason=Reason.HOST_STOP),
        keys=True,
    ),
    Case(
        "any other set stops, even one that changes nothing",
        (7, 9),
        (
            Step("AG0;", r"AG0(?P<ag>\d{3});"),
            *_stopped_by(Step("AG0{ag};"), reason=Reason.CAT_SET),
        ),
        keys=True,
    ),
    Case(
        "a second prepare stops the sweep",
        (1, 7, 9),
        _stopped_by(Step(PREPARE, r"\?;"), reason=Reason.CAT_SET),
        keys=True,
    ),
    Case(
        "a rejected frame stops the sweep",
        (7, 9),
        _stopped_by(Step("YW9;", r"\?;"), reason=Reason.REJECTED_FRAME),
        keys=True,
    ),
)
