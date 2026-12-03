# Opt-in extended TX (`patches/ext-tx/`, WS7 D7.5)

**Status: MAIN complete, waiting for the TFT label and the bench run. Not for release
yet.** Two patch sets, built together with the shared `patches/menu-ext/`:

- `ext-tx-core.toml`: the flag 0xFFB468, the selector helpers and the `YX` read-back. It
  cannot turn the flag on.
- `ext-tx-menu.toml`: menu item 154 with its confirmation step (the only way to turn the
  flag on) and the indicator bits for the TFT (frame byte 37 bit 5 for the header label).

Build: see [Build](#build-local-only-never-commit-the-output).

**Release condition (maintainer, 2026-12-02): no release without WS8's TFT label**
(issue #53), and a passed `docs/bench/ext-tx.md`. Without the TFT label the bit is sent
but nothing is shown, which does not meet `SAFETY.md`.

What this is and is not:

- Off by default. With the flag off, the transmit-limit selection is **exactly stock**
  for every configuration value and band class. The golden test checks this
  exhaustively.
- On: the selector uses the **firmware's own wide tables**, A (1.8–30 and 50–54 MHz)
  or B (137–164 and 420–470 MHz), as a radio whose configuration allows them would. No
  table is widened. The configuration word is neither read differently nor written, and
  the receive-only band class still cannot transmit.
- Never an always-on unlock (CLAUDE.md rule 7).

## Selector patch [verified]

The stock selector (`analysis/main/tx_limits.md`, TL;DR and §1; pinned by
`tests/golden/test_stock_tx_limits.py`) tests one bit of the configuration byte with an
8-byte `btst`, then `beq` to the region table:

| address | stock | patched |
|---|---|---|
| 0x284E8 | `btst #7,@0xFF2005:32` | `jsr @0x3E100:24; nop; nop` |
| 0x284FA | `btst #3,@0xFF2005:32` | `jsr @0x3E11C:24; nop; nop` |

The `beq` after each test is unchanged. Each helper returns a Z flag:

```
helper A (0x3E100), helper B (0x3E11C) is the same with bit 3:
    btst  #7,@0xFF2005:32   ; the stock test
    bne   done              ; configuration allows wide: Z clear, as stock
    cmp.b #0xA5,@0xFFB468:32
    bne   off
    andc  #0xFB,ccr         ; flag on: Z clear -> wide table
    rts
off: orc  #0x04,ccr         ; flag off: Z set -> region table, as stock
done: rts
```

Why this is exactly stock with the flag off:

- When the configuration bit is set, the helper returns straight after the stock `btst`.
- When it is clear and the flag is not 0xA5, the helper sets Z, which is what `btst`
  gives for a clear bit.
- `jsr` and `rts` do not change CCR.
- On every path from the `beq` to the selector's `rts`, only Z is read. Each exit sets
  or clears carry explicitly (`orc #1` / `andc #0xFE`). The helper's `cmp.b` also
  changes N, V and C, but none of them is read.
- The helpers use no register and only 4 bytes of stack (the return address).
- Every instruction form they use also occurs in stock MAIN code.

`tests/golden/test_ext_tx.py` runs the real stock and patched bytes from the band-class
test at 0x284DC to the selector's exits. It uses a small H8SX model
(`tests/h8sx_model.py`), which rejects any opcode it does not model. The runs cover all 8
band classes, all 256 configuration values, and every flag value: all 255 non-magic
values for classes 0 and 3, a sample for the others.

## Flag byte 0xFFB468 [verified]

The flag is the first of the six spare bytes at the end of the 200-byte menu block
(`analysis/main/menu.md` §4.2, `analysis/main/eeprom.md` §2): RAM 0xFFB468, EEPROM
0x27D. "On" means **exactly 0xA5**. Any other value is off. A random or stale byte
therefore almost never enables it.

Static evidence that nothing else uses that byte, from MAIN V02-07:

- No instruction refers to 0xFFB468–0xFFB46D absolutely, at any width. No 32-bit
  pointer to 0xFFB466–0xFFB46D exists in the image. The nearest absolute accesses end at
  0xFFB467 (`mov.l` at 0xFFB464) or start at 0xFFB46E (the next EEPROM block).
- Every base load of the block was traced:
  - `#0xFFB3A6`: 0x8428, 0x843C, 0x150AC, 0x15116, 0x1522C, 0x24CEC, 0x24D80;
  - `#0xFFB310`: 0x8400, 0x8414, 0x851C, 0x14566.

  The walks at 0x150AC, 0x15116 and 0x1522C read only the first 5–6 bytes. 0x14566 is
  reached only for 0xFFB345–0xFFB350. The 0x851C sub-range table stops below 0xFFB443.
- The byte is written only by:
  - the whole-block save (0x8420), on menu exit or `EX` set;
  - the whole-block load (0x8434);
  - the menu reset (0x82EA) and the full reset (0x7070). Both write 0x00 from the ROM
    default images (0x74FE in both), so a reset turns extended TX off;
  - the bulk settings import (the deny-listed service transfer `E0`; handler 0x24D80).
    It writes the whole block, so **a settings clone from a radio with the flag on also
    sets it**. The indicator makes that visible, and a menu reset clears it.
- No single-byte EEPROM write targets 0x27D–0x282. The nearest resolved one is 0x259.

Not excluded:

- About 60 calls to the copy helpers 0x2C41A and 0x2C426 have pointers that were not
  each traced to their source. None of the resolved ones reaches the byte, and no base
  constant from which they could reach it was found. [inferred]

## YX read-back

`YX;` answers `YX0;` or `YX1;` (ADR 0006, `docs/cat/vendor-commands.md`). It takes the
slot of the stub FK, the same way `cat-build-id` takes BG. Any parameter answers `?;`, so
CAT can never change the setting.

## Menu item 154 [verified]

`ext-tx-menu.toml` fills `menu-ext` slot 0 (0x3F800) with the descriptor at 0x3F840
(`analysis/main/menu.md` §7). The screen line reads `154 TX GNRL  EXT TX`.

| Flag byte 0xFFB468 | Shown as | `+` (dial clockwise) | `-` (dial anticlockwise) |
|---|---|---|---|
| 0xA5 | `ON` | OFF (0x00) | OFF (0x00) |
| 0x01 | `SURE? TURN -` (still off) | OFF (0x00) | **ON (0xA5)** |
| anything else | `OFF` | `SURE? TURN -` (0x01) | OFF (0x00) |

- Turning it on takes two deliberate steps in opposite directions on this one item:
  `+` arms it, `-` confirms. Any step from ON turns it off.
- The armed value 0x01 is still off for the transmit selector, which tests for exactly
  0xA5 (§Flag byte). It **never persists**: leaving edit mode, closing the menu and the
  start-up load all turn it OFF (next section, maintainer decision 2026-12-02).
- Default: OFF. "Is default" is true for every value but 0xA5 and 0x01, so the menu
  marks the item while it is armed or on. Set-default writes 0x00. The menu reset and the
  full reset write 0x00 from the ROM default image (0x74FE).
- CAT: `EX154;` answers `EX1540;` or `EX1541;` (1 only for 0xA5). Every `EX154` set
  answers `?;` and leaves the flag unchanged. `EX155` and up stay out of range.
- The cases follow the stock contracts in `menu.md` §7.2: the increment, decrement and
  default cases write the byte and `rts`; is-default returns carry; the value text goes
  through the stock 16-byte copy at 0x19936; EX read through the stock one-digit answer
  at 0x1E37A (`EX` + 3 digits + value + `;`, length 7), which stock one-digit items use.

`tests/golden/test_ext_tx_menu.py` runs the real bytes from each menu switch for all 256
starting values of the flag. It checks that only `-` from 0x01 gives 0xA5, that only `+`
from an off value gives 0x01, and that CAT can never change the byte.

The two-step confirmation (`+` then `-`) is the accepted level of deliberateness
(maintainer decision 2026-12-02); no stronger action is planned.

## Armed state does not persist [verified]

`SURE? TURN -` (0x01) lasts only while the operator stays in edit mode on item 154. Three
hooks call one helper (0x3F932) that turns exactly 0x01 into 0x00 and leaves every other
value alone (it changes only CCR):

| Site | Stock | Event (`menu.md` §1, entry points) | Hook |
|---|---|---|---|
| 0xA76E | `btst #4,@0xFF201D:32` | the menu key leaves edit mode (bit 5 of 0xFF201D toggled clear at 0xA73C, then `jsr 0xA76E`); also called from 0x132E2 | disarm, then the stock `btst`. Its Z flag reaches the stock `beq` at 0xA776 across `rts`, so the save of the menu block (0x8420) that follows runs exactly as before, and writes 0x00 |
| 0xA6E0 | `bclr #6,@0xFF201D:32` | menu close: the only instruction that clears bit 6 of 0xFF201D (menu open; set at 0xA7AC) | the stock `bclr`, then disarm. Only CCR can differ; the next instruction is `jsr 0x8544`, whose first instruction (`mov.w`) sets the flags afresh |
| 0x8442 | `jsr 0x94B4` in 0x8434 | the start-up load of the menu block from EEPROM. 0x8434 has one static caller, in the start-up code (0x6E3A) | the stock read, then disarm |

- **Power cycle.** Even if 0x01 reached EEPROM (for example a CAT `EX` set of another
  item saves the block while item 154 is armed), the start-up load turns it into 0x00
  before anything reads it. Start-up paths that do not load the block leave the default
  0x00 (RAM is zeroed at 0x98A and the defaults come from ROM).
- **Leaving the item.** The dial moves the cursor only outside edit mode (`menu.md` §1,
  0x16966), and the value of item 154 changes only in edit mode, so leaving item 154
  means leaving edit mode first.
- No branch lands inside the three hooked ranges [verified, branch-target scan].
- The hooks are verified code; which operator actions reach them is from `menu.md` §1
  (edit mode bit 5, menu key 0xA722). The bench procedure checks each one (step 5.4).

`tests/golden/test_ext_tx_menu.py` runs each hook for every flag value and every value
of 0xFF201D against stock: same state byte, same Z flag, same registers, and 0x01 → 0x00.

## Header indicator bit: frame byte 37 bit 5 [verified]

While the flag is 0xA5, MAIN sets **bit 5 of byte 37 of the common status block**, and
clears it otherwise. Every frame ID carries that block, and the TFT draws the header from
the latest frame of any ID, so WS8's `EXT TX` header label is current on every operating
page, including the MENU page where item 154 is changed (WS8's findings on issue #53;
`analysis/tft/ext_tx_label.md`).

- The shared builder 0x2CBAA keeps the frame pointer in er2. Frame byte 37 is finished at
  0x2D1CA (`inc.l #1,er2`, where the byte-37 branches meet), followed by `bclr #1,@0xFF203A`
  at 0x2D1CC. Byte 38 is then built with `bset`/`btst` on `@er2` and absolute addresses
  only, up to the `inc.l` at 0x2D268; byte 39 is stored from r0l, loaded at 0x2D26A.
  (`analysis/main/rx_state.md` §3 in `patches/rx-state-bits/` has the same builder.)
  [verified]
- Branches target 0x2D1CA but nothing targets 0x2D1CB–0x2D1D3, and no 32-bit literal in the
  image equals any of those addresses. [verified, branch-target and literal scan]
- The builder never writes byte 37 bit 5 (WS8's census, `analysis/tft/status_block.md` §4),
  and some callers reuse a buffer without clearing it, so the helper writes the bit **both
  ways** (`bset` or `bclr`). [verified]
- The patch replaces the 10 bytes at 0x2D1CA (`inc.l`, `bclr`) with `jsr` to a helper at
  0x3F9A0, then three `nop`s. The helper writes the bit, then does the stock `inc.l` and
  `bclr`. It changes r0l and the flags. r0l is dead: it is not read until the load at
  0x2D26A. The flags are dead: the next instruction, `btst` at 0x2D1D4, sets Z, every
  branch up to 0x2D284 reads only Z, and `jsr 0x9858` at 0x2D284 returns with C set or
  cleared for the `bcc` at 0x2D288. [verified; the golden test runs it against stock]
- The hook is clear of `tx-status-bit` (0x2CC74), `scope-frame` (0x2F936) and
  `rx-state-bits` (0x2D270).

## Indicator bit [verified]

*Superseded for the label by frame byte 37 bit 5 above: the TFT no longer reads this bit
(WS8, #53). The bit is still sent and is harmless.*

While the flag is 0xA5, MAIN sets **bit 0 of byte 0x52 of the TFT settings frame 0x21**
(and the full refresh `p`, which runs the same code). WS8 proposed this bit and draws the
`EXT TX` label (issue #53):

- 0x2F8C2 builds byte 0x52. It is called from the frame-`p` path (0x2F952) and reached
  in line by the frame-0x21 path (0x2F8BC `add.l #0x51,er2`). Stock: `btst #7,@0xFFB445`
  (menu 115), `beq`, `bset #6,@er2`, then `inc.l #1,er2` at 0x2F8D0. No branch lands
  inside 0x2F8C2–0x2F8CF. [verified]
- The patch replaces those 14 bytes with `jsr` to a helper that repeats the stock bit-6
  test and adds `bset #0,@er2` when the flag is exactly 0xA5, then 5 `nop`s. It changes
  only CCR, which `inc.l` at 0x2F8D0 overwrites. [verified; the golden test runs it]
- The frame buffer is cleared before it is built, and the scope bytes are compared with
  a shadow copy, so setting the bit resends the frame by itself (`display_options.md`
  §4.1, WS8). [verified by WS8]
- **A stock TFT ignores bit 0** [inferred by WS8, `display_options.md` §4.2]: no reader
  of the bit was found. This matters only for a radio flashed with this MAIN and a stock
  TFT, which the bench procedure forbids for release.

## What is missing

1. **The TFT label** (WS8, issue #53; it reads frame byte 37 bit 5). WS8 has checked that
   the TFT does not depend on the menu item count.
2. **The bench run** `docs/bench/ext-tx.md` (dummy load only).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/menu-ext/menu-ext.toml \
    patches/ext-tx/ext-tx-core.toml patches/ext-tx/ext-tx-menu.toml -o build-T
```
