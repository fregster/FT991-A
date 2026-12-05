# WS10 D10.8: faster scope painters (`perf-tft-paint`)

- Done: `patches/perf-tft-paint/` rewrites the column loops of the stock SPECTRUM
  (0x0C015A12) and WATER FALL (0x0C015C54) painters. Identical pixels, proved by
  differential emulation in `tests/sh2a_emu.py` (`tests/golden/test_perf_tft_paint.py`)
  and by the full product in `analysis/perf/scripts/d108_exhaustive.py`, run locally.
  About 4.5x fewer painter instructions per sweep (`analysis/perf/NOTES.md` §6.4).
- Composition: checked byte for byte against `tft-waterfall`, `scope-layout`,
  `scope-layout-s2`, `ext-tx-label` and `new-layout`; pins in
  `tests/golden/combined_pins.toml`. In tft-final the stock painters are not reached
  (WS8's painter replaces them), so the set is excluded from the final products with
  that reason (`tests/test_final_products.py`).
- Open: whether to ship it in a bundle without S2 (coordinator); WS8 could carry the same
  saving into its own painter (NOTES §6.4). Bench: `docs/bench/perf-tft-paint.md` (draft).
- Next: D10.6 (waterfall scroll ring buffer), starting with locating the blit of buffer
  0x0C3146B8.
