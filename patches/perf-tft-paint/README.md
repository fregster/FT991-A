# Scope painter speed-up (`patches/perf-tft-paint/`, WS10 D10.8)

`perf-tft-paint.toml` rewrites the column loops of the TFT's two stock scope painters, the
SPECTRUM painter 0x0C015A12 (59 rows) and the WATER FALL painter 0x0C015C54 (the 29-row
spectrum above the waterfall), with our own SH-2A code. The pixels written are the same;
only the instruction count changes. Identical class.

- **Effect (interpreter steps, not measured on hardware):**

  | painter | stock, even point | ours | stock, odd point (two columns) | ours |
  |---|---|---|---|---|
  | SPECTRUM | 2,275 | 543 | 4,378 | 603 |
  | WATER FALL | 1,165 | 318 | 2,203 | 348 |

  Both painters run on every sweep point, so a 201-point sweep drops from about 1.01M to
  about 0.18M painter instructions, all inside IRQ1 (`analysis/perf/NOTES.md` §6.4; the
  TFT clock and wait states are unverified, so no time is claimed beyond an estimate).
- **Where it helps.** Only in images **without** `scope-layout-s2`: there both painter
  entries become jumps to WS8's own painter, so these loops are never reached. In
  `tft-final` this set changes no behaviour (NOTES §6.4 also gives WS8's painter costs).
  It helps `tft-waterfall` alone (the tft-bundle class) and stock.
- **Guard:** each entry uses `expected_sha256` (the 108 stock bytes replaced), so no stock
  code is in this repository (CLAUDE.md rule 1).

## Design

Each stock loop is compiled C that, for every pixel, reloads the level and x from RAM,
computes `row·59·2` and `row·598` with `mulr`, loads three literals and tests the colour
key 0xF81F (NOTES §6.2): about 38 instructions a pixel.

The rewrite starts after the stock level clamp (the first loop instruction, `mov #0,r2` at
0x0C015B42 / 0x0C015D86, stays and is a dead store) and ends with a branch to the stock
epilogue (0x0C015C4A / 0x0C015E8E), so the entry, sprite selection, x reset, level clamp
and register restore are all stock bytes.

- The level and x are read once. Only the painters write them (NOTES §6.4), and no store
  of the loop can reach them for any x the prefix lets through.
- The sprite column pointer (`sprite + 2·level`) steps by the stride (118 or 58 bytes) and
  the buffer pointer (`buffer + 2x`) by 598 bytes, both in registers.
- `mov.w` sign-extends, so the key test compares with 0xFFFFF81F; a key pixel is written
  as 0, any other as its value.
- On an odd point index, when x + 1 < 299, stock paints a second, identical column at
  x + 1. We write both columns in the same pass (`mov.w r0,@r2` and `mov.w r0,@(2,r2)`).
- x ends at x + 1, or x + 2 after two columns, as in stock; the level variable is left as
  the clamp stored it.
- 8 instructions a pixel for one column, 9 a pixel pair for two, plus 1 for a key pixel.
- Uses r0-r7, r12 and r14 (r12 and r14 are saved by the stock prologue and restored by the
  stock epilogue, as stock's loop also uses them).

## Proof

- `tests/golden/test_perf_tft_paint.py` (firmware needed; runs in pre-commit): differential
  emulation in `tests/sh2a_emu.py` of stock against the built image.
  - Only the two loop regions change.
  - The stock prefix, for every level byte, every sprite selection and five point
    indexes, reaches the loops with exactly the 7 sprites × N levels.
  - Every (sprite, level) pair, every x 0..298 (and out-of-range x), even and odd points,
    and whole calls: the same bytes written, the same r8-r15, MACH, MACL and FPSCR.
  - Composition: builds and pins with `tft-waterfall` and with all of tft-final's sets, in
    either order; in tft-final, whole painter calls are unchanged by this set.
- `analysis/perf/scripts/d108_exhaustive.py` (lab, run locally): the full product, every
  (sprite, level) pair × every x from −2 to 298 × even and odd points, for both painters
  (NOTES §6.4 records the result).

## Composition

No byte overlaps `tft-waterfall`, `scope-layout`, `scope-layout-s2`, `ext-tx-label` or
`new-layout` (checked against the sets on integration on 2026-12-04). The nearest WS8
records are the S2 entry stubs at 0x0C015A12 (18 bytes) and 0x0C015C54 (16 bytes) and the
blit literal at 0x0C015AB0; `tft-waterfall` writes 0x0C0159E4, 0x0C015F88 and
0x0C015FD8. The build refuses overlaps, so the combined pins in
`tests/golden/combined_pins.toml` also prove there are none.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `perf-tft-paint.toml` | `9b172b4c356cf9d1b9b086afef645b6daf5d3d22940b363a881bc37299972366` |
| `../tft-waterfall/tft-waterfall.toml` + `perf-tft-paint.toml` | `34d8e7b3217bad829497cf0f50be83387b2b601018f42660590ac65902f72200` |
| tft-final's five sets + `perf-tft-paint.toml` | `c68ea8c9bbe424c8b388630f042dd6d3f14288cab57869b021126cf7f183d95a` |

## Bench

[`docs/bench/perf-tft-paint.md`](../../docs/bench/perf-tft-paint.md) (draft): the scope
looks the same as stock and as `tft-waterfall`, and the sweep rate does not drop.

## Not yet known

- Cycle counts on the TFT: the interpreter counts instructions only; the TFT clock
  (144 MHz is assumed elsewhere) and memory wait states are unverified.
- Whether the saving is visible (a faster sweep or a smoother touch response) depends on
  what else IRQ1 and the main loop do; the bench records the sweep count.
- Not in a final product: tft-final uses WS8's painter (see above). Whether to ship it in
  a release-1-style bundle is a coordinator question.
