"""Golden test for SWR PROTECT (``patches/swr-protect/``, WS7 D7.7, ADR 0013).

The set builds on stock MAIN V02.07 with ``menu-ext``, ``cat-ext`` and ``main-loop-ext``
into pinned images (``combined_pins.toml``, section ``swr-protect``). The H8SX
interpreter (``tests/h8sx_emu.py``) runs the real bytes:

- **OFF is stock**: with the setting bit (0xFFB445 bit 0) set, each hooked site (cap
  0x31542, HI-SWR 0x30B68, unkey 0x355C6, inhibit 0x35AE4) ends at the same PC with the
  same registers, flags and RAM as stock, whatever our RAM holds, and the stage only
  clears its own state;
- **differential test**: the stage is stepped tick by tick on SSB, CW, FM and AM
  envelopes, an ATU tune, an open feeder, a slowly rising SWR and random sequences, and
  after every tick its RAM equals the state of ``ft991a.swr_protect.step`` (cap, window,
  settle, trip count, latch, indicator) and the cap hook drives the model's
  ``drive_watts``;
- the hooks with the feature ON: cap = min, one-shot unkey that clears the CAT TX bit,
  inhibit until release, the HI-SWR bit;
- menu item 163 for every value of 0xFFB445 (a zero byte is ON); ``YS`` for every state;
- the cap table is ``ft991a.swr_protect.TABLE``, and only the declared bytes change.
"""

import itertools
import random
from collections.abc import Callable, Iterable
from pathlib import Path

import combined_pins
import pytest

from ft991a import evidence, known_files
from ft991a import swr_protect as sp
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import C, Cpu, Z

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = combined_pins.REPO_ROOT
PINS = combined_pins.section("swr-protect")
PATCHES = REPO_ROOT / "patches"
BASE_SETS = tuple(
    PATCHES / f"{n}.toml"
    for n in ("menu-ext/menu-ext", "cat-ext/cat-ext", "main-loop-ext/main-loop-ext")
)
SWR = PATCHES / "swr-protect" / "swr-protect.toml"
SMALL = (*BASE_SETS, SWR)

# stock addresses (patches/swr-protect/README.md)
SETTING = 0xFFB445
CAP_SITE, CAP_NEXT, TUNE = 0x31542, 0x31546, 0x31676
HI_SITE, HI_NEXT = 0x30B68, 0x30B70
UNKEY_SITE, UNKEY_NEXT, END_TX = 0x355C6, 0x355D2, 0x356CC
INH_SITE, INH_NEXT, FREQ_CHECK = 0x35AE4, 0x35AE8, 0x35BFC
NOTIFY_SAVE = 0x97E8  # called by 0x35D12/0x35D62; replaced by a return
MENU_SLOT, CAT_SLOT, STAGE_SLOT = 0x3F824, 0x407D0, 0x418C0
TX_STATE, RF_OUT, ATU, ATAS, FWD, REF, TICKS = (
    0xFF200B, 0xFFFBA4, 0xFF2021, 0xFF204E, 0xFF24CF, 0xFF2D80, 0xFF2007,
)  # fmt: skip
PTT_BITS = ((0xFF2012, 7), (0xFF2012, 6), (0xFF2012, 5), (0xFF2012, 4), (0xFF2012, 3),
            (0xFF2012, 1), (0xFF2013, 1), (0xFF2015, 1), (0xFF202E, 7))  # fmt: skip
CAT_TX, CONFLICT, METER, PERMIT = 0xFF202E, 0xFF2052, 0xFF200D, 0xFF2011
# our RAM
CAP, FLAGS, SETTLE, OVER, COUNT, IDX, WIN, EFF, LAST = (
    0xFFB700, 0xFFB701, 0xFFB702, 0xFFB703, 0xFFB704, 0xFFB705, 0xFFB706, 0xFFB70B, 0xFFB70C,
)  # fmt: skip
OURS = range(0xFFB700, 0xFFB710)
LATCH, UNKEY, HI, TRIPPED = 1, 2, 4, 8
# menu and CAT
INC, DEC, IS_DEFAULT, SET_DEFAULT = 0x16A06, 0x175F8, 0x1817E, 0x18C32
FORMAT, EX_SET, EX_READ = 0x19640, 0x1C968, 0x1E0A6
VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE = 0x19936, 0x1E37A, 0x1C95C, 0x1C958
ITEM = 162  # index of menu item 163
PARAMS, ANSWER, REJECT = 0xFF8FF6, 0x2040C, 0x203FA
CALLER, STACK = 0xABCDE0, 0xFFC000
REGS = [0x11223344, 0x55667788, 0x99AABBCC, 0x0D0E0F10, 0x4444, 0x5555, 0x6666]


