"""Tier A SWR scan: a key-per-point sweep with stock CAT commands only (WS9 D9.5, plan W1).

For each point, in receive: ``FA`` to the point, then ``IF;`` and ``PC;`` to check that
nothing else changed. Then ``TX1;``, and ``TX;``, ``RM5;`` (PO), ``RM6;`` (SWR) and
``RI0;`` (high SWR) are polled until two reads agree. Then ``TX0;``, and ``TX;`` must
answer 0 before the next point.

What it relies on (WS3 SWR-scan note, ``analysis/main/swr_scan.md``, PR #240):

- ``RM6`` gives SWR only in transmit. Below 10 FWD counts, and in receive, it is 0, which
  the radio would show as 1.0:1. A point is therefore valid only when PO (``RM5``) is
  at least a threshold, and an invalid point is never given an SWR.
- ``RM6`` 255, or ``RI0`` = 1, means "at least about 5:1" (the mapping overflows above
  about 7:1 [inferred]): over range, invalid.
- The raw-to-SWR scale is the stock meter's piecewise mapping [verified code], but what
  it means in true SWR depends on the detector law [unverified]. :func:`provisional_swr`
  is labelled provisional until bench B0 (``docs/bench/swr-scale.md``).
- Stock refuses ``FA`` in transmit, so the scan unkeys between points.
- The PTT arbiter clears CAT TX when another source keys (``TX;`` then answers 2 or 0):
  any change of TX state aborts the scan.

The PC side carries every interlock, because nothing on the radio stops a carrier that a
crashed program left keyed: preconditions read before anything changes, a band the user
names, power 5-10 W read back, a 60 s session cap, a per-point timeout, abort on any
unexpected answer, and ``TX0;`` on every exit path, signals included. Frequency, mode and
power are restored once the radio is confirmed back in receive.
"""

from __future__ import annotations

import csv
import io
import itertools
import re
import signal
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Final, NoReturn, Self

from ft991a.cat.errors import CatError, CatProtocolError, ScanAbortedError, ScanRefusedError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence
    from types import FrameType

    from ft991a.cat.transport import CatClient


@dataclass(frozen=True, slots=True)
class Band:
    """A band the scan may transmit in: its carriers stay ``BAND_GUARD_HZ`` inside the edges."""

    name: str
    low_hz: int
    high_hz: int


#: Amateur HF and 6 m allocations common to the three ITU regions (the narrowest edges).
#: Your own licence may be narrower still: checking it is the operator's job.
BANDS: Final[Mapping[str, Band]] = {
    band.name: band
    for band in (
        Band("160m", 1_810_000, 1_850_000),
        Band("80m", 3_500_000, 3_800_000),
        Band("40m", 7_000_000, 7_200_000),
        Band("30m", 10_100_000, 10_150_000),
        Band("20m", 14_000_000, 14_350_000),
        Band("17m", 18_068_000, 18_168_000),
        Band("15m", 21_000_000, 21_450_000),
        Band("12m", 24_890_000, 24_990_000),
        Band("10m", 28_000_000, 29_700_000),
        Band("6m", 50_000_000, 50_500_000),
    )
}
BAND_GUARD_HZ: Final = 3_000
MAX_SPAN_HZ: Final = 1_000_000
MIN_POINTS: Final = 2
MAX_POINTS: Final = 51
DEFAULT_POINTS: Final = 21
MIN_POWER_W: Final = 5  # the lowest stock PC setting
MAX_POWER_W: Final = 10
#: The longest a scan may run, from the first point to the last unkey.
SESSION_CAP_S: Final = 60.0
#: Carrier modes: the ``MD`` code for each.
MODES: Final[Mapping[str, str]] = {"AM": "5", "FM": "4"}
#: ``RM5`` (PO) below this marks a point invalid. Provisional: bench B0 measures PO at 5 W.
DEFAULT_PO_MIN: Final = 20
#: ``RM6`` at the top of its scale: over range.
SWR_OVER_RANGE: Final = 255
#: The stock ``RM6`` mapping (WS3 note, 0x31146-0x311C6): raw value to SWR break points.
SWR_SCALE: Final[tuple[tuple[int, float], ...]] = (
    (0, 1.0),
    (65, 1.5),
    (95, 2.0),
    (130, 3.0),
    (255, 5.0),
)
SCALE_NOTE: Final = (
    "SWR scale unverified until bench B0 (docs/bench/swr-scale.md): swr_provisional is provisional"
)
UNKEY_ATTEMPTS: Final = 3
#: Menu 036 TX TOT must be on, at most this many minutes: the only radio-side limit if the
#: PC stops while the radio is keyed.
MAX_TOT_MIN: Final = 3
MAX_MIN_SETTLE_S: Final = 1.0


