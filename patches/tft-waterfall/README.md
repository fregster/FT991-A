# TFT waterfall and trace (`patches/tft-waterfall/`, WS8)

WS8 D8.3 item 3, approved by the maintainer on 2026-12-02, with D8.4 (full 10-bit samples).
TFT (display) only. This is the
first patch set for the display image, and it needs `target = "display"` support in
`ft991a build` (D8.3 item 2).

| file | what |
|---|---|
| `tft-waterfall.toml` | 64-step waterfall palettes for all eight menu 118 colours, a reference-level/range window on the waterfall using full 10-bit samples, and an averaged spectrum trace. The window is the full range (settings bytes zero). |
| `bench-window.toml` | an overlay for the bench: window 32–159 counts (k = 16) and a peak-hold trace. Build it together with `tft-waterfall.toml`. |
| `ramps.json` | our own colour ramps (control points), the data the palettes are made from |

The design and every patched address are in `analysis/tft/display_options.md` §2.5–2.7,
§13 and §14 (verified).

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
  - Settings byte 2 selects the mode: 0 averaged, 1 peak-hold, 2 or more raw (stock
    behaviour).
- **Settings block.** It sits in the image's zero pad, so it starts at zero. D8.3 item 4 will
  fill it from MAIN's menu through frame 0x21; until then the values are fixed at build time.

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
  - the averaged trace rises a quarter of the way per sweep;
  - peak-hold falls 4 counts per sweep.
- Every hand-written instruction was assembled with GNU binutils 2.43.1 (`sh-elf`,
  `--isa=sh2a -big`) and read back with `sh-elf-objdump -m sh2a` (GNU objdump 2.43.1).
  `assemble.py check` re-assembles them.

## Pins

| files | output SHA-256 | size |
|---|---|---|
| `tft-waterfall.toml` | `63a4883b6a2a312124250b4476b98d1883fc828c4ca88184bed22b6548f19e50` | 2 752 528 |
| `tft-waterfall.toml` + `bench-window.toml` | `19ff061aa7db96d8404196228ca62a40f2910a4b679776a31ff5b8ea874cf830` | 2 752 528 |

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
