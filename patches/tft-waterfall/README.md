# TFT waterfall and trace (`patches/tft-waterfall/`, WS8)

WS8 D8.3 item 3, approved by the maintainer on 2026-12-02, with D8.4 (full 10-bit samples)
and the TFT side of D8.3 item 4 (settings from MAIN through frame 0x21). TFT (display) only. This is the
first patch set for the display image, and it needs `target = "display"` support in
`ft991a build` (D8.3 item 2).

| file | what |
|---|---|
| `tft-waterfall.toml` | 64-step waterfall palettes for all eight menu 118 colours, a reference-level/range window on the waterfall using full 10-bit samples, and an averaged or peak-hold spectrum trace. Window and trace follow MAIN's frame 0x21 bytes 0x62–0x64; a stock MAIN sends zeros, which gives the full range and the raw (stock) trace. |
| `bench-averaged.toml` | an overlay for the bench: full range and the averaged trace, locked against MAIN. Build it together with `tft-waterfall.toml`. |
| `bench-window.toml` | an overlay for the bench: window 32–159 counts (k = 16) and a peak-hold trace, locked against MAIN. Build it together with `tft-waterfall.toml`. |
| `ramps.json` | our own colour ramps (control points), the data the palettes are made from. Version 2 (2026-12-05) puts the brightness and hue change between about 0.25 and 0.75 of the range, where the noise floor and signals sit at full range; version 1 kept most of it near the top, so the waterfall looked like one shade of blue on the radio. Version 3 (same day, from a bench photo at full range: floor about 50 counts, S9 about 115) moves the change down to about 0.14–0.5; `multi` gives S1–S3 blue, S3–S6 green, S7–S9 orange and S9+ red (estimated at about 8 counts per S unit; the bench confirms it). |

The design and every patched address are in `analysis/tft/display_options.md` §2.5–2.7,
§13, §14 and §15 (verified).

## What changes

- **10-bit samples (D8.4).** The scope ISR's getter literal (0x0C0034D8) points at a sampler
  wrapper in the pad (0x0C001220). It reads the 10-bit getter 0x0C00250A, keeps the value at
  0x0C001B04, and returns `v10 >> 2`, which is exactly the stock 8-bit sample. The sample
  array, the trace and both spectra stay 8-bit, since the spectrum is at most 59 px high.
- **Waterfall index** (0x0C015F88 calls a routine at 0x0C001240, hand-written SH-2A). The stock
  code computes `|clamp(round(29v/255) − 1, 0, 28) − 28|` into a 29-colour palette. It is
  replaced by `clamp(((w − 4·ref) · (16 + k)) >> 8, 0, 63)` into a 64-colour palette.
  - `w` is the kept 10-bit sample. If its top 8 bits are not the painter's sample `v`, `4·v`
    is used instead. This is a guard: the ISR pairs them (§14).
  - `ref` (in 8-bit counts) and `k` are bytes 0 and 1 of a settings block at 0x0C001800. The
    window spans `4096 / (16 + k)` counts, from 256 (k = 0) down to 16 (k = 240).
  - With k = 0 the result is `v >> 2` for every ref: exactly D8.3's full-range output.
  - **k changed meaning in D8.4.** D8.3 used `64 + k` on 8-bit samples. A 128-count window was
    k = 64 and is now k = 16. The bench overlay is updated.
  - `tools/display/waterfall.py window --ref R --range N` prints the bytes for a window from
    R to R + N counts, and how many colours it uses from 10-bit and from 8-bit samples.
- **Palettes.** There are 8 × 64 RGB565 words at 0x0C001400, made from `ramps.json` by
  `tools/display/waterfall.py`, weakest signal first. The eight literals the painter picks
  its palette from (0x0C015FD8–0x0C015FF7) now point at them. The stock palettes stay in the
  image, unused.