def _build(raw: bytes, paths: Iterable[Path]) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    result = apply_patch_sets(raw, sets)
    assert apply_patch_sets(raw, sets) == result  # reproducible
    pin = PINS.get(tuple(paths))
    if pin is not None:
        assert known_files.sha256(result.image) == pin
    return MainFirmware.from_bytes(result.image).image()


@pytest.fixture(scope="module")
def raw(firmware_file: Loader) -> bytes:
    return firmware_file("AH067_V0207.SFL", "V02.07")


@pytest.fixture(scope="module")
def stock(raw: bytes) -> bytes:
    return MainFirmware.from_bytes(raw).image()


@pytest.fixture(scope="module")
def image(raw: bytes) -> bytes:
    return _build(raw, SMALL)


def _long(image: bytes, at: int) -> int:
    return int.from_bytes(image[at : at + 4], "big")


def _jsr_target(image: bytes, site: int) -> int:
    assert image[site] == 0x5E
    return int.from_bytes(image[site + 1 : site + 4], "big")


# ------------------------------------------------------------------------------ build


def test_every_pin_is_built(raw: bytes) -> None:
    for paths, sha in PINS.items():
        sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
        assert known_files.sha256(apply_patch_sets(raw, sets).image) == sha
    assert SMALL in PINS
    assert any(len(paths) > len(SMALL) for paths in PINS)  # with the main-final sets


def test_only_declared_bytes_change(raw: bytes, image: bytes) -> None:
    before = _build(raw, BASE_SETS)
    changed = {a for a in range(len(before)) if before[a] != image[a]}
    allowed = {
        *range(0x30B68, 0x30B70), *range(0x31542, 0x31546), *range(0x355C6, 0x355CE),
        *range(0x35AE4, 0x35AE8), *range(0x3F824, 0x3F828), *range(0x407D0, 0x407D8),
        *range(0x40900, 0x41000), *range(0x418C0, 0x418C4),
    }  # fmt: skip
    assert changed <= allowed
    assert image[CAT_SLOT : CAT_SLOT + 4] == b"YS\0\0"


def test_table_is_generated_by_the_model(image: bytes) -> None:
    start = image.find(sp.TABLE, 0x40900, 0x41000)
    assert start > 0
    assert image.count(sp.TABLE, 0x40900, 0x41000) == 1
    assert (sp.SETTLE_SAMPLES, sp.WINDOW_SAMPLES, sp.TRIP_SAMPLES) == (3, 5, 20)  # in the code
    assert (sp.TRIP_RHO_PERCENT, sp.FWD_MIN_COUNTS, sp.TABLE_SIZE) == (80, 10, 101)


def test_rom_default_is_on(image: bytes) -> None:
    assert image[0x743C + (SETTING - 0xFFB3A6)] == 0  # menu reset image: bit 0 = 0 = ON
    assert image[0x73A6 + 0x25A - 0x125] == 0  # full-reset image, EEPROM 0x25A


# ------------------------------------------------------------------------------ helpers


def _cpu(image: bytes, pc: int, ram: dict[int, int], er: list[int] | None = None) -> Cpu:
    cpu = Cpu(image, pc, ram=dict(ram), er=[*(er or REGS), STACK])
    cpu.push(CALLER)
    return cpu


def _run_to(
    cpu: Cpu, stops: set[int], stubs: dict[int, Callable[[Cpu], None]] | None = None
) -> Cpu:
    stubs = stubs or {}
    for _ in range(5000):
        if cpu.pc in stops:
            return cpu
        if cpu.pc in stubs:
            stubs[cpu.pc](cpu)
            cpu.pc = cpu.pop()
            continue
        cpu.step()
    raise AssertionError(hex(cpu.pc))


def _not_ours(cpu: Cpu) -> dict[int, int]:
    return {a: v for a, v in cpu.ram.items() if a not in OURS and a < STACK - 64}


