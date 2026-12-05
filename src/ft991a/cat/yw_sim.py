"""A host model of the ``YW`` sweep state machine in the CAT simulator (WS7 D7.8, ADR 0012).

:class:`SweepSimulatedRadio` is a :class:`ft991a.cat.sim.TxSimulatedRadio` that also
answers ``YW`` as ``docs/cat/yw-sweep.md`` specifies. It is the reference the D7.9 MAIN
patch is tested against: each ADR 0012 control has a host-model test through it.

Time moves only when a test calls :meth:`SweepSimulatedRadio.advance`, in 10 ms steps (the
stock meter pass, ``analysis/main/swr_scan.md`` Q1 [verified code; 1 ms tick inferred]).
Frames are handled at the current time, as the firmware handles a CAT frame in one pass of
the main loop.

What the model takes as inputs, because other deliverables own them:

- ``tx_ranges``: a stand-in for the stock region transmit table (``analysis/main/tx_limits.md``);
  D7.9 uses the firmware's own table. ``ext_tx`` widens only the *stock band-edge* check, as
  the firmware does, never the sweep's own region check.
- ``filter_slots``: the frequency ranges of one LPF slot each (``f0_facts.md`` §6.3); a sweep
  must stay in one.
- ``rho``: the reflection coefficient in whole percent at a frequency. The sweep's power cap
  is the SWR PROTECT curve at that rho (:func:`ft991a.swr_protect.cap_watts`, D7.6), applied
  whether or not the SWR PROTECT menu item is on (ADR 0015 §2). A rho at or above the trip
  level (:data:`ft991a.swr_protect.TRIP_RHO_PERCENT`) trips at once; the model leaves the
  200 ms trip window to D7.7.
- ``load``: the meters at a frequency, as for the tier A scan.
- Settling, key-up and unkey times: provisional until bench B0.
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Final, override

from ft991a.cat.catalogue import classify
from ft991a.cat.sim import TxSimulatedRadio
from ft991a.cat.yw import (
    CODE,
    DEAD_MAN_MS,
    INVALID_FLAGS,
    INVALID_RUN_LIMIT,
    MAX_POWER_W,
    METER_MAX,
    SESSION_MS,
    TOKEN_WINDOW_MS,
    Flag,
    Reason,
    State,
    Sweep,
    check_sweep,
    page_answer,
    parse_start,
    status_answer,
)
from ft991a.swr_protect import TRIP_RHO_PERCENT, cap_watts

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from ft991a.cat.sim import Load

TICK_MS: Final = 10
#: PO (``RM5`` raw) below this marks a point invalid. Provisional, as for the tier A scan.
PO_MIN: Final = 20
#: How far two samples (raw counts) may differ and still agree.
TOLERANCE: Final = 3
#: Time from a retune (or RF enable) to the first sample. Provisional until bench B0.
SETTLE_MS: Final = 100
#: The per-point timeout (control 5): no two agreeing valid samples by then, and the point is
#: invalid.
POINT_TIMEOUT_MS: Final = 500
#: PTT to RF enable: 21-38 ticks plus the DSP round trip (``f0_facts.md`` §2.3) [inferred].
KEY_UP_MS: Final = 50
#: Key-up sequence until the TX flag clears (``f0_facts.md`` §2.3: +4 then +5 ticks).
UNKEY_MS: Final = 10

#: Bands the model treats as the stock region table by default (the narrowest edges common to
#: the three ITU regions, as the tier A scan uses).
DEFAULT_TX_RANGES: Final[tuple[tuple[int, int], ...]] = (
    (1_810_000, 1_850_000),
    (3_500_000, 3_800_000),
    (7_000_000, 7_200_000),
    (10_100_000, 10_150_000),
    (14_000_000, 14_350_000),
    (18_068_000, 18_168_000),
    (21_000_000, 21_450_000),
    (24_890_000, 24_990_000),
    (28_000_000, 29_700_000),
    (50_000_000, 50_500_000),
)
#: What the stock band-edge check allows with extended TX on (the wide table), for the model.
WIDE_TX_RANGES: Final[tuple[tuple[int, int], ...]] = ((1_800_000, 56_000_000),)


class Event(Enum):
    """Things that happen at the radio, not over CAT."""

    PTT = "ptt"
    PANEL = "panel"  # a key, the dial or another front-panel action
    MENU = "menu"
    BAND = "band"
    MODE = "mode"
    OTHER_SOURCE = "other-source"  # another TX source asks; the stock arbiter rules
    PLL_UNLOCK = "pll-unlock"
    TX_ENABLE_DROP = "tx-enable-drop"
    TOT = "tot"


#: The stop reason each event gives (control 7).
STOP_REASONS: Final[Mapping[Event, Reason]] = {
    Event.PTT: Reason.PTT_OR_PANEL,
    Event.PANEL: Reason.PTT_OR_PANEL,
    Event.MENU: Reason.MENU_BAND_MODE,
    Event.BAND: Reason.MENU_BAND_MODE,
    Event.MODE: Reason.MENU_BAND_MODE,
    Event.OTHER_SOURCE: Reason.OTHER_TX_SOURCE,
    Event.PLL_UNLOCK: Reason.PLL_UNLOCK,
    Event.TX_ENABLE_DROP: Reason.TX_ENABLE_DROPPED,
    Event.TOT: Reason.TOT,
}
#: Events that also hold the radio in transmit until released.
HOLDS: Final = frozenset({Event.PTT, Event.OTHER_SOURCE})


#: Stock sets that key the transmitter; while a sweep runs or unkeys they answer ``?;``.
_KEYING_SETS: Final = frozenset({"TX1;", "TX2;", "MX1;"})


def _token_stream() -> Iterator[int]:
    """A deterministic stand-in for the firmware's token source: 0001-9999, never 0000."""
    value = 1234
    while True:
        value = (value * 4421 + 1) % 10_000
        if value:
            yield value


