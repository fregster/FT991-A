"""SWR PROTECT curve, table and host model of the dynamics (ADR 0013, plan P1)."""

from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import swr_protect as sp

# ------------------------------------------------------------------------------- helpers


def tx(fwd: int, ref: int, *, user: int = 100, **flags: bool) -> sp.Tick:
    """A transmitting tick with TX-enable set and no tuning, unless ``flags`` say so."""
    fields = {
        "transmitting": True,
        "tx_enable": True,
        "atu_tuning": False,
        "atas_tuning": False,
        "ptt_requested": True,
    }
    fields.update(flags)
    return sp.Tick(fwd=fwd, ref=ref, user_watts=user, **fields)


def rx(*, ptt: bool = False, user: int = 100) -> sp.Tick:
    return sp.Tick(
        fwd=0,
        ref=0,
        transmitting=False,
        tx_enable=False,
        atu_tuning=False,
        atas_tuning=False,
        ptt_requested=ptt,
        user_watts=user,
    )


def at_rho(fwd: int, rho: int) -> int:
    """REF counts that make the stock maths give exactly ``rho`` % at ``fwd`` counts."""
    ref = -(-rho * fwd // 100)  # ceiling: 100*ref//fwd == rho when fwd >= 100
    assert sp.rho_percent(fwd, ref) == rho
    return ref


def swr_percent(swr: Fraction) -> int:
    """Rho in whole percent, rounded to nearest (ADR 0013 labels each percent by its SWR)."""
    return round(sp.rho_of_swr(swr) * 100)


def oracle(ticks: list[sp.Tick]) -> list[tuple[int, bool, bool]]:
    """An independent restatement of ADR 0013's dynamics: (cap, end_tx, inhibit) per tick."""
    curve = sp.table()
    out: list[tuple[int, bool, bool]] = []
    cap, valid, settle, run, latch = 100, list[int](), 0, 0, False
    for t in ticks:
        if not t.transmitting:
            cap, valid, settle, run = 100, [], 0, 0
            latch = latch and t.ptt_requested
        else:
            ok = t.tx_enable and settle >= 3 and not (t.atu_tuning or t.atas_tuning) and t.fwd >= 10
            settle = min(settle + 1, 3) if t.tx_enable else 0
            if ok:
                rho = 100 * min(t.ref, t.fwd - 1) // t.fwd
                valid.append(rho)
                run = run + 1 if rho >= 80 else 0
                latch = latch or run >= 20
                if len(valid) >= 5:
                    cap = min(cap, curve[sum(valid[-5:]) // 5])
        out.append((cap, latch and t.transmitting, latch))
    return out


ticks_strategy = st.builds(
    sp.Tick,
    fwd=st.one_of(st.integers(0, 12), st.integers(100, 255)),
    ref=st.one_of(st.integers(0, 40), st.integers(150, 300)),
    transmitting=st.sampled_from([True] * 9 + [False]),
    tx_enable=st.sampled_from([True] * 9 + [False]),
    atu_tuning=st.sampled_from([False] * 9 + [True]),
    atas_tuning=st.sampled_from([False] * 9 + [True]),
    ptt_requested=st.booleans(),
    user_watts=st.integers(5, 100),
)
sequences = st.lists(ticks_strategy, max_size=120)


# ----------------------------------------------------------------------- the curve


def test_constants_follow_adr_0013() -> None:
    assert (sp.MAX_WATTS, sp.MIN_WATTS, sp.BUDGET_WATTS) == (100, 5, 12)
    assert sp.TAIL_ANCHORS == ((4, 33), (5, 10), (6, 5))
    assert sp.TABLE_SIZE == 101
    assert (sp.TICK_MS, sp.FWD_MIN_COUNTS, sp.TRIP_RHO_PERCENT) == (10, 10, 80)
    assert (sp.SETTLE_SAMPLES, sp.WINDOW_SAMPLES, sp.TRIP_SAMPLES) == (3, 5, 20)
    assert (sp.FWD_MAX, sp.REF_MAX) == (0xFF, 0xFFFF)


def test_rho_of_swr() -> None:
    assert sp.rho_of_swr(Fraction(1)) == 0
    assert sp.rho_of_swr(Fraction(2)) == Fraction(1, 3)
    assert sp.rho_of_swr(Fraction(4)) == Fraction(3, 5)
    assert sp.rho_of_swr(Fraction(9)) == Fraction(4, 5)
    with pytest.raises(ValueError, match="below 1"):
        sp.rho_of_swr(Fraction(99, 100))


def test_budget_and_tail_pieces() -> None:
    assert sp.budget_watts(Fraction(0)) == 100
    assert sp.budget_watts(Fraction(1, 2)) == 48
    assert sp.budget_watts(Fraction(3, 5)) == Fraction(100, 3)
    assert sp.tail_watts(Fraction(59, 100)) == 100
    assert sp.tail_watts(Fraction(3, 5)) == 33
    assert sp.tail_watts(Fraction(2, 3)) == 10
    assert sp.tail_watts(Fraction(5, 7)) == 5
    assert sp.tail_watts(Fraction(1)) == 5
    # Midway along each segment.
    assert sp.tail_watts(Fraction(19, 30)) == Fraction(43, 2)
    assert sp.tail_watts(Fraction(29, 42)) == Fraction(15, 2)


@pytest.mark.parametrize(
    ("rho", "watts"),
    [
        (0, 100),
        (34, 100),  # 2.03:1, budget 103.8 W
        (35, 97),
        (40, 75),  # 2.33:1: exactly 12 W / 0.16 (ADR 0013's table says 74: float rounding)
        (50, 48),  # 3:1
        (55, 39),  # 3.44:1
        (59, 34),
        (60, 33),  # 4:1
        (61, 29),  # the tail is below the budget (32.25) just past 4:1
        (64, 19),  # 4.56:1
        (66, 12),
        (67, 9),  # 5.06:1
        (70, 6),  # 5.67:1
        (71, 5),  # 5.9:1
        (72, 5),
        (100, 5),
    ],
)
def test_cap_watts_values(rho: int, watts: int) -> None:
    assert sp.cap_watts(rho) == watts


@pytest.mark.parametrize(
    ("swr", "watts"),
    [(Fraction(2), 100), (Fraction(3), 48), (Fraction(4), 33), (Fraction(506, 100), 9)],
)
def test_cap_at_named_swr(swr: Fraction, watts: int) -> None:
    assert sp.cap_watts(swr_percent(swr)) == watts


@pytest.mark.parametrize("swr", [Fraction(59, 10), Fraction(6), Fraction(9), Fraction(99)])
def test_cap_is_minimum_beyond_5_9(swr: Fraction) -> None:
    assert sp.cap_watts(swr_percent(swr)) == 5


@pytest.mark.parametrize("rho", [-1, 101])
def test_cap_watts_rejects_out_of_range(rho: int) -> None:
    with pytest.raises(ValueError, match=r"outside 0\.\.100"):
        sp.cap_watts(rho)


def test_table_golden() -> None:
    data = sp.table()
    assert len(data) == 101
    assert data == sp.TABLE
    assert list(data) == [sp.cap_watts(i) for i in range(101)]
    assert hashlib.sha256(data).hexdigest() == (
        "e73570eb787b45517dfe431c5b4b88aa1032f66e01ee52f287472ae72a8824cb"
    )
    assert (data[33], data[50], data[60], data[67], data[71]) == (100, 48, 33, 9, 5)


def test_table_reflected_power_stays_within_budget_up_to_4_to_1() -> None:
    for rho, watts in enumerate(sp.table()[:61]):
        assert watts * Fraction(rho, 100) ** 2 <= 12


@given(st.integers(0, 99))
def test_table_monotone_non_increasing(rho: int) -> None:
    assert sp.cap_watts(rho) >= sp.cap_watts(rho + 1)


@given(st.integers(0, 100))
def test_table_within_5_to_100(rho: int) -> None:
    assert 5 <= sp.cap_watts(rho) <= 100


@given(st.fractions(0, 1), st.fractions(0, 1))
def test_exact_curve_monotone(a: Fraction, b: Fraction) -> None:
    low, high = sorted((a, b))

    def curve(rho: Fraction) -> Fraction:
        return min(sp.budget_watts(rho), sp.tail_watts(rho))

    assert curve(low) >= curve(high)


@given(st.fractions(Fraction(599, 1000), Fraction(601, 1000)))
def test_continuous_at_4_to_1_within_1_watt(rho: Fraction) -> None:
    at_4 = Fraction(33)
    near = min(sp.budget_watts(rho), sp.tail_watts(rho))
    assert abs(near - at_4) <= 1


def test_table_step_across_4_to_1_is_at_most_1_watt() -> None:
    data = sp.table()
    assert data[59] - data[60] <= 1


# -------------------------------------------------------------------- measurements


@pytest.mark.parametrize(
    ("fwd", "ref", "rho"),
    [(9, 0, None), (0, 5, None), (10, 0, 0), (10, 5, 50), (10, 50, 90), (200, 100, 50)],
)
def test_rho_percent_like_stock(fwd: int, ref: int, rho: int | None) -> None:
    assert sp.rho_percent(fwd, ref) == rho


@given(st.integers(10, 255), st.integers(0, 0xFFFF))
def test_rho_percent_is_valid_below_100(fwd: int, ref: int) -> None:
    rho = sp.rho_percent(fwd, ref)
    assert rho is not None
    assert 0 <= rho <= 99


@pytest.mark.parametrize(
    ("field", "value", "match"),
    [
        ("fwd", -1, "fwd -1"),
        ("fwd", 256, "fwd 256"),
        ("ref", -1, "ref -1"),
        ("ref", 0x10000, "ref 65536"),
        ("user_watts", 4, "user power 4"),
        ("user_watts", 101, "user power 101"),
    ],
)
def test_tick_rejects_out_of_range(field: str, value: int, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        replace(tx(100, 0), **{field: value})  # type: ignore[arg-type]


@pytest.mark.parametrize(("fwd", "ref", "user"), [(0, 0, 5), (255, 0xFFFF, 100)])
def test_tick_accepts_range_ends(fwd: int, ref: int, user: int) -> None:
    assert tx(fwd, ref, user=user).fwd == fwd


# -------------------------------------------------------------------- the dynamics


def test_initial_state() -> None:
    assert sp.State(cap=100, window=(), settle=0, over=0, latched=False) == sp.INITIAL


def test_settle_window_then_smoothing_then_lookup() -> None:
    ref = at_rho(200, 50)  # 3:1
    outs = sp.run([tx(200, ref)] * 10)
    # 3 settle ticks, then 5 valid samples fill the window; the 8th tick looks up.
    assert [o.rho for o in outs] == [None] * 7 + [50, 50, 50]
    assert [o.cap for o in outs] == [100] * 7 + [48] * 3
    assert outs[7].drive_watts == 48
    assert outs[7].hi_swr
    assert not outs[7].end_tx
    assert not outs[7].inhibit


def test_window_is_floor_average_of_last_five() -> None:
    rhos = [50, 50, 50, 50, 54, 60, 60, 60, 60, 60]
    ticks = [tx(200, 0)] * 3 + [tx(200, at_rho(200, r)) for r in rhos]
    outs = sp.run(ticks)
    assert [o.rho for o in outs[7:]] == [50, 52, 54, 56, 58, 60]
    assert [o.cap for o in outs[7:]] == [48, 44, 41, 38, 35, 33]


def test_one_syllable_does_not_move_the_cap() -> None:
    ticks = [tx(200, 0)] * 8 + [tx(200, at_rho(200, 90))] + [tx(200, 0)] * 10
    outs = sp.run(ticks)
    assert all(o.cap == 100 for o in outs)
    assert outs[8].rho == 18


def test_user_power_below_cap_means_no_indication() -> None:
    outs = sp.run([tx(200, at_rho(200, 50), user=40)] * 9)
    assert outs[-1].cap == 48
    assert outs[-1].drive_watts == 40
    assert not outs[-1].hi_swr


def test_user_power_exactly_cap_is_not_hi_swr() -> None:
    outs = sp.run([tx(200, at_rho(200, 50), user=48)] * 9)
    assert outs[-1].drive_watts == 48
    assert not outs[-1].hi_swr


def test_custom_curve_is_used() -> None:
    curve = bytes([7] * 101)
    state = sp.State(window=(0, 0, 0, 0), settle=3)
    new, out = sp.step(state, tx(200, 0), curve)
    assert out.cap == 7
    assert new.cap == 7


@pytest.mark.parametrize(
    "flags",
    [
        {"atu_tuning": True},
        {"atas_tuning": True},
        {"tx_enable": False},
    ],
)
def test_invalid_flags_hold(flags: dict[str, bool]) -> None:
    state = sp.State(cap=48, window=(50, 50, 50, 50, 50), settle=3, over=4)
    new, out = sp.step(state, tx(200, at_rho(200, 95), **flags))
    assert (new.cap, new.window, new.over, new.latched) == (48, state.window, 4, False)
    assert out.rho is None
    assert out.cap == 48


def test_low_fwd_holds() -> None:
    state = sp.State(cap=48, window=(50, 50, 50, 50, 50), settle=3, over=4)
    new, _ = sp.step(state, tx(9, 9))
    assert new == state
    new, _ = sp.step(state, tx(10, 9))
    assert new.window == (50, 50, 50, 50, 90)


def test_tx_enable_off_restarts_settle() -> None:
    state = sp.State(settle=3)
    new, _ = sp.step(state, tx(200, 0, tx_enable=False))
    assert new.settle == 0
    new, _ = sp.step(sp.State(settle=1), tx(200, 0, atu_tuning=True))
    assert new.settle == 2
    assert new.window == ()


def test_settle_needs_three_ticks() -> None:
    state = sp.INITIAL
    for expected in (1, 2, 3, 3):
        state, _ = sp.step(state, tx(200, 0))
        assert state.settle == expected
    assert state.window == (0,)


def test_release_only_at_end_of_tx() -> None:
    state = sp.State(cap=33, window=(60,) * 5, settle=3, over=0)
    state, out = sp.step(state, tx(200, 0))  # a good sample does not raise it
    assert out.cap == 33
    state, out = sp.step(state, rx())
    assert out.cap == 100
    assert out.drive_watts == 100
    assert state == sp.INITIAL


def test_trip_after_twenty_valid_samples() -> None:
    ref = at_rho(200, 80)
    outs = sp.run([tx(200, ref)] * 24)
    assert [o.end_tx for o in outs] == [False] * 22 + [True] * 2
    assert outs[22].inhibit
    assert outs[22].cap == 5


def test_trip_needs_consecutive_valid_samples() -> None:
    hi, lo = at_rho(200, 80), at_rho(200, 79)
    ticks = [tx(200, hi)] * 22 + [tx(200, lo)] + [tx(200, hi)] * 19
    assert not any(o.end_tx for o in sp.run(ticks))
    # Invalid samples hold the count instead of resetting it.
    ticks = [tx(200, hi)] * 22 + [tx(5, 5)] * 50 + [tx(200, hi)]
    assert sp.run(ticks)[-1].end_tx


def test_latch_holds_until_ptt_release() -> None:
    state = sp.State(cap=5, latched=True, settle=3, over=20)
    state, out = sp.step(state, rx(ptt=True))
    assert (out.inhibit, out.end_tx, out.cap) == (True, False, 100)
    state, out = sp.step(state, tx(200, 0))
    assert out.end_tx
    state, out = sp.step(state, rx(ptt=True))
    assert out.inhibit
    state, out = sp.step(state, rx(ptt=False))
    assert not out.inhibit
    assert state == sp.INITIAL


def test_run_starts_from_given_state() -> None:
    outs = sp.run([rx(ptt=True)], sp.State(latched=True))
    assert outs[0].inhibit
    assert sp.run([]) == []


# ----------------------------------------------------------------- property tests


def chain(ticks: list[sp.Tick]) -> list[tuple[sp.State, sp.State, sp.Output]]:
    state = sp.INITIAL
    result = []
    for tick in ticks:
        new, out = sp.step(state, tick)
        result.append((state, new, out))
        state = new
    return result


@given(sequences)
def test_model_matches_oracle(ticks: list[sp.Tick]) -> None:
    outs = sp.run(ticks)
    assert [(o.cap, o.end_tx, o.inhibit) for o in outs] == oracle(ticks)


@given(sequences)
def test_deterministic(ticks: list[sp.Tick]) -> None:
    assert sp.run(ticks) == sp.run(ticks)


@given(sequences)
def test_drive_within_5_to_100_and_user_power(ticks: list[sp.Tick]) -> None:
    for tick, out in zip(ticks, sp.run(ticks), strict=True):
        assert 5 <= out.cap <= 100
        assert out.drive_watts == min(tick.user_watts, out.cap)
        assert 5 <= out.drive_watts <= tick.user_watts
        assert out.hi_swr == (out.cap < tick.user_watts)


@given(sequences)
def test_never_raises_during_tx_and_releases_only_at_end(ticks: list[sp.Tick]) -> None:
    for (old, new, _), tick in zip(chain(ticks), ticks, strict=True):
        if tick.transmitting:
            assert new.cap <= old.cap
        else:
            assert new.cap == 100


@given(sequences)
def test_invalid_samples_hold(ticks: list[sp.Tick]) -> None:
    for (old, new, out), tick in zip(chain(ticks), ticks, strict=True):
        if tick.transmitting and not sp.sample_valid(old, tick):
            assert (new.cap, new.window, new.over, new.latched) == (
                old.cap,
                old.window,
                old.over,
                old.latched,
            )
            assert out.rho is None


@given(sequences)
def test_trip_latch_semantics(ticks: list[sp.Tick]) -> None:
    for (old, new, out), tick in zip(chain(ticks), ticks, strict=True):
        assert out.end_tx == (new.latched and tick.transmitting)
        assert out.inhibit == new.latched
        if new.latched and not old.latched:
            # Set only by a valid sample that completes the over-threshold run.
            assert tick.transmitting
            assert sp.sample_valid(old, tick)
            assert new.over >= 20
            assert sp.rho_percent(tick.fwd, tick.ref) is not None
        if old.latched and not new.latched:
            assert not tick.transmitting
            assert not tick.ptt_requested
        if old.latched and tick.transmitting:
            assert new.latched


@given(sequences)
def test_window_only_holds_valid_samples(ticks: list[sp.Tick]) -> None:
    for _, new, out in chain(ticks):
        assert len(new.window) <= 5
        assert all(0 <= r <= 99 for r in new.window)
        if out.rho is not None:
            assert out.rho == sum(new.window) // 5


# ------------------------------------------------------------ scenario envelopes


def keyed(envelope: list[tuple[int, int]], **flags: bool) -> list[sp.Tick]:
    """TX ticks from (fwd, ref) pairs, between a short RX lead-in and the key-up."""
    return [rx(ptt=True)] + [tx(f, r, **flags) for f, r in envelope] + [rx()]


def ssb_voice(rho: int, seconds: int) -> list[tuple[int, int]]:
    """Syllables of 150-250 ms at varying level with 60-200 ms pauses (FWD under 10)."""
    out: list[tuple[int, int]] = []
    k = 0
    while len(out) < seconds * 100:
        k += 1
        length, gap = 15 + (7 * k) % 11, 6 + (5 * k) % 15
        for i in range(length):
            fwd = 20 + (180 * math.sin(math.pi * (i + 1) / (length + 1))) * (0.5 + (k % 3) / 4)
            f = int(fwd)
            out.append((f, f * rho // 100 + (i % 2)))
        out.extend((k % 9, k % 3) for _ in range(gap))
    return out


def test_ssb_voice_into_1_to_1_no_cap_no_trip() -> None:
    outs = sp.run(keyed(ssb_voice(rho=3, seconds=10)))
    assert all(o.cap == 100 and o.drive_watts == 100 for o in outs)
    assert not any(o.end_tx or o.inhibit or o.hi_swr for o in outs)
    assert any(o.rho is not None for o in outs)


def test_ssb_voice_into_open_feeder_trips() -> None:
    outs = sp.run(keyed(ssb_voice(rho=99, seconds=3)))
    first = next(i for i, o in enumerate(outs) if o.end_tx)
    assert first < 100  # within the first second of speech
    assert outs[first].cap == 5
    assert not outs[-1].inhibit  # PTT released at the end


def cw(rho: int, seconds: int) -> list[tuple[int, int]]:
    """20 WPM keying (60 ms dits): carrier 200 counts, key-up gaps at FWD 0."""
    pattern = [1, 0, 1, 1, 1, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0]
    out: list[tuple[int, int]] = []
    while len(out) < seconds * 100:
        for element in pattern:
            out.extend(((200, 200 * rho // 100) if element else (0, 0)) for _ in range(6))
    return out


def test_cw_keying_into_3_to_1_caps_without_trip() -> None:
    outs = sp.run(keyed(cw(rho=50, seconds=5)))
    caps = [o.cap for o in outs[1:-1]]
    assert caps[-1] == 48
    assert caps == sorted(caps, reverse=True)
    assert not any(o.end_tx for o in outs)
    assert outs[-1].cap == 100


def test_cw_keying_into_1_to_1_is_untouched() -> None:
    outs = sp.run(keyed(cw(rho=2, seconds=3)))
    assert all(o.cap == 100 for o in outs)


@pytest.mark.parametrize(("rho", "cap"), [(5, 100), (33, 100), (50, 48), (60, 33), (75, 5)])
def test_fm_steady_carrier(rho: int, cap: int) -> None:
    outs = sp.run(keyed([(220, at_rho(220, rho))] * 300))
    assert outs[-2].cap == cap
    assert not any(o.end_tx for o in outs)


def test_am_carrier_envelope_ratio_stays_constant() -> None:
    envelope = []
    for i in range(400):
        fwd = int(150 + 50 * math.sin(2 * math.pi * i / 7.3))
        envelope.append((fwd, at_rho(fwd, 50)))
    outs = sp.run(
        [rx(ptt=True, user=40)] + [tx(f, r, user=40) for f, r in envelope] + [rx(user=40)]
    )
    assert {o.cap for o in outs[9:-1]} == {48}
    assert all(o.drive_watts == 40 and not o.hi_swr for o in outs)


def test_atu_tune_window_at_high_swr_does_not_trip() -> None:
    tune = [tx(100, at_rho(100, 95), atu_tuning=True, user=10)] * 300
    outs = sp.run([rx(ptt=True), *tune, rx()])
    assert all(o.cap == 100 and not o.end_tx and not o.inhibit for o in outs)
    tune = [tx(100, at_rho(100, 95), atas_tuning=True)] * 300
    assert not any(o.end_tx for o in sp.run(tune))


def test_open_feeder_carrier_trips_and_inhibits_until_release() -> None:
    open_feeder = [tx(150, 150)] * 40
    outs = sp.run([rx(ptt=True), *open_feeder, rx(ptt=True), rx(ptt=True), rx(), *open_feeder])
    first = next(i for i, o in enumerate(outs) if o.end_tx)
    assert first == 1 + 3 + 19  # settle, then the 20th valid sample
    assert outs[first].cap == 5
    assert outs[41].inhibit
    assert outs[42].inhibit
    assert not outs[42].end_tx
    assert not outs[43].inhibit
    assert outs[44].cap == 100
    assert next(i for i, o in enumerate(outs) if i > 43 and o.end_tx) == 44 + 3 + 19


def test_slowly_rising_swr_gives_monotone_cap() -> None:
    envelope = [(200, at_rho(200, i // 10)) for i in range(800)]  # 0 to 79 % over 8 s
    outs = sp.run(keyed(envelope))
    caps = [o.cap for o in outs[1:-1]]
    assert caps == sorted(caps, reverse=True)
    assert caps[-1] == sp.cap_watts(79)
    assert not any(o.end_tx for o in outs)
    for o in outs:
        if o.rho is not None:
            assert o.cap == sp.cap_watts(o.rho)
