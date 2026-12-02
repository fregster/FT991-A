# Scope settings in frame 0x21 (`patches/scope-frame/`, WS8)

The MAIN side of WS8 D8.3 item 4. MAIN only.

| file | what |
|---|---|
| `scope-frame.toml` | fills frame 0x21 (and 'p') bytes 0x62–0x64 from RAM 0xFFB469–0xFFB46B: waterfall reference level, range `k` and trace mode |
| `bench-defaults.toml` | bench overlay: menu-reset defaults ref 32, k 16, peak-hold (2) for those bytes. Build it together with `scope-frame.toml`. |

Evidence: `analysis/tft/frame_settings_main.md` (MAIN) and `analysis/tft/display_options.md`
§15 (TFT, in the `tft-waterfall` set).

## What changes

- **Call.** 0x2F936 `inc.l #1,er2; inc.l #2,er2` (`0b 72 0b f2`) becomes `jsr @0x3E200:24`.
  It sits at the end of the scope-byte builder 0x2F8C2, which frames 0x21 and 'p' share. The
  `rts` at 0x2F93A stays.
- **Routine.** A new 32-byte routine at 0x3E200 (two new S-records) copies 0xFFB469,
  0xFFB46A and 0xFFB46B to `@er2+`. That advances er2 by 3, as the stock code did.
- **Values.** The three RAM bytes are the last unused bytes of the menu block (EEPROM
  0x27E–0x280). They are saved, loaded, reset (default `00 00 00`) and cloned with it.
- **Meaning.** 0 means stock behaviour:
  - byte 0x62 is `ref` in 8-bit detector counts;
  - byte 0x63 is `k`, a window of `4096 / (16 + k)` counts;
  - byte 0x64 is the trace mode: 0 raw, 1 averaged, 2 peak-hold.
- **Install order.**
  - A stock TFT ignores these bytes.
  - A patched TFT with a stock MAIN reads zeros.
  - So MAIN and TFT can be installed in either order.
- **Without the overlay** the set changes nothing visible until menu items 155–157 exist.
  Those follow WS7's shared menu-extension set.

## Allocation (recorded for WS7's registry in `analysis/main/menu.md`)

| what | WS8 | WS7 neighbour |
|---|---|---|
| code | 0x3E200–0x3E2FF | 0x3E000–0x3E1FF |
| RAM / EEPROM | 0xFFB469–0xFFB46B / 0x27E–0x280 | 0xFFB468 / 0x27D (extended-TX flag) |
| menu items | 155, 156, 157 (planned) | 154 (extended TX) |
| frame 0x21 | bytes 0x62–0x64 | byte 0x52 bit 0 (proposed in #53) |

## Pins

| files | output SHA-256 | size |
|---|---|---|
| `scope-frame.toml` | `eaa6fb05333452c2e867c9adb8fcb9409ec46e9c947b7a08a0b373cf0451886d` | 716 616 |
| `scope-frame.toml` + `bench-defaults.toml` | `94c62790f862d76c1ce7492b318c20a9d9f3ea55589bb89b0413fd85aab51083` | 716 616 |

`tests/golden/test_scope_frame.py` checks the following:

- the pins and the evidence links;
- that the build does not depend on the order of the patch sets;
- that only declared bytes change;
- that every stock record keeps its place, and the two new records follow them.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/scope-frame/scope-frame.toml -o build
```

Flash with the official updater as described in `docs/bench/scope-frame.md`. To roll back,
flash stock MAIN.
