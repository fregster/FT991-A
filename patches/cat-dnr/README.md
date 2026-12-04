# Vendor CAT commands YN and YL (`patches/cat-dnr/`, WS7 D7.3)

The DNR v2 CAT controls of ADR 0006 (`docs/cat/vendor-commands.md`, plan in issue #195):

| Command | Forms | Meaning | Same setting as |
|---|---|---|---|
| `YN` | `YN;` → `YN P1;`; set `YN P1;` | DNR engine: 0 AUTO, 1 LMS, 2 Wiener | menu 162 DNR ALGORITHM (`EX162`) |
| `YL` | `YL;` → `YL P1P1;`; set `YL P1P1;` | DNR level 01–15 | the stock `RL0` (DNR level, DSP ID 0x45) |

A set gives no reply; any error answers `?;`. Neither command emits anything on its own.

**Build together with** `patches/cat-ext/cat-ext.toml` (the vendor table; this set fills its
slots 0 and 1) and, for YN, `patches/menu-ext/menu-ext.toml` and
`patches/menu-dsp/menu-dsp.toml` (menu 162). Without cat-ext both codes answer `?;` as on
stock. Without menu 162, `YN` answers `?;` in every form; `YL` works.

## How it works [verified]

Evidence: `analysis/main/cat_dispatch.md` §6.1 (the vendor table) and §6.2 (the RL and EX
entry points). Both handlers keep the stock handler contract (§3).

### YN: a front end of `EX162`

- **Installed?** The handler reads the first byte of `menu-ext` slot 8 (0x3F820, item 162).
  Erased (bit 7 set) means menu 162 is not in the image: `?;`.
- **Read** (`YN;`): bits 3–4 of 0xFFB46D (the menu-162 value) mapped to the YN numbering,
  answered as `YN P1;`:

  | menu 162 value (stored) | menu text | `YN` |
  |---|---|---|
  | 0 | AUTO | 0 |
  | 1 | WIENER | 2 |
  | 2 | LMS | 1 |
  | 3 (never written) | reads as AUTO | 0 |

- **Set** (`YN0;`–`YN2;`): the handler rewrites the work buffer to `EX162` plus the mapped
  menu value (`EX1620`, `EX1622`, `EX1621`), sets r3l = 4 and jumps to the stock EX handler
  0x21854. From there everything is the stock EX set path: menu-dsp's case stores the
  value, 0x8420 writes the menu block to EEPROM (so the value survives a power cycle), and
  bit 7 of 0xFF200C runs the apply routine, which sends DSP ID 0x7B when the value changed
  (`patches/menu-dsp/README.md`). It is exactly what `EX162` does, including the EEPROM
  write on every set: do not set YN in a fast loop.
- `YN3;` (NLMS) answers `?;` in this revision. NLMS is menu 162 value 3, which WS2's DSP
  side (#192) defines; it comes as a separate small step that adds value 3 to menu 162 and
  to YN together.
- Any other parameter or length: `?;`.

### YL: an alias of `RL0`

- **Set** (`YL P1P1;`): the handler rewrites the buffer to `RL0P1P1`, sets r3l = 3 and
  jumps to the stock RL handler 0x23A42, which checks the digits and the range 1–15, stores
  the level in the current VFO record and applies it exactly as for `RL`. `YL00;` and
  `YL16;` answer `?;`, as `RL000;` and `RL016;` do.
- **Read** (`YL;`): the same as RL's read — `jsr 0x9746` (load the current VFO record),
  then the low nibble of 0xFF2070 — answered as two digits, `YL P1P1;`.
- `RL` is untouched, so it answers exactly as before. DNR on/off stays with the stock `NR`
  command; `YL` never switches DNR on or off.
- Any other length: `?;`.

### Auto-information [unverified]

Neither handler emits anything itself. A YL or YN set changes the same state as `RL` or
`EX162`; whether stock AI reports such a change (as it may for a knob turn) depends on the
AI emitter, which is not traced (`cat_dispatch.md` §7). Either way the traffic is stock
traffic.

## Code and slots

| Range | Content |
|---|---|
| 0x407C0–0x407C7 | cat-ext slot 0: `YN`, handler 0x40800 |
| 0x407C8–0x407CF | cat-ext slot 1: `YL`, handler 0x40890 |
| 0x40800–0x40883 | YN handler and its two mapping tables |
| 0x40890–0x408F3 | YL handler |

The region 0x40800–0x408FF is registered in `analysis/main/menu.md` §7.3.

## Pin and tests

`tests/golden/test_cat_dnr.py` builds the set with cat-ext (and with menu-ext and menu-dsp)
into images pinned in `tests/golden/combined_pins.toml` (section `cat-dnr`). It runs both real
dispatchers in the H8SX interpreter, on both ports:

- `YN;` for all 256 values of 0xFFB46D;
- every `YN` parameter byte, against the `EX162` set of the mapped value (same RAM, EEPROM
  saves and return), and every wrong length;
- `YN` without menu 162: `?;` in every form;
- `YL;` against `RL0;` for every level and both VFO records;
- every two-character `YL` set over digits and non-digits, against the stock image's `RL0`
  set (same RAM, answer and return);
- `RL` and `EX` unchanged against stock.

The release image `main-final` carries this set (`release/products.toml`).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/menu-dsp/menu-dsp.toml patches/cat-ext/cat-ext.toml patches/cat-dnr/cat-dnr.toml \
    -o build-cat-dnr
```

Bench: `docs/bench/cat-dnr.md`, run inside the round-C MAIN checklist (`round-c-main`).
