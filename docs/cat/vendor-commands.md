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
| `YN` | DNR engine | set, read | reserved (D7.3) | — |
| `YL` | DNR level | set, read | reserved (D7.3) | — |
| `YP` | DNR raw parameter (tuning) | set, read | reserved (D7.3) | — |
| `YX` | Extended-TX state | read only | proposed (D7.5) | `patches/ext-tx/` |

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

### YN: DNR engine (reserved, D7.3)

`YN P1;` sets and `YN;` reads. P1 is one digit:

- `0`: auto, the maintainer's default (Wiener for voice modes, LMS for CW and data);
- `1`: LMS (DNR v2 stage A);
- `2`: Wiener (DNR v2 stage B).

A value the installed build does not support answers `?;`.

### YL: DNR level (reserved, D7.3)

`YL P1P1;` sets and `YL;` reads, two digits. The range is provisional (01–15, the scale
of the stock `RL` command) and is fixed in D7.3, when the Wiener level scale is known.

### YP: DNR raw parameter (reserved, D7.3, tuning only)

- `YP P1P1P1 P2P2P2P2P2P2P2P2;` sets parameter P1 (three decimal digits) to P2, a
  32-bit value as eight upper-case hexadecimal digits in the byte order the DSP receives.
- `YP P1P1P1;` reads it.
- An unknown index answers `?;`.
- The values are RAM-only and return to the build's defaults at power-on.
- D7.3 publishes the parameter table here. No index reaches calibration, identity or
  transmit settings.

### YX: extended-TX state

| form | text |
|---|---|
| set | none (`YX` plus anything answers `?;`) |
| read | `YX;` |
| answer | `YX P1;`, where P1 is `0` (off, stock limits) or `1` (the opt-in menu item is on) |

- It reports the opt-in menu setting of `SAFETY.md`, nothing else. CAT cannot turn
  extended TX on or off.