@dataclass(frozen=True, slots=True)
class ScanConfig:
    """What to scan and how. :func:`plan` checks every value before anything is sent.

    Times are in seconds. ``tolerance`` is how far two reads (in raw meter counts) may
    differ and still agree; ``min_settle_s`` is how long after key-up a read can count.
    """

    band: str
    start_hz: int
    stop_hz: int
    power_w: int
    points: int = DEFAULT_POINTS
    mode: str = "AM"
    po_min: int = DEFAULT_PO_MIN
    tolerance: int = 3
    min_settle_s: float = 0.15
    poll_s: float = 0.05
    point_timeout_s: float = 2.0
    unkey_timeout_s: float = 1.0


class Status(Enum):
    """Whether a point carries an SWR."""

    VALID = "valid"
    LOW_PO = "low-po"
    OVER_RANGE = "over-range"


@dataclass(frozen=True, slots=True)
class Point:
    """One measured point. ``swr`` is ``None`` unless the point is valid."""

    index: int
    freq_hz: int
    po_raw: int
    swr_raw: int
    hi_swr: bool
    status: Status
    reads: int
    settle_s: float

    @property
    def swr(self) -> float | None:
        """The provisional SWR, or ``None`` for an invalid point (never 1.0 by default)."""
        return provisional_swr(self.swr_raw) if self.status is Status.VALID else None


@dataclass
class ScanResult:
    """The points measured, and how the scan ended.

    ``tx0_confirmed`` is false if the radio could not be shown to be back in receive:
    the user must unkey it by hand. ``restored`` is ``None`` when restoring was not tried
    (only ever after receive is confirmed).
    """

    config: ScanConfig
    points: list[Point] = field(default_factory=list)
    aborted: str | None = None
    tx0_confirmed: bool = False
    restored: bool | None = None
    restore_detail: str = ""

    @property
    def complete(self) -> bool:
        """Every point measured, receive confirmed and the radio restored."""
        return (
            self.aborted is None
            and len(self.points) == self.config.points
            and self.tx0_confirmed
            and self.restored is True
        )


class ScanInterruptedError(BaseException):
    """A signal (Ctrl-C, SIGTERM, ...) arrived during the scan.

    Like ``KeyboardInterrupt``, it is not an ``Exception``, so nothing on the way out can
    swallow it by accident.
    """


@dataclass(frozen=True, slots=True)
class Saved:
    """The answers to restore after the scan: VFO-A, mode and power."""

    fa: str
    md: str
    pc: str


@dataclass(frozen=True, slots=True)
class _Info:
    freq_hz: int
    rit: str
    xit: str
    mode: str
    vfo: str
    shift: str


def provisional_swr(raw: int) -> float:
    """The SWR the stock meter mapping gives for ``RM6`` ``raw`` (0-255). Provisional (B0)."""
    if not 0 <= raw <= SWR_OVER_RANGE:
        msg = f"RM6 value {raw} is outside 0-255"
        raise ValueError(msg)
    for (low, low_swr), (high, high_swr) in itertools.pairwise(SWR_SCALE):
        if raw <= high:
            return round(low_swr + (high_swr - low_swr) * (raw - low) / (high - low), 2)
    raise AssertionError  # the scale ends at 255


def _refuse(msg: str) -> NoReturn:
    raise ScanRefusedError(msg)