def _bits(*pairs: tuple[int, int]) -> dict[int, int]:
    ram: dict[int, int] = {}
    for address, bit in pairs:
        ram[address] = ram.get(address, 0) | 1 << bit
    return ram


OUR_STATES = [
    {},
    {CAP: 5, FLAGS: 0x0F, EFF: 100},
    {CAP: 33, FLAGS: LATCH | UNKEY | HI},
    {CAP: 0xFF, FLAGS: 0xFF, SETTLE: 0xFF, OVER: 0xFF, COUNT: 0xFF, IDX: 0xFF},
]


# -------------------------------------------------------------------- the cap site


def _cap_site(image: bytes, ram: dict[int, int], r0l: int) -> Cpu:
    er = list(REGS)
    er[0] = (er[0] & ~0xFF) | r0l
    return _run_to(_cpu(image, CAP_SITE, ram, er), {CAP_NEXT})


CAP_INPUTS = [
    _bits(*b)
    for n in range(4)
    for b in itertools.combinations([(ATAS, 5), (ATU, 7), (0xFF2013, 1)], n)
]


def test_cap_site_off_is_stock(stock: bytes, image: bytes) -> None:
    for inputs, ours, r0l in itertools.product(CAP_INPUTS, OUR_STATES, (0, 5, 10, 50, 100, 255)):
        ram = inputs | ours | {SETTING: 0x81}
        want = _cap_site(stock, ram, r0l)
        got = _cap_site(image, ram, r0l)
        assert got.er == want.er
        assert got.ccr & C == want.ccr & C  # the next mov.b sets N and Z, keeps C
        assert _not_ours(got) == _not_ours(want)
        assert got.read8(EFF) == want.r8(8)


@pytest.mark.parametrize("cap", [0, 5, 6, 9, 19, 33, 48, 75, 99, 100])
def test_cap_site_on_drives_the_minimum(stock: bytes, image: bytes, cap: int) -> None:
    for inputs, setting, r0l in itertools.product(CAP_INPUTS, (0x00, 0xFE), range(256)):
        ram = inputs | {SETTING: setting, CAP: cap}
        want = _cap_site(stock, ram, r0l)
        got = _cap_site(image, ram, r0l)
        effective = want.r8(8)
        drive = effective if cap == 0 else min(effective, cap)
        assert got.r8(8) == drive
        assert got.read8(EFF) == effective
        assert got.er[0] & ~0xFF == want.er[0] & ~0xFF
        assert got.er[1:] == want.er[1:]
        assert _not_ours(got) == _not_ours(want)


# --------------------------------------------------------------- HI-SWR indicator


def _hi_site(image: bytes, ram: dict[int, int]) -> Cpu:
    return _run_to(_cpu(image, HI_SITE, ram), {HI_NEXT})


def test_hi_swr_site(stock: bytes, image: bytes) -> None:
    for meter, flags, setting in itertools.product(range(256), range(16), (0, 1, 0xFE, 0xFF)):
        ram = {METER: meter, FLAGS: flags, SETTING: setting}
        want = _hi_site(stock, ram)
        got = _hi_site(image, ram)
        on = not setting & 1
        expected = want.read8(METER) | (0x10 if on and flags & HI else 0)
        assert got.read8(METER) == expected
        assert got.er == want.er
        assert _not_ours(got) | {METER: 0} == _not_ours(want) | {METER: 0}


# ------------------------------------------------------------------- unkey site


def _unkey_site(image: bytes, ram: dict[int, int]) -> Cpu:
    return _run_to(
        _cpu(image, UNKEY_SITE, ram), {UNKEY_NEXT, END_TX}, {NOTIFY_SAVE: lambda _: None}
    )


UNKEY_INPUTS = [
    {CONFLICT: c, CAT_TX: t, 0xFF2012: p, 0xFF2013: q}
    for c, t, p, q in itertools.product((0, 1, 0xFE, 0xFF), (0, 0x80), (0, 0x05, 0xFA), (0, 0x80))
]


def test_unkey_site_off_is_stock(stock: bytes, image: bytes) -> None:
    for inputs, ours in itertools.product(UNKEY_INPUTS, OUR_STATES):
        ram = inputs | ours | {SETTING: 0x01}
        want = _unkey_site(stock, ram)
        got = _unkey_site(image, ram)
        assert got.pc == want.pc
        assert got.er == want.er
        assert got.ccr & Z == want.ccr & Z
        assert _not_ours(got) == _not_ours(want)
        assert {a: got.read8(a) for a in OURS} == {a: ours.get(a, 0) for a in OURS}


