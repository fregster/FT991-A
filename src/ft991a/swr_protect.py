"""SWR PROTECT: the reflected-power cap curve and a host model of its dynamics (ADR 0013).

Two parts, both pure and deterministic:

- **The curve.** ``cap = min(user power, 12 W / rho**2, tail(rho))``, where rho is the
  voltage reflection coefficient. The tail is linear in rho through 33 W at 4:1, 10 W at
  5:1 and 5 W at 6:1, and flat at 5 W beyond. :func:`table` turns it into the 101-byte
  patch table indexed by rho in whole percent, watts rounded down. The generator uses
  exact rational arithmetic, so the table does not depend on floating-point rounding.
- **The dynamics.** :func:`step` advances the protection by one sample tick, in integer
  arithmetic that the H8SX MAIN can reproduce: rho in percent by integer division as the
  stock SWR routine forms it, a moving average over a fixed number of valid samples, fast
  attack, release only at the end of a transmission, hold on invalid samples, and a trip
  latch. The later MAIN patch (plan P2) is tested against this model.

Evidence: the measurement rules (rho = 100 * min(REF, FWD - 1) // FWD; FWD below 10 counts
is invalid) are **verified** in stock MAIN V02.07 (WS3 SWR investigation,
``analysis/main/swr_protect.md`` §4). The sample tick is an **unverified** assumption:
stock computes SWR every 10 ticks of an inferred 1 ms tick, so the model assumes one
sample every 10 ms (:data:`TICK_MS`); the bench measures the real period (plan P4). The
detector law (rho as a voltage ratio) is **inferred** until bench B0.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final

# ----------------------------------------------------------------------------- the curve

MAX_WATTS: Final = 100
"""The radio's maximum power setting (HF and 50 MHz); the table never exceeds it."""

MIN_WATTS: Final = 5
"""The radio's minimum power setting; the cap never goes below it (ADR 0013 tail)."""

BUDGET_WATTS: Final = 12
"""Constant reflected-power budget that sets the cap up to 4:1 (ADR 0013)."""

TAIL_ANCHORS: Final[tuple[tuple[int, int], ...]] = ((4, 33), (5, 10), (6, 5))
"""(SWR, watts) anchors of the tail, linear in rho between them (ADR 0013).

Flat at the last anchor's watts beyond it, and no tail below the first anchor.
"""

TABLE_SIZE: Final = 101
"""One entry per whole percent of rho, 0 to 100 inclusive."""


def rho_of_swr(swr: Fraction) -> Fraction:
    """Return the voltage reflection coefficient for ``swr`` (``(S - 1) / (S + 1)``).

    Raises:
        ValueError: ``swr`` is below 1.
    """
    if swr < 1:
        msg = f"SWR {swr} is below 1"
        raise ValueError(msg)
    return (swr - 1) / (swr + 1)


def budget_watts(rho: Fraction) -> Fraction:
    """Return the cap from the reflected-power budget alone, ``12 W / rho**2``.

    For rho 0 (a perfect match) the budget sets no limit, so this returns
    :data:`MAX_WATTS`.
    """
    if rho == 0:
        return Fraction(MAX_WATTS)
    return BUDGET_WATTS / (rho * rho)


def tail_watts(rho: Fraction) -> Fraction:
    """Return the tail's limit at ``rho``: :data:`MAX_WATTS` below the first anchor.

    Linear interpolation in rho between consecutive :data:`TAIL_ANCHORS`, and flat at the
    last anchor's watts beyond it.
    """
    points = [(rho_of_swr(Fraction(swr)), Fraction(watts)) for swr, watts in TAIL_ANCHORS]
    if rho < points[0][0]:
        return Fraction(MAX_WATTS)
    for (rho_a, watts_a), (rho_b, watts_b) in itertools.pairwise(points):
        if rho <= rho_b:
            return watts_a + (watts_b - watts_a) * (rho - rho_a) / (rho_b - rho_a)
    return points[-1][1]


def cap_watts(rho_percent: int) -> int:
    """Return the cap in whole watts (rounded down) for rho in whole percent (0 to 100).

    ``min(12 W / rho**2, tail(rho))``, clamped to :data:`MIN_WATTS`..:data:`MAX_WATTS`.
    The user's power setting is applied at run time, not here.

    Raises:
        ValueError: ``rho_percent`` is outside 0..100.
    """
    if not 0 <= rho_percent < TABLE_SIZE:
        msg = f"rho {rho_percent} % is outside 0..{TABLE_SIZE - 1}"
        raise ValueError(msg)
    rho = Fraction(rho_percent, 100)
    watts = math.floor(min(budget_watts(rho), tail_watts(rho)))
    return max(MIN_WATTS, min(MAX_WATTS, watts))


