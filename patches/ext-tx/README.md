# Opt-in extended TX (`patches/ext-tx/`, WS7 D7.5)

**Status: MAIN core only. Not for release.** `ext-tx-core.toml` gives the opt-in
behaviour of [`SAFETY.md`](../../SAFETY.md) a flag and a CAT read-back, but nothing in it
can turn the flag on. The menu item with its confirmation step and the on-screen
indicator come in their own patch sets (see [What is missing](#what-is-missing)). Until
then a radio with this image behaves exactly as stock: the flag's default is 0.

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

## What is missing

1. **The menu item, with its confirmation step** (D7.5 part 2). This needs new menu
   item 154. The stock menu switch helper 0x2C38E takes its table from the return
   address of its `jsr` (`menu.md` §4.2), so each of the menu switches can be hooked at
   its `jsr` without copying any Yaesu table into this repository. CAT `EX154` stays
   rejected (`cmp.w #0x9A` unchanged), so CAT cannot set the flag.
2. **The on-screen indicator.** MAIN sends the TFT finished text and status frames
   (`analysis/tft/`). An indicator that is always visible needs either a field MAIN
   already sends or a TFT change; asked of WS8 in the issue linked from the PR.
3. **Bench run:** `docs/bench/ext-tx.md`, once the setter exists. It transmits only into
   a dummy load. With the flag off it must match stock; with it on it must give exactly
   the wide tables.

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/AH067_V0207.SFL patches/ext-tx/ext-tx-core.toml -o build-T
```