def test_unkey_site_on(stock: bytes, image: bytes) -> None:
    for inputs, flags in itertools.product(UNKEY_INPUTS, range(16)):
        ram = inputs | {SETTING: 0x80, FLAGS: flags}
        want = _unkey_site(stock, ram)
        got = _unkey_site(image, ram)
        if inputs[CONFLICT] & 1 or not flags & UNKEY:  # stock decides, request untouched
            assert (got.pc, got.er, got.ccr & Z) == (want.pc, want.er, want.ccr & Z)
            assert _not_ours(got) == _not_ours(want)
            assert got.read8(FLAGS) == flags
            continue
        assert got.pc == END_TX
        assert got.read8(FLAGS) == flags & ~UNKEY  # one shot
        assert not got.read8(CAT_TX) & 0x80  # CAT TX request cleared, as 0x35692 does
        # what 0x35D12 and 0x35D62 do (the stock conflict path's notifications)
        assert got.read8(0xFF2012) == inputs[0xFF2012] & ~0x05
        if inputs[0xFF2012] & 0x05:
            assert got.read8(0xFF2013) & 0x80


# ----------------------------------------------------------------- inhibit site


def _freq_check(*, permitted: bool) -> Callable[[Cpu], None]:
    def stub(cpu: Cpu) -> None:
        value = cpu.read8(PERMIT)
        cpu.write(PERMIT, value | 0x20 if permitted else value & ~0x20, 1)
        cpu.ccr = cpu.ccr | C if permitted else cpu.ccr & ~C

    return stub


def _inh_site(image: bytes, ram: dict[int, int], *, permitted: bool) -> Cpu:
    stubs = {FREQ_CHECK: _freq_check(permitted=permitted)}
    return _run_to(_cpu(image, INH_SITE, ram), {INH_NEXT}, stubs)


def test_inhibit_site(stock: bytes, image: bytes) -> None:
    cases = itertools.product((0, 0x20, 0xFF), range(16), (0, 1), (False, True))
    for permit, flags, setting, ok in cases:
        ram = {PERMIT: permit, FLAGS: flags, SETTING: setting}
        want = _inh_site(stock, ram, permitted=ok)
        got = _inh_site(image, ram, permitted=ok)
        assert got.er == want.er
        if ok and not setting & 1 and flags & LATCH:  # refused, as stock does out of band
            assert not got.c
            assert got.read8(PERMIT) == want.read8(PERMIT) & ~0x20
        else:
            assert got.c == want.c
            assert _not_ours(got) == _not_ours(want)


# -------------------------------------------------------------------- the stage


def _stage_address(image: bytes) -> int:
    return _long(image, STAGE_SLOT)


class Radio:
    """The stage running on persistent RAM, one model tick per call."""

    def __init__(self, image: bytes, ram: dict[int, int] | None = None) -> None:
        self.image = image
        self.stage = _stage_address(image)
        self.ram: dict[int, int] = dict(ram or {})

    def step(
        self, tick: sp.Tick, *, gate: bool = True, ptt_bit: tuple[int, int] = PTT_BITS[0]
    ) -> Cpu:
        ram = self.ram
        for address in {a for a, _ in PTT_BITS}:
            ram[address] = 0
        if tick.ptt_requested:
            ram[ptt_bit[0]] = 1 << ptt_bit[1]
        ram[TICKS] = 1 if gate else 0
        ram[TX_STATE] = 0x80 if tick.transmitting else 0
        ram[RF_OUT] = 0x04 if tick.tx_enable else 0
        ram[ATU] = 0x80 if tick.atu_tuning else 0
        ram[ATAS] = 0x20 if tick.atas_tuning else 0
        ram[FWD], ram[REF], ram[EFF] = tick.fwd, tick.ref, tick.user_watts
        cpu = _cpu(self.image, self.stage, ram, [0, 0, 0, 0, *REGS[4:]])
        _run_to(cpu, {CALLER})
        assert cpu.er[4:7] == REGS[4:7]  # the main-loop-ext stage contract
        self.ram = {a: v for a, v in cpu.ram.items() if a < STACK - 64}
        return cpu

    def read(self, address: int) -> int:
        return self.ram.get(address, 0)

    def state(self) -> tuple[int, tuple[int, ...], int, int, bool]:
        count = self.read(COUNT)
        ring = [self.read(WIN + i) for i in range(5)]
        window = tuple(sorted(ring if count >= sp.WINDOW_SAMPLES else ring[:count]))
        cap = self.read(CAP) or sp.MAX_WATTS
        return cap, window, self.read(SETTLE), self.read(OVER), bool(self.read(FLAGS) & LATCH)

    def drive(self, user: int) -> int:
        """What the cap hook drives for an effective power ``user``."""
        cpu = _cpu(self.image, CAP_SITE, self.ram, [user, *REGS[1:]])
        return _run_to(cpu, {CAP_NEXT}).r8(8)


