# Vendor CAT commands (registry)

This file is the registry of the project's own CAT commands. The rules are in
[ADR 0006](../adr/0006-vendor-cat-namespace.md): Y\* codes first, W\* as overflow,
Yaesu-style fixed-width grammar, `?;` for every error, no reply to a successful set, and
no auto-information output. WS7 owns this file. To get a code, open an issue
`[WS<N>→WS7] …`.

`tests/test_vendor_commands.py` reads the **Registry** table below. It checks that every
code is two upper-case letters with a Y or W prefix and is listed once, and that no code
collides with the FT-991A firmware table or with the codes of newer Yaesu radios (ADR 0006,
Context).

The **transmits** column follows [ADR 0012](../adr/0012-vendor-commands-that-transmit.md):
only a code marked `yes` may reach a keying path, and it must meet all twelve controls of
that ADR, each mapped in its definition below. `tests/test_vendor_transmits.py` checks
what can be checked from the registry and the patch sets today (see its docstring).

## Registry

| code | name | forms | status | transmits | patch set |
|---|---|---|---|---|---|
| `YI` | Build identification | read only | proposed (D7.2) | no | `patches/cat-build-id/` |
| `YN` | DNR engine | set, read | proposed (D7.3) | no | `patches/cat-dnr/` |
| `YL` | DNR level | set, read | proposed (D7.3) | no | `patches/cat-dnr/` |
| `YP` | DNR raw parameter (tuning) | set, read | reserved (deferred) | no | — |
| `YX` | Extended-TX state | read only | proposed (D7.5) | no | `patches/ext-tx/` |
| `YS` | SWR PROTECT state | read only | proposed (D7.7) | no | `patches/swr-protect/` |
| `YW` | SWR sweep | set (start, stop), read (prepare, status, page) | reserved (D7.8 design; D7.9 implements) | yes | `patches/swr-sweep/` (D7.9) |

Transmits values:

- **no:** the command never keys the transmitter (ADR 0006 as amended by ADR 0012);
- **yes:** the command may key the transmitter, under every control of ADR 0012. The
  definition below maps each control to the grammar and to the firmware behaviour that
  enforces it.

Status values:

- **reserved:** the code is allocated, but its fields may still change;
- **proposed:** the fields are fixed and a patch set implements them, but no bench run has
  passed yet;
- **released:** a release ships it, so the fields never change again;
- **retired:** no longer implemented. A retired code is never reused.

## Command definitions

`P1`, `P2`, … are fixed-width fields. The number of repeats is the number of characters,
as in the CAT manual: `P1P1` is two characters.

### YI: build identification

| form | text |
|---|---|
| set | none (`YI` plus anything answers `?;`) |
| read | `YI;` |
| answer | `YI P1P1 P2P2P2P2P2P2P2P2;` (without spaces, 13 characters in all) |

- **P1:** the revision of the vendor command set, two decimal digits. `01` means ADR 0006
  as first accepted.
- **P2:** the build identifier, eight characters from `0-9`, `A-Z` and `-`. It names the
  revision of the patch set that installed `YI`. The values are listed below.
- A stock radio answers `YI;` with `?;`. Clients can use this to detect a project build.

| P2 | patch set | meaning |
|---|---|---|
| `CATID001` | `cat-build-id` revision 1 | D7.2 spike: `YI` only |

### YN: DNR engine

| form | text |
|---|---|
| set | `YN P1;` (no reply) |
| read | `YN;` |
| answer | `YN P1;` (4 characters) |

P1 is one digit:

