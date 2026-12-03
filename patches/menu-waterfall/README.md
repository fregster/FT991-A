# Waterfall menu items 155–157 (`patches/menu-waterfall/`, WS7)

The menu side of WS8's waterfall settings (issue #167). `patches/scope-frame/` already sends
three menu-block bytes to the TFT in frame 0x21 bytes 0x62–0x64. This set adds the menu items
that edit them, on the shared menu extension (`patches/menu-ext/`). With 0 in all three
bytes, which is the default, the waterfall is the stock one.

| Item | Screen line | Byte (RAM / EEPROM) | Values (step → stored byte) | CAT |
|---|---|---|---|---|
| 155 | `155 SCOPE  WF REF LEVEL` | 0xFFB469 / 0x27E → frame 0x62 | `0`–`9` (default `0`) → 16 × step: `ref`, the waterfall's black level | `EX155;` → `EX1550;`…`EX1559;`; set 0–9 |
| 156 | `156 SCOPE  WF RANGE` | 0xFFB46A / 0x27F → frame 0x63 | `FULL` (default), `1/2` … `1/10` → 16 × step: `k`, window `256 / (step + 1)` counts | `EX156;` → `EX1560;`…`EX1569;`; set 0–9 |
| 157 | `157 SCOPE  WF TRACE` | 0xFFB46B / 0x280 → frame 0x64 | `RAW` (default), `AVERAGE`, `PEAK HOLD` → 0, 1, 2 | `EX157;` → `EX1570;`…`EX1572;`; set 0–2 |

The values are WS8's spec on issue #167, and the TFT meanings are in
`analysis/tft/display_options.md` §15. The dial stops at both ends of each item, with no
wrap. `0` / `FULL` / `RAW` is the stock look. The bench overlay's bytes (ref 32, k 16,
peak-hold) are 155 = `2`, 156 = `1/2`, 157 = `PEAK HOLD`.

## How it works [verified]

- **Storage.** The three bytes are the WS8 bytes of the menu block (`analysis/main/menu.md`
  §7.3; `patches/scope-frame/README.md`). The stock EEPROM save and load carry them. Their
  ROM default bytes are 0 (ROM 0x74FF–0x7501; the golden test reads them), so the menu reset
  and the full reset give the stock look.
- **Menu slots 1–3** (0x3F804–0x3F80F) point to the descriptors at 0x40200, 0x40246 and
  0x4028C. The cases follow the stock contracts in `menu.md` §7.2: the value text goes
  through 0x19936, and `EX` uses one digit (stock tail 0x1E37A, success 0x1C95C, refusal
  0x1C958).
- **Steps.** Items 155 and 156 write only canonical bytes (16 × step). They read any byte as
  step `min(byte >> 4, 9)`, so a byte that some other firmware wrote shows as the nearest
  step. Item 157 writes 0–2 and reads 3–255 as `RAW`, as the TFT does.
- **Code** is at 0x40200–0x405E7, in free flash (`analysis/main/code_placement.md` §1).

## Pin

`tests/golden/test_menu_waterfall.py` builds `menu-ext.toml` + `menu-waterfall.toml` and
pins the image (see the test). It runs every case of the three items for all 256 values of
each byte. It checks the steps, the texts, the dial ends, `EX` read and set for every
digit, and that each case leaves the other two bytes alone.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/scope-frame/scope-frame.toml patches/menu-waterfall/menu-waterfall.toml -o build-N
```

Bench: stage F4 in `docs/bench/scope-frame.md` (image **N**, with WS8's TFT image W).