def _model_view(state: sp.State) -> tuple[int, tuple[int, ...], int, int, bool]:
    return state.cap, tuple(sorted(state.window)), state.settle, min(state.over, 255), state.latched


def _differential(
    image: bytes, ticks: list[sp.Tick], rng: random.Random | None = None
) -> list[tuple[sp.State, sp.Output]]:
    radio = Radio(image)
    state = sp.INITIAL
    trace = []
    for n, tick in enumerate(ticks):
        was_latched = state.latched
        ptt_bit = rng.choice(PTT_BITS) if rng else PTT_BITS[0]
        radio.step(tick, ptt_bit=ptt_bit)
        state, out = sp.step(state, tick)
        assert radio.state() == _model_view(state), (n, tick)
        flags = radio.read(FLAGS)
        assert bool(flags & HI) == out.hi_swr, n
        rising = state.latched and not was_latched
        if rising:
            assert flags & (UNKEY | TRIPPED) == UNKEY | TRIPPED
            assert radio.read(LAST) == sp.rho_percent(tick.fwd, tick.ref)
        elif not tick.transmitting:
            assert not flags & UNKEY
        # the stock tune override (10 W while ATU or ATAS tunes) runs first in the hook
        effective = 10 if tick.atu_tuning or tick.atas_tuning else tick.user_watts
        assert radio.drive(tick.user_watts) == min(effective, out.cap), n
        if effective == tick.user_watts:
            assert radio.drive(tick.user_watts) == out.drive_watts, n
        trace.append((state, out))
    return trace


# --- envelopes (FWD counts, rho %) per 10 ms tick


