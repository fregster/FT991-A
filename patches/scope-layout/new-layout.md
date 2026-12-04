# New layout art (`new-layout.toml`, WS8)

The art for the New layout, the FTDX10-style main screen approved in
[`analysis/tft/scope_layouts.md`](../../analysis/tft/scope_layouts.md) §7.4–§7.12. TFT
(display) only. This is **PR 1 of 2**: the images and the host model. **Nothing draws the
art yet**, so a radio flashed with this set looks stock. PR 2 adds the drawing code once the
layout engine (PR #141) has merged.

## What the set changes

- **`[[repack]]`:** frames 825–832 re-encoded from raw to opaque row-RLE, with the same
  pixels. This frees about 284 KB of the frame block 0x0C098A20–0x0C0E3F80
  (`analysis/tft/images.md` §5, verified). It is the same record as the S2 art's
  (`scope-layout-s2.toml`, PR #134).
- **23 `[[generated]]` images**, drawn at build time from our own parameters and the vendored
  Saira fonts (SIL OFL 1.1, ADR 0009). No table slot is used: code draws each image through
  its cell (`images.md` §1, verified).
  - The strips and arcs are packed down from the top of the freed block,
    0x0C0DC150–0x0C0E3F80 (32 304 bytes), so its bottom stays free for the S2/S3 art and code.
  - The 11 VFO-A glyphs (`nl-a-0` … `nl-a-9`, `nl-a-dot`) are packed up from the floor of the
    New layout's share, 0x0C0CC000–0x0C0CCD20 (3 360 bytes).
- **5 `[[section]]`s and 2 `[[patch]]`es, the meter (§7.8),** inside the New layout's share
  of the freed tail, 0x0C0CC000–0x0C0E3F7F (`layout_state2.md` §20; Classic owns everything
  below it), and below the art:
  - the meter hook at 0x0C0D9200 (388 bytes, 0x200 reserved);
  - the needle routine at 0x0C0D9400 (132 bytes, 0x100 reserved);
  - the outer band's span block (S and TX scales, 5384 bytes) at 0x0C0D9500, as two
    sections (0x0C0D9500, 0x0C0DA500) because the firmware guard exempts assembly records
    only up to 4096 bytes, and the inner (PO) band's (3728 bytes) at 0x0C0DAA08, ending at
    0x0C0DB898;
  - the literal-pool words 0x0C00A704 and 0x0C00AF2C, each read by one `jsr/n` call to the
    stock meter routine 0x0C014EBE, now hold the hook. With 159 = NEW it draws the arcs and
    split needles; otherwise it jumps to the stock routine unchanged.
  - `tests/test_new_layout_needle.py` checks that the sections are the model's and runs them
    in the emulator.
- **1 `[[section]]` and 1 `[[patch]]`, the VFO-A digits (§7.5):**
  - the digits hook at 0x0C0D8E00 (480 bytes, 0x400 reserved), with its slot and glyph
    tables and the one-step block that clears the box;
  - the literal-pool word 0x0C009C24, read by the one `jsr/n` call (at 0x0C009B3C) to the
    stock digit routine 0x0C0136AC, now holds the hook. With 159 = NEW it fills x 172–318,
    y 4–28 black and blits the glyph of each non-blank slot of `MMM.kkk.hh`, right-aligned
    to x 318; otherwise it jumps to the stock routine unchanged. With frame byte 2 bit 4
    (DG-ID text) the caller draws 0x0C013B86 instead, so the hook is not called; the New
    DG-ID tag comes with the memory tag.
  - `tests/test_new_layout_digits.py` runs the hook in the emulator against the model.

- **3 `[[section]]`s and 1 `[[patch]]`, the status line (§7.5, PR 3a):**
  - the drawing-context save area at 0x0C0D5D00 (684 zero bytes; the hook's run-time copy
    of the context, `layout_state2.md` §22);
  - the mask font at 0x0C0D6000 (1994 bytes, 0x1C00 reserved): `nl-text-9`'s advances and
    per-glyph ink rects, so text is painted in any colour with one stock fill per rect;
  - the status-line hook at 0x0C0D7C00 (2332 bytes, 0x1200 reserved), with its bar tables,
    badge strings and label pens;
  - the literal-pool word 0x0C008BEC, read by the five `jsr/n` calls to the stock sub display
    0x0C00A082 (four main-screen calls, one MENU call), now holds the hook.
    - On frames 0x20 / 0x21 with 159 = NEW, it calls the stock routine first, so its side
      effects stay those of Classic. It then fills x 0–319, y 59–86 black and draws the
      status line as `_status_line` in the model: the accent rule, RF/MLT and the
      32-segment bar with its zones and ticks; the AGC/NB/DNR badges, or the VFO-B text in
      memory states; HI-SWR or tone/REC; VOX; GPS; and the clock, or magenta `EXT TX`.
      Around the overdraw it copies the whole 684-byte drawing context to a save area at
      0x0C0D5D00 and back, so the context ends as the
      stock routine left it. If the save area does not keep a word, it leaves the stock
      sub display (`layout_state2.md` §22).
    - On every other page, or with 159 = CLASSIC, it jumps to the stock routine with r4
      unchanged.
    - `ext-tx-label`'s header literal (0x0C009C1C) is untouched, so in tft-final the
      Classic header label and the New status-line label both work.
  - `tests/test_new_layout_status.py` runs the hook in the emulator against the model, pixel
    for pixel; `tests/golden/test_new_layout.py` proves the literal's five readers.

| image | what | size |
|---|---|---|
| `nl-a-0` … `nl-a-9`, `nl-a-dot` | VFO-A characters, one image each: Saira Semi Condensed Italic 30 px/em (#169) | 8–17 × 21–22 (point 4 × 3) |
| `nl-digits-b` | VFO-B digits and the clarifier offset, Saira italic 22 px/em, `0-9 . - +` | 195 × 17 |
| `nl-text-9` | badges, status line, meter names: Saira medium 9 px/em, printable ASCII (95) | 950 × 9 |
| `nl-text-11` | tile labels and values (same size, §7.5 v3), channel badge, long-tag fallback: 11 px/em, 95 characters | 1140 × 12 |
| `nl-tag` | large memory tag and DG-ID text: 18 px/em, 95 characters | 1805 × 18 |
| `nl-arc-s` … `nl-arc-vdd` | outer band: S (receive) and PO, ALC, SWR, COMP, ID, VDD (transmit), one per meter | 126 × 31 at (2,2) |
| `nl-arc-po-inner` | inner band: PO, with its own needle in transmit | 126 × 19 at (2,33) |

- **Text strips are 1-bit masks.** Each is white on the transparent key 0xF81F (keyed
  row-RLE, `bg = "key"`, #144), with no anti-aliased edge pixels. The drawing code paints
  every non-key pixel in the colour it needs: accent, label tone, white, grey or light blue.
  One strip therefore serves every colour, and the accent rule of §7.12 is a choice of
  colour at draw time.
- **The digits are tabular.** Every digit advances by the widest digit's advance, so a
  frequency never shifts sideways while tuning. The model holds the advance table and the
  cell constants (`tools/display/new_layout.py tables`).
- **The arc is two images, one per band.** The arc-scale generator draws one arc per image,
  and two non-overlapping rectangles can hold the two bands: the outer band and its labels
  in the top 31 rows, the inner PO band (labels inside its arc) in the bottom 19. Each band
  has its own needle (§7.8), drawn by code between the `needle` radii, which the generator
  checks at both ends of the sweep. The S scale drops `+40`, as §7.5 allows, because `+20`,
  `+40` and `+60` overlap at this size.
- **Every scale sits at the stock positions.** Each tick and label is at the fraction
  (column − 46) / 216 of where the stock bar meter prints the same value (images 136–141).
  So the needle rule at = (T[v] − 1) / 72, with T the stock meter table, reads the same
  value as the stock bar (`analysis/tft/scope_layouts.md` §7.8, calibration). PO reads
  0/10/50/100/150, SWR 1/1.5/2/3/5, COMP 0–20, ID 0–20 and VDD 0/10/13.8, as stock. ALC
  has only the stock ALC-zone end tick. The inner PO band labels only 0 and 100, so its
  labels do not overlap.

## Host model and previews

`tools/display/new_layout.py` is the reference that PR 2's SH-2A code is written and tested
against. It decodes frame 0x20 for every element (tiles, badges, digits, RF-P bar, accent),
builds the §7.7 level-coloured spectrum sprite from the `tft-waterfall` palettes, draws the
art from this patch set with the build's own generators, and composes a full 320 × 240 frame:

```sh
uv run python tools/display/new_layout.py preview build/new-layout-preview   # PNGs; never commit them
uv run python tools/display/new_layout.py tables
```

The samples are receive, transmit (METER = SWR, and METER = PO), and memory, each in all
seven accent colours. The soft keys show as placeholders: the stock routine draws them.

## Tests

- `tests/test_new_layout_model.py` (no firmware needed):
  - contrast: outlines ≥ 3:1 on black, badge text ≥ 4.5:1 on its fill, tile labels and
    values ≥ 4.5:1 on #2D2D34, also after rounding to RGB565;
  - **red**: on every rendered sample in every accent, each red pixel belongs to the TX cue,
    HI-SWR, a 1 px accent outline under the RED accent, or an RF-P **red-zone segment**
    (the whitelisted exception, by segment index). Nothing else may be red;
  - the "never" list: those pixels are identical under all seven accents;
  - geometry: every element's ink inside its §7.5 box, the two arc images tiling the
    126 × 50 art, needles inside the art for every meter value 0–255;
  - the touch table: nine entries, the tile codes 5–9, no overlaps, no F-menu code (80–87),
    the hit test spanning the 1 px gaps between tiles;
  - tiles, badges, digits, RF-P zones and ticks, the spectrum sprite, and every generated
    image against its pinned SHA-256.
- `tests/golden/test_new_layout.py` (real TFT V02-00): the pins below, `ft991a preflight`
  passing (T7: repacked frames keep their stock pixels, 13 generated images decode as
  drawn), nothing changed outside the frame block and its eight table entries, and
  `tft-waterfall`'s bytes identical to `tft-waterfall` built alone.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `new-layout.toml` | `284e2a41a94711f17025b29d35fd1d98709b04a5e2a8e1e6301273079ecda658` |
| `new-layout.toml` + `../tft-waterfall/tft-waterfall.toml` | `5c6e810eb24045c422c84c17d89f2b9ba7e769ae2af1864bddf3193f1436daa8` |

Preflight T6 warns on about 20 `mov.l`-shaped halfwords inside the generated pixel data
(T6 skips the pixel data of images in the table, and these images have no table slot).
They are image data, not code; #157 asks WS1 to skip `[[generated]]` ranges.

## Open items (tags as in `CLAUDE.md`)

- **Meter calibration [unverified].** The scale labels and their positions, and the needle's
  linear map from the ADC value (0–255) to the sweep, are our placeholders. PR 2 measures
  them against the stock bar meter before any needle ships.
- **Decided by the coordinator (#155 review):**
  - The REC/PLAY badge is widened to x 248–270 and the GPS mark moved to x 272–281, so
    `PLAY` fits.
  - The memory-state VFO-B text on the status line is right-aligned to end at x 205, clear
    of the badges.
- **VFO-A digit face:** Saira Semi Condensed Italic at 30 px/em (#169): 22 ink rows in the
  25-row box (y 4–28), and eight tabular digits with two points in 140 px of the 147.
  - Each character is its own image, because the stock blit 0x0C025A00 draws a whole image
    from its cell and has no source offset.
  - They are white as stored. The blit does not recolour, so "1-bit masks painted in any
    colour" holds only for code that paints the mask itself (none yet).
- **VFO-A digits shown:** the eight stock digits (100 MHz to 10 Hz), as `MMM.kkk.hh`
  (accepted; the maintainer may tweak it, the GPS mark and the knob label at the bench).
- **Not in PR 1:** the WIRES-X/GM badge (its fb35 meanings are open with WS7), the centre
  and SHIFT/WIDTH bar variants (the stock arithmetic is ported in PR 2), the 18 MULTI
  function names, the peak-hold tick, the lower pages under the New header, and the GPS
  glyph (the model draws a placeholder mark).
- **Combining with the S2 art:** both sets carry the same `[[repack]]`, so they are not built
  together yet. PR 2 brings the New-layout art into the engine's build next to the S2 art.

## Credit

The image table, header and row-RLE facts this set relies on were mapped with the help of
**M0OAI**'s [FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy) (MIT),
used as a text reference only and re-derived from our own disassembly
(`analysis/tft/images.md`). None of its code, patches or images is used.