def table() -> bytes:
    """Return the 101-byte cap table: byte ``i`` is :func:`cap_watts` of ``i`` percent."""
    return bytes(cap_watts(rho_percent) for rho_percent in range(TABLE_SIZE))


TABLE: Final = table()
"""The cap table, generated once at import."""


# ------------------------------------------------------------------------- the dynamics

TICK_MS: Final = 10
"""Assumed period of one model tick (one SWR sample), in ms. **Unverified** (bench P4).

Stock MAIN computes SWR every 10 ticks of an inferred 1 ms tick (WS3). Every ``*_SAMPLES``
constant below is a duration from ADR 0013 divided by this period.
"""

FWD_MIN_COUNTS: Final = 10
"""FWD below this many ADC counts is invalid, as in stock (**verified**, WS3 §4)."""

SETTLE_MS: Final = 30
"""Settle window after the TX-enable output rises, in ms (WS3 starting value)."""

SETTLE_SAMPLES: Final = SETTLE_MS // TICK_MS
"""Ticks with TX-enable set before a sample may count: 3 at the assumed tick."""

WINDOW_MS: Final = 50
"""Length of the rho moving average, in ms (ADR 0013: "about 50 ms")."""

WINDOW_SAMPLES: Final = WINDOW_MS // TICK_MS
"""Valid samples in the moving average: 5 at the assumed tick."""

TRIP_RHO_PERCENT: Final = 80
"""A valid rho at or above this (9:1) counts towards a trip (ADR 0013)."""

TRIP_MS: Final = 200
"""How long rho must stay at or above :data:`TRIP_RHO_PERCENT` to trip (ADR 0013)."""

TRIP_SAMPLES: Final = TRIP_MS // TICK_MS
"""Consecutive valid samples at or above the trip threshold: 20 at the assumed tick."""

FWD_MAX: Final = 0xFF
"""FWD is one byte of ADC result (0xFF24CF)."""

REF_MAX: Final = 0xFFFF
"""Upper bound accepted for the calibrated REF (0xFF2D80); its width is unverified."""


def rho_percent(fwd: int, ref: int) -> int | None:
    """Return rho in whole percent as stock MAIN forms it, or None for an invalid reading.

    ``100 * min(ref, fwd - 1) // fwd``, so a valid reading is 0..99 %. FWD below
    :data:`FWD_MIN_COUNTS` is invalid (stock shows SWR 1.0 for it).
    """
    if fwd < FWD_MIN_COUNTS:
        return None
    return _rho(fwd, ref)


def _rho(fwd: int, ref: int) -> int:
    return 100 * min(ref, fwd - 1) // fwd


@dataclass(frozen=True, slots=True)
class Tick:
    """The inputs of one tick, as the MAIN patch would read them.

    Attributes:
        fwd: forward-power ADC counts (0xFF24CF).
        ref: calibrated reflected counts (0xFF2D80).
        transmitting: the radio is in TX (0xFF200B bit 7). False is the end of a
            transmission: the cap is released and the window cleared.
        tx_enable: the TX-enable output (0xFFFBA4 bit 2); samples count only after it has
            been set for :data:`SETTLE_SAMPLES` ticks.
        atu_tuning: the internal ATU is tuning (0xFF2021 bit 7).
        atas_tuning: ATAS is tuning (0xFF204E bit 5).
        ptt_requested: any PTT source still requests TX (PTT, MOX/CAT, VOX, data). A trip
            latch clears only once this is False in RX.
        user_watts: the effective power setting after every stock limit (5..100).
    """

    fwd: int
    ref: int
    transmitting: bool
    tx_enable: bool
    atu_tuning: bool
    atas_tuning: bool
    ptt_requested: bool
    user_watts: int

    def __post_init__(self) -> None:
        """Reject readings outside the hardware ranges.

        Raises:
            ValueError: a field is out of range.
        """
        if not 0 <= self.fwd <= FWD_MAX:
            msg = f"fwd {self.fwd} is outside 0..{FWD_MAX}"
            raise ValueError(msg)
        if not 0 <= self.ref <= REF_MAX:
            msg = f"ref {self.ref} is outside 0..{REF_MAX}"
            raise ValueError(msg)
        if not MIN_WATTS <= self.user_watts <= MAX_WATTS:
            msg = f"user power {self.user_watts} W is outside {MIN_WATTS}..{MAX_WATTS}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class State:
    """The protection's state between ticks (what the MAIN patch keeps in RAM).

    Attributes:
        cap: the current cap in watts; :data:`MAX_WATTS` means no cap.
        window: the last valid rho samples in percent, oldest first, at most
            :data:`WINDOW_SAMPLES` of them.
        settle: ticks the TX-enable output has been set, saturating at
            :data:`SETTLE_SAMPLES`.
        over: consecutive valid samples at or above :data:`TRIP_RHO_PERCENT`.
        latched: a trip happened; TX is refused until every PTT source is released.
    """

    cap: int = MAX_WATTS
    window: tuple[int, ...] = ()
    settle: int = 0
    over: int = 0
    latched: bool = False


