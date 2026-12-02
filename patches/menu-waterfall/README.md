# Waterfall menu items 155–157 (`patches/menu-waterfall/`, WS7)

The menu side of WS8's waterfall settings (issue #167). `patches/scope-frame/` already sends
three menu-block bytes to the TFT in frame 0x21 bytes 0x62–0x64. This set adds the menu items
that edit them, on the shared menu extension (`patches/menu-ext/`). With 0 in all three
bytes, which is the default, the waterfall is the stock one.

| Item | Screen line | Byte (RAM / EEPROM) | Values | CAT |
|---|---|---|---|---|
| 155 | `155 SCOPE  WF REF LEVEL` | 0xFFB469 / 0x27E → frame 0x62 | 0–255 (default 0): reference level in 8-bit detector counts, the bottom of the colour window | `EX155;` → `EX155nnn;`; set `EX155000;`…`EX155255;` |
| 156 | `156 SCOPE  WF RANGE` | 0xFFB46A / 0x27F → frame 0x63 | 0–255 (default 0): `k`, window span `4096 / (16 + k)` counts | `EX156;` → `EX156nnn;`; set `EX156000;`…`EX156255;` |
| 157 | `157 SCOPE  WF TRACE` | 0xFFB46B / 0x280 → frame 0x64 | `RAW` (default), `AVERAGE`, `PEAK HOLD` | `EX157;` → `EX1570;`…`EX1572;`; set 0–2 |

The meanings are WS8's (`analysis/tft/display_options.md` §15). The dial steps 155 and 156 by
1 and stops at 0 and 255; 157 stops at both ends. No value wraps.

## How it works [verified]

- **Storage.** The three bytes are the WS8 bytes of the menu block (`analysis/main/menu.md`
  §7.3; `patches/scope-frame/README.md`). The stock EEPROM save and load carry them, and
  their ROM default bytes are 0 (ROM 0x74FF–0x7501; the golden test reads them), so the
  menu reset and the full reset give stock behaviour.
- **Menu slots 1–3** (0x3F804–0x3F80F) point to the descriptors at 0x40200, 0x40246 and
  0x4028C. The cases follow the stock contracts in `menu.md` §7.2.
- **Items 155 and 156 use the stock numeric-item tails**, exactly as stock items such as 010
  and 046 do:
  - value text: `mov.l #byte,er1; jmp 0x19B08`, the stock routine that writes the byte as 1–3
    decimal digits into the caller's text buffer (er3);
  - `EX` read: `mov.l #byte,er5; jmp 0x1E3E8`, the stock three-digit answer
    (`EXnnnddd;`, length 9);
  - `EX` set: `mov.l #byte,er5; jsr 0x1CE4C`, the stock parser for three ASCII digits (carry
    clear if any is not a digit), then `cmp.w #0x100,r3` and the stock success (0x1C95C) or
    refusal (0x1C958) path. Stock item 010 at 0x1CE30 is the same sequence with its own
    limit. The descriptor's digit count is 3, so the CAT layer passes three digits.
- **Item 157** stores 0–2. Values 3–255 are never written; they read as `RAW`, as the TFT
  treats them (frame 0x64: "3–255 raw").
- **Code** at 0x40200–0x40467 in free flash (`analysis/main/code_placement.md` §1).

## Pin

`tests/golden/test_menu_waterfall.py` builds `menu-ext.toml` + `menu-waterfall.toml` and
pins the image (see the test). It runs every case of the three items for all 256 values of
each byte, the stock tails above included: the value text equals the decimal number, `EX`
read answers three digits, `EX` set takes 000–255 and refuses 256–999 and non-digits, and
each case leaves the other two bytes alone.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/scope-frame/scope-frame.toml patches/menu-waterfall/menu-waterfall.toml -o build-N
```

Bench: stage F4 in `docs/bench/scope-frame.md` (image **N**, with WS8's TFT image W).
