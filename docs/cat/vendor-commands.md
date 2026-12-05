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

## Registry

| code | name | forms | status | patch set |
|---|---|---|---|---|
| `YI` | Build identification | read only | proposed (D7.2) | `patches/cat-build-id/` |
| `YN` | DNR engine | set, read | proposed (D7.3) | `patches/cat-dnr/` |
| `YL` | DNR level | set, read | proposed (D7.3) | `patches/cat-dnr/` |
| `YP` | DNR raw parameter (tuning) | set, read | reserved (deferred) | — |
| `YX` | Extended-TX state | read only | proposed (D7.5) | `patches/ext-tx/` |
| `YS` | SWR PROTECT state | read only | proposed (D7.7) | `patches/swr-protect/` |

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