| P1 | engine | menu 162 DNR ALGORITHM |
|---|---|---|
| `0` | auto, the maintainer's default: Wiener on voice, NLMS on CW/data (with a DSP without NLMS: LMS on CW and data) | `AUTO` |
| `1` | LMS (DNR v2 stage A) | `LMS` |
| `2` | Wiener (DNR v2 stage B) | `WIENER` |
| `3` | NLMS (WS11), in every mode, voice included (#192); a DSP without NLMS treats it as AUTO | `NLMS` |

- YN reads and writes **the same setting as menu 162** (`EX162`). The numbering differs
  from the menu's (the menu stores 0 AUTO, 1 WIENER, 2 LMS, 3 NLMS); the handler maps between them.
  So `YN1;` and `EX1622;` do the same thing, and `YN;` and `EX162;` read the same setting.
- **Persistence:** saved. A set goes through the stock `EX` set path: the menu block is
  written to EEPROM (on every set, as for `EX`, so do not set it in a fast loop) and the
  DSP gets the new value at once, exactly as from the menu.
- A build without menu 162 answers `?;` to every `YN` form.
- Any other parameter, or any other length, answers `?;`.

### YL: DNR level

| form | text |
|---|---|
| set | `YL P1P1;` (no reply) |
| read | `YL;` |
| answer | `YL P1P1;` (5 characters) |

- P1P1 is the stock DNR level, `01`–`15`: the level of the stock `RL0` command and of the
  DNR knob (DSP ID 0x45), used by every engine (`patches/dnr-v2b/README.md`).
- YL is an **alias of `RL0`**: a set is checked and applied exactly as `RL0P1P1;`, and a
  read answers the level `RL0;` reads. `RL` itself is unchanged and answers as before.
- `00` is not "off": it answers `?;`, as `RL000;` does. DNR on and off stays with the
  stock `NR` command.
- **Persistence:** as `RL` (the level is part of the VFO record).
- Any other length, a non-digit or a value outside 01–15 answers `?;`.

### YP: DNR raw parameter (reserved, deferred; tuning only)

Deferred by the maintainer (#195): D7.3 does not build it, and the code stays reserved.

- `YP P1P1P1 P2P2P2P2P2P2P2P2;` sets parameter P1 (three decimal digits) to P2, a
  32-bit value as eight upper-case hexadecimal digits in the byte order the DSP receives.
- `YP P1P1P1;` reads it.
- An unknown index answers `?;`.
- The values are RAM-only and return to the build's defaults at power-on.
- If it is built, its parameter table is published here. No index reaches calibration, identity or
  transmit settings.

### YX: extended-TX state

| form | text |
|---|---|
| set | none (`YX` plus anything answers `?;`) |
| read | `YX;` |
| answer | `YX P1;`, where P1 is `0` (off, stock limits) or `1` (the opt-in menu item is on) |

- It reports the opt-in menu setting of `SAFETY.md`, nothing else. CAT cannot turn
  extended TX on or off.

### YS: SWR PROTECT state

| form | text |
|---|---|
| set | none (`YS` plus anything answers `?;`) |
| read | `YS;` |
| answer | `YS P1 P2P2P2 P3 P4P4;` (without spaces, 10 characters in all) |

- **P1:** the menu 163 SWR PROTECT setting: `1` ON, `0` OFF.
- **P2:** the power cap in force now, in watts, three decimal digits. `100` means no cap
  (receive, OFF, or no reading has capped this transmission).
- **P3:** `1` the trip latch is set (RF inhibited until every PTT source is released);
  `2` no latch now, but a trip happened since power-on; `0` no trip since power-on.
- **P4:** the last reflection coefficient ρ the protection computed, in per cent, two
  decimal digits, clamped to `99`. It is `00` until the first valid reading.
- It reports state only. CAT cannot turn SWR PROTECT off or clear a trip: `EX163` sets are
  refused (`patches/swr-protect/README.md`), and only the front-panel menu changes it.
- A build without SWR PROTECT answers `?;`.

### YW: SWR sweep (reserved; transmits)

The full design is [`yw-sweep.md`](yw-sweep.md); the grammar, codes and conformance cases
are in `src/ft991a/cat/yw.py`, and the host model is `src/ft991a/cat/yw_sim.py`. `YW`
keys the transmitter: it runs an SWR sweep inside MAIN, at low power, on frequencies the
host names and the radio checks. It is **reserved** until D7.9 implements it. The PC
client's normal read and set refuse every `YW` frame; only the bench conformance entry point
(`src/ft991a/cat/yw_bench.py`) may send them, under the dummy-load procedure
`docs/bench/swr-sweep.md` (ADR 0015 (PR #268) §4).

| form | send | answer |
|---|---|---|
| prepare | `YW1;` | `YW1 P1×4;` (8 characters): a one-time token `0001`–`9999` |
| start | `YW2 P1×4 P2×9 P3×7 P4×3 P5;` (28 characters) | none on success |
| status (poll, dead man) | `YW;` | `YW P1 P2×2 P3×3 P4×3;` (12 characters) |
| page | `YW3 P1×3;` | `YW3 P1×3 P2×9 P3×3 P4×3 P5;` (23 characters) |
| stop | `YW0;` | none, in every state |

Any error answers `?;`. After a refused prepare or start, `YW;` gives the reason.

- **Start:** P1 the token, P2 the start frequency in Hz (as `FA`), P3 the span in Hz
  (from points − 1 up to 1 000 000), P4 the points (002–101), P5 the carrier mode as the
  `MD` code: `4` FM or `5` AM. Point i is at P2 + i × P3 ÷ (P4 − 1), rounded down.
- **Status:** P1 the state (0 idle, 1 prepared, 2 sweeping, 3 unkeying, 4 done,
  5 stopped), P2 the reason (below), P3 the points measured, P4 the points in the sweep.
- **Page:** P1 the point index, P2 its frequency in Hz, P3 the raw RM6-equivalent
  (000–255) **only when P5 is 0**, otherwise `999`; P4 the raw PO (000–255), `999` if
  none; P5 the flag: 0 valid, 1 low PO, 2 over range, 3 no reading (point timed out),
  4 not reached. An index beyond the sweep, or before any sweep since power-on, answers
  `?;`.

Reason codes (P2 of the status answer):

| code | meaning | code | meaning |
|---|---|---|---|
| 00 | none | 34 | split on |
| 01 | finished | 35 | RIT or XIT on |
| 10 | malformed start | 36 | not used (was "SWR PROTECT off"; dropped by ADR 0015 before release, never reused) |
| 11 | no prepare (none, cancelled, or token already used) | 40 | stopped by `YW0;` or `TX0;` |
| 12 | token does not match | 41 | stopped by another set (including `TX1;`, a second prepare or start) |
| 13 | token older than 2 s | 42 | stopped by a frame the radio rejected |
| 20 | span out of range | 44 | dead man: no `YW;` for more than 500 ms |
| 21 | points out of range | 45 | 60 s session limit |
| 22 | mode not AM or FM | 46 | stock TOT |
| 23 | range not inside one range of the stock region table | 50 | PTT, key or front-panel action |
| 24 | range crosses an LPF slot | 51 | menu, band or mode change |
| 30 | transmitting | 52 | another TX source |
| 31 | not in VFO mode | 53 | PLL unlock |
| 32 | scanning | 54 | TX-enable output dropped |
| 33 | tuner on or tuning | 55 | invalid readings on 2 consecutive points |
| | | 56 | SWR PROTECT trip |
| | | 57 | stock band-edge check refused a step |

- **After a sweep:** a complete sweep with at least one valid point leaves the VFO on the
  valid point with the lowest SWR (a tie goes to the point nearest the original frequency,
  then to the lower one); a stopped sweep, or one with no valid point, restores the
  original frequency. Mode, power, split and meter selection are always restored, once
  receive is confirmed (ADR 0015 §1).
- **RAM:** 512 B in the project area from 0xFFB500 (ADR 0015 §3; `f0_facts.md` F0.5).
- **Persistence:** none. Everything is RAM-only; a reset or power cycle leaves the radio
  in receive with no sweep, no token and no results (ADR 0012 control 8).
- **Auto-information:** none, as for every vendor command.

#### ADR 0012 controls

| # | control | in the grammar | D7.9 enforces |
|---|---|---|---|
| 1 | deliberate start | `YW1;` gives a token; `YW2` must echo it within 2 s, on the same port, with no frame between (reasons 11–13) | token in RAM, cleared by any other dispatched frame on either port and by its use |
| 2 | low, fixed power (amended by ADR 0015 §2) | no power field | min(10 W, stored power, SWR PROTECT curve) at the stock power path 0x31542, whether or not the SWR PROTECT menu item is on (D7.7 exposes the curve as a routine); stored setting untouched |
| 3 | carrier mode | P5 of start: AM or FM only (22) | sets the mode before keying, restores it after |
| 4 | stock limits | whole range checked before keying, refused never clipped (23, 24) | checks the stock **region** table even with extended TX on; the stock band-edge check still runs each step (57) |
| 5 | bounded | span ≤ 1 MHz, points ≤ 101 (20, 21) | 60 s session (45), 500 ms per point (flag 3), TOT ceiling 60 s (46) |
| 6 | dead man | `YW;` on the session port every ≤ 500 ms | unkeys when the poll stops (44) |
| 7 | stop on anything | `YW0;`, `TX0;` (40); any other set (41); noise (42) | the stops 40–57; `TX1;`/`MX1;` answer `?;` until receive is confirmed |
| 8 | never resumes | a new prepare/start pair only | RAM-only state; zeroed at start-up |
| 9 | restore after receive (amended by ADR 0015 §1) | state 3 until the TX flag clears | mode, meter restored only then, never on a timeout; FA parked on the minimum after a complete sweep with a valid point, otherwise restored |
| 10 | honest data | flag in every page; SWR field `999` unless valid | PO threshold, over-range by value 255 or the high-SWR bit |
| 11 | preconditions | prepare and start refused (30–35) | VFO, receive, no scan, tuner off, no split, RIT/XIT off |
| 12 | visible | state 2 while keyed | the stock TX display; meter forced to SWR (`MS3`) |
