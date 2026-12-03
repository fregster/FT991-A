# Display menu items 158 and 159 (`patches/menu-display/`, WS7)

MAIN side of WS8's scope layouts and display style (issue #81). It adds two menu items on
the shared menu extension (`patches/menu-ext/`) and sends their values to the TFT. The
TFT side, which draws the layouts and the new style, is WS8's
(`analysis/tft/scope_layouts.md`).

| Item | Screen line | Values | CAT |
|---|---|---|---|
| 158 | `158 SCOPE  SCOPE LAYOUT` | `ORIGINAL` (default), `COMPACT`, `FULL SCREEN`, `FULL COMPACT`, `SPECTRUM ONLY` | `EX158;` → `EX1581;`…`EX1585;`; set `EX1581;`…`EX1585;` |
| 159 | `159 DISPLAY  DISPLAY STYLE` | `CLASSIC` (default), `NEW` | `EX159;` → `EX1590;`/`EX1591;`; set `EX1590;`/`EX1591;` |

Item 158 sets the layout at power-on; a tap on the scope cycles it at run time inside the
TFT. Value 5 `SPECTRUM ONLY` is the fifth state of Classic's tap cycle (issue #159); with
159 = NEW, 158 = 5 starts in SPECTRUM ONLY and every other value starts in SPLIT (WS8's
side). The dial stops at both ends of each item (no wrap), like most stock items.

## How it works [verified]

- **Setting byte 0xFFB46C (EEPROM 0x281)**, the fifth of the six spare bytes at the end of
  the 200-byte menu block (`analysis/main/menu.md` §4.2 and §7.3; the same static
  evidence as the extended-TX flag 0xFFB468 in `patches/ext-tx/README.md`, §Flag byte).
  Layout − 1 (0–4) is held in bits 0–1 (its bits 0–1) and bit 3 (its bit 2); bit 2 =
  style (1 = NEW); bits 4–7 unused. Values 1–4 are stored exactly as before issue #159;
  value 5 is bits 0–1 = 0 with bit 3 set. Bit 3 together with non-zero bits 0–1 is never
  written and reads as 1 ORIGINAL. The ROM default byte
  (0x7502) is 0x00, so the default, the menu reset and the full reset all give
  ORIGINAL and CLASSIC.
- **Menu slots 4 and 5** (0x3F810, 0x3F814) point to the two descriptors at 0x3FA00 and
  0x3FA46. The cases follow the stock contracts in `menu.md` §7.2. EX set accepts one
  digit, writes it and returns through the stock success path 0x1C95C (`bset #7,@0xFF2008`,
  carry set), or refuses through 0x1C958 (carry clear, `?;`). EX read answers through
  the stock one-digit tail 0x1E37A.
- **Frame 0x21 byte 0x52: bits 1–2 = bits 0–1 of layout − 1, bit 3 = style, bit 4 =
  bit 2 of layout − 1.** 0x2F8C2 builds the
  byte; stock sets only bit 6 (menu 115), and bit 0 is the extended-TX indicator
  (`patches/ext-tx/`). This set does not touch 0x2F8C2. It replaces the next two
  instructions, `inc.l #1,er2; jsr 0x2C2FE` at 0x2F8D0–0x2F8D5, with `jsr` to a helper
  and a `nop`. The helper saves er0 and er1, sets the four bits in `@er2` from the
  setting byte, restores er0 and er1, then runs
  `inc.l #1,er2` and jumps to 0x2C2FE, which returns to the `nop` and on to 0x2F8D6 as
  before. 0x2C2FE sees the same registers and stack depth. The only branch to the range
  is the stock `beq` at 0x2F8CA, which targets its first byte. [verified; the golden test
  runs it]
- With the setting at 0 the byte is exactly stock, and the frame is change-driven, so a
  new value is sent at once (WS8, issue #81). Frame `p` (the full refresh) runs the same
  code.
- **A stock TFT ignores bits 1–4** [inferred by WS8, `display_options.md` §4.2; for bit 4
  WS8 reports the only TFT reader of the byte as the bit-6 test at 0x0C015856, issue
  #159], so MAIN and TFT can be installed in either order. A TFT that reads only bits 1–2
  shows value 5 as state 1, the stock layout.

## Gaps in the menu

Items 155–157 are reserved for WS8's waterfall settings. Until that set is built in, the
menu shows them as `--- (NOT INSTALLED)` (`menu.md` §7.2); item 154 likewise without
`ext-tx`. The numbers of 158 and 159 never move.

## Pin

`tests/golden/test_menu_display.py` builds `menu-ext.toml` + `menu-display.toml` and pins
the image (see the test). It runs every case for all 256 values of the setting byte and
compares the byte-0x52 hook with stock for each value and for bits 0 and 6 already set
(registers, stack depth and the call to 0x2C2FE included).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/menu-display/menu-display.toml -o build-D
```

Bench: the item checks belong in WS8's scope-layout procedure, which needs the WS8 TFT
image to see any effect; on a stock TFT the only check is that the display does not
change, for every value 1–5 of item 158 (value 5 included: it must look like 1).