def _inside(ranges: Sequence[tuple[int, int]], low: int, high: int) -> bool:
    return any(lo <= low and high <= hi for lo, hi in ranges)


class SweepSimulatedRadio(TxSimulatedRadio):
    """A transmitting simulated radio that also runs the ``YW`` sweep (ADR 0012).

    Args:
        load: the meters at a frequency, as for :class:`TxSimulatedRadio`.
        tx_ranges: the stock region transmit table (see the module docstring).
        filter_slots: LPF slot ranges; a sweep must lie in one (default: ``tx_ranges``).
        ext_tx: the opt-in extended-TX menu item; it widens only the stock band-edge check.
        protect_on: the SWR PROTECT menu item. It does not change the sweep: the curve
            always applies (ADR 0015 §2).
        rho: the reflection coefficient in whole percent at a frequency (default: 0).
        tokens: the token source (default: a fixed sequence, never 0000).
        answers: as for :class:`ft991a.cat.sim.SimulatedRadio`.
        faults: as for :class:`ft991a.cat.sim.SimulatedRadio`.
    """

    def __init__(  # noqa: PLR0913 (each argument is one modelled input)
        self,
        *,
        load: Load | None = None,
        tx_ranges: Sequence[tuple[int, int]] = DEFAULT_TX_RANGES,
        filter_slots: Sequence[tuple[int, int]] | None = None,
        ext_tx: bool = False,
        protect_on: bool = True,
        rho: Callable[[int], int] | None = None,
        tokens: Iterator[int] | None = None,
        answers: Mapping[str, str] | None = None,
        faults: Mapping[str, bytes] | None = None,
    ) -> None:
        """Start in receive, idle, at time 0; see the class docstring."""
        super().__init__(load=load, answers=answers, faults=faults)
        self.tx_ranges = list(tx_ranges)
        self.filter_slots = list(filter_slots if filter_slots is not None else tx_ranges)
        self.ext_tx = ext_tx
        self.protect_on = protect_on
        self.rho: Callable[[int], int] = rho or (lambda _freq_hz: 0)
        self.tokens = tokens or _token_stream()
        self.now_ms = 0
        #: Times the sweep keyed the transmitter (stock ``TX1;`` counts in ``keys``).
        self.sweeps = 0
        #: Power the sweep drives at, in watts (0 when not sweeping). The stored setting
        #: (``PC;``) never changes.
        self.drive_w = 0
        #: Every power the sweep has driven at, for the tests of control 2.
        self.drive_log: list[int] = []
        self._port = 1
        self._held = False  # another TX source holds the radio in transmit
        self._power_on()

    def _power_on(self) -> None:
        """RAM state as after start-up: nothing prepared, nothing kept (control 8)."""
        self.sweep_state = State.IDLE
        self.reason = Reason.NONE
        self.token: int | None = None
        self.points: list[int] = []
        self.results: list[tuple[int | None, int | None, Flag]] = []
        self.index = 0
        self._session_port = 1
        self._prepared_at = 0
        self._started_at = 0
        self._last_poll = 0
        self._rf_at = 0
        self._point_at = 0
        self._unkey_at = 0
        self._invalid_run = 0
        self._previous: int | None = None
        self._saved: dict[str, str] = {}

    # ----------------------------------------------------------------- inputs from tests

    def write_port2(self, data: bytes) -> None:
        """A frame on the other CAT port (the USB second port or the rear jack)."""
        self._port = 2
        try:
            self.write(data)
        finally:
            self._port = 1

    def advance(self, ms: int) -> None:
        """Let ``ms`` milliseconds pass, in 10 ms steps."""
        for _ in range(ms // TICK_MS):
            self.now_ms += TICK_MS
            self._step()

    def press(self, event: Event) -> None:
        """Something happens at the radio. PTT and another source key it until :meth:`release`."""
        if event in HOLDS:
            self._held = True
            self.tx = "2"
        self._stop(STOP_REASONS[event])

    def release(self) -> None:
        """The other TX source lets go; outside a sweep the radio is back in receive at once."""
        self._held = False
        if self.sweep_state is not State.UNKEYING:
            self.tx = "0"

    def power_cycle(self) -> None:
        """Switch off and on: RAM is lost, the radio comes up in receive (control 8).

        The model keeps the settings the sweep saved, because the design requires that the
        sweep's own changes are never written to EEPROM (``docs/cat/yw-sweep.md``).
        """
        for frame, answer in self._saved.items():
            self.state[frame] = answer
        self.tx = "0"
        self._held = False
        self.drive_w = 0
        self._power_on()

    # ----------------------------------------------------------------- CAT

    @override
    def _process(self, text: str) -> str:
        if self.sweep_state is State.PREPARED and not (
            text.startswith(f"{CODE}2") and self._port == self._session_port
        ):
            self.sweep_state, self.token, self.reason = State.IDLE, None, Reason.NO_PREPARE
        if text.startswith(CODE):
            return self._yw(text)
        frame = classify(text)
        if self.sweep_state in {State.SWEEPING, State.UNKEYING}:
            if frame is None:
                self._stop(Reason.REJECTED_FRAME)
            elif not frame.is_read:
                self._stop(Reason.HOST_STOP if text == "TX0;" else Reason.CAT_SET)
                if text == "TX0;":
                    return ""
                if text in _KEYING_SETS:
                    return "?;"
        return super()._process(text)

    def _yw(self, text: str) -> str:
        params = text[len(CODE) : -1] if text.endswith(";") else None
        if params == "":
            if self.sweep_state is State.SWEEPING and self._port == self._session_port:
                self._last_poll = self.now_ms
            return status_answer(self.sweep_state, self.reason, self.index, len(self.points))
        if params == "0":
            self._stop(Reason.HOST_STOP)
            return ""
        if params is not None and len(params) == 4 and params[0] == "3" and params.isdigit():  # noqa: PLR2004
            return self._page(int(params[1:]))
        busy = self.sweep_state in {State.SWEEPING, State.UNKEYING}
        if busy or params is None or params[:1] not in {"1", "2"}:
            self._stop(Reason.CAT_SET if params and params[0] in "12" else Reason.REJECTED_FRAME)
            return "?;"
        return self._prepare() if params == "1" else self._start(params)

    def _refuse(self, reason: Reason) -> str:
        self.reason = reason
        return "?;"

    def _precondition(self) -> Reason | None:
        checks = (
            (self.tx != "0", Reason.TRANSMITTING),
            (self.vfo_state != "0", Reason.NOT_VFO),
            (self.state["SC;"] != "SC0;", Reason.SCANNING),
            (self.state["AC;"][4] != "0", Reason.TUNER_ON),
            (self.state["FT;"] != "FT0;", Reason.SPLIT_ON),
            (self.state["RT;"] != "RT0;" or self.state["XT;"] != "XT0;", Reason.CLARIFIER_ON),
        )
        return next((reason for failed, reason in checks if failed), None)

    def _prepare(self) -> str:
        if (reason := self._precondition()) is not None:
            return self._refuse(reason)
        self.token = next(self.tokens)
        self.sweep_state, self.reason = State.PREPARED, Reason.NONE
        self._prepared_at, self._session_port = self.now_ms, self._port
        return f"{CODE}1{self.token:04d};"

    def _start(self, params: str) -> str:
        token, prepared_at = self.token, self._prepared_at
        was_prepared = self.sweep_state is State.PREPARED
        self.sweep_state, self.token = State.IDLE, None  # a token is used once
        sweep = parse_start(params)
        if not was_prepared:
            return self._refuse(Reason.NO_PREPARE)
        if sweep is None:
            return self._refuse(Reason.MALFORMED)
        if sweep.token != token:
            return self._refuse(Reason.TOKEN_MISMATCH)
        if self.now_ms - prepared_at > TOKEN_WINDOW_MS:
            return self._refuse(Reason.TOKEN_EXPIRED)
        reason = check_sweep(sweep) or self._limits(sweep) or self._precondition()
        if reason is not None:
            return self._refuse(reason)
        self._begin(sweep)
        return ""

    def _limits(self, sweep: Sweep) -> Reason | None:
        low, high = sweep.start_hz, sweep.start_hz + sweep.span_hz
        if not _inside(self.tx_ranges, low, high):
            return Reason.OUTSIDE_STOCK_LIMITS
        if not _inside(self.filter_slots, low, high):
            return Reason.CROSSES_FILTER_SLOT
        return None

    def _page(self, index: int) -> str:
        if index >= len(self.points):
            return "?;"
        swr, po, flag = self.results[index]
        return page_answer(index, self.points[index], swr, po, flag)

    # ----------------------------------------------------------------- the sweep

    def _begin(self, sweep: Sweep) -> None:
        self._saved = {frame: self.state[frame] for frame in ("FA;", "MD0;", "MS;")}
        self.points = sweep.frequencies()
        self.results = [(None, None, Flag.NOT_REACHED)] * len(self.points)
        self.index = 0
        self.state["MD0;"] = f"MD0{sweep.mode};"  # mode and meter before keying
        self.state["MS;"] = "MS3;"
        self._retune()
        self.sweep_state, self.reason = State.SWEEPING, Reason.NONE
        self.tx = "1"
        self.sweeps += 1
        self._started_at = self._last_poll = self.now_ms
        self._rf_at = self.now_ms + KEY_UP_MS
        self._point_at = self._rf_at
        self._invalid_run = 0

    def _retune(self) -> None:
        freq = self.points[self.index]
        self.state["FA;"] = f"FA{freq:09d};"
        stored = int(self.state["PC;"][2:-1])
        self.drive_w = min(MAX_POWER_W, stored, cap_watts(self.rho(freq)))
        self.drive_log.append(self.drive_w)
        self._previous = None

    def _stop(self, reason: Reason) -> None:
        if self.sweep_state is not State.SWEEPING:
            return
        self.sweep_state, self.reason = State.UNKEYING, reason
        self.drive_w = 0
        self._unkey_at = self.now_ms

    def _step(self) -> None:
        if self.sweep_state is State.UNKEYING:
            self._confirm_receive()
        elif self.sweep_state is State.SWEEPING:
            if self.now_ms - self._last_poll > DEAD_MAN_MS:
                self._stop(Reason.DEAD_MAN)
            elif self.now_ms - self._started_at >= SESSION_MS:
                self._stop(Reason.SESSION_LIMIT)
            elif self.now_ms >= self._point_at + SETTLE_MS:
                self._measure()

    def _confirm_receive(self) -> None:
        """Restore only once the TX flag has cleared; a timeout is not confirmation."""
        if self._held or self.now_ms < self._unkey_at + UNKEY_MS:
            return
        self.tx = "0"
        self.state.update(self._saved)
        done = self.reason is Reason.FINISHED
        if done and (park := self.minimum()) is not None:
            self.state["FA;"] = f"FA{park:09d};"
        self.sweep_state = State.DONE if done else State.STOPPED

    def minimum(self) -> int | None:
        """The frequency a complete sweep parks on (ADR 0015 §1), or ``None`` if no point is valid.

        The valid point with the lowest SWR; a tie goes to the point nearest the original
        frequency, and then to the lower frequency.
        """
        original = int(self._saved["FA;"][2:-1])
        valid = [
            (swr, abs(freq - original), freq)
            for freq, (swr, _po, flag) in zip(self.points, self.results, strict=True)
            if flag is Flag.VALID and swr is not None
        ]
        return min(valid)[2] if valid else None

    def _measure(self) -> None:
        freq = self.points[self.index]
        po, swr, high = self.load(freq)
        if self.rho(freq) >= TRIP_RHO_PERCENT:
            self._record(None, po, Flag.OVER_RANGE)
            self._stop(Reason.SWR_TRIP)
            return
        timed_out = self.now_ms >= self._point_at + POINT_TIMEOUT_MS
        if po < PO_MIN:
            if timed_out:
                self._next(None, po, Flag.LOW_PO)
            return
        if swr >= METER_MAX or high:
            self._next(None, po, Flag.OVER_RANGE)
            return
        previous, self._previous = self._previous, swr
        if previous is not None and abs(previous - swr) <= TOLERANCE:
            self._next(swr, po, Flag.VALID)
        elif timed_out:
            self._next(None, po, Flag.NO_READING)

    @override
    def _meter(self, text: str) -> str:
        """``RM5;``, ``RM6;`` and ``RI0;`` during a sweep read the meters at the swept frequency."""
        if self.sweep_state is not State.SWEEPING:
            return super()._meter(text)
        rf = self.now_ms >= self._rf_at
        po, swr, high = self.load(self.points[self.index]) if rf else (0, 0, False)
        value = {"RM5;": f"RM5{po:03d}", "RM6;": f"RM6{swr:03d}", "RI0;": f"RI0{int(high)}"}
        return value[text] + ";"

    def _record(self, swr: int | None, po: int | None, flag: Flag) -> None:
        self.results[self.index] = (swr, po, flag)
        self.index += 1

    def _next(self, swr: int | None, po: int | None, flag: Flag) -> None:
        self._record(swr, po, flag)
        self._invalid_run = self._invalid_run + 1 if flag in INVALID_FLAGS else 0
        if self._invalid_run >= INVALID_RUN_LIMIT:
            self._stop(Reason.INVALID_READINGS)
        elif self.index == len(self.points):
            self._stop(Reason.FINISHED)
        elif not self._allowed(self.points[self.index]):
            self._stop(Reason.BAND_EDGE)
        else:
            self._retune()
            self._point_at = self.now_ms

    def _allowed(self, freq: int) -> bool:
        """The stock band-edge check (the wide table with extended TX on) and the region table."""
        table = WIDE_TX_RANGES if self.ext_tx else self.tx_ranges
        return _inside(table, freq, freq) and _inside(self.tx_ranges, freq, freq)