def _ref_for(fwd: int, rho: int) -> int:
    """A REF reading whose stock rho is ``rho`` at ``fwd`` (as close as a byte allows)."""
    return min(255, -(-rho * fwd // 100))


def _tick(  # noqa: PLR0913 - one keyword per model input
    fwd: int = 0,
    ref: int = 0,
    *,
    tx: bool = False,
    en: bool = False,
    atu: bool = False,
    atas: bool = False,
    ptt: bool = True,
    user: int = 100,
) -> sp.Tick:
    return sp.Tick(
        fwd=fwd,
        ref=ref,
        transmitting=tx,
        tx_enable=en,
        atu_tuning=atu,
        atas_tuning=atas,
        ptt_requested=ptt,
        user_watts=user,
    )


def _keyed(envelope: list[tuple[int, int]], user: int = 100, **flags: bool) -> list[sp.Tick]:
    ticks = [_tick(user=user)]
    ticks += [_tick(tx=True, user=user)] * 3  # key-down, RF not yet on
    for fwd, rho in envelope:
        ticks.append(
            _tick(
                fwd,
                _ref_for(fwd, rho),
                tx=True,
                en=True,
                atu=flags.get("atu", False),
                atas=flags.get("atas", False),
                user=user,
            )
        )
    ticks += [_tick(ptt=False, user=user)] * 2  # key-up, released
    return ticks


def _ssb(rng: random.Random, rho: int, n: int) -> list[tuple[int, int]]:
    return [(rng.choice((0, 3, 8, 40, 120, 200)), rho + rng.randint(-3, 3)) for _ in range(n)]


def _cw(rho: int, n: int) -> list[tuple[int, int]]:
    return [(180 if (i // 6) % 2 else 0, rho) for i in range(n)]


SCENARIOS: dict[str, Callable[[random.Random], list[sp.Tick]]] = {
    "fm-matched": lambda _: _keyed([(200, 2)] * 60),
    "fm-3-to-1": lambda _: _keyed([(200, 50)] * 60),
    "fm-4-to-1-at-50w": lambda _: _keyed([(150, 60)] * 60, user=50),
    "am-carrier-2-to-1": lambda r: _keyed(
        [(90 + r.randint(-30, 30), 34) for _ in range(80)], user=40
    ),
    "ssb-voice-1-to-1": lambda r: _keyed(_ssb(r, 5, 300)),
    "ssb-voice-3-to-1": lambda r: _keyed(_ssb(r, 50, 300)),
    "cw-6-to-1": lambda _: _keyed(_cw(71, 200)),
    "open-feeder": lambda _: _keyed([(200, 99)] * 60),
    "atu-tune-then-open": lambda _: _keyed([(60, 95)] * 40, atu=True) + _keyed([(200, 95)] * 40),
    "atas-tune": lambda _: _keyed([(60, 95)] * 40, atas=True),
    "slowly-rising": lambda _: _keyed([(200, min(99, i // 4)) for i in range(400)]),
    "trip-then-held-ptt": lambda _: (
        _keyed([(200, 90)] * 30)[:-2]
        + [_tick()] * 5
        + [_tick(tx=True)] * 5
        + [_tick(ptt=False)] * 2
    ),
}


#: What each scenario must show (so the differential test is not vacuous): lowest cap, tripped.
EXPECTED = {
    "fm-matched": (100, False),
    "fm-3-to-1": (sp.TABLE[50], False),
    "fm-4-to-1-at-50w": (sp.TABLE[60], False),
    "am-carrier-2-to-1": (sp.TABLE[34], False),
    "ssb-voice-1-to-1": (100, False),
    "ssb-voice-3-to-1": (None, False),
    "cw-6-to-1": (sp.TABLE[71], False),
    "open-feeder": (5, True),
    "atu-tune-then-open": (5, True),
    "atas-tune": (100, False),
    "slowly-rising": (5, True),
    "trip-then-held-ptt": (sp.TABLE[90], True),
}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_stage_matches_the_model(image: bytes, name: str) -> None:
    trace = _differential(image, SCENARIOS[name](random.Random(name)))  # noqa: S311 - test data
    lowest, tripped = EXPECTED[name]
    if lowest is not None:
        assert min(state.cap for state, _ in trace) == lowest
    else:
        assert 5 < min(state.cap for state, _ in trace) < 100
    assert any(state.latched for state, _ in trace) == tripped


def _random_ticks(rng: random.Random, *, high: bool) -> list[sp.Tick]:
    """Bursts of TX (mostly valid samples, a few invalid ones) between short RX gaps."""
    ticks: list[sp.Tick] = []
    while len(ticks) < 400:
        user = rng.choice((5, 10, 20, 40, 50, 100, rng.randint(5, 100)))
        gap = rng.randint(1, 4)
        ticks += [
            _tick(0, rng.randint(0, 255), ptt=rng.random() < 0.5, user=user) for _ in range(gap)
        ]
        level = rng.randint(84, 99) if high else rng.randint(0, 99)
        for _ in range(rng.randint(5, 80)):
            fwd = rng.choice((0, 5, 9, 10, 11)) if rng.random() < 0.1 else rng.randint(10, 255)
            rho = max(0, min(99, level + rng.randint(-8, 8)))
            ticks.append(
                sp.Tick(
                    fwd=fwd, ref=_ref_for(fwd, rho) if rng.random() < 0.9 else rng.randint(0, 255),
                    transmitting=True, tx_enable=rng.random() < 0.95,
                    atu_tuning=rng.random() < 0.03, atas_tuning=rng.random() < 0.03,
                    ptt_requested=rng.random() < 0.9, user_watts=user,
                )
            )  # fmt: skip
    return ticks


@pytest.mark.parametrize("seed", range(12))
def test_stage_matches_the_model_on_random_sequences(image: bytes, seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - test data
    high = seed % 2 == 1  # half the runs hover near the trip threshold
    trace = _differential(image, _random_ticks(rng, high=high), rng)
    assert any(state.cap < sp.MAX_WATTS for state, _ in trace)
    if high:
        assert any(state.latched for state, _ in trace)


def test_key_up_releases_the_cap(image: bytes) -> None:
    radio = Radio(image)
    for tick in _keyed([(200, 50)] * 20)[:-2]:
        radio.step(tick)
    assert radio.read(CAP) == sp.TABLE[50]
    assert radio.drive(100) == sp.TABLE[50]
    assert radio.read(FLAGS) & HI
    radio.step(_tick(ptt=False))
    assert radio.read(CAP) == 0
    assert radio.drive(100) == 100
    assert not radio.read(FLAGS) & HI


def test_atu_tune_holds(image: bytes) -> None:
    radio = Radio(image)
    for tick in _keyed([(200, 99)] * 200, atu=True)[:-2]:
        radio.step(tick)
    assert (radio.read(CAP), radio.read(OVER), radio.read(COUNT), radio.read(FLAGS)) == (0, 0, 0, 0)


def test_trip_latch_holds_until_every_ptt_source_is_released(image: bytes) -> None:
    for source in PTT_BITS:
        radio = Radio(image)
        for tick in _keyed([(200, 90)] * 30)[:-2]:
            radio.step(tick, ptt_bit=source)
        assert radio.read(FLAGS) & (LATCH | TRIPPED) == LATCH | TRIPPED
        for _ in range(5):  # RX, the source still held: the latch stays
            radio.step(_tick(), ptt_bit=source)
            assert radio.read(FLAGS) & LATCH
        radio.step(_tick(ptt=False))
        assert radio.read(FLAGS) == TRIPPED


def test_stage_waits_for_the_ten_tick_flag(image: bytes) -> None:
    radio = Radio(image)
    before = dict(radio.ram)
    radio.step(_tick(200, 200, tx=True, en=True), gate=False)
    unchanged = [a for a in OURS if a != EFF]  # EFF is this test's own input
    assert {a: radio.read(a) for a in unchanged} == {a: before.get(a, 0) for a in unchanged}


def test_stage_off_only_clears_its_own_state(image: bytes) -> None:
    for flags in range(256):
        ram = {SETTING: 0x01, CAP: 7, FLAGS: flags, SETTLE: 3, OVER: 9, COUNT: 5, IDX: 2, LAST: 81}
        radio = Radio(image, ram)
        for gate, tx in itertools.product((False, True), (False, True)):
            cpu = radio.step(_tick(200, 200, tx=tx, en=tx), gate=gate)
            assert cpu.pc == CALLER
        ours = {a: radio.read(a) for a in OURS}
        assert ours == dict.fromkeys(OURS, 0) | {FLAGS: flags & TRIPPED, LAST: 81, EFF: 100}


def test_corrupt_ram_stays_in_bounds(image: bytes) -> None:
    rng = random.Random(7)  # noqa: S311 - test data
    for _ in range(200):
        ram = {a: rng.randint(0, 255) for a in OURS} | {SETTING: 0}
        radio = Radio(image, ram)
        radio.step(_tick(200, rng.randint(0, 255), tx=True, en=True))
        assert radio.read(IDX) < 5
        assert set(radio.ram) <= set(ram) | {
            TICKS,
            TX_STATE,
            RF_OUT,
            ATU,
            ATAS,
            FWD,
            REF,
            EFF,
            *(a for a, _ in PTT_BITS),
        }


# ----------------------------------------------------------------- menu item 163


def _menu(image: bytes, site: int, setting: int, param: int = 0) -> Cpu:
    er = [ITEM, 0, 0, 0, 0, 0, 0, STACK]
    cpu = Cpu(image, site, ram={SETTING: setting, 0xFF8FF9: param}, er=er)
    cpu.push(CALLER)
    cpu.run_until({CALLER, VALUE_COPY, EX_DIGIT, EX_OK, EX_REFUSE})
    return cpu


def test_menu_item(image: bytes) -> None:
    assert 0x40900 < _long(image, MENU_SLOT) < 0x41000
    cpu = Cpu(image, 0x2E300, er=[ITEM, ITEM * 0x28, 0, 0, 0, 0, 0, STACK])
    cpu.run_until({0x2E306})
    name = bytes(cpu.read8(cpu.er[1] + i) for i in range(40))
    assert name == b"163 TX GNRL     SWR PROTECT".ljust(40)
    for setting in range(256):
        on = not setting & 1
        assert _menu(image, INC, setting).read8(SETTING) == setting & ~1  # + gives ON
        assert _menu(image, DEC, setting).read8(SETTING) == setting | 1  # - gives OFF
        assert _menu(image, SET_DEFAULT, setting).read8(SETTING) == setting & ~1
        assert _menu(image, IS_DEFAULT, setting).c == on
        text = _menu(image, FORMAT, setting)
        assert text.pc == VALUE_COPY
        shown = bytes(text.read8(text.er[1] + i) for i in range(16))
        assert shown == (b"ON" if on else b"OFF").ljust(16)
        read = _menu(image, EX_READ, setting)
        assert (read.pc, read.r8(8)) == (EX_DIGIT, int(on))
        for digit in range(0x30, 0x3A):  # CAT can never change it
            cpu = _menu(image, EX_SET, setting, digit)
            assert (cpu.pc, cpu.read8(SETTING)) == (EX_REFUSE, setting)


def test_zero_eeprom_byte_is_on(image: bytes) -> None:
    assert _menu(image, IS_DEFAULT, 0).c
    assert _menu(image, EX_READ, 0).r8(8) == 1
    radio = Radio(image, {SETTING: 0})
    for tick in _keyed([(200, 50)] * 20)[:-2]:
        radio.step(tick)
    assert radio.read(CAP) == sp.TABLE[50]


# ------------------------------------------------------- the curve routine (ADR 0015)

CURVE = 0x40900  # fixed entry point: the first instruction of the code row


def test_curve_routine_is_the_cap_for_every_input(image: bytes) -> None:
    """swr_curve: r0l = rho %, r0h = watts in; r0h = curve, r0l = min(watts, curve) out."""
    for setting in (0x00, 0x01):  # the menu bit never matters
        for rho in range(256):
            curve = sp.cap_watts(min(rho, 100))
            for watts in (0, 1, 4, 5, 6, 33, 48, 99, 100, 101, 255, rho):
                ram = {SETTING: setting} | dict.fromkeys(OURS, 0xA5)
                cpu = _cpu(image, CURVE, ram, [rho | watts << 8, *REGS[1:]])
                cpu = _run_to(cpu, {CALLER})
                assert cpu.er[0] == (curve << 8) | min(watts, curve), (rho, watts)
                assert cpu.er[1:] == [*REGS[1:], STACK]
                stack = {a: v for a, v in cpu.ram.items() if STACK - 16 <= a < STACK}
                assert cpu.ram == ram | stack


# --------------------------------------------------------------------------- YS


def _ys(image: bytes, ram: dict[int, int], length: int = 0) -> Cpu:
    handler = _long(image, CAT_SLOT + 4)
    er = [0, 0, 0, length, *REGS[4:]]
    return _run_to(_cpu(image, handler, ram, er), {ANSWER, REJECT})


def test_ys_answers(image: bytes) -> None:
    caps, lasts = (0, 5, 33, 99, 100, 255), (0, 7, 80, 99, 255)
    for setting, cap, flags, last in itertools.product((0, 1), caps, range(16), lasts):
        cpu = _ys(image, {SETTING: setting, CAP: cap, FLAGS: flags, LAST: last})
        assert (cpu.pc, cpu.r8(8)) == (ANSWER, 10)
        text = bytes(cpu.read8(PARAMS + i) for i in range(8)).decode()
        state = "1" if flags & LATCH else "2" if flags & TRIPPED else "0"
        watts = cap or 100
        assert text == f"{'0' if setting else '1'}{watts:03d}{state}{min(last, 99):02d};"
    for length in range(1, 8):
        assert _ys(image, {}, length).pc == REJECT


@pytest.mark.parametrize("state", ["0", "1", "2"])
def test_ys_after_a_trip(image: bytes, state: str) -> None:
    radio = Radio(image)
    ticks = _keyed([(200, 90)] * 30)
    if state == "0":
        ticks = _keyed([(200, 5)] * 30)
    elif state == "1":
        ticks = [*ticks[:-2], _tick()]
    for tick in ticks:
        radio.step(tick)
    cpu = _ys(image, radio.ram)
    text = bytes(cpu.read8(PARAMS + i) for i in range(8)).decode()
    assert text[4] == state
    assert text[5:7] == ("00" if state == "0" else f"{sp.rho_percent(200, _ref_for(200, 90)):02d}")