def plan(config: ScanConfig) -> list[int]:
    """The frequencies to scan, in Hz, or :class:`ScanRefusedError` if a setting is refused."""
    band = BANDS.get(config.band)
    if band is None:
        _refuse(f"unknown band {config.band!r}; choose one of {', '.join(BANDS)}")
    if not MIN_POINTS <= config.points <= MAX_POINTS:
        _refuse(f"points must be {MIN_POINTS}-{MAX_POINTS}, not {config.points}")
    if not MIN_POWER_W <= config.power_w <= MAX_POWER_W:
        _refuse(f"power must be {MIN_POWER_W}-{MAX_POWER_W} W, not {config.power_w}")
    if config.mode not in MODES:
        _refuse(f"mode must be one of {', '.join(MODES)}, not {config.mode!r}")
    if not 1 <= config.po_min < SWR_OVER_RANGE:
        _refuse(f"the PO threshold must be 1-254, not {config.po_min}")
    if not 0 <= config.min_settle_s <= MAX_MIN_SETTLE_S:
        _refuse(f"the settle time must be 0-{MAX_MIN_SETTLE_S} s, not {config.min_settle_s}")
    if config.start_hz >= config.stop_hz:
        _refuse("the start frequency must be below the stop frequency")
    if config.stop_hz - config.start_hz > MAX_SPAN_HZ:
        _refuse(f"the span is limited to {MAX_SPAN_HZ} Hz")
    low, high = band.low_hz + BAND_GUARD_HZ, band.high_hz - BAND_GUARD_HZ
    if config.start_hz < low or config.stop_hz > high:
        _refuse(
            f"{config.start_hz}-{config.stop_hz} Hz is not inside {band.name} "
            f"({low}-{high} Hz, {BAND_GUARD_HZ} Hz in from the band edges)"
        )
    span, steps = config.stop_hz - config.start_hz, config.points - 1
    return [config.start_hz + (i * span + steps // 2) // steps for i in range(config.points)]


def _read(client: CatClient, frame: str, pattern: str) -> re.Match[str]:
    answer = client.read(frame)
    match = re.fullmatch(pattern, answer)
    if match is None:
        msg = f"{frame!r}: unexpected answer {answer!r}"
        raise CatProtocolError(msg)
    return match


def _tx(client: CatClient) -> str:
    return _read(client, "TX;", r"TX([012]);")[1]


def _meter(client: CatClient, number: int) -> int:
    value = int(_read(client, f"RM{number};", rf"RM{number}(\d{{3}});")[1])
    if value > SWR_OVER_RANGE:
        msg = f"RM{number}: value {value} is above 255"
        raise CatProtocolError(msg)
    return value


def _info(client: CatClient) -> _Info:
    match = _read(client, "IF;", r"IF\d{3}(\d{9})[+-]\d{4}([01])([01])(\w)(\d)\d\d{2}([012]);")
    return _Info(int(match[1]), match[2], match[3], match[4], match[5], match[6])


def _check_info(info: _Info, *, where: str) -> None:
    if info.vfo != "0":
        _refuse(f"{where}: the radio is not in VFO mode (IF P7 = {info.vfo})")
    if info.rit != "0" or info.xit != "0":
        _refuse(f"{where}: turn the RX and TX clarifiers (RIT/XIT) off")
    if info.shift != "0":
        _refuse(f"{where}: a repeater shift is on (IF P10 = {info.shift})")


def _expect(client: CatClient, frame: str, wanted: str, problem: str) -> str:
    answer = client.read(frame)
    if answer != wanted:
        _refuse(f"{problem} ({answer})")
    return answer


def preconditions(client: CatClient) -> Saved:
    """Check the radio may be scanned, change nothing, and return what to restore.

    Raises:
        ScanRefusedError: a precondition failed; nothing was sent but reads.
        CatError: a read failed.
    """
    _expect(client, "TX;", "TX0;", "the radio is transmitting")
    _expect(client, "AI;", "AI0;", "Auto Information is on: its unsolicited answers would mix in")
    _expect(client, "MX;", "MX0;", "MOX is on")
    _expect(client, "FT;", "FT0;", "split is on: transmit is on VFO-B")
    _expect(client, "AC;", "AC000;", "the tuner is on: switch it off (the scan never does)")
    _expect(client, "SC;", "SC0;", "the radio is scanning")
    _expect(client, "UL;", "UL0;", "the PLL is unlocked")
    tot = int(_read(client, "EX036;", r"EX036(\d{2});")[1])
    if not 1 <= tot <= MAX_TOT_MIN:
        _refuse(
            f"set menu 036 TX TOT to 1-{MAX_TOT_MIN} min (it is {tot:02d}; 00 is off): it is "
            "the only thing on the radio that ends a carrier if this PC stops"
        )
    _check_info(_info(client), where="before the scan")
    return Saved(
        _read(client, "FA;", r"FA\d{9};")[0],
        _read(client, "MD0;", r"MD0\w;")[0],
        _read(client, "PC;", r"PC\d{3};")[0],
    )


def _setup(client: CatClient, config: ScanConfig) -> None:
    mode = f"MD0{MODES[config.mode]};"
    power = f"PC{config.power_w:03d};"
    client.set(mode)
    client.set(power)
    for frame, wanted in (("MD0;", mode), ("PC;", power)):
        answer = client.read(frame)
        if answer != wanted:
            msg = f"{frame!r} reads back {answer!r} after setting {wanted!r}"
            raise ScanAbortedError(msg)


class _Session:
    """One scan's clock, deadlines and keying, so every limit is checked in one place."""

    def __init__(
        self,
        client: CatClient,
        config: ScanConfig,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        self.client, self.config, self.clock, self.sleep = client, config, clock, sleep
        self.start = clock()

    def check_cap(self) -> None:
        if self.clock() - self.start > SESSION_CAP_S:
            msg = f"the session reached its {SESSION_CAP_S:.0f} s cap"
            raise ScanAbortedError(msg)

    def point(self, index: int, freq_hz: int) -> Point:
        self.check_cap()
        tx = _tx(self.client)
        if tx != "0":
            msg = f"point {index}: TX answered {tx} before keying (another transmit source?)"
            raise ScanAbortedError(msg)
        self.client.set(f"FA{freq_hz:09d};")
        info = _info(self.client)
        try:
            _check_info(info, where=f"point {index}")
        except ScanRefusedError as exc:
            raise ScanAbortedError(str(exc)) from exc
        changed = info.freq_hz != freq_hz or info.mode != MODES[self.config.mode]
        power = self.client.read("PC;")
        if changed or power != f"PC{self.config.power_w:03d};":
            msg = f"point {index}: frequency, mode or power changed ({info}, {power})"
            raise ScanAbortedError(msg)
        self.client.key()
        point = self.measure(index, freq_hz)
        self.unkey(index)
        return point

    def measure(self, index: int, freq_hz: int) -> Point:
        keyed = self.clock()
        previous: tuple[int, int, bool] | None = None
        reads = 0
        while True:
            self.check_cap()
            elapsed = self.clock() - keyed
            if elapsed > self.config.point_timeout_s:
                msg = f"point {index}: meters did not settle in {self.config.point_timeout_s} s"
                raise ScanAbortedError(msg)
            tx = _tx(self.client)
            if tx != "1":
                msg = f"point {index}: the radio left CAT transmit (TX answered {tx})"
                raise ScanAbortedError(msg)
            sample = (_meter(self.client, 5), _meter(self.client, 6), _read_hi_swr(self.client))
            reads += 1
            if (
                previous is not None
                and elapsed >= self.config.min_settle_s
                and _agree(previous, sample, self.config.tolerance)
            ):
                po, swr, high = sample
                status = classify(po, swr, high=high, po_min=self.config.po_min)
                return Point(index, freq_hz, po, swr, high, status, reads, round(elapsed, 3))
            previous = sample
            self.sleep(self.config.poll_s)

    def unkey(self, index: int) -> None:
        self.client.set("TX0;")
        deadline = self.clock() + self.config.unkey_timeout_s
        while (tx := _tx(self.client)) != "0":
            if self.clock() > deadline:
                msg = f"point {index}: the radio did not return to receive (TX answered {tx})"
                raise ScanAbortedError(msg)
            self.sleep(self.config.poll_s)


def _read_hi_swr(client: CatClient) -> bool:
    return _read(client, "RI0;", r"RI0([01]);")[1] == "1"


def _agree(a: tuple[int, int, bool], b: tuple[int, int, bool], tolerance: int) -> bool:
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance and a[2] == b[2]


def classify(po: int, swr: int, *, high: bool, po_min: int) -> Status:
    """Whether a reading is valid: PO at least ``po_min``, ``RM6`` not over range, no flag."""
    if po < po_min:
        return Status.LOW_PO
    if high or swr >= SWR_OVER_RANGE:
        return Status.OVER_RANGE
    return Status.VALID


def _confirm_receive(client: CatClient) -> bool:
    """Send ``TX0;`` and check ``TX;`` answers 0, a few times. Never raises a CAT error."""
    for _ in range(UNKEY_ATTEMPTS):
        try:
            client.set("TX0;")
            if _tx(client) == "0":
                return True
        except CatError:
            continue
    return False


def _restore(client: CatClient, saved: Saved) -> tuple[bool, str]:
    """Restore mode, then power (its limits depend on the mode), then VFO-A."""
    try:
        for frame, read in ((saved.md, "MD0;"), (saved.pc, "PC;"), (saved.fa, "FA;")):
            client.set(frame)
            answer = client.read(read)
            if answer != frame:
                return False, f"{read} reads {answer} after restoring {frame}"
    except CatError as exc:
        return False, str(exc)
    return True, f"restored {saved.md} {saved.pc} {saved.fa}"


_SIGNALS: Final = tuple(
    getattr(signal, name)
    for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")
    if hasattr(signal, name)
)


class _SignalGuard:
    """Turns the stop signals into :class:`ScanInterruptedError` until cleanup starts.

    Once cleanup has started, a further signal is ignored, so a second Ctrl-C cannot stop
    the ``TX0;`` and the restore half way.
    """

    def __init__(self) -> None:
        self.cleaning = False
        self.received: list[str] = []
        self._previous: dict[int, object] = {}

    def handler(self, signum: int, frame: FrameType | None) -> None:
        del frame
        name = signal.Signals(signum).name
        self.received.append(name)
        if not self.cleaning:
            msg = f"interrupted by {name}"
            raise ScanInterruptedError(msg)

    def __enter__(self) -> Self:
        for number in _SIGNALS:
            self._previous[number] = signal.signal(number, self.handler)
        return self

    def __exit__(self, *_exc: object) -> None:
        for number, previous in self._previous.items():
            signal.signal(number, previous)  # type: ignore[arg-type]


def scan(
    client: CatClient,
    config: ScanConfig,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[Point], None] | None = None,
) -> ScanResult:
    """Run the scan and return its result. Must be called from the main thread (signals).

    Raises:
        ScanRefusedError: a setting or a precondition is refused; nothing was changed.
        CatError: a precondition read failed; nothing was changed.
    """
    frequencies = plan(config)
    saved = preconditions(client)
    result = ScanResult(config)
    with _SignalGuard() as guard:
        try:
            _setup(client, config)
            session = _Session(client, config, clock, sleep)
            for index, freq_hz in enumerate(frequencies):
                point = session.point(index, freq_hz)
                result.points.append(point)
                if progress is not None:
                    progress(point)
        except CatError as exc:
            result.aborted = str(exc)
        except (KeyboardInterrupt, ScanInterruptedError) as exc:
            result.aborted = f"interrupted ({str(exc) or 'Ctrl-C'})"
        finally:
            guard.cleaning = True
            result.tx0_confirmed = _confirm_receive(client)
            if result.tx0_confirmed:
                result.restored, result.restore_detail = _restore(client, saved)
    return result


CSV_COLUMNS: Final = (
    "index",
    "freq_hz",
    "po_raw",
    "swr_raw",
    "hi_swr",
    "status",
    "swr_provisional",
    "reads",
    "settle_s",
)


def to_csv(result: ScanResult) -> str:
    """The result as CSV, with ``#`` comment lines for the scale note and an abort."""
    config = result.config
    out = io.StringIO()
    out.write(f"# ft991a SWR scan, tier A (stock CAT). {SCALE_NOTE}.\n")
    out.write(
        f"# band {config.band}, {config.start_hz}-{config.stop_hz} Hz, {config.points} points, "
        f"{config.mode}, {config.power_w} W, PO threshold {config.po_min}\n"
    )
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for p in result.points:
        swr = "" if p.swr is None else f"{p.swr:.2f}"
        status = p.status.value
        row = (p.index, p.freq_hz, p.po_raw, p.swr_raw, int(p.hi_swr), status, swr, p.reads)
        writer.writerow((*row, f"{p.settle_s:.3f}"))
    if result.aborted is not None:
        out.write(f"# ABORTED: {result.aborted}\n")
    return out.getvalue()


PLOT_WIDTH: Final = 40  # characters for SWR 1.0 to 5.0
_REASONS: Final = {
    Status.LOW_PO: "INVALID: PO below threshold",
    Status.OVER_RANGE: "INVALID: over range (>= about 5:1)",
}


def plot(points: Sequence[Point]) -> Iterator[str]:
    """A text plot: one line per point, a bar for the provisional SWR from 1.0 to 5.0."""
    yield f"Provisional SWR. {SCALE_NOTE}."
    yield f"{'MHz':>11} {'SWR':>5}  1.0       2.0       3.0       4.0       5.0"
    yield f"{'':>11} {'':>5}  |{'---------|' * 4}"
    for p in points:
        mhz = f"{p.freq_hz / 1e6:11.6f}"
        if p.swr is None:
            yield f"{mhz} {'--':>5}  {_REASONS[p.status]}"
        else:
            bar = "#" * round((p.swr - 1.0) * PLOT_WIDTH / 4)
            yield f"{mhz} {p.swr:5.2f}  |{bar}"
