# Extended-TX label (`patches/ext-tx-label/`, WS8, issue #53)

The TFT half of the extended-TX indicator that `SAFETY.md` requires. TFT (display) only.

| file | what |
|---|---|
| `ext-tx-label.toml` | while frame byte 37 bit 5 is set, the header shows `EXT TX` in magenta at the top right, in place of the clock |

Evidence: [`analysis/tft/ext_tx_label.md`](../../analysis/tft/ext_tx_label.md).

## Release coupling (read this first)

- **Extended TX never ships without this image.** The MAIN side (`patches/ext-tx/`, WS7,
  menu item 154) and this TFT set are released together or not at all (`SAFETY.md`,
  maintainer 2026-12-02).
- **This image needs WS7's bit.** The label follows **frame byte 37 bit 5** of the common
  status block, not frame 0x21 byte 0x52 bit 0: byte 0x52 is sent only for the main screen
  and not during TX, so it cannot drive a label on the MENU, F menu, memory list and C4FM
  pages (`ext_tx_label.md` §2). WS7's MAIN must set bit 5 from the item-154 flag
  (`ext_tx_label.md` §8). With a MAIN that does not, the label never appears, so an ext-TX
  MAIN image without that bit must not be released either.
- On its own, with a stock MAIN, this image draws exactly as stock.

## What changes

- **The clock call.** The header 0x0C009562 is drawn by every operating page. Its only call
  of the clock routine goes through the literal 0x0C009C1C, which now points at our routine
  at 0x0C001EB0. The header passes the common record in r4, as before.
- **Bit clear:** the routine jumps straight to the stock clock 0x0C014192 with every argument
  register and the stack untouched. The screen is stock.
- **Bit set:** it calls the stock text routine 0x0C018F08 instead of the clock: font 3 (the
  stock 8-pixel font), `EXT TX`, colour 0xFF00FF, at (264, 1) with the stock spacing 1. The
  six 9-pixel cells end at x 318, right of the longest memory tag (x 257) and above the GPS
  icon (y 10) and the digits (y 18).
- **Why instead of the clock:** the header has no free 50 × 9 area, and the label belongs at
  the top of every page. The clock comes back as soon as the bit clears. Approved as
  designed (magenta `EXT TX` in place of the clock while ext-TX is on): maintainer,
  2026-12-03.
- **Why magenta:** red is reserved for TX and HI-SWR (`scope_layouts.md` §7.12). The text
  routine's channel order is not verified, and 0xFF00FF is the same colour either way.

## Pad bytes

| range | use |
|---|---|
| 0x0C001EB0–0x0C001EDF | the routine (48 bytes) |
| 0x0C001FE4–0x0C001FF5 | literals: 0x0C014192, 0x0C018F08, 0x00FF00FF, and `EXT TX` (18 bytes) |

0x0C001EE0–0x0C001EEF and 0x0C001FF6–0x0C001FFF stay free. Both ranges are free in the
pad map of scope-layout S2 since piece (c1), PR #168 (`layout_state2.md` §13), so this set
builds together with S1 + S2 + `tft-waterfall` (pinned below).

## The New layout

On every page except its own main screen the New layout keeps the Classic header (rule P0),
so this set shows the label there too. Its own main screen must draw the label from the same
bit, as a badge on the status line next to HI-SWR, from the `nl-text-9` strip
(`ext_tx_label.md` §10). That is New-layout PR 2's work.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `ext-tx-label.toml` | `1ce7b965bd796b6b51027ce510a9bebbb8804ea6ca8ae7c210c2c15cb2ed4310` |
| `ext-tx-label.toml` + `../tft-waterfall/tft-waterfall.toml` | `5ebc25c8a6aa30163736e623fc5612e0253528eb2598a276729063293a4f9f74` |
| `ext-tx-label.toml` + `../scope-layout/scope-layout.toml` + `../tft-waterfall/tft-waterfall.toml` | `233935905427da46bdc820a674432ad5c2867a818da97bbddd35772278ddff24` |
| `ext-tx-label.toml` + `../scope-layout/new-layout.toml` | `857a1295417dee9e583bab5cb991b69205b7004a670c3b05617254387bc8a4aa` |
| `ext-tx-label.toml` + `../scope-layout/scope-layout.toml` + `../scope-layout/scope-layout-s2.toml` + `../tft-waterfall/tft-waterfall.toml` | `72aeb006c9e92ceb2daff5c59a3cce1e7bfa9b579c68a78539aa15335067642f` |

`tests/golden/test_ext_tx_label.py` checks the pins in both orders, that only the declared
bytes change, that the label corner is black in all seven header colours, and, by
differential emulation of the stock and patched header in `tests/sh2a_emu.py`, that the
header makes exactly the stock calls with the bit clear and only swaps the clock call for
the label call with it set.

## Bench

[`docs/bench/ext-tx-label.md`](../../docs/bench/ext-tx-label.md) (draft).