- **Spectrum trace** (renderer call at 0x0C0159E6; hook at 0x0C001180).
  - For each sweep point, the hook keeps a value in 8.8 fixed point, either averaged or
    peak-hold:
    - averaged: `a += ((v << 8) − a) >> 2`;
    - peak-hold: `a = max(a − 4·256, v << 8)`.
  - Both spectrum painters draw that value. The waterfall still gets the raw sample.
  - Settings byte 2 selects the mode: 0 raw (stock behaviour), 1 averaged, 2 peak-hold, 3 or
    more raw. **This changed in item 4:** item 3 had 0 averaged, 1 peak-hold, 2+ raw, so
    that a stock MAIN's zeros now mean the stock trace.
- **Settings from MAIN (item 4, TFT side).** The renderer's hook literal points at a refresh
  routine (0x0C001290). At point 0 of every sweep it copies the scope record bytes 16–18
  (frame 0x21 bytes 0x62–0x64, at 0x0C31CFD9) into settings bytes 0–2, then runs the trace
  hook.
  - Settings byte 3 is a build-time lock: when it is non-zero the copy is skipped, so the
    bench overlays keep their values with a stock MAIN.
  - The MAIN side, which fills those frame bytes, is a separate MAIN patch set.
- **Settings block.** It sits in the image's zero pad at 0x0C001800, so it starts at zero:
  byte 0 `ref`, byte 1 `k`, byte 2 trace mode, byte 3 lock.

**Known limitations:**

- The backdrop image's colour legend is stock artwork and still shows the 29-step ramps.
- The window's best values depend on the radio's noise floor in detector counts, which only
  the bench can measure.

## Host model and tests

- `tools/display/waterfall.py` mirrors the hand-written code: the window, the clamp and the
  trace filters.
- `tests/test_waterfall_model.py` checks that the palettes in the patch set are exactly the
  model's output from `ramps.json`, and shows the mapping. Examples:
  - full range is `v >> 2`;
  - window 32/128 maps 32 → 0 and 159 → 63, using all 64 colours;
  - with k = 0, every ref gives D8.3's output (the D8.4 golden gate);
  - narrow windows: from 10-bit samples a 32-count window uses all 64 colours and a 16-count
    window uses 64, against 33 and 17 from 8-bit samples;
  - at sweep start the settings follow frame 0x21 bytes 0x62–0x64 unless locked;
  - the averaged trace rises a quarter of the way per sweep;
  - peak-hold falls 4 counts per sweep.
- Every hand-written instruction was assembled with GNU binutils 2.43.1 (`sh-elf`,
  `--isa=sh2a -big`) and read back with `sh-elf-objdump -m sh2a` (GNU objdump 2.43.1).
  `assemble.py check` re-assembles them.

## Pins

| files | output SHA-256 | size |
|---|---|---|
| `tft-waterfall.toml` | `ce9f22e428fc3933f8d4d19f57341c9e33271048e8051c7f90a6fa664417c289` | 2 752 528 |
| `tft-waterfall.toml` + `bench-averaged.toml` | `d7f085837b59ea838e6455314b90621170d762730b39536ac51c09d688e209d4` | 2 752 528 |
| `tft-waterfall.toml` + `bench-window.toml` | `bbeb10b6d40753361959e147f5f801fb83e81fd973aae717ce871f11333c54af` | 2 752 528 |

`tests/golden/test_tft_waterfall.py` checks the following:

- the pins;
- the evidence links;
- that the build does not depend on the order of the patch sets;
- that only declared bytes change.

`ft991a build` also refuses any write to the reset vectors or the NOR-flash driver, and any
pointer or branch into the driver or the flash window (§12).

## Build (local only, never commit the output)

```sh
uv run ft991a build path/to/TFT_AH067M_V02-00.bin patches/tft-waterfall/tft-waterfall.toml -o build
```

Flash with the official TFW as described in `docs/bench/tft-waterfall.md`. To roll back, flash
the stock `.bin` with TFW, keeping MAIN stock.