@dataclass(frozen=True, slots=True)
class Output:
    """What one tick tells the rest of MAIN.

    Attributes:
        cap: the cap in watts after this tick.
        drive_watts: the power actually driven, ``min(user power, cap)``.
        hi_swr: the cap is below the user's power (lights the stock HI-SWR indicator).
        end_tx: end the transmission now through the stock end-TX path.
        inhibit: refuse TX requests (the trip latch is set).
        rho: the smoothed rho in percent used this tick, or None if no new lookup ran.
    """

    cap: int
    drive_watts: int
    hi_swr: bool
    end_tx: bool
    inhibit: bool
    rho: int | None


INITIAL: Final = State()
"""The state at power-on (the RAM is zeroed at start-up)."""


def sample_valid(state: State, tick: Tick) -> bool:
    """Return whether ``tick`` gives a usable sample, given the settle count in ``state``.

    Valid only in TX, with TX-enable set and settled, no ATU or ATAS tuning, and FWD at or
    above :data:`FWD_MIN_COUNTS`.
    """
    return (
        tick.transmitting
        and tick.tx_enable
        and state.settle >= SETTLE_SAMPLES
        and not tick.atu_tuning
        and not tick.atas_tuning
        and tick.fwd >= FWD_MIN_COUNTS
    )


def step(state: State, tick: Tick, curve: bytes = TABLE) -> tuple[State, Output]:
    """Advance the protection by one tick.

    In RX the cap returns to :data:`MAX_WATTS`, the window and counters clear, and the trip
    latch clears once no PTT source requests TX. In TX an invalid sample holds the cap,
    the window and the trip count. A valid sample enters the window; once the window is
    full, its floor average indexes ``curve`` and the cap can only fall. A valid rho at or
    above :data:`TRIP_RHO_PERCENT` for :data:`TRIP_SAMPLES` consecutive valid samples sets
    the latch, which ends the transmission.

    Args:
        state: the state after the previous tick.
        tick: this tick's inputs.
        curve: the cap table to look up (default :data:`TABLE`).
    """
    if not tick.transmitting:
        latched = state.latched and tick.ptt_requested
        new = State(latched=latched)
        return new, _output(new, tick, None)
    settle = min(state.settle + 1, SETTLE_SAMPLES) if tick.tx_enable else 0
    held = replace(state, settle=settle)
    if not sample_valid(state, tick):
        return held, _output(held, tick, None)
    rho = _rho(tick.fwd, tick.ref)
    over = state.over + 1 if rho >= TRIP_RHO_PERCENT else 0
    latched = state.latched or over >= TRIP_SAMPLES
    window = (*state.window, rho)[-WINDOW_SAMPLES:]
    smoothed = None
    cap = state.cap
    if len(window) == WINDOW_SAMPLES:
        smoothed = sum(window) // WINDOW_SAMPLES
        cap = min(cap, curve[smoothed])
    new = State(cap=cap, window=window, settle=settle, over=over, latched=latched)
    return new, _output(new, tick, smoothed)


def _output(state: State, tick: Tick, rho: int | None) -> Output:
    drive = min(tick.user_watts, state.cap)
    return Output(
        cap=state.cap,
        drive_watts=drive,
        hi_swr=state.cap < tick.user_watts,
        end_tx=state.latched and tick.transmitting,
        inhibit=state.latched,
        rho=rho,
    )


def run(ticks: list[Tick], state: State = INITIAL) -> list[Output]:
    """Run :func:`step` over ``ticks`` from ``state`` and return every tick's output."""
    outputs = []
    for tick in ticks:
        state, output = step(state, tick)
        outputs.append(output)
    return outputs
