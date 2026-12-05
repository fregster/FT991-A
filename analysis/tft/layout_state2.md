# Scope layout state 2 (Compact): every Patch C site, and the redraw trigger (WS8 S2a)

Stage S2a of the scope layouts (`scope_layouts.md` §6, §7). TFT V02-00 (SH-2A, big-endian,
loaded at 0x0C000000). This note gives, for every site that M0OAI's "Patch C" edits, its stock
value, its state-2 value, what it controls and our evidence. It also settles how the stock
main screen is redrawn (§5), which S2b's layout switch relies on.

Tags: **verified** = read in the stock image or our disassembly; **inferred**; **unverified**;
**third-party** = published by M0OAI and not yet checked by us.

## Credit and sources

The compact layout is M0OAI's, from
[FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy) (MIT licence). For this
note we read, **as text only**, their `README.md`, `docs/firmware-notes.md` and
`tools/patch_lite.py`. We did not download or apply their `.ips` files, and we ran none of their
code. Their values are quoted below as facts about their layout, and each one is checked against
our own disassembly and against our derivation from §6.

- **Naming.** Our notes call the layout "Patch C". Their repository now calls it **"Lite"**
  (`patch_lite.py`; S = 20, H = 73, frame at y 129). Their "Full" variant (frame 113–201, 66
  waterfall rows, smaller digits) is a different layout and is not covered here. [verified: both
  read in their text]
- Our checks used a standalone script on the local stock image (`python -I`, not committed) and
  `tests/test_layouts_model.py`, whose `firmware` test re-reads every state-1 value from the image.

## 1. Summary

| | count | result |
|---|---|---|
| Code immediates Patch C edits: `mov #imm8` | 42 | all stock values match [verified] |
| Code immediates: `movi20` | 16 | all stock values match [verified] |
| Literal-pool words (buffer and fill-sprite pointers) | 17 | all stock values match [verified] |
| ROM `.data` buffer descriptors (h, size, pointer) | 3 | h and pointer match; size differs from Patch C's assumption (§4) [verified] |
| Sites whose role we confirmed in the disassembly | 58 of 58 code sites, 17 of 17 pool words | [verified] |
| State-2 values derived from §6 that differ from Patch C | **0** | |

- **Count correction.** `scope_layouts.md` §3 says "42 `mov`, 16 `movi20`, 7 literal-pool words
  (65 sites)". Patch C actually edits **17** literal-pool words: the two buffer pointers, seven
  WATER FALL fill-sprite pointers, seven SPECTRUM fill-sprite pointers and one more SPECTRUM
  sprite pointer (§3). All 17 match stock. The §3 count of 7 is an undercount, not a mismatch.
  [verified]
- **Third-party summary count.** Their `firmware-notes.md` says "about 63 opcode constants and 24
  literal-pool words". Their own script edits 58 opcode immediates, 17 pool words and 3 × 3
  descriptor fields. The difference is in their prose, not their code. [verified: counted in
  their script]
- **Every state-2 value derived from the §6 geometry equals Patch C's published value.**
  `tests/test_layouts_model.py::test_state_2_gives_patch_c_published_values_outside_spectrum_mode`
  asserts this for all 46 record-driven sites (since c2, the 12 SPECTRUM-mode sites take
  option (b)'s stock 59 rows at y 142 instead, §13.1, §17), and `test_meter_row_maps_give_the_overlay_and_bar_sites` asserts
  it for the 8 meter-art sites.

## 2. The record-driven sites (46)

Columns: the stock value, our state-2 value, how it follows from the layout record
(`scope_layouts.md` §7.1; `full_h` = N, `spec_h` = S, `wf_h` = W), the role, and Patch C's
published value.

- **Stock value:** verified at the address in the image (opcode `0xE000 | reg << 8 | imm` for
  `mov`, `0x0n00` then the 16-bit value for `movi20`).
- **Role:** verified by reading the surrounding code in our disassembly.
- **Patch C column:** third-party, matched.

| address | instruction | stock | state 2 | from the record | role | Patch C | tag |
|---|---|---|---|---|---|---|---|
| 0x0C015D02 | `mov` r4 | 29 | 20 | spec_h | levels = rows | 20 | verified |
| 0x0C015D2E | `mov` r7 | 28 | 19 | spec_h-1 | level clamp | 19 | verified |
| 0x0C015D88 | `mov` r7 | 29 | 20 | spec_h | row loop | 20 | verified |
| 0x0C015D92 | `mov` r7 | 29 | 20 | spec_h | sprite stride | 20 | verified |
| 0x0C015DF6 | `mov` r7 | 29 | 20 | spec_h | row loop | 20 | verified |
| 0x0C015E14 | `mov` r7 | 29 | 20 | spec_h | row loop | 20 | verified |
| 0x0C015E1E | `mov` r7 | 29 | 20 | spec_h | sprite stride | 20 | verified |
| 0x0C015E7E | `mov` r7 | 29 | 20 | spec_h | row loop | 20 | verified |
| 0x0C015F46 | `mov` r7 | 28 | 49 | wf_h-1 | scroll loop | 49 | verified |
| 0x0C015F4E | `mov` r2 | 28 | 49 | wf_h-1 | scroll source row | 49 | verified |
| 0x0C015F62 | `mov` r2 | 28 | 49 | wf_h-1 | scroll target row | 49 | verified |
| 0x0C015F82 | `mov` r7 | 28 | 49 | wf_h-1 | scroll loop | 49 | verified |
| 0x0C015AFE | `mov` r4 | 59 | 71 | full_h | levels = rows | 71 | verified |
| 0x0C015B2A | `mov` r7 | 58 | 70 | full_h-1 | level clamp | 70 | verified |
| 0x0C015B44 | `mov` r7 | 59 | 71 | full_h | row loop | 71 | verified |
| 0x0C015B4E | `mov` r7 | 59 | 71 | full_h | sprite stride | 71 | verified |
| 0x0C015BB2 | `mov` r7 | 59 | 71 | full_h | row loop | 71 | verified |
| 0x0C015BD0 | `mov` r7 | 59 | 71 | full_h | row loop | 71 | verified |
| 0x0C015BDA | `mov` r7 | 59 | 71 | full_h | sprite stride | 71 | verified |
| 0x0C015C3A | `mov` r7 | 59 | 71 | full_h | row loop | 71 | verified |
| 0x0C015902 | `mov` r13 | 61 | 73 | frame_h | frame h (WATER FALL) | 73 | verified |
| 0x0C015914 | `movi20` r13 | 137 | 129 | frame_y | frame y (WATER FALL) | 129 | verified |
| 0x0C01592A | `mov` r13 | 29 | 20 | spec_h | spectrum buffer h | 20 | verified |
| 0x0C01593C | `movi20` r13 | 138 | 130 | spec_y | spectrum buffer y | 130 | verified |
| 0x0C015952 | `mov` r13 | 29 | 50 | wf_h | waterfall buffer h | 50 | verified |
| 0x0C015964 | `movi20` r13 | 168 | 151 | wf_y | waterfall buffer y | 151 | verified |
| 0x0C01598C | `mov` r13 | 61 | 73 | frame_h | frame h (SPECTRUM) | 73 | verified |
| 0x0C01599E | `movi20` r13 | 137 | 129 | frame_y | frame y (SPECTRUM) | 129 | verified |
| 0x0C0159B4 | `mov` r13 | 59 | 71 | full_h | SPECTRUM buffer h | 71 | verified |
| 0x0C0159C8 | `movi20` r13 | 138 | 130 | full_y | SPECTRUM buffer y | 130 | verified |
| 0x0C01539E | `movi20` r9 | 187 | 191 | label_y | span label y (x 280) | 191 | verified |
| 0x0C0153DA | `movi20` r9 | 187 | 191 | label_y | span label y (x 10) | 191 | verified |
| 0x0C01551C | `movi20` r1 | 140 | 132 | frame_y+3 | off-span arrow y (x 295) | 132 | verified |
| 0x0C01555E | `movi20` r9 | 140 | 132 | frame_y+3 | off-span arrow y (x 12) | 132 | verified |
| 0x0C0155F0 | `mov` r9 | 59 | 71 | full_h | TX centre line h (image 167) | 71 | verified |
| 0x0C015600 | `movi20` r9 | 138 | 130 | full_y | TX centre line y | 130 | verified |
| 0x0C015636 | `mov` r9 | 59 | 71 | full_h | RX centre line h (image 152) | 71 | verified |
| 0x0C015646 | `movi20` r9 | 138 | 130 | full_y | RX centre line y | 130 | verified |
| 0x0C015742 | `movi20` r9 | 129 | 121 | rt_y | R/T marker y | 121 | verified |
| 0x0C01577E | `movi20` r9 | 129 | 121 | rt_y | R/T marker y | 121 | verified |
| 0x0C0157C0 | `movi20` r9 | 129 | 121 | rt_y | R/T marker y | 121 | verified |
| 0x0C015806 | `movi20` r9 | 129 | 121 | rt_y | R/T marker y | 121 | verified |
| 0x0C00AD82 | `mov` r11 | 38 | 30 | meter_h | meter background h | 30 | verified |
| 0x0C00AC96 | `mov` r11 | 115 | 118 | box_h | box 124 h | 118 | verified |
| 0x0C014FD0 | `mov` r12 | 38 | 30 | meter_h | meter bar h | 30 | verified |
| 0x0C0150DC | `mov` r12 | 38 | 30 | meter_h | meter bar h | 30 | verified |

How each group was confirmed [verified]:

- **WATER FALL mode spectrum painter 0x0C015C54.** 0x0C015D02 is the multiplier in
  `level = floor(29·v/255) − 1` (`mulr` with the 0x80808081 reciprocal and `shad` −7, a
  floor; §8 and the emulation tests confirm it). An earlier reading said `round`. 0x0C015D2E
  is the clamp `level ≥ 29 → 28`, stored to 0x0C31CE70. 0x0C015D88/DF6/E14/E7E are `cmp/ge` loop bounds over
  the rows. 0x0C015D92/E1E multiply the row by 29 to index the 29 × 29 fill sprite, so they are
  the **sprite stride**: in state 2 the sprite must be S × S, which is why the fill-sprite
  pointers change too (§3).
- **SPECTRUM mode painter 0x0C015A12.** The same pattern with 59 and 58 (clamp stored to
  0x0C31CE68).
- **Waterfall line painter 0x0C015E98 (its scroll loop).** It is not only a scroll: it
  also draws the new waterfall row (§9). 0x0C015F46/F82 bound its scroll loop of rows − 1. 0x0C015F4E and
  0x0C015F62 compute source and target rows (`28 − i`, × 598 bytes) from the buffer at
  0x0C3146B8 (pool 0x0C016000).
  - The `mov #29,r4` at 0x0C015F8E, just after the loop, is the **palette quantisation**, not a
    row count. Patch C leaves it, and our `tft-waterfall` patch already replaces that stretch
    (0x0C015F88 + 12). It is not a layout site. [verified]
- **Frame and buffer blits in 0x0C01584C.** Each site is a stack argument (h) or `r7` (y) of a
  call to the blitter 0x0C025A00. The images are 825–832 by span (WATER FALL), 159 (SPECTRUM) and
  the RAM descriptors 0x0C37D2AC (WATER FALL spectrum), 0x0C37D2A8 (waterfall) and 0x0C37D2A4
  (SPECTRUM).
- **Labels and markers in 0x0C01518A.**
  - 0x0C01539E/0x0C0153DA: span labels, 29 × 10 at x 280 and x 10.
  - 0x0C01551C/0x0C01555E: the 12 × 7 off-span arrows at x 295 and x 12, y = frame top + 3.
  - 0x0C0155F0/0x0C015600 and 0x0C015636/0x0C015646: the 1-px centre marker lines, images 167
    (TX) and 152 (RX), h 59 at y 138. Both are 59-row images, so they must be rebuilt at N rows.
  - 0x0C015742–0x0C015806: four R/T marker draws, 9 × 7 at y 129.
- **Meter.** 0x0C00AD82 is the meter background (images 136–141) drawn at (3, 90) in the main
  screen 0x0C00AC28. 0x0C014FD0 and 0x0C0150DC are the bar draws (h 38 at y 90) in the meter
  routine 0x0C014EBE. 0x0C00AC96 is the height of box image 124 at (0, 87).

## 3. Sites outside the record

### 3.1 Meter art sites (8): overlays and the bar-zone clear

These sites belong to the meter routine 0x0C014EBE and follow the meter art, not the scope
record. `tools/display/layouts.py::meter_style_sites` derives them from the two row maps (§6).

| address | instruction | stock | state 2 | role | Patch C | tag |
|---|---|---|---|---|---|---|
| 0x0C014EF8 | `mov` r12 | 14 | 13 | overlay 144 (upper scale label) h | 13 | verified stock, role |
| 0x0C014EFC | `mov` r12 | 36 | 35 | overlay 144 w | 35 | verified stock, role |
| 0x0C014F08 | `mov` r7 | 94 | 91 | overlay 144 y (x 7) | 91 | verified stock, role |
| 0x0C014F4C | `mov` r12 | 14 | 13 | overlay 131 (lower scale label) h | 13 | verified stock, role |
| 0x0C014F50 | `mov` r12 | 36 | 35 | overlay 131 w | 35 | verified stock, role |
| 0x0C014F5C | `mov` r7 | 110 | 106 | overlay 131 y (x 7) | 106 | verified stock, role |
| 0x0C015144 | `mov` r6 | 106 | 103 | bar-zone clear, top y (rectangle built by 0x0C03740C) | 103 | verified stock, role |
| 0x0C01513C | `mov` r12 | 112 | 107 | bar-zone clear, bottom y (inclusive, §18) | 107 | verified stock, role, edge |

- Overlay 144 is drawn from source rows 4–17 of the meter, and overlay 131 from rows 20–33.
  Each loses one row to the label-column map, so h = 13. The new y is 90 + the row's index after
  the drop: 91 and 106.
- The overlays are cropped to 35 px. Column 35 is blank in both images [verified with our
  decoder, `ft991a.tft_images`].
- The bar zone is meter rows 16–21. The scale map drops rows 17 and 20, so 4 rows remain, at
  indices 13–16: y 103 up to 107. Both far edges of the clear are inclusive (§18: verified
  by emulation), so stock clears y 106–112 (meter rows 16–22) and state 2 clears y 103–107:
  each one row past its bar zone, as stock does and as Patch C's 107 does.

### 3.2 Sites on other screens (4)

These sites are **not on the main screen**. The layout record does not own them.

| address | instruction | stock | Patch C | role | tag |
|---|---|---|---|---|---|
| 0x0C00A63C | `mov` r12 | 38 | 30 | meter background h in the meter strip 0x0C00A4F6, which frames 0x30, 0x34, 0x40–0x43 and 0x72 draw (seven callers) | verified |
| 0x0C00A596 | `mov` r12 | 50 | 36 | box 145 h in the same strip. The image is 44 rows; stock passes 50, a clip larger than the image | verified |
| 0x0C00A6B8 | `mov` r13 | 61 | 73 | frame 159 h in 0x0C00A670 | verified |
| 0x0C00A6C8 | `movi20` r13 | 137 | 129 | frame 159 y in 0x0C00A670 | verified |

- **0x0C00A670 has no static caller.** No `bsr`/`jsr` reaches it and no aligned word in the
  image holds its address. It may be dead code, or it may be reached by a computed branch.
  [verified absence of a static reference; that it is dead: inferred]
- **Box 145 in state 2.** Patch C rebuilds image 145 at 36 rows (44 − 8) and passes h = 36.
  From §6 we would carry the stock relation (clip 50 for a 44-row image) as 42. Both draw the
  whole image. We record **36**, matching the rebuilt image, and flag it here as the one place
  where §6 alone does not fix the value. [design]
- **Decision for S2b (maintainer).** Patch C compacts the meter on every page. Our engine owns
  only frames 0x20/0x21 (rule P0, `scope_layouts.md` §7.11). Two options:
  - **(a) Keep the other pages stock.** The 38-row meter images stay in the image for state 1,
    so this is free.
  - **(b) Make the strip follow the state.**

  We recommend (a). **Caveat:** the meter routine 0x0C014EBE is shared by both callers
  (0x0C00A666 in the strip, 0x0C00ADB6 in the main screen) [verified]. With option (a) the engine
  must call its own meter routine, or select the style before calling the stock one, so other
  pages keep the stock constants.

### 3.3 Literal-pool words (17) and descriptors (3)

All stock values match [verified]. In state 2 each value is **an address the engine allocates**,
not a geometry number, so the column below says what must be there rather than a number.

| address | stock | read by | what state 2 needs | tag |
|---|---|---|---|---|
| 0x0C015FC8 | 0x0C318A76 | WATER FALL spectrum painter (0x0C015DB6, 0x0C015DD6, 0x0C015E56, 0x0C015E60) | a 20-row spectrum buffer. It cannot stay: 50 waterfall rows from 0x0C3146B8 run to 0x0C31BB84, over the stock spectrum buffer | verified |
| 0x0C015D48 | 0x0C374888 | SPECTRUM painter (0x0C015B72, 0x0C015B92, 0x0C015C12, 0x0C015C1C) | a 71-row buffer: 42 458 bytes, more than the stock 59 rows | verified |
| 0x0C015D54–0x0C015D6C (7) | 0x0C0E4874, 0x0C0E4F1C, 0x0C0E55C4, 0x0C0E5C6C, 0x0C0E6314, 0x0C0E69BC, 0x0C0E3F80 | WATER FALL painter sprite select (menu 117 colour) | 20 × 20 sprites (§7.6 builder) | verified |
| 0x0C015AC4–0x0C015ADC (7) | 0x0C08D000, 0x0C08EB4C, 0x0C090698, 0x0C0921E4, 0x0C093D30, 0x0C09587C, 0x0C08B4B4 | SPECTRUM painter sprite select | 71 × 71 sprites | verified |
| 0x0C015D38 | 0x0C08B4B4 | SPECTRUM painter, default sprite (0x0C015AE0) | as above | verified |
| descriptor 0x0C26939C | type 12, 299 × 59, buffer 0x0C374888 | copied to RAM 0x0C37D25C | h 71, the new buffer | verified |
| descriptor 0x0C2693B4 | 299 × 29, 0x0C3146B8 | | h 50, same buffer | verified |
| descriptor 0x0C2693CC | 299 × 29, 0x0C318A76 | | h 20, the new buffer | verified |

- **The descriptor size field is not h × 598.** All three descriptors hold size 0x89D2 = 35 282
  (59 rows), including the two 29-row ones. Patch C writes h × 598. Whether the blitter reads
  the size of a type-12 image is unknown, so the engine should write h × 598 like Patch C.
  [size values verified; blitter use of size: unverified]
- **Patch C changes neither the waterfall buffer pointer (0x0C016000) nor the sprite resampler
  inputs.** Its sprites are nearest-neighbour resamples of the stock sprites. Our §7.6 builder
  replaces that with the gradient-plus-cap rule. This differs from Patch C by design and does not
  change any site value. [design]

## 4. State 2 geometry, derived from §6 and checked

| element | stock | state 2 | rule | tag |
|---|---|---|---|---|
| meter | 314 × 38 at (3, 90) | 314 × 30 at (3, 90), rows 90–119 | row maps (§6) | third-party layout, values derived |
| box 124 | (0, 87) h 115 (to y 201) | h **118** (to y 204) | box bottom = frame bottom + 3 | third-party value, matched |
| R/T markers | y 129 | y 121 | frame y − 8 | matched |
| frame | y 137, H 61 | y 129, H 73 (to y 201) | | matched |
| WATER FALL spectrum | y 138, S 29 | y 130, S 20 | frame y + 1 | matched |
| waterfall | y 168, W 29 | y 151, W 50 | spectrum y + S + 1; H = S + W + 3 | matched |
| SPECTRUM | y 138, N 59 | y 130, N 71 | N = H − 2 | matched |
| centre lines | y 138, h 59 | y 130, h 71 | = SPECTRUM buffer | matched |
| off-span arrows | y 140 | y 132 | frame y + 3 | matched |
| span labels | y 187 | y 191 | frame y + H − 11 | matched |
| touch | (2, 137, 315, 60) | (2, 129, 315, 72) | the frame, inclusive | design (S1 table) |

- **Box 124 height.** Patch C computes it as `115 + (frame_y + H + 3 − 202)`. Applied to stock,
  that gives 114, not 115, so the formula is not "the stock rule moved". The stock box ends 4
  rows below the frame; Patch C's ends 3 rows below. The difference is one row of box background
  above the soft keys. We keep 118 (bench-tested by M0OAI), and the model's invariant only
  requires that the box covers the frame and ends above y 206. [verified arithmetic]
- **The y 201–205 clear does not erase state 2.** 0x0C00AC28 fills (0, 201)–(320, 205) first,
  then draws box 124, the meter, 0x0C01518A (scope) and 0x0C014EBE. So frame row 201 and the box
  rows to 204 are drawn after the clear. [verified, call order]
- **Box 124 art at 118 rows.** Rows 100–109 of the stock image are identical, so Patch C repeats
  row 100 three times: rows 0–109, then row 100 × 3, then rows 110–114. Box 145: rows 4–39 are
  identical, so it drops 8 interior rows (rows 0–9, then 18–43). Both claims checked with our
  decoder. [verified]

## 5. How Patch C builds its 30-row meter (the row maps)

The meter art is the 12 images 136–141 (backgrounds, type 1) and 126, 129, 134, 135, 142, 143
(bars, type 10), all 314 × 38. Patch C drops **8 of 38 rows** with **two row maps**, one per
column band, and joins them.

- **Label column, x 0–39:** drop rows {0, 1, 2, 17, 20, 35, 36, 37}.
- **Scale area, x 40–313:** drop rows {0, 11, 13, 17, 20, 26, 28, 37}.

Columns 38–41 are blank in every row of all 12 images, so the two bands can drop different rows
without a seam [verified with our decoder]. These sets are **parameters**, so the patch set can
hold our own TOML row map, with the same or different rows, and `ft991a.tft_images.RowMap` with
two `Band`s applies it at build time to the user's stock file. No Yaesu pixels are committed.

What we checked with our decoder on the stock image [verified]:

- In every one of the 12 images, the rows dropped from the label column are blank (0 or the key
  0xF81F) for x < 40.
- In the 6 bar images, rows 16–21 (the bar zone) are identical, so dropping rows 17 and 20 loses
  nothing.
- **In the 6 background images, the scale map is lossy.** Some dropped scale rows are neither
  blank nor a copy of a neighbouring row: row 11 in images 136, 137, 139 and 141; row 26 in 136,
  139 and 141; row 28 in all six except 136. These rows lie in the scale text and ticks (rows
  1–14 upper scale, 23–36 lower scale; their layout description). So state 2 thins a row of
  some glyphs. M0OAI bench-tested it as readable. [lossiness verified; readability third-party]
- Overlays 144 and 131 lose rows 17 and 20, which are blank in them, and column 35 is blank.

An S2b row map of our own could prefer duplicate rows where they exist. That is a bench
decision, and the TOML makes it a data change.

## 6. Redraw on a layout switch

Question from `scope_layouts.md` §7.2: which stock flag forces a full main-screen redraw?

**Finding: no flag is needed. The stock TFT redraws the whole main screen periodically,
whether or not anything changed.** A layout switch therefore takes effect on the next period.

- **Dispatcher.** The dispatcher 0x0C007778 handles message 0x1234 (in r5) at 0x0C0077EA
  [verified]. That r4 is a window or task handle is inferred: it is passed on to the timer
  calls below.
  - It reads the current screen-frame ID with 0x0C01A66C (the byte at 0x0C37D30C) and keeps a
    copy at 0x0C31CE34.
  - For ID 0x20 **and** for 0x21 it calls 0x0C00873C. That returns 0 only when the word at
    0x0C374874 is 2 (set by 0x0C008734, on message 0x1235 at 0x0C007DFE; set to 1 by 0x0C00872C
    at 0x0C007CC0).
  - On 0 it calls **0x0C008A04**.
  - Other frame IDs call their own whole-screen routine the same way.
  - Every message path ends at 0x0C0080CA, which calls 0x0C0279E4 with the full screen
    (0, 0, 320, 240) and then 0x0C0279C0.
- **0x0C008A04 draws everything** [verified].
  - It draws the header (0x0C009562). Then, by common byte 0 (frame byte 1, the lower page),
    0x0C009B50, 0x0C00A082, and the soft keys 0x0C00AA28 or a lower page.
  - Then, only if 0x0C019D02(0x21) is non-null, it calls 0x0C00AC28: the clear of y 201–205,
    box 124, the meter background, the scope 0x0C01518A → 0x0C01584C, and the meter
    0x0C014EBE.
  - There is no "changed" test anywhere on this path.
- **Message 0x1234 is a periodic timer** [verified].
  - 0x0C045CA8(window, id, period) fills a 10-entry, 28-byte timer table at 0x0C380004. Its
    fields: active byte, start time at +4, id word at +12, window at +16, message at +20,
    period at +24.
  - 0x0C007F6C arms id 0x1234 with period 40, in the handler of timer 0x1239 (after it kills
    0x1239 and arms 0x1238 with 15).
  - The timer service 0x0C046066 posts the message through 0x0C028BAA when
    `now − start ≥ period`, then stores the new start time. The entry stays active, so the timer
    repeats.
  - No code kills 0x1234: the only immediates 0x1234 are the compare at 0x0C007796 and the
    arming at 0x0C007F6C.
- **[inferred]** The period of 40 is in the timer service's time unit (0x0C01E364). If that
  unit is 1 ms, the main screen is redrawn at 25 Hz. **[unverified]** The unit itself.
- **[inferred]** 0x0C0279E4 / 0x0C0279C0 present a back buffer. A whole-screen redraw every
  period would flicker otherwise. This does not affect the finding.

**What S2b does on a switch.**

1. The S1 tap hook (or the frame 0x21 menu value) writes the state byte 0x0C001B80.
2. The engine notices the change at its next entry and rebuilds what is cached: the
   descriptors at 0x0C37D25C, the composed frame image, the fill sprites. It clears the shared
   scope buffer and resets the trace accumulators.
3. The next 0x1234 tick redraws the whole main screen with the new record. Box 124 is redrawn
   over y 87 to the box bottom first, so no pixels of the old layout survive in y 87–205.
   [verified for states 1 and 2, whose boxes reach y 201 and y 204; S3's hidden-meter states
   must also clear y 87 to the box top]

Nothing has to call 0x0C008A04 directly; calling it from the touch path is not advised, since
that path runs from the touch driver, not the window's message loop [inferred]. The latency is
at most one timer period. The bench check is: tap, and the new layout appears with no visible
delay.

**The painters are separate.** Our ISR hook at 0x0C001180 calls the painters 0x0C015A12 and
0x0C015C54 per sweep, outside the redraw. They must read the same record. Switching between two
sweeps keeps a painter and a blit from using different heights. [design; the ISR path is
verified in `display_options.md` §13]

## 7. The engine's blit hook (S2b piece b1) [verified]

Every frame, buffer, label, marker, meter and box site of §2 that is not a painter or scroll
loop count (26 sites), and the six overlay sites of §3.1, is an **argument of one stock blit**.
This lets the engine change them without rewriting the routines that set them. All facts
below are from static reading of the stock TFT V02-00 image.

- **The blit 0x0C025A00** takes r4 = context, r5 = a pointer to an image cell, r6 = x,
  r7 = y and three stacked words: @r15 = w, @(4,r15) = h, @(8,r15) = a flag. It reads
  them at @(36,r15), @(40,r15), @(44,r15), after saving r10-r14, PR (`movmu.l`) and MACL.
  [verified]
- **It does not read r0-r3 as inputs.** It writes r1 (0x0C025A12) and r2 (0x0C025A18)
  before its first exit (0x0C025A2E), and r7 at 0x0C025A0C. r3 is not written on its
  early exits, and r0 is not written before the first call inside it. So a caller sees r0
  and r3 as it left them. [verified]
- **21 calls carry the sites.** They go through seven literal-pool words, all holding
  0x0C025A00: 0x0C00AD28, 0x0C00AF24, 0x0C015004, 0x0C015340, 0x0C0154DC, 0x0C015828 and
  0x0C015AB0. Every one of the 31 loads from those words is followed by `jsr/n` through
  the loaded register, so changing a word redirects only calls to the blit. [verified]
- **Where each site lands.** A forward model of the instructions between each site and its
  call (`tools/display/layouts.py`, `trace_call`) shows which argument each site sets:
  r7 (y), the last push (w) or the push before it (h). For example, frame h 0x0C015902
  is h and frame y 0x0C015914 is y. The table `BLIT_CALLS` lists all 21 calls. The model
  stops on any instruction it does not know. [verified on firmware by
  `tests/test_layouts_model.py`]
- **`jsr/n` has no delay slot.** PR is the call's address + 2, so the return address
  identifies the call site. [verified: SH-2A instruction set; the 21 return addresses are
  distinct]

**The hook.** The engine points the seven words at its own routine at 0x0C001C40. It is our
own code (`hook_asm`).

1. It finds the call by PR in a table of 21 entries.
2. For the current state it writes y into r7, and w and h into @r15 and @(4,r15). The value
   0xFFFF leaves the stock argument.
3. It then jumps to 0x0C025A00. It uses only r1-r3, and loads r3 with the blit address
   before the jump, as the stock caller did. It leaves r0, PR, MACL and r4-r6 alone.

A call that is not in the table goes to the blit with every register and stack word as stock
left it, except r1, r2 and T, which the blit overwrites before any exit. The table holds, for
each state, the values of `all_site_values(record)`. For state 1 these are the stock
immediates: the test reads each one from the image. **So with state 1 every argument is the
stock value, and the blit draws exactly what stock draws.**

- **Only the seven words lead in, and the PR match is exact.** In the image built with S1 and
  `tft-waterfall`, the only words equal to 0x0C001C40 are the seven literal-pool words, and no
  `bra`/`bsr` lands in the hook. Every way in is a `jsr/n` after a load from one of them,
  so PR is one of 31 exact return addresses. The table matches PR with `cmp/eq` against 21
  of them, and the other 10 differ from all 21. No other code, including `tft-waterfall`'s
  ISR hook, can reach the hook. [verified, `test_layouts_model.py`] The hook keeps no
  state, so an interrupt that arrives while it runs leaves it correct, provided the ISR
  restores the registers it uses, as any ISR must for the stock code too. [inferred]
- **The stack depth never changes.** The hook writes only @r15 and @(4,r15), and only for an
  argument `trace_call` found the call itself pushing, as its last or second-to-last push,
  with no other r15 change before the `jsr/n`. The hook never pushes, pops or adjusts r15.
  [verified, `test_layouts_model.py`]
- **The state byte 0x0C001B80 is inferred writable.** It lies in the pad inside the image
  span, and no static route confirms that the span is RAM. The loader that copies the image
  is not in our files, no stock variable lies in the span (`_INITSCT` places .data and BSS
  from 0x0C2A0010 up), and the application never sets up the memory controller. If the byte
  cannot be written, a tap changes nothing and the radio stays stock: a safe failure. The S2
  bench procedure makes this an early gate. [inferred]

The painters' and the waterfall line painter's scroll row counts (§2, 20 sites) and the bar-zone clear
(§3.1, two sites, arguments of 0x0C03740C) are not blit arguments. They come in a later
piece.

## 8. The engine's painters (S2b piece b2a) [verified]

**What the two stock painters do.** This is read statically from stock TFT V02-00, and the
differential test below checks it.

- **SPECTRUM 0x0C015A12 and WATER FALL 0x0C015C54 are the same routine with different
  constants.** [verified] Each is entered with r4 = the level bytes and r5 = the column
  index, and does the following:
  1. It reads v = r4[r5].
  2. It calls 0x0C019D02(0x21) for the frame-0x21 record. Byte 15's high nibble (menu 117
     colour) picks one of six sprites when it is 1-6. Otherwise, or with no record, it uses
     the default sprite.
  3. It sets the column variable X to 0 when r5 ≤ 0 or X ≥ 299.
  4. It sets the level variable to L = floor(N·v/255) − 1, clamped to 0..N−1. The division
     is the magic multiply 0x80808081 with `shad` −7.
  5. It paints column X. Row r takes sprite pixel (r·N + L), and the key 0xF81F becomes 0,
     into buffer + r·598 + 2X.
  6. It increments X. If X < 299 and r5 is odd, it paints a second column with the same L
     and increments X again.

| constant | SPECTRUM | WATER FALL |
|---|---|---|
| rows N (also the sprite stride) | 59 | 29 |
| buffer | 0x0C374888 | 0x0C318A76 |
| column variable X | 0x0C31CE6C | 0x0C31CE74 |
| level variable L | 0x0C31CE68 | 0x0C31CE70 |
| default sprite | 0x0C08B4B4 | 0x0C0E3F80 |
| sprites 1-6 | pool 0x0C015AC4-0x0C015AD8 | pool 0x0C015D54-0x0C015D68 |

**Our painter.** It replaces both, at 0x0C001D90, and is our own code (`paint_asm` in
`tools/display/layouts.py`).

- Each stock entry is overwritten by `r1 = that painter's parameter blocks; jump`. The
  SPECTRUM entry is 2 mod 4, so it gets a `nop` first. Every caller therefore reaches the
  new painter unchanged, including `tft-waterfall`'s ISR hook at 0x0C001180 and its
  0x0C0159E4 patch, with none of `tft-waterfall`'s bytes touched.
- It selects the block for the state byte. A value not below the state count selects
  state 1.
- A **parameter block** is 48 bytes:
  - N and the sprite stride S (two u16);
  - buffer, &X, &L and the default sprite;
  - six sprites;
  - a column map (u32 each; 0 means the level is the sprite column).
- Only state 1 exists in this piece. Its blocks hold the stock constants above.
- **The stock arithmetic is kept exactly.** The level formula, the clamps, the X reset and
  wrap at 299, the key test, and the FPSCR mask after the frame lookup (`and` 0xFFE7FFFF,
  as stock does) are all the same. The painter saves r8-r14, PR, MACH and MACL, as stock
  saves r12-r14, PR, MACH and MACL.

**Proof: differential emulation** (`tests/golden/test_scope_painters.py`, using our
interpreter `tests/sh2a_emu.py`). This is the `docs/PROGRAM.md` phase 3d gate. The stock
image and the image built with S1, S2 and `tft-waterfall` run from each painter's entry
on the same inputs:

- every level 0-255;
- column indices −1, 0, 1, 2 and 7;
- X at 0, 150, 297, 298, 299 and 400;
- no frame record, and styles 0-15.

The frame lookup is a stub that both runs share. Each run must leave every byte outside
the stack, r8-r15, MACH, MACL and FPSCR identical. [verified]

**For WS10 (faster painters).** The painters now live at one entry, 0x0C001D90, and take
every constant from a parameter block. A faster painter should replace that routine and
keep the r1 block interface, not patch the stock bodies, which are no longer reached. The
stock entries 0x0C015A12 (18 bytes) and 0x0C015C54 (16 bytes) belong to this set. The
differential test above compares any replacement with stock.

## 9. The waterfall line painter and the engine's scroll (S2b piece b2b) [verified]

**The stock routine 0x0C015E98** is the waterfall **line painter**. It is entered with
r4 = level bytes and r5 = index, like the two scope painters. I read it statically; the
differential test below checks it. [verified]

1. It reads v = r4[r5] and calls 0x0C019D02(0x21). The **low** nibble of frame byte 15
   picks one of seven palettes (pool 0x0C015FD8-0x0C015FF0: 0x0C0E4628 … 0x0C0E4820),
   otherwise the default 0x0C0989CC.
2. **When r5 ≤ 0 it scrolls the waterfall down one row.** It zeroes 0x0C37D2C4 and
   0x0C37D2C8. Then, for i = 0..27, it calls the copy routine 0x0C01DEFC with
   dst = 0x0C3146B8 + (28 − i)·598, src = dst − 598 and length 598. That is bottom-up:
   row 27 → 28 first, row 0 → 1 last. The call is `jsr/n` through the literal at
   0x0C016004, and its return address is 0x0C015F78. These are the four scroll sites of
   §2 (28 = wf_h − 1).
3. It then quantises v to 29 palette levels (0x0C015F8E onwards; `tft-waterfall` replaces
   this stretch, 0x0C015F88 + 12) and draws row 0 from the palette.

`tft-waterfall` patches this routine: its level code at 0x0C015F88 and its palette literals
at 0x0C015FD8 + 32. **So the engine does not replace the routine.** It changes only the
copy call.

- **The copy routine 0x0C01DEFC** is a memmove (r4 = dst, r5 = src, r6 = length; it returns
  dst). Its first instruction writes r2, and its first branch's delay slot writes r7 from
  r4. On the paths a 598-byte copy takes, r0 and r1 are written before they are read.
  [verified, static]
- **The literal 0x0C016004 is loaded once**, at 0x0C015F74, by the `mov.l` before the
  `jsr/n @r3` at 0x0C015F76. In the built images, the only word equal to the hook address is
  that literal. [verified, `test_scope_scroll.py`]

**Our scroll hook** at 0x0C001EF0 is our own code (`scroll_asm`, 144 bytes plus a 4-byte-per-
state table of waterfall rows). The literal now points at it.

- **For the stock height (29, state 1)** it uses only r3 and r7, then jumps to the copy
  routine with r3 = 0x0C01DEFC, exactly as the stock caller left r3. So state 1 is the stock
  call by construction.
- **For another height (state 2, piece c)** it recognises the line painter's call by all of
  these together:
  - PR = 0x0C015F78;
  - length 598;
  - src = dst − 598;
  - dst a row of the buffer.

  On the first, bottom call (dst = row 28) it copies rows N − 2 down to 0, one row down,
  bottom-up like stock. The 27 later calls return at once with no side effect. Any call it
  does not recognise goes to the copy routine.

**Proof** (`tests/golden/test_scope_scroll.py`, our interpreter `tests/sh2a_emu.py`): the
`docs/PROGRAM.md` phase 3d gate.

- **The differential runs.** Two pairings are compared: stock against S2 alone, and
  `tft-waterfall` alone against S1 + S2 + `tft-waterfall`. Each pair runs the line painter
  on the same inputs:
  - levels 0, 1, 9, 100, 200 and 255;
  - index −1, 0, 1 and 2 (both the scroll and the plain branch);
  - no frame record, and all 16 palette nibbles.

  The waterfall buffer is pre-filled with a pattern. The frame lookup and the copy routine
  (as memmove) are stubs shared by both sides. Each pair must write the same bytes and leave
  r8-r15, MACH, MACL and FPSCR the same.
- **The state-2 path**, with a test-only 50-row table entry:
  - it makes exactly 49 copy calls, bottom-up, so rows 1-49 take rows 0-48 and row 50 is
    untouched;
  - later stock calls return with no write;
  - calls that are not recognised (another PR, src, length, row 0 or a row below 28) reach
    the copy routine. [verified]

## 10. Piece (c) brief (for the next agent)

This section is self-contained. Read §6-§9 and `scope_layouts.md` §6-§7 first.

**Where things stand.** The PRs stack in this order:

| PR | piece | content |
|---|---|---|
| #128 | S2a | the site table, the record format and the host model |
| #134 | (a) | the repack of frames 825-832 and 27 derived state-2 images |
| #136 | (b1) | the blit hook at 0x0C001C40 and its table at 0x0C001C90 |
| #139 | (b2a) | one painter at 0x0C001D90 with parameter blocks at 0x0C001E90 and 0x0C001EC0 |
| this PR | (b2b) | the scroll hook at 0x0C001EF0 and its rows table at 0x0C001F80 |

Branch (c) from the b2b branch; never rebase or force-push. Pad space left:
0x0C001F84-0x0C001FFF (124 bytes). Code may also go in the freed block, which is only read,
but **buffers may not** (rule below).

**What (c) must do.** Every table generator in `tools/display/layouts.py` takes a list of
layouts. Change `STATES[:1]` to `STATES[:2]` in the patch set and add the state-2 values.

1. **State-2 records and values.**
   - `hook_table(STATES[:2])`: the values come from `all_site_values(STATE_2)`, which already
     exists and is tested.
   - `painter_params` for state 2: rows 71 (SPECTRUM) and 20 (WATER FALL), and a sprite
     stride of 59 or 29, because the sprites stay 59 or 29 columns wide.
   - The sprites become the derived row-map images. Their data pointers are the derived
     headers' data addresses, so add 14 `[[image]]` row maps of the 14 sprite images:
     - 71 × 59 for SPECTRUM, and 20 × 29 for WATER FALL;
     - first check that the 14 stock sprites are image-table images (find them by data
       address) [unverified]. If they are not, a derived image needs another source form.
   - Add a column map (one byte per level, `round(L·(cols−1)/(N−1))`) in the pad or the
     freed block.
   - `scroll_rows(STATES[:2])` gives 29 and 50.
   - Change `mov #1` (the state count) in each asm generator to 2.
2. **Image substitution.** In state 2 the blit hook must also swap r5, the image cell, for
   the derived cell:
   - frames 825-832 and 159 → the 73-row frames;
   - meter images → the 30-row ones;
   - overlays 144 and 131;
   - box 124;
   - centre lines 152 and 167.

   The cells are the `[[image]]` addresses in `scope-layout-s2.toml`. Extend the hook entry
   with a per-state "cell map" pointer, or add a separate (stock cell → derived cell) table
   that is searched only when the state is not 1. Keep state 1 a pure pass-through and prove
   it again with the b1 tests. Box 145 (36 rows in state 2) is not among the b1 calls, so
   first find where the main screen blits it [unverified]. The other screens' meter and
   boxes stay stock (WS8 decision).
3. **The descriptor rewrites at 0x0C37D25C.** These are three RAM descriptors (SPECTRUM,
   WATER FALL, WF-mode spectrum: type 12, 299 wide) holding h, size and buffer.
   - On a state change, rewrite h (71, 50, 20), size = h·598 (§3.3; Patch C writes h·598,
     and whether the blitter reads the size is **unverified**) and the buffer pointers.
   - Where to do it: in the painter entry or the blit hook, when the state differs from a
     "last state" byte. That byte needs writable memory. Use a byte in stock-written RAM, or,
     to avoid needing one, recompute and write the three descriptors on every frame blit in
     0x0C01584C. They are idempotent writes into verified RAM.
4. **The buffer map, in stock-written RAM only** (verified writable; the pad and the freed
   block are only inferred). The stock buffers are:
   - A = 0x0C3146B8, 29 rows (17 342 bytes): the waterfall;
   - B = 0x0C318A76, 29 rows: the WF-mode spectrum, contiguous with A (0x0C3146B8 + 29·598 =
     0x0C318A76) and running to 0x0C31CE34;
   - C = 0x0C374888, 59 rows (35 282 bytes): the SPECTRUM buffer.

   A + B together are 58 rows (34 684 bytes). State 2 needs a 50-row waterfall plus a
   20-row spectrum (70 rows, 41 860 bytes) in WATER FALL mode, and a 71-row SPECTRUM
   (42 458 bytes) in SPECTRUM mode. **Neither fits in its stock area alone:** 70 > 58, and
   71 > 59.
   - The two modes are never shown together. If the WATER FALL buffers A + B (58 rows) and
     the SPECTRUM buffer C (59 rows) are free in the other mode, a mode change could share
     them. But A + B and C are not contiguous, so neither 70 nor 71 rows fits in one
     stretch.
   - **Open question with numbers:**
     - (i) What lies between 0x0C31CE34 and 0x0C374888 (0x57A54 bytes)? Is any of it
       provably unused?
     - (ii) Can the painters write a buffer in two pieces? The blitter reads a type-12
       descriptor as one image, so no.
     - (iii) Can the blitter's descriptor point at a buffer whose rows wrap? No.
   - So **state 2 as designed does not fit in verified-writable RAM** unless (i) finds space.
     Report this to WS8 before writing (c)'s buffer code. A fallback is a smaller state 2
     (for example 58-row WATER FALL: a 20-row spectrum plus a 38-row waterfall), or waiting
     for the bench to verify that the freed block is writable.
5. **A 2-state cycle in S1.** The filter at 0x0C001C00 (`scope-layout.toml`) advances the
   state with `and #3`. For S2 it must be modulo 2.
   - Add a patch in `scope-layout-s2.toml` that changes that byte (`c9 03` → `c9 01`). The
     two sets would then overlap at that byte, which the build refuses.
   - So either move the change into `scope-layout.toml` (S1, still in review), or have the
     engine treat state byte values ≥ 2 as state 1, which every generator already does
     (`cmp/hs` → 0). The second option needs no change: taps then cycle 1, 2, 1, 1, ….
     State 3 and 4 slots look like state 1 until S3. Decide with WS8.
6. **A redraw on switch.** The next periodic tick of timer 0x1234 redraws the screen (§6,
   verified). On a switch, clear the waterfall buffer and reset tft-waterfall's trace
   accumulators at 0x0C001804. That memory is the pad, so its writability is inferred; the
   failure is cosmetic.
7. **A bench procedure** (`docs/bench/scope-layout.md`, S2 section, with explicit "Needs
   first" items for WS9's PLAN.md):
   - Needs first: S1's tap-cycle step.
   - **Early gate:** "tap cycles layouts; if nothing changes, stop: the pad is not
     writable; report". The state byte 0x0C001B80 is inferred writable, as in §7.
   - Then check: state 1 looks identical to stock (compare photos); state 2 geometry
     matches §4; the switch takes effect within one redraw period (the timer unit is
     unverified, so measure it); both scope modes work; menu 117 colours work; TX is
     unchanged; the bar-zone clear is right.
   - Note the known cosmetic loss in rows 11, 26 and 28 of the meter backgrounds.
8. **The bar-zone clear (two sites, arguments of 0x0C03740C at 0x0C015144/0x0C01513C)**
   still needs a hook for state 2's meter (`meter_style_sites`, §3.1). Use the same pattern
   as b1: find the literal word that calls 0x0C03740C there, check that it is used only by
   jsr/n calls, and write r6 and the stacked value by PR.
9. **Pins and tests.** Update the golden pins (README and
   `tests/golden/test_scope_layout_s2.py`) and the T7 image count. Extend the differential
   tests so that state 1 still matches stock with two states present (set the state byte to
   0 and to ≥ 2). Add state-2 tests against host models (`site_values`, row maps, a 50-row
   scroll).

**Unverified items (as of b2b).**
- The pad and the freed block are writable at run time (inferred). This affects the state
  byte, tft-waterfall's settings and 0x0C001804.
- Whether the blitter reads a type-12 descriptor's size.
- The timer 0x1234's time unit.
- Whether 0x0C31CE34-0x0C374888 holds any unused space (item 4).
- How the state-2 meter and frame look on the panel (bench).

## 11. Open items

- The timer unit, and therefore the redraw period: unverified (bench: time to the new layout
  after a tap).
- Whether the blitter uses a type-12 descriptor's size field: unverified. Write h × 598.
- Box 145 at 36 or 42, and the other pages stock or compact (option (a) recommended): for the
  maintainer.
- A lossless or different scale row map for the background images: bench decision, data only.

## 12. Piece (c): buffer fit for state 2 (the blocker) [mixed; tagged per line]

Static reading of stock TFT V02-00. Rows are 598 bytes (299 RGB565 pixels). The question
from §10 item 4: where can state 2's scope buffers live, using only RAM that stock code is
verified to write?

### 12.1 Every mode writes every buffer: the painters are not mode-gated [verified]

- The IRQ1 renderer 0x0C0159E0 calls all three painters for every sweep point, with no
  mode test: SPECTRUM 0x0C015A12 (writes C), WATER FALL spectrum 0x0C015C54 (writes B) and
  the line painter 0x0C015E98 (writes A) (`display_options.md` §13). `tft-waterfall`'s
  hook at 0x0C001180 also calls both spectrum painters with no mode test.
- So on stock, all three buffers are live in both scope modes. Only the blit chooses: the
  routine 0x0C01584C tests bit 6 of byte 0 of the frame-0x21 record (`bld #6` at
  0x0C015856). With bit 6 set it blits frame 825-832, the WATER FALL spectrum (cell
  0x0C37D2AC) and the waterfall (cell 0x0C37D2A8). With bit 6 clear it blits frame 159 and
  the SPECTRUM buffer (cell 0x0C37D2A4).
- That record is the same one the painters fetch. The chain is: 0x0C008A04 takes
  r5 = 0x0C019D02(0x21), then 0x0C00AC28 (r12 = r5), then 0x0C01518A (r4 = r12), then
  0x0C01584C (r4 = r14). [verified]
- The column and level variables 0x0C31CE68-0x0C31CE74 are loaded only inside the two
  stock painters. [verified, literal census]

**Consequence.** State 2 cannot share buffers between modes unless our painter (b2a) stops
painting in the mode that does not show it. That gate is cheap: the painter already holds
the frame-0x21 record after its lookup. Every option below needs it. Piece (c1) adds it
(§13). The line painter is stock and stays ungated. It writes row 0 of A on every point
and, through our scroll hook, rows 1 to W − 1 when it scrolls.

### 12.2 Question 1: separate buffers in WATER FALL mode, so WATER FALL mode fits [verified]

- In WATER FALL mode the spectrum and the waterfall are **two descriptors, two cells and
  two blit calls**: the cells at 0x0C37D2AC and 0x0C37D2A8, the calls returning at
  0x0C01594C and 0x0C015974. They point to two RAM descriptors, at 0x0C37D28C and
  0x0C37D274, in .data. [verified: the ROM image of the cells at 0x0C2693E4-0x0C2693EC,
  the loads at 0x0C015934 and 0x0C01595C]
- Each descriptor is 24 bytes:
  - type 12 and width 299 at +0 and +2;
  - height at +4, which 0x0C052C30 reads (`mov.w @(4,r13)`, 0x0C052D14);
  - size at +12;
  - buffer at +16, which the blit reads at 0x0C025A9E.
  [verified]
- The waterfall's base cannot move. The stock line painter writes row 0 and computes its
  scroll rows from the literals 0x0C016000 and 0x0C01622C (both 0x0C3146B8).
- So the WATER FALL mode map with the gate is:

| buffer | where | rows | bytes | end | tag |
|---|---|---|---|---|---|
| waterfall (W = 50) | A, from 0x0C3146B8 | 50 | 29 900 | 0x0C31BB84 (≤ 0x0C31CE34) | verified writable: stock writes A and B |
| spectrum (S = 20) | C, from 0x0C374888 | 20 | 11 960 | 0x0C377740 | verified writable: stock writes C |
| (free) | A+B rows 50-57 | 8 | 4 784 | 0x0C31CE34 | |

- **WATER FALL mode fits**, provided the SPECTRUM painter is gated off in WATER FALL mode,
  because C now holds the 20-row spectrum.
- The C rows 20-58 left over hold stale SPECTRUM rows. They are never blitted in this
  mode.

### 12.3 Question 2: no usable 42 458-byte range in 0x0C31CE34-0x0C374888 [refs verified; roles inferred]

- **Method.** I collected every value in BSS and .data (0x0C2A0010-0x0C3B3ED0) that stock
  code loads with a PC-relative `mov.l` (code 0x0C000000-0x0C08B000). I added every aligned
  word of the ROM .data image (0x0C260920-0x0C2A0010) that holds such a value. That gives
  1 019 distinct bases. Computed addresses reach their objects from these bases (gbr
  bases, `@(disp,Rn)`, indexed arrays).
  - A gap between two bases is usable only if the object at the lower base is shown to
    end before the gap.
  - The same scan over the whole image (image data included) adds only coincidental words
    inside pixel data.
- **The gap 0x0C31CE34-0x0C374888 (359 508 bytes)** is, in address order:

| range | bytes | what | tag |
|---|---|---|---|
| 0x0C31CE34-0x0C323AFC | 27 848 | scope state, screen variables, arrays; densely referenced; the largest stretch between two bases is 16 000 bytes (0x0C31FC7C-0x0C323AFC) | refs verified |
| 0x0C323AFC-0x0C323C8C | 400 | drawing-surface records (0x0C323B4C: 320 × 240, stride 640, 16 bpp, buffer 0x3C080000), set up by 0x0C0496DE | verified |
| 0x0C323C8C-0x0C34948C | 153 600 | = 320 × 240 × 2: the second surface's pixel buffer (stored at record + 168 by 0x0C0497AE) | size and pointer verified; that it is a live screen surface: inferred |
| 0x0C34948C-0x0C36EC8C | 153 600 | = 320 × 240 × 2: another 320 × 240 buffer (stored at record + 232 by 0x0C04981E) | size and pointer verified; role inferred |
| 0x0C36EC8C-0x0C3747E0 | 23 380 | structures: 0x0C36EC8C (51 loads), two 10 244-byte objects at 0x0C36F5B4 and 0x0C371DB8, 0x0C3745BC | refs verified |
| 0x0C3747E0-0x0C374888 | 168 | .data variables (0x0C374874 = the 0x1234 gate word of §6) | verified |

- **No range in the gap qualifies.** Apart from the two 153 600-byte surfaces, no
  unreferenced stretch reaches 42 458 bytes; the largest is 16 000 (26 rows). The surfaces
  are full-screen pixel buffers whose contents a screen needs, and I found no proof that
  either is idle on the scope main screen. Using one would rest on an inference.
- **The rest of BSS** has one larger unreferenced stretch, 0x0C2A34CC-0x0C30B5F0
  (426 276 bytes). It is not free. A table at 0x0C06E7A0 (loaded at 0x0C005A9A) lists 17
  pools: 0x0C2A3530 + 0x8000 × 4, 0x0C2C3530 + 0x10000 × 3, 0x0C2F3530 + 0x8000 × 3,
  nine of 0x20, and 0x0C30B610 + 0x8000. Together they tile 0x0C2A3530-0x0C313610.
  [table verified; that they are kernel pools or task stacks: inferred]
- **C cannot grow.** Below it sit 0x0C374884 and the other .data variables. Above it,
  0x0C374888 + 59 × 598 = 0x0C37D25A, and the descriptors start at 0x0C37D25C. **A + B
  cannot grow either:** 0x0C314694 and 0x0C314664 lie just below A, and 0x0C31CE34 (the
  frame-ID copy) just above B. [verified]

### 12.4 Options for SPECTRUM mode (71 rows, 42 458 bytes, one contiguous buffer)

In SPECTRUM mode, with the gate, the line painter still writes A rows 0-49, the WATER
FALL spectrum painter is off, and C (59 rows) is free for the SPECTRUM painter.

| option | SPECTRUM mode in state 2 | RAM | new art and tooling | evidence | cost |
|---|---|---|---|---|---|
| **(a)** verified-unused range | 71 rows at y 130 | none found (§12.3) | — | — | not available |
| **(b)** 59 rows in C | frame 73 rows (y 129-201) as designed; buffer **59 rows at y 142, bottom-aligned**; the top 12 interior rows (y 130-141) show the derived frame's interior; level count 59 = stock | C, 35 282 bytes, verified | none: the stock 59-row SPECTRUM sprites (images 160-166) and painter constants are reused unchanged; centre lines either stock (59 at y 142) or the derived 71-row ones at y 130 | all verified | the same vertical resolution as stock (59 px); 12 rows of headroom the trace never reaches |
| (b′) 59 rows, top-aligned | buffer at y 130; empty band y 189-200 at the bottom | as (b) | as (b) | verified | the floor floats 12 rows above the frame bottom; worse than (b) |
| (d) split buffer | 71 rows: 59 in C plus 12 in A+B rows 50-57 (only 8 free) or rows 1-57 if our scroll hook is also gated off in SPECTRUM mode | verified | 7 SPECTRUM sprites at 71 × 59, but they are **type 12**, which `ft991a.tft_images` cannot decode or derive yet (WS1 tooling); a second blit from the hook (it must preserve r4-r7 and re-push w, h, flag); a split row in the painter | verified RAM, new code | the most code; the sprites are blocked on tooling |
| (c) freed block | 71 rows anywhere in ≈ 284 KB | freed block | as (d) for the sprites | **inferred writable only**; not allowed without the coordinator's acceptance | blocked on the bench gate |

**Recommendation: (b)** for piece (c2).

- It needs no inference and no new art.
- It is the only option without new tooling.
- It keeps stock SPECTRUM resolution.

The record changes in one place only: SPECTRUM y = 142 and N = 59. The model's invariants
N = H − 2 and SPECTRUM y = frame y + 1 then become N ≤ H − 2 and SPECTRUM y + N = frame
y + H − 1.

If the bench later verifies that the freed block is writable, (c) can raise SPECTRUM to 71
rows as a data change, once WS1 can derive type-12 images.

### 12.5 A second blocker: space for the engine's state-2 tables [verified]

- The pad has 124 bytes left (0x0C001F84-0x0C001FFF). State 2 needs about 500 bytes of
  tables and code there:
  - the hook's state-2 values: 21 entries × 8 bytes;
  - a (stock cell → derived cell) map: about 22 pairs × 8 bytes;
  - two state-2 painter blocks: 96 bytes, plus a 20-byte column map;
  - the extra hook code.
- The brief allowed code and tables in the freed block, but **the build refuses any
  `[[patch]]` inside a `[[repack]]` block**: `build.apply_patch_sets`, its second
  `find_overlap` against the whole block. A patch's `expected` bytes would also have to be
  the stock frame pixels, which may not be committed.
- So piece (c2) needs one of these:
  - a WS1 tooling change that lets a patch set place its own bytes in a repack's freed
    tail (expected = the zeros the repack leaves; applied after the repack);
  - a smaller encoding of the state-2 values;
  - another free area.
- This is independent of the buffer choice.

## 13. Piece (c1): what it adds [verified]

- **The painter's mode gate.**
  - The high byte of a parameter block's row count N (u16) is now a mode: 0 = always
    (state 1, and every stock-equivalent block), 1 = only in WATER FALL mode, 2 = only in
    SPECTRUM mode.
  - The painter tests it after the frame lookup and the FPSCR fix-up.
  - In a gated block it paints nothing (no write, column and level variables untouched)
    when there is no frame record or when bit 6 of record byte 0 does not match.
  - N is read as one byte (`mov.b @(1,r14)`), so every state-1 block keeps its bytes.
  - `tests/golden/test_scope_painters.py` re-proves state 1 against stock and checks the
    gate.
- **Seven WATER FALL fill sprites at 20 × 29** (`[[image]]`, raw):
  - They are nearest-neighbour row maps of stock images 833 and 841-846, which are the
    painter's default and six sprites; their data addresses equal the stock literals.
  - The 59-row SPECTRUM sprites are images 160-166 [verified]. They are type 12, which our
    tooling does not decode; option (b) does not need them.
  - The column map (one byte per level, `round(L · 28 / 19)`; this is our own
    nearest-neighbour map from a level to a sprite column, not the stock level arithmetic,
    which is a floor, §8) is computed by
    `tools/display/layouts.py`. A test runs our painter on a 20-row block over the derived
    sprite and compares the painted column with the host model.
- **State 2 is not selectable.** Every state count stays 1. Taps change nothing on screen,
  as in b2b.
- **Pad map after c1.** The hook is at 0x0C001C40 and its table at 0x0C001C90. The painter
  is at 0x0C001D90 (288 bytes, up to 0x0C001EB0). The scroll hook is at 0x0C001EF0 and its
  rows at 0x0C001F80. The parameter blocks are at 0x0C001F84 (SPECTRUM) and 0x0C001FB4
  (WATER FALL). **219 bytes are left** (a census of every TFT patch set's writes in the pad;
all are zero in stock and in the S1 + S2 build) [verified]:
  - 0x0C001B81-0x0C001BFF, 127 bytes, after the state byte;
  - 0x0C001EB0-0x0C001EEF, 64 bytes, after the painter;
  - 0x0C001FE4-0x0C001FFF, 28 bytes.
  An earlier version of this section counted only the last range. 219 bytes are still short
  of c2's ≈ 500, so §12.5 applies to c2.
- **No stock reference into these ranges.**
  - No aligned 32-bit word in the stock image holds a value in them.
  - No `movi20` or `movi20s` immediate lands anywhere in the pad. [verified]
  - Computed references stay inferred absent, as for the rest of the pad
    (`display_options.md` §5).
  - In the whole pad (0x0C001174-0x0C001FFF), only three aligned words hold pad values, and
    none is a pointer [verified]:
    - 0x0C024F84 (`0c001302`) and 0x0C04B030 (`0c001802`) are `movi20 #0x1302,r12` and
      `movi20 #0x1802,r12`. Each value then goes to a `jsr/n` as a 16-bit argument in r5,
      and nothing loads either word as a literal.
    - 0x0C16F850 (`0c001973`) lies inside the pixel data 0x0C16F220-0x0C170030.

- **Pad map beside the state byte after PR 3b** [verified, `tests/test_scope_pad_map.py`].
  Every record a TFT release set writes in the pad (`[[patch]]`, `[[section]]`,
  `[[reserve]]`) is checked against every other, and none overlap. The engine's records
  after the state byte all lie in the census range 0x0C001B81-0x0C001BFF above, below S1's
  filter at 0x0C001C00:

  | range | record | set |
  |---|---|---|
  | 0x0C001B80 | state byte (run time) | S1 |
  | 0x0C001B81-0x0C001B85 | wrap table (5 bytes) | S1 |
  | 0x0C001B86 | history-clear flag (run time; zero in the image) | S2, PR 3b |
  | 0x0C001B88-0x0C001B8C | path table (5 bytes) | S2 |
  | 0x0C001B90-0x0C001BB1 | tap step (`advance_asm`, 34 bytes) | S1, PR 3b |
  | 0x0C001BBC-0x0C001BBF | tap-rule word (0x0C0B20A0; 0 with S1 alone) | S2, PR 3b |
  | 0x0C001BC0-0x0C001BEB | path routine (`path_asm`, 44 bytes) | S2 (3b: NEW term) |
  | 0x0C001C00-0x0C001C3B | tap filter (`filter_asm`, 60 bytes) | S1 |

  0x0C001B87, 0x0C001B8D-0x0C001B8F, 0x0C001BB2-0x0C001BBB and 0x0C001BEC-0x0C001BFF
  (34 bytes) stay free. The clear flag is a run-time byte, not a record: only the tap rule
  sets it and only the sweep routine reads and resets it. That the pad is writable is
  **inferred**, as for the state byte (§7); if it is not, the flag stays 0 and the only
  loss is the history clear. With S1 alone the tap-rule word is 0, so S1's
  own step runs and its taps match the S1 of before PR 3b
  (`tests/golden/test_scope_classic_unchanged.py`).

### 13.1 Decisions for (c2) (WS8 director, provisional pending the coordinator)

- **SPECTRUM mode: option (b).**
  - 59 rows in C, bottom-aligned at y 142, with the stock sprites 160-166 and the stock
    constants.
  - The 12 rows of headroom at the top (y 130-141) are intentional.
  - The centre lines are the stock 59-row lines at y 142. The derived 71-row centre lines
    leave the S2 set in (c2).
  - The host model's invariants relax to N ≤ H − 2 and SPECTRUM y + N = frame y + H − 1.
- **WATER FALL mode** as in §12.2: the waterfall 50 rows in A, the spectrum 20 rows in C,
  with the mode gate.
- **Option (d)** is the future path once our tooling can derive type-12 images. It is not
  built now.
- **Space.** Our own read-only code and tables go in the repack's freed tail. This needs a
  separate tooling PR from integration (WS1 review). Then no writability question arises.
- **Descriptors.** The engine rewrites the RAM descriptors; it does not point cells into
  the image.
- **Meter hook (rule P0).** The state counts as 1 unless the frame ID at 0x0C37D30C is
  0x20 or 0x21.

## 14. State 5, SPECTRUM ONLY: analysis (5-lite built, §16; 5-full with S3) [mixed; tagged per line]

A maintainer requirement, received through the WS8 director. Classic's tap cycle becomes
five states:

1. original;
2. compact;
3. full-screen with the original split;
4. full-screen with the compact split;
5. SPECTRUM ONLY: the spectrum fills the scope area.

The stock menu that chooses SPECTRUM or WATER FALL keeps working in states 1-4. Menu 158
gains the value 5. In transmit, state 5 shows the meter, as states 3 and 4 do.

### 14.1 How stock draws its own SPECTRUM mode [verified]

- **Only one place in the TFT branches on the mode bit.** That is the scope blit routine
  0x0C01584C (`bld #6` at 0x0C015856, on byte 0 of the frame-0x21 record).
  - The record is fetched in four places, all `mov #33,r4` before a call to 0x0C019D02:
    0x0C008A82 (the main screen) and the three painters (0x0C015A26, 0x0C015C68,
    0x0C015EAC).
  - The parser's call at 0x0C01B826 belongs to frame reception and does not read the bit.
  - The main screen passes the pointer only along the chain 0x0C00AC28 → 0x0C01518A →
    0x0C01584C. 0x0C00AC28 passes r12 on only at 0x0C00ADA8, and 0x0C01518A has no
    `bld #6`.
  - The painters use the record only for byte 15, the colours.
  - Labels, R/T markers, touch and the meter do not depend on the mode.
- **With bit 6 clear** (menu SPECTRUM), the routine makes two blits:
  - frame 159 (type 10, 316 × 61) at (2, 137);
  - cell 0x0C37D2A4, the descriptor for buffer C at 0x0C374888, as 299 × 59 at (10, 138).
- **With bit 6 set** (menu WATER FALL), it makes three blits:
  - a frame 825-832, chosen by span, at (2, 137);
  - cell 0x0C37D2AC (buffer B) as 299 × 29 at (10, 138);
  - cell 0x0C37D2A8 (buffer A) as 299 × 29 at (10, 168).
- **All three buffers are painted in both modes** (§12.1). The SPECTRUM painter 0x0C015A12
  writes 59 rows of C with sprites 160-166.
- **Sprites 160-166 are type 12, 59 × 59, and size 6 962 = 59 · 59 · 2.** Their data is
  therefore raw RGB565, and only `ft991a.tft_images` refuses type 12; the format is not
  the obstacle. [header verified; that the data is plain raw: inferred from the size]

### 14.2 Can state 5 just force the stock SPECTRUM path? Yes, but it fills only 59 rows

- **Forcing works with no new drawing code and no new buffers** [design; its parts are
  verified]:
  - The SPECTRUM path is stock code drawing into stock buffers, which stock writes, so
    they are writable by construction.
  - Forcing needs one of two mechanisms:
    - a hook in place of the mode test. The 14 bytes 0x0C015850-0x0C01585D (the record
      load up to the `bra`/`nop`) take "bit 6, unless the state is 5";
    - or the c2 blit hook's per-state cell map, which sends the WATER FALL path's blits to
      the SPECTRUM frame and cell.
  - The painter gate from c1 needs no change. Mode 3 in a parameter block already means
    "never": the gate expects bit 6 = 2 − mode, and −1 is never 0 or 1. [verified, gate
    arithmetic]
  - So state 5's blocks are SPECTRUM = mode 0 (always) and WATER FALL spectrum = mode 3.
  - The menu bit no longer matters in state 5, and is kept as it is for states 1-4.
- **The catch: what "fills the scope area" means.**

| | frame (y, H) | SPECTRUM rows (y-range) | buffer | tag |
|---|---|---|---|---|
| stock SPECTRUM mode (state 1 geometry) | 137, 61 | **59** (138-196) | C, 59 rows | verified |
| state 2 geometry, option (b) | 129, 73 | 59 (142-200), 12 rows headroom | C | verified (§12.4) |
| **state 5 as a full-screen state (geometry of states 3/4, §6 of `scope_layouts.md`)** | 96, 106 | **104** (97-200) | none contiguous; see below | arithmetic |

  - The stock path forced as it is fills a state-1 frame completely (59 of 59 interior
    rows).
  - In the full-screen frame it would leave 45 of 104 rows (43 %) empty.
- **Filling 104 rows with verified RAM needs a split buffer.** This is option (d) of §12.4,
  at 104 rows:
  - C gives 59 rows.
  - A + B gives rows 1-57 (57 rows). The stock line painter keeps writing A row 0, and our
    scroll hook must write no rows in state 5.
  - Together that is 116 ≥ 104 rows. [RAM verified]
  - It needs a second blit and a painter that splits each column across the two buffers.
    Those are the engine's split-buffer mechanism (§15.2).
  - It needs no new sprites. The painter reads the stock 59-row sprites 160-166 through a
    run-time row map (§15.2), so it does not depend on WS1 type-12 support.
- **This is exactly what states 3 and 4 need in SPECTRUM mode,** since they have the same
  104 rows (`scope_layouts.md` §6).
  - So a full-screen state 5 adds nothing to S3's SPECTRUM-mode work except the forcing and
    the cycle.
  - It cannot come before S3 as a full-screen state.
- **Two ways to schedule it:**
  - **5-full, with S3.** State 5 = the geometry of state 3 with SPECTRUM forced. It shares
    S3's split buffer and its 104-row sprites. In transmit it falls back to state 1
    geometry with SPECTRUM forced, which is the stock path exactly.
  - **5-lite, right after c2.** State 5 = the geometry of state 1 with SPECTRUM forced:
    59 rows filling the 61-row frame. The meter stays, so transmit needs no special case.
    It needs no new drawing code, buffers or art: only the forcing, the 5-state cycle and
    the records. When S3 lands, it becomes 5-full as a data change plus S3's code.
  - **Status (WS8 director):** 5-full is planned with S3, on the shared split-buffer
    mechanism (§15.2). 5-lite is **not to be built** unless the maintainer accepts a
    SPECTRUM ONLY state that keeps the meter until S3; the question is with the
    coordinator.
  - 5-full's transmit fallback (state 1 geometry, SPECTRUM forced) is proposed and awaits
    confirmation.
  - The 5-state wrap moves into the engine's code in the freed tail, not the S1 filter.
    S1's pins change, and the PR lists the old and new pins.

### 14.3 States 3 and 4 against the S1/S3 plan [geometry verified as data; buffer fit verified RAM]

- **States 3 and 4 are already defined** in `scope_layouts.md` §6:
  - state 3, "full-screen, original split": spectrum 51 and waterfall 52, close to stock's
    29 : 29;
  - state 4, "full-screen, compact split": spectrum 29 and waterfall 74, close to state 2's
    20 : 50.
  - Both hide the meter. The frame is at y 96 with H 106, and the touch rectangle is
    (2, 96, 315, 105). In transmit they fall back to states 1 and 2 respectively.
  - The director's naming matches them.
- **Buffer fit with verified RAM only** (this was not in §7.4, which assumed the freed
  block):
  - **State 3, WATER FALL mode: fits.** The waterfall takes 52 rows of A + B (58 rows); the
    line painter's base is A, as it must be. The spectrum takes 51 rows of C (59 rows).
  - **State 4, WATER FALL mode: fits, as a split waterfall** (§15.2). The idea comes from
    the New-layout agent; I checked the arithmetic.
    - Rows 0-57 go in A + B. Row 0 stays the stock line painter's.
    - The 16-row tail goes in C rows 29-44.
    - The spectrum goes in C rows 0-28, so C holds 45 of its 59 rows.
    - At y 127 + 58 = 185 the tail runs to y 200, the last interior row of the 106-row
      frame.
    - The first version of this note said state 4 does not fit; that was without a split.
  - **States 3, 4 and 5, SPECTRUM mode:** the split buffer of §14.2.
- **The S1 counter.** The filter at 0x0C001C00 advances the state byte with `add #1,r0;
  and #3,r0` (§5 of `scope_layouts.md`) [verified]. A mask cannot wrap at 5.
  - Five states need a compare: `cmp/eq #5,r0; bf 2f; mov #0,r0`. That is two more
    halfwords than the `and`.
  - The filter fills 0x0C001C00-0x0C001C3F up to the blit hook at 0x0C001C40.
  - Decided: the wrap moves into the engine's code in the freed tail (#151), and the
    filter is not repacked. The S1 pins change.

### 14.4 Menu 158 with the value 5 [WS7 tables verified; proposal]

- **Today:**
  - EEPROM byte 0xFFB46C holds item 158 in bits 0-1 and item 159 in bit 2.
  - On the wire, frame 0x21 byte 0x52 (the scope record's byte 0) carries the value − 1 of
    item 158 in bits 1-2, item 159 in bit 3, and the extended-TX indicator in bit 0
    (`analysis/main/menu.md`).
  - Bit 6 is menu 115, the stock mode bit.
  - Bits 4, 5 and 7 are not allocated. No TFT code reads them; the only reader of record
    byte 0 is the bit-6 test of §14.1 [verified].
- **Proposed encoding:** value − 1 = 0-4, as three bits.
  - Bits 0-1 of the value go where they are today (wire bits 1-2, EEPROM bits 0-1).
  - Bit 2 of the value goes to **wire bit 4** and **EEPROM 0xFFB46C bit 3**.
  - Values 1-4 are then unchanged on the wire and in EEPROM.
  - A TFT that reads only bits 1-2 shows state 1 for value 5, which is stock.
  - Item 159 keeps bit 3.
- **The New layout needs no further values** (from the New-layout agent):
  - with 159 = NEW, 158 = 5 starts in SPECTRUM ONLY;
  - every other value starts in SPLIT;
  - the New layout ignores bit 6.
- **Issue:** #159 ([WS8→WS7]) proposes the encoding.

## 15. Buffer map by state (shared table for Classic and the New layout)

This table is the single record of which rows of the stock scope buffers each state uses.
Both Classic and the New layout extend it.

- Rows are 598 bytes.
- A = 0x0C3146B8, with A + B being 58 rows up to 0x0C31CE34.
- C = 0x0C374888, 59 rows.
- The stock line painter writes A row 0 on every point in every state.
- Only one state is live at a time, and a switch clears what the new state uses.

| look / state / mode | A + B rows (0-57) | C rows (0-58) | blits | status |
|---|---|---|---|---|
| Classic 1, WATER FALL | A 0-28 waterfall, B 29-57 spectrum | 0-58 (painted, not shown) | stock | stock |
| Classic 1, SPECTRUM | 0-57 (painted, not shown) | 0-58 spectrum | stock | stock |
| Classic 2, WATER FALL | 0-49 waterfall | 0-19 spectrum | B → C cell | built (§17) |
| Classic 2, SPECTRUM | 0-49 waterfall (not shown) | 0-58 spectrum at y 142 | stock C | built (§17), option (b) |
| Classic 3, WATER FALL | 0-51 waterfall (A, y 149) | 0-50 spectrum (y 97) | stock cells, buffers swapped | built (§19) |
| Classic 4, WATER FALL | 0-57 waterfall (top of a split, y 127) | 0-28 spectrum (y 97); 29-44 waterfall tail (y 185) | spectrum, top, tail (cell 0x0C37D2A4) | built (§19) |
| Classic 3/4/5-full, SPECTRUM | 1-45 spectrum top (45 rows, y 97), scroll off | 0-58 spectrum bottom (59 rows, y 142) | top (cell 0x0C37D2A8), bottom | built (§19) |
| Classic 5-lite | not shown (stock painters, state 1 blocks) | 0-58 spectrum (stock path, forced) | stock SPECTRUM path | built (§16) |
| New, SPECTRUM ONLY | the New-layout agent's rows | the New-layout agent's rows | force SPECTRUM | the New-layout agent corrects these rows in its PR 2 |
| New, SPLIT | the New-layout agent's rows | the New-layout agent's rows | force WATER FALL | the New-layout agent corrects these rows in its PR 2 |

### 15.1 Rules for every state

- **A row 0 is never ours.** The stock line painter writes it on every point.
  - A state that shows a waterfall uses it as the newest line.
  - A state that does not show one starts its rows at A row 1, and sets the scroll to 0
    rows, so our scroll hook writes nothing.
- **The waterfall's top must start at A.** The stock line painter's base is fixed
  (0x0C016000, 0x0C01622C) [verified].
- **A painter that a state does not show must be off**, through mode 3 in its parameter
  block (§14.2). Otherwise it overwrites rows another part uses.
  - The stock WATER FALL spectrum painter is replaced by ours, as are both spectrum
    painters; only the line painter stays stock.
- **Cells.** Three stock cells exist: 0x0C37D2A4 (SPECTRUM, descriptor 0x0C37D25C),
  0x0C37D2A8 (waterfall, descriptor 0x0C37D274) and 0x0C37D2AC (WATER FALL spectrum,
  descriptor 0x0C37D28C) [verified].
  - The path that is not blitted leaves its cell idle, and a state may use that cell for a
    split part. That the SPECTRUM cell can be reused in WATER FALL mode is inferred, until
    an emulation test of the hook's extra blit proves it.
  - In an **auto** state (§15.2, `path`), the menu can change the mode without changing
    the state. So the engine writes the descriptors' height (+4), size (+12) and buffer
    (+16) at blit time, not only on a state switch.
    - A forced state's path never changes, but it writes them the same way, so there is
      one code path.

### 15.2 The split-buffer mechanism (engine feature; one implementation for Classic and New)

One mechanism serves Classic 4 (split waterfall), Classic 3/4/5-full SPECTRUM (split
spectrum), New SPLIT and New SPECTRUM ONLY. WS8 piece (c2) and S3 own it. The New layout
consumes it, and must not reimplement it.

**A split** is one logical buffer of N rows made of two parts:

- the **top part**: k rows from address P (A + B for a waterfall, which must start at A);
- the **bottom part**: N − k rows from address Q.

Each part is drawn by its own blit at (10, y) and (10, y + k), with h = k and h = N − k.

**Parameter block, extended.** c1's 48 bytes:

- mode u8, rows u8, sprite stride u16;
- buffer, X, L, default sprite and six sprites (u32 each);
- the column map (u32).

Fields that the split painter, the row map and the fill mode add, after those 48 bytes:

| offset | field | meaning |
|---|---|---|
| +48 | `split` u8 | k, the rows in the first buffer (0 = no split: all N rows at `buffer`) |
| +49 | `fill` u8 | 0 = sprite (as c1); 1 = row table (below) |
| +50 | `source_rows` u16 | rows of the sprites the block reads (59 for 160-166, 29 for 833/841-846); equal to rows = no row map |
| +52 | `second` u32 | the bottom part's address Q (row k of the logical buffer) |
| +56 | `row_map` u32 | address of N bytes: logical row r reads sprite row row_map[r] (0 = identity) |

- **Mode 3 = never.** The c1 gate already does nothing for it [verified arithmetic, §14.2].
  `params_block` in the host model must allow it.
- **Painting a column of N rows:** logical row r < k goes to `buffer` + r · 598, and r ≥ k
  to `second` + (r − k) · 598.
  - The pixel is sprite[row_map[r]][colmap[level]], with the colour key 0xF81F written as
    0, as today.
- **Fill mode 1, the row table** (the New layout's level-coloured fill; accepted by the
  director):
  - The pixel at height h above the floor is table[h] if h ≤ level, else 0.
    - h = N − 1 − r for logical row r, because row 0 is the top as in every stock buffer.
    - The level is quantised over N (`rows`), not over `source_rows`, with the stock
      painter's floor arithmetic: L = floor(N·v/255) − 1, clamped to 0..N − 1 (the
      0x80808081 multiply and `shad` −7, §8) [verified by emulation for the stock N].
    - table[0] is the floor row.
  - The default-sprite word points at N RGB565 words, the table. The table lives in spare
    buffer rows that the state's buffer map reserves.
  - `row_map`, `source_rows` and the column map are ignored, and the six sprite words are
    unused.
  - The cost is one compare per pixel instead of one sprite read, and no N × N sprite in
    RAM.
  - Like everything here, it is proven by differential emulation: fill 0 paints exactly as
    stock, and fill 1 matches the host model.
- **The taller spectrum uses this, not new art.** Classic 3/4/5-full SPECTRUM (104 rows)
  and New SPECTRUM ONLY (113 rows) read the stock 59-row SPECTRUM sprites 160-166 through a
  build-time `row_map` (`sprite_rows(59, N)`).
  - They do not depend on WS1 type-12 support.
  - The bar height still has 59 steps, the stock resolution, so each step is about 1.8
    rows at N = 104.
  - The New layout's per-row colour table (§7.6 of `scope_layouts.md`) remains its own
    choice of sprite source. It feeds the same `row_map`/sprite interface, with its own
    sprite and `source_rows`.

**Blit path per state** (accepted by the director):

- Each state's record has a `path` byte:
  - 0 = auto: follow record bit 6, as stock does;
  - 1 = force WATER FALL: frame plus the spectrum, waterfall and tail blits;
  - 2 = force SPECTRUM.
- The blit hook decides the path from this byte, not from bit 6 alone. It does so either
  by the 14-byte hook in place of the test at 0x0C015856 (§14.2) or by mapping the other
  path's blits; c2 picks one and proves it by emulation.
- Classic states 1-4 are auto. Classic 5 forces SPECTRUM. The New layout forces WATER FALL
  for SPLIT and SPECTRUM for SPECTRUM ONLY, because it ignores bit 6.
- **The painter gate stays as c1 built it.** A forced state gives its blocks mode 0
  (always) or 3 (never) to match its path, so no painter consults bit 6 in a forced state.
  Only auto states use modes 1 and 2.

**Scroll across the join** (a waterfall split; the scroll hook's rows word becomes a small
record):

| field | meaning |
|---|---|
| `rows` u16 | W − 1 lines to move (0 = no scroll: SPECTRUM-only states) |
| `split` u16 | k, the rows in A + B (k ≤ 58) |
| `tail` u32 | Q, C's address for logical row k |

The order is newest at the top, moving down:

1. the tail bottom-up: Q[N−k−2] → Q[N−k−1], down to Q[0] → Q[1];
2. A + B row k − 1 → Q[0];
3. A + B rows down to row 0 → row 1, as the stock loop does.

The stock line painter then writes row 0. Nothing is lost at the join.

**The extra blit.** The hook issues one more blit than the stock path:

- the stock WATER FALL path has 3 (frame, spectrum, waterfall) and Classic 4 needs 4;
- the stock SPECTRUM path has 2 (frame, spectrum) and a split spectrum needs 3.

The extra blit uses the idle cell (0x0C37D2A4 in WATER FALL mode, 0x0C37D2A8 or 0x0C37D2AC
in SPECTRUM mode). Before the call, its descriptor is rewritten with the part's h, size and
address.

- The call must keep r4 (the context) and re-push w, h and the flag. That is the blit's
  calling convention [verified, §7].
- That this gives the right picture is inferred, until an emulation test proves it.

**Buffer-map entries.** Each state's record names its parts, as rows of A + B and of C
(the table above). A state is valid only if:

- its parts do not overlap within the state;
- no part uses A row 0 unless it is the newest waterfall line;
- the waterfall's top part starts at A.

The host model checks these, as it does the layout invariants.

## 16. 5-lite: what it adds [verified]

5-lite is the interim Classic state 5, SPECTRUM ONLY, decided by the coordinator (§14.2).
It is stock SPECTRUM mode in state 1 geometry, with the meter kept: 59 rows filling the
61-row frame. That holds whatever the stock SPECTRUM / WATER FALL menu says.

All facts below come from static reading of stock TFT V02-00. The proofs are in
`tests/golden/test_scope_path.py`.

- **The tap cycle is a table** (S1).
  - The filter's `and #3,r0` becomes `mov.b @(r0,r1),r0`. r1 holds the state byte's
    address and r0 the state byte + 1, so the filter reads the next state from 0x0C001B81
    + state byte.
  - The table is `wrap_table((0, 4))` = 04 00 00 00 00, so taps go 1 ↔ 5. States 2-4 are
    not reachable until c2 and S3 widen the table, which is a data change.
  - The filter stays 64 bytes.
  - `bench-trace.toml` keeps `and #3`, because its counter is the tft-waterfall trace
    mode, 0-3.
- **Every state has a scope path** (S2, the `path` byte of §15.2).
  - The 14 bytes at 0x0C015850-0x0C01585D held the stock mode test: from `mov.b @r4,r6` to
    `bra 0x0C01597A; nop`. They become a call to the path routine, then `bt 0x0C01585E`
    (the stock WATER FALL path) or `bra 0x0C01597A` (the stock SPECTRUM path).
  - The call's address comes from the pool word 0x0C015AB0. b1 points that word at the
    blit hook 0x0C001C40, and `add #-128` gives 0x0C001BC0. So no new literal is needed.
  - Registers:
    - The routine 0x0C01584C saves PR with `movmu.l` and restores it on exit, so the
      `jsr/n` is safe.
    - r0, r2, r3 and r6 are set again on both paths before any use.
    - r4, the record, is kept.
  - **The path routine** (22 bytes at 0x0C001BC0; 44 since PR 3b, §13) reads the path byte of the current state
    from 0x0C001B88 + state byte:
    - 0 (auto) returns record byte 0 bit 6 in T, exactly the stock test (`bld #6`);
    - 1 forces WATER FALL;
    - 2 forces SPECTRUM.
  - The table is `path_table((0, 0, 0, 0, 2))`: states 1-4 auto, state 5 SPECTRUM.
- **Nothing else changes.**
  - The engine's other hooks treat a state byte at or above their state count (1) as
    state 1. So state 5 gets state 1's geometry, painter blocks (mode 0: both spectrum
    painters paint, as stock), scroll and meter.
  - The SPECTRUM path is stock code drawing stock buffer C, which stock writes.
- **Pad.** 0x0C001B81-0x0C001B85 (the wrap table, S1), 0x0C001B88-0x0C001B8C (the path
  table) and 0x0C001BC0-0x0C001BD5 (the routine). That is 32 bytes in the pad, plus the 14
  bytes replaced in place. 187 pad bytes are left.
- **In transmit,** state 5 keeps the meter (state 1 geometry), so it needs no special case.
- **Menu 158 value 5** comes from WS7 (#159). Until it lands, state 5 is reachable only by
  tap.

## 17. Piece (c2): what it adds [verified]

State 2 (Compact) is selectable. A tap cycles state 1 → state 2 → state 5 → state 1
(`wrap_table(CYCLE)` = 01 04 00 00 00 at 0x0C001B81). Every fact below is from static
reading of stock TFT V02-00, and every behaviour is proven by differential emulation
against the hash-pinned stock image (`tests/golden/test_scope_state2.py`,
`test_scope_painters.py`, `test_scope_scroll.py`, `test_scope_path.py`).

- **The record.** State 2's SPECTRUM fields become y 142, N 59 (option (b), §13.1). The
  model's invariants are N ≤ H − 2 and SPECTRUM y + N = frame y + H − 1. The 71-row centre
  lines leave the S2 set; SPECTRUM mode draws the stock lines at y 142.
- **State count 2.** The blit hook, the painter and the scroll hook count two states. A
  state byte of 2 or more (state 5 included) is state 1 to them; only state 5's path byte
  differs (§16).
- **The blit hook** is rewritten in place (144 bytes at 0x0C001C40) and its table moves to
  the freed tail. An entry is the return address, then per state y, w, h, a kind and a word
  (28 bytes for two states).
  - **Rule P0.** The hook uses state 1 unless the screen frame ID (the byte at 0x0C37D30C,
    read by 0x0C01A66C) is 0x20 or 0x21, the two IDs for which the 0x1234 redraw calls
    0x0C008A04 (§6). So other screens that share the meter and box routines stay stock.
  - **Kind 1, buffer calls** (returns 0x0C01594C, 0x0C015974, 0x0C0159D8). The hook writes
    the word (the buffer) at +16 and the h it passes at +4 of the descriptor that r5's cell
    points at. State 1's words are the descriptors' stock buffers (B, A, C) and its h the
    stock 29, 29 and 59, which is what the ROM `.data` image holds. The size word at +12 is
    not written: stock holds 0x89D2 (59 × 598) in all three descriptors, also for h = 29,
    so the blit works with a size larger than h × 598 [verified: ROM image]. No literal in
    stock code points into the descriptors, only at the three cells, from the scope blit
    routine's pool [verified: literal census]; computed writes are inferred absent. So
    state 1's writes leave the descriptors as stock has them.
  - **Kind 2, image calls** (the two frame blits, the meter background, box 124, the two
    meter-bar blits and the two overlays). In state 2 the hook looks r5 up in the cell map
    (24 pairs: `&table[index]` → derived cell) and replaces it when listed. Every one of
    these calls gets r5 from the lookup 0x0C037354, which returns `&table[index]`
    [verified, `images.md` §1, and the calls at 0x0C0158F8, 0x0C015982, 0x0C00AC8E,
    0x0C00AD7A, 0x0C014EF0, 0x0C014FC2, 0x0C0150CE]. r5 is an argument register the
    caller does not keep past the call (SH calling convention) [inferred]; in the
    emulation of both routines every later call is still the host model's.
  - The hook uses r1-r3, r5 (kind 2 only) and the two stacked words, as b1 did, and never
    moves r15.
- **The bar-zone clear** (§3.1, item 8 of §10). The rectangle routine 0x0C03740C takes
  r4 = the rectangle, r5 = x0, r6 = top, r7 = x1, @r15 = bottom, and writes r1 and r2
  before reading them [verified]. Its literal-pool word 0x0C015348 is loaded twice, both
  times followed by `jsr/n` (0x0C015148, 0x0C0151AE) [verified]. The word now points at an
  80-byte hook in the freed tail. For PR = 0x0C01514C in state 2 (rule P0 applies) it
  writes top 103 and bottom 107 (`meter_style_sites`); every call then goes to 0x0C03740C.
- **The painters.** The parameter block grows to 60 bytes with §15.2's split, fill,
  source rows, second and row-map fields; c2 builds split 0 and fill 0 only, so the
  painter code is unchanged apart from the block size. Mode 3 (never) is allowed in the
  model.
  - State 2, SPECTRUM painter: the stock constants with mode 2 (SPECTRUM mode only).
  - State 2, WATER FALL painter: mode 1 (WATER FALL mode only), 20 rows into C, stride 29,
    the derived 20 × 29 sprites (data = cell + 4, checked on the built image) and the
    column map.
  - So C holds the 20-row spectrum in WATER FALL mode and the 59-row one in SPECTRUM mode,
    never both (§12.2). In the other mode the block writes nothing.
- **The scroll hook** reads 29 or 50 rows from the tail and scrolls rows 0-48 in state 2.
  The waterfall stays in A rows 0-49 (§15).
- **The freed tail.** `[[section]]` records (#151) at 0x0C0B2000 (the bar-zone hook) and
  0x0C0B2060-0x0C0B2468 (hook table, cell map, painter blocks, column map, scroll rows,
  bar-zone rows). They are read only. Every buffer the engine writes is stock-written RAM
  (A and C).
- **The pad.** The b1 table (0x0C001C90), the scroll rows (0x0C001F80) and the c1 painter
  blocks (0x0C001F84) are gone; the pad keeps the state byte, the two 5-byte tables, the
  path routine, the filter, the hook, the painter and the scroll hook.
- **Proofs.**
  - The scope blit routine 0x0C01584C and the meter routine 0x0C014EBE, emulated with
    recording stubs for the blit and the rectangle routine, make exactly the stock calls
    (cell, x, y, w, h, flag, descriptor) in state 1, in state bytes 2, 3 and 255, and in
    state 2 on another screen. In state 2 they make the host model's calls.
  - The hook swaps every mapped cell for image calls only, and keeps r0, r4, r6, MACH,
    MACL, PR and the flag word.
  - The painters paint state 2 as the host model says, and nothing in the other mode.
  - The scroll hook moves rows 0-48 once, bottom-up, in state 2.
  - The whole main-screen routine 0x0C00AC28 (box 124, the meter, the scope frame, labels
    and R/T markers), emulated with only the blit stubbed, now that the interpreter models
    the SH-2A `@(disp12,Rn)` moves and `divu`/`divs`: in state 1, with state byte 255, and
    with state 2's byte on another screen (rule P0), our image makes exactly stock's 11
    blits and changes exactly the RAM stock changes, and returns with r8-r15 as stock
    (`test_the_whole_main_screen_in_state_1_is_stock`). The input is one frame-0x21 record
    with a 100 kHz span; other spans and records are not covered [verified for that input].
- **Not yet checked.**
  - How state 2 looks on the panel, and the switch delay [bench: `docs/bench/scope-layout.md`
    5.6, 5.7].
  - Box 145 (other screens) stays stock; where the main screen draws it is still
    unverified (§10 item 2).

## 18. S3a: the split-buffer painter [verified]

The painter part of §15.2. No state uses it yet; S3b's states 3, 4 and full-screen 5 will.
Proofs: `tests/golden/test_scope_painters.py` (differential emulation against stock for
states 1 and 2, and against the host model `paint_column` for the new fields).

- **The painter moves to the freed tail** (0x0C0B3000, 416 bytes, read only). It no longer
  fits the pad's 288 bytes, and 0x0C001EB0 onwards is taken by the ext-TX label. The two
  stock painter entries load the new address. The pad 0x0C001D90-0x0C001EAF is free again.
- **The fast path is c2's loop.** When the block's split and fill bytes (+48, +49) and its
  row map (+56) are all 0, the column subroutine runs the c2 loop unchanged, so states 1
  and 2 paint exactly as before (the c2 tests pass unchanged).
- **The general column** otherwise, for logical row r = 0..N − 1 (0 = top):
  - the destination is buffer + 598 r + 2X below k, and second + 598 (r − k) + 2X from k
    (k = 0: no split);
  - fill 0: the pixel is the sprite at row `row_map[r]` (r without a map) and the level's
    column (through the column map, as c1), the key 0xF81F written as 0;
  - fill 1: with h = N − 1 − r, the pixel is table[h] when h ≤ L, else 0; the table is the
    block's default-sprite word, and L is the level the painter just stored (the stock
    floor arithmetic over N).
  - It uses r0-r7 only, inside the subroutine the painter already calls; the callee-saved
    registers stay as the c2 tests check.
- **Block rules** (`params_block`): 0 ≤ k < N, with a second part exactly when k > 0; fill
  0 or 1, and no row map with fill 1; a row map exactly when the sprite's rows differ from
  N (fill 0). `source_rows` is informational for the painter.
- **Scroll across the join** (`scroll_record`, `scroll_asm`). Each state's scroll record
  is W (u16), k (u16) and Q (u32). On the line painter's first copy call the hook moves
  logical rows W − 2 down to 0 one row down, bottom-up, row j being A + 598 j below k and
  Q + 598 (j − k) from k. So the tail moves first, A + B row k − 1 goes to Q row 0, and
  A + B moves as stock; the line painter then writes row 0. The stock height with no split
  still passes every copy through; the model refuses a split at the stock height, k > 58,
  or a tail without a split. Proof: a 74-row waterfall split at 58 in
  `test_scope_scroll.py` (every row once, in that order, nothing lost). The hook is 192
  bytes at 0x0C001EF0 (region 0xC0), clear of the ext-TX label's 0x0C001FE4. It tests the
  count before the loop: W = 0 and W = 1 move nothing and write nothing outside the buffer
  (emulated, with the host model `scroll_moves`). The first version ran the loop body once
  first, so W = 1 copied the 598 bytes below A onto row 0 (found by the New-layout agent).
- **The extra blit** (hook kind 3, `extra_asm`, `extra_record`). The entry's word points
  at a record: main buffer (u32), extra cell (u32), extra y and h (u16), extra buffer
  (u32). The hook writes the main descriptor as kind 1 does, then saves PR, r0 and r4-r7,
  pushes the flag, the extra h and w (the blit reads its arguments at @r15, @(4,r15),
  @(8,r15), §7), points the extra cell's descriptor at the extra buffer and h, and calls
  the blit with r5 = the extra cell and r7 = the extra y. It then pops everything and
  jumps to the main blit as before, so the main call is unchanged. Proof:
  `test_scope_state2.py`, a test-only kind-3 entry on the waterfall call: one more call
  through the idle SPECTRUM cell (0x0C37D2A4) with the record's y, h and buffer and the
  main call's x, w and flag, then the main call exactly as without it, and r15 as on entry.
  That the panel shows the two parts as one picture is for the bench [inferred].
- **The fill rectangle's far edges are inclusive [verified by emulation].** The bar-zone
  clear's stock chain, run in our interpreter once it models the SH-2A 32-bit
  `@(disp12,Rn)` moves (`tests/test_sh2a_emu.py`): the rectangle routine 0x0C03740C stores
  (x0, top, x1, bottom) as given; the fill 0x0C025B1C clips it to the context and calls
  0x0C053AC8, which passes the target's draw callback w = x1 − x0 + 1 and
  h = bottom − top + 1 (`test_the_stock_fill_includes_the_far_edges`). The fill's other
  path, 0x0C05380C, computes the width the same way (`sub`, `add #1`) [verified static].
  So the stock clear (106, 112) covers 7 rows, y 106–112, and a rectangle
  (top, bottom) = (t, t) clears exactly row t. The earlier notes called the bottom
  exclusive; that was wrong.
- **No state uses any of it yet.** S3b's states 3, 4 and full-screen 5 do (§19).

## 19. S3b: states 3, 4 and 5-full [verified]

S3b adds the full-screen states and the transmit fallback on top of S3a, using only the
stock buffers (§15) and the freed image block. A scope tap now cycles 1 → 2 → 3 → 4 → 5 → 1
(the S1 wrap table is `0102030400`). Proofs, all differential emulation against the
pinned stock image or against host models: `test_scope_state2.py` (blits, meters,
rectangle, transmit), `test_scope_painters.py`, `test_scope_scroll.py`,
`test_scope_path.py` (the five-state cycle) and `test_layouts_model.py`.

- **Geometry.** States 3, 4 and 5 hide the meter: the scope runs from y 97 to 201 (104
  rows), with the 106-row frames derived from stock frames 825-832 (`frame-82x-106-s3`,
  `-s4`), frame 159 at 106 rows and the centre lines 152 and 167 at 104 rows: 19 derived
  images at 0x0C0B3800-0x0C0C8B9C in the freed block. State 5 is state 3's layout with
  SPECTRUM forced through the stock path table (as 5-lite).
- **Buffers** (§15 table): SPECTRUM mode splits the 104-row spectrum into a top part, A + B
  rows 1-45 (A + 598, clear of A row 0, which the line painter writes on every point),
  and C rows 0-58 below it. State 3 WATER FALL puts the 51-row spectrum in C and the
  52-row waterfall in A. State 4 WATER FALL puts the 29-row spectrum in C rows 0-28 and a
  74-row waterfall in A + B rows 0-57 plus a tail in C rows 29-44 (C + 29 × 598).
- **Extra blits** (kind 3, §18): the SPECTRUM top goes through the idle waterfall cell
  0x0C37D2A8 at y 97, h 45; state 4's waterfall tail through the idle SPECTRUM cell
  0x0C37D2A4 at y 185, h 16. The main blits are unchanged.
- **Hidden meters** (hook kind 4): the hook returns with `rts/n` before the blit for the
  meter calls (0x0C00ADA0, 0x0C014FEC, 0x0C0150F8, 0x0C014F14, 0x0C014F68). No caller
  reads r0 after those blits [verified, disassembly]. The bar-zone clear still runs, so
  the rectangle hook sets it to row 205 alone, (205, 205): both far edges are inclusive
  (§18), and row 205 is cleared by 0x0C00AC28 on every redraw anyway [inferred safe].
  Row 206, the soft-key bar's top row, is not touched.
- **Painters.** Full SPECTRUM: N = 104, split 45, from the 59-row sprites through row map
  `sprite_rows(59, 104)` and column map `column_map(104, 59)`; painted in SPECTRUM mode
  only (always in state 5). WATER FALL spectrum: state 3 N = 51 into C through
  `column_map(51, 29)` and `sprite_rows(29, 51)`; state 4 N = 29 into C, no maps; state 5
  never. The tables live in the tail (0x0C0B2A34-0x0C0B2B80).
- **Scroll** (S3b record: W u16, k u8, gate u8, Q u32). The hook moves to the freed tail at
  0x0C0B3200 (260 bytes; the copy literal 0x0C016004 points there) and frees its pad
  region. A gated record (states 3 and 4) scrolls only while frame 0x21 byte 0 bit 6
  shows WATER FALL mode (the hook calls 0x0C019D02(33), then masks FPSCR as stock does),
  so the split spectrum and the waterfall never share A + B rows in one mode. W = 0
  (state 5) never scrolls; W ≤ 1 moves nothing (§18).
- **Transmit fallback.** Frame byte 2 bit 1 (0x0C31CF79 bit 1, the TFT copy of MAIN's
  TX status) selects the second half of a 16-byte state map: RX `0 1 2 3 4 0 0 0`, TX
  `0 1 0 1 0 0 0 0`. So in TX states 3 and 4 draw as states 1 and 2 (the meter comes
  back), and state 5 draws with state 1's geometry but keeps SPECTRUM forced (the path
  table is still indexed by the state byte). Every routine uses the same index
  (`index_asm`): the hook and the rectangle hook apply rule P0 (frame 0x20/0x21) after
  it; the painter and the scroll hook do not.
  **This needs MAIN's `tx-status-bit` patch (#85).** On stock MAIN the bit is always 0, so
  states 3, 4 and 5 keep the meter hidden during TX [inferred: the TFT side reads only
  that bit, verified; that stock MAIN leaves it 0 is from #85's analysis]. The bench procedure lists #85 under "Needs first".
- **Tap areas (maintainer decision 2026-12-03).** States 1 and 2 keep stock's area, S1's
  entry (2, 137, 315, 60), y 137-197; the full-screen states 3-5 take their whole frame,
  y 96-201 (the hit test is inclusive, so h = 105); in transmit every state takes stock's,
  the area of the layout drawn. The stock hit test 0x0C01D9F0 points r6 at the screen's
  table at 0x0C01DA20 before it scans the entries [verified, disassembly]; S2 replaces
  those 20 bytes with a call to our routine at 0x0C0B2B80 (140 bytes, the freed tail),
  which, when table 0 has S1's five entries, writes entry 4's y and h (0x0C258E84,
  0x0C258E88) from the area table at 0x0C0B2C10 for the engine's state index (transmit
  included) on the scope screens (frame ID 0x20/0x21, rule P0), else stock's, and then sets
  r0-r2 and r5-r7 as the stock instructions did. So the entry is right before every scan,
  for every touch event, whatever changed the state (a tap, the start state, transmit).
  Proof: `test_scope_touch.py`, the whole hit test with S1's filter, emulated, against the
  build without S2: states 1 and 2 (and state byte 255), transmit in every state, and other
  screens are identical for every y 0-239, seven x values and both touch events (registers,
  filter outputs, state byte and all RAM, table 0 included); in states 3-5 a touch-down on
  x 2-317, y 96-201 advances the state, a held finger does not, and every other touch gives
  the same result as before (only the stock scratch copy of the last scanned entry,
  0x0C31FC10-0x0C31FC17, differs) [verified]. That table 0 (in the loaded image) is
  writable at run time is **inferred**, like the pad's state byte (§7); the bench
  writability gate checks both. If it were not, states 3-5 would keep stock's area: a safe
  failure. S1 alone keeps stock's area in every state.
- **Known cosmetic effects [inferred, for the bench]:** after a mode switch in states 3
  and 4, stale rows stay until they scroll out or are repainted; during TX the sweep
  probably stops, so frozen buffers show in state 1/2 geometry.

## 20. Freed-block allocation (one table for Classic and the New layout)

The engine (`scope-layout-s2.toml`) owns its tables for every state index, Classic's 0-4 and
the New layout's 5-6 (PR 3b, option E). Outside the freed block it also uses the pad: S1's
tap step at 0x0C001B90-0x0C001BB1 (`advance_asm`, 34 bytes, `scope-layout.toml`), S2's
tap-rule word at 0x0C001BBC and its path routine at 0x0C001BC0-0x0C001BEB (`path_asm`, 44
bytes).

The repack of frames 825-832 frees 0x0C098A20-0x0C0E3F80 (`images.md` §5). Classic (the
engine and its art, `scope-layout-s2.toml`) grows **up** from the bottom; the New layout
(`new-layout.toml`) grows **down** from the top. Each owner stays inside its range; a new
`[[section]]` or `[[image]]` is added to this table in the same PR.

| range | what | owner |
|---|---|---|
| 0x0C098A20-0x0C09E9DB | frames 825-832, row-RLE (the repack itself) | both (same record) |
| 0x0C09E9DC-0x0C0B1FFF | state-2 art and WATER FALL sprites (32 images, up to 0x0C0B0EEC + its size) | Classic c1/c2 |
| 0x0C0B2000-0x0C0B207F | bar-zone clear hook (`rect_asm`, 128 bytes) | engine (Classic c2, 3b) |
| 0x0C0B20A0-0x0C0B20E7 | tap rule (`tap_asm`, 72 bytes; sets the clear flag on a New toggle) | engine PR 3b |
| 0x0C0B20E8-0x0C0B20FF | free | engine |
| 0x0C0B2100-0x0C0B216F | tile routine (`tiles_asm`, 112 bytes; table 0's New entries 5-8) | engine PR 3c |
| 0x0C0B2170-0x0C0B217F | free | engine |
| 0x0C0B2180-0x0C0B21A7 | tile entries (`tile_entries`, 40 bytes, kind "bytes") | engine PR 3c |
| 0x0C0B21A8-0x0C0B2B7F | free | engine |
| 0x0C0B2B80-0x0C0B2C2B | tap-area routine (`touch_asm`, 172 bytes; calls the tile routine) | engine (Classic S3b, 3b, 3c) |
| 0x0C0B2C40-0x0C0B2C87 | start-state routine (`start_asm`, 72 bytes, §22) | engine (Classic, 3b) |
| 0x0C0B3000-0x0C0B31E3 | painter (`paint_asm`, 484 bytes; calls the sweep routine at column 0 of a fill-1 block) | engine (Classic S3a, 3b) |
| 0x0C0B3200-0x0C0B3317 | scroll hook (`scroll_asm`, 280 bytes) | engine (Classic S3b, 3b) |
| 0x0C0B3800-0x0C0C8B9B | full-screen art (19 images) | Classic S3b |
| 0x0C0C8B9C-0x0C0C9887 | engine tables, seven states (`engine_tail`, 3308 bytes): hook table, state map (32 bytes), cell maps (Classic and New), painter blocks, extra records (Classic and New), scroll rows, bar rows | engine PR 3b |
| 0x0C0C9888-0x0C0C99D3 | engine byte tables (`byte_tables`, 332 bytes, kind "bytes") | engine PR 3b |
| 0x0C0C99D4-0x0C0C99EF | tap areas (`touch_areas`, 28 bytes) | engine PR 3b |
| 0x0C0C9A00-0x0C0C9C93 | New scope code (`new_code`, 660 bytes): frame routine 0x0C0C9A00 (`frame_asm`), sweep routine 0x0C0C9B80 (`sweep_asm`) | engine PR 3b |
| 0x0C0C9C94-0x0C0C9CFF | free, reserved for the engine | engine |
| 0x0C0C9D00-0x0C0CA49F | New frequency marker lines (`centre-line-152-40`, `-167-40`, `-152-113`, `-167-113`, 4 images) | engine PR 3b |
| 0x0C0CA4A0-0x0C0CBFFF | free, reserved for the engine | engine |
| 0x0C0CC000-0x0C0CCD1F | VFO-A glyphs (`nl-a-*`, 11 images) | New layout PR 2 |
| 0x0C0CCD20-0x0C0CCFFF | free, reserved for the New layout | New layout |
| 0x0C0CD000-0x0C0CDFFF | tile and channel-badge mask font (`mask_font` of `nl-text-11`, 2325 bytes, kind "bytes"; 0x1000 reserved) | New layout PR 3c |
| 0x0C0CE000-0x0C0CEFFF | tag and DG-ID mask font (`mask_font` of `nl-tag`, 3433 bytes, kind "bytes"; 0x1000 reserved) | New layout PR 3c |
| 0x0C0CF000-0x0C0CFFFF | top section (`top_asm`, 1804 bytes; 0x1000 reserved): y 0-53 cleared, the arc box outline, the right-column badges, the VFO-B row and the status-line tag | New layout PR 3d |
| 0x0C0D0000-0x0C0D07FF | VFO-B digit mask font (`mask_font` of `nl-digits-b`, partial, 917 bytes, kind "bytes"; 0x800 reserved) | New layout PR 3d |
| 0x0C0D0800-0x0C0D0FFF | MENU page and clock-frame hooks (`menu_asm`, 768 bytes; 0x800 reserved): +0 in place of the stock page routine 0x0C00B300 (literal 0x0C008C10), +4 the page drawn from the status hook's menu entry (scope_layouts §7.14), +8 in place of the record lookup behind 0x0C00946C, which keeps frame 0x75 from redrawing the Classic header (§7.15) | New layout, MENU stage 1 |
| 0x0C0D1000-0x0C0D59FF | free, reserved for the New layout | New layout |
| 0x0C0D5A00-0x0C0D5CAB | frame routine's drawing-context save area (684 zero bytes, written at run time, §21) | engine PR 3b |
| 0x0C0D5D00-0x0C0D5FAB | drawing-context save area (`ctx_save_asm`, 684 zero bytes, written at run time, §21) | New layout PR 3a |
| 0x0C0D6000-0x0C0D7BFF | status-line mask font (`mask_font`, 1994 bytes; 0x1C00 reserved) | New layout PR 3a |
| 0x0C0D7C00-0x0C0D89FF | status-line hook and its text tables (`status_asm`, 3516 bytes; 0xE00 reserved): entries +0 status line and tiles, +4 DG-ID text, +8 / +12 the meter hook's context save and labels, then the helper `bra` table at +16 that the top section calls through | New layout PR 3a, 3c, 3d |
| 0x0C0D8A00-0x0C0D8DFF | status-line colours and bar tables (`status_tables`, 736 bytes, kind "bytes": colours, accent outline, label, fill and badge-text colours, bar tables; 0x400 reserved) | New layout PR 3c, 3d |
| 0x0C0D8E00-0x0C0DBADB | digits hook, meter hook, needle routine and span blocks | New layout PR 2 |
| 0x0C0DBADC-0x0C0E3F7F | generated images (13, packed down from the top) | New layout |

## 21. The stock drawing context and the fill [verified]

The New-layout status hook (PR 3a) draws over the stock sub display with the stock calls
SET_CLIP 0x0C0287BC, SET_COLOUR 0x0C0288B0 and the fill 0x0C025B1C, on the context whose
pointer is at 0x0C31CEA0. An earlier note said the fill writes nothing in the context
[inferred]. That was wrong.

- **Size: 684 bytes [verified, static and emulation].** 0x0C0557C2 allocates the context
  with 0x0C02F280(1, 0, 684) and clears 684 bytes with 0x0C01E22C before it fills in the
  fields. Stock reads ctx + 36 with `mov.l`, so the context is 4-aligned.
- **The fill writes the context [verified, static and emulation].** Whenever ctx + 36
  (the pen colour that SET_COLOUR sets) is not -1, the fill ends with the outline step
  0x0C053644. That step ends with `mov.w r1,@(50,r12)` at 0x0C0537EA, where r12 is the
  context (copied from r4 at 0x0C05364E and not changed in between): ctx + 50 = 0. The
  line routine it calls writes the same word (0x0C067840). With a pen wider than 1
  (ctx + 40 / + 42 > 1 and ctx + 46 not 0), the outline also goes through 0x0C061770,
  0x0C064ECC, 0x0C064B48 and 0x0C06C9B0, which use ctx + 452 to + 604 as scratch (stores
  at + 452 to + 476, + 504 / + 506 and + 508 to + 604) [verified static]. All of these
  words lie inside the 684 bytes.
- **Emulation.** `tests/golden/test_stock_fill_ctx.py` runs the pinned stock image from
  reset in our interpreter: `_INITSCT`, then start-up to just after the first full-screen
  blit of 0x0C007604, which creates the context. Only the pin and clock set-up
  (0x0C01BE90, 0x0C01BFE4, peripheral writes) is skipped. Stock builds the context at
  0x0C2A3544 there, with its target 0x0C323B4C set up by 0x0C0496E0: the span-fill
  callback at target + 80 is 0x0C0498D4, a plain frame-buffer span fill that does not
  touch the context, and target + 92 is 0. The REAL SET_CLIP, SET_COLOUR and fill then
  run with no stubs. Every byte the fill writes is on its stack, in the frame buffer, or
  the u16 at ctx + 50, written at 0x0C0537EA. The test checks this for the hook's band
  fill, a glyph rect, a rect clipped at the edges and one wholly outside the clip. The
  emulated start-up reads 0 from every peripheral register, so it shows the
  configuration that stock builds without hardware input. It is not a census of every
  configuration; the static facts above cover the rest.
- **Consequence for the hook [verified].** After the stock call, the hook copies all 684
  bytes of the context to a save area at 0x0C0D5D00 (§20). It reads each word back, and
  if one did not stick (an image that is not writable at run time) it returns at once, so
  the stock sub display stays. After the overdraw it copies the 684 bytes back. The
  context therefore ends exactly as the stock routine left it, whatever the fill or a
  wide pen writes inside it. `tests/test_new_layout_status.py` has the fill stub
  scribble over all 684 bytes on every call, and checks that every byte comes back.
  - That the loaded image is writable at run time is **inferred**, as for the scope state
    byte (§7). Bench `scope-layout` 5.6 step 3 (the writability gate) covers it.
  - Writes outside the context: none in the emulated configuration (ctx + 46 = 0, so no
    wide pen). The wide-pen path's context stores are all inside the 684 bytes, but its
    callees (0x0C06528E and others) also store through other pointers, and where those
    point is **unverified**. The hook never sets a pen width, so it only meets that path
    if stock left a wide pen set.

### 21.1 The fill's interior colour (PR 3d) [verified]

An earlier reading had the fill paint the whole rect in the pen colour. That was wrong, and
it only looked right because of the colour the context holds at boot.

- **Edge and interior [verified, emulation].** The fill 0x0C025B1C paints the rect's 1 px
  edge in the pen colour (ctx + 36, set by SET_COLOUR 0x0C0288B0) and everything inside it
  in the RGB565 word at ctx + 60. A rect 2 px wide or high is all edge.
  `tests/golden/test_stock_fill_ctx.py` runs the real SET_CLIP, SET_COLOUR, 0x0C055950 and
  the fill on the booted context and checks every pixel of four rects.
- **Setting it [verified, static and emulation].** 0x0C055950(ctx, colour) stores the
  colour as given at ctx + 648 and its RGB565 form at ctx + 60 (through 0x0C055A54 when
  ctx + 660 = 1). 0x0C055B38 sets ctx + 56 and + 644, and 0x0C02886C(ctx, a, b) calls
  both. Stock sets the pen and the interior before each fill it makes. At boot ctx + 60 is
  0 (black).
- **Where stock leaves it [verified, emulation].** On the main screen the stock MULTI bar
  routine (its fill at 0x0C013EBE) leaves ctx + 60 = white. A hook that only calls
  SET_COLOUR before a fill therefore drew white interiors on the composed screen: the
  VFO-A box hid the digits, and the tiles and the scope frame were black only where
  ctx + 60 still held the boot value.
- **Consequence [verified].** Every New-layout fill now calls `SET_FILL` (0x0C055950)
  with the same colour as SET_COLOUR: the status hook's colour helper (which the top
  section uses too), the needle routine (which the digits hook's box clear also goes
  through; it puts ctx + 60 and + 648 back as it found them, since the meter and digits
  hooks do not save the whole context) and the scope frame routine. The status hook and
  the frame routine restore the whole 684-byte context afterwards anyway (§21).
  `tests/golden/test_new_layout_screen.py` runs the whole stock main-screen routine on
  tft-final and checks y 0-86 against the model pixel for pixel.

## 22. Start state from menu 158 [verified]

> **PR 3b:** the routine no longer excludes NEW. A 158 change applies in both styles (under
> NEW, byte 4 shows SPECTRUM ONLY and any other byte SPLIT, `scope_layouts.md` §7.13), so a
> 159 change also re-applies 158 both ways. The NEW-exclusion text below describes #222 as
> it merged.

Item 158 (`patches/menu-display/`, WS7 #164) chooses the Classic layout state at power-on;
C-M 5.4 asks that the TFT also change layout at once when the item changes, keep it over
a power cycle, and still cycle on taps.

**What MAIN sends** [verified, `patches/menu-display/README.md` "How it works", golden test
for all 256 setting values]: frame 0x21 (and the full refresh 'p', 0x70) byte 0x52 carries
layout − 1 of item 158 in bits 1-2 (its bits 0-1) and bit 4 (its bit 2), item 159 in bit 3
(1 = NEW), the extended-TX indicator in bit 0 and menu 115 in bit 6. The frame is
change-driven.

**Where the TFT receives it** [verified, disassembly of the stock image]:

- The receive routine 0x0C01A00A dispatches on the frame ID. Frame 0x21 (0x0C01A150)
  copies frame bytes 1-81 to 0x0C31CF78 and bytes 82-100, the 19 scope bytes, to
  **0x0C31CFC9**: `mov.l @(pool 0x0C01A294),r4` at 0x0C01A16C, `mov #19,r6`, `mov r2,r5`,
  `mov.l @(pool 0x0C01A258),r3` (the copy routine 0x0C01DEFC) at 0x0C01A17A,
  `jsr/n @r3` at 0x0C01A17C, then `bra` to the epilogue 0x0C01A516.
- Frame 'p' (0x0C01A37C, reached from the ID compare at 0x0C01A07C) copies the same 19
  bytes to 0x0C31CFC9 the same way: `mov.l @(pool 0x0C01A53C),r4` at 0x0C01A396, the copy
  routine through `mov.l @(pool 0x0C01A524),r3` at 0x0C01A3A2 and `jsr/n @r3` at
  0x0C01A3A4. Its next instructions set r1, r5, r7, r4, r2, r6 and r3 before reading them.
- Each destination pool word, 0x0C01A294 and 0x0C01A53C, is read by that one `mov.l` and
  nothing else (a census of every `mov.l @(disp,pc)` in the image;
  `tests/golden/test_scope_start_state.py`).
- 0x0C31CFC9 is in BSS 0x0C2A0010-0x0C3747E0, which the start-up routine 0x0C01DD4C
  (`_INITSCT`, table 0x0C26090C) fills with zeros, so byte 0x52 reads 0 before the first
  frame.

**No guard before the first frame 0x21.** The accessor 0x0C019D02(0x21) copies the 19
bytes from 0x0C31CFC9 to 0x0C31D920 and always returns 0x0C31D920 (the return is `rtv/n
r5`; the same holds for 0x20 and 0x0C31D661), so the `tst` of the returned pointer at
0x0C008A96 never skips the scope. Until the first frame 0x21 the main screen therefore
draws from a zero record. A start state read at the first scope draw could read that zero,
so the state is set on **receipt** instead. (The earlier "no scope before the first 0x21"
row in `scope_layouts.md` §12 is corrected there.)

**The hook.** At each of the two sites the destination load becomes `mov.l @(same
pool),r3`, the load of the copy routine becomes `nop`, and the pool word holds
`start_asm` (0x0C0B2C40). The stock `jsr/n @r3` then calls our routine with r5 = the
source and r6 = 19, exactly as before. The routine:

1. reads the old byte 0x52 at 0x0C31CFC9;
2. calls 0x0C01DEFC with r4 = 0x0C31CFC9, so the copy is stock's;
3. if bits 1-4 changed and bit 3 is clear (Classic), writes layout − 1 to the state byte
   0x0C001B80 (values 5-7, never sent, give 0);
4. returns with r8-r15 and the copy routine's r0.

So the first frame after power-on (old byte 0) sets the menu's state; a changed menu value
is applied at once; a frame with the same value leaves a tap's state; with item 159 =
NEW the state byte is never written. Bit 3 is one of the compared bits, so switching
back from NEW to CLASSIC counts as a change and applies the current item-158 value. Proven by differential emulation in
`tests/golden/test_scope_start_state.py`.

## 23. No PC-relative load in a delay slot (round-C lock-up)

The round-C TFT image TF (`040aee77…`) locked the display on the radio: at once on any scope
tap (Classic), at once when menu 159 was set to NEW, and at power-on with 159 = NEW (the
`YAESU` start screen stayed up). Release 1's image W, under the same MAIN and DSP, did not.

**What TF held [verified, by reading the patch sets and their tests].** The Classic tap
cycle 1 → 2 → 3 → 4 → 5 with every state drawn by the engine (S2, S3a, S3b), and the whole
New layout: meter, digits, status line, tiles, top rows, scope frame, sweep and tap toggle.
`docs/user/WHATS-NEW.md` still said "drawing still to land" for both; it is corrected.

**Under our interpreter, nothing hangs [verified].** On TF booted from reset
(`test_new_layout_screen.py`'s harness), the stock main-screen routine 0x0C008A04 with the
real scope routine returned, stack balanced, for every state byte 0-4 with frame-0x21
byte 0 = 0x00, 0x40 (Classic, both scope modes), 0x08 and 0x48 (NEW): 3.7-6.6 million
instructions each. The tap through the stock hit test also returned.

**Our code had a PC-relative load in a delay slot [verified, from the patch sets' sources
and a scan of TF against stock].** Exactly three generators did, and nothing else in any
patch set (the scan `tests/test_sh2a_delay_slots.py` runs):

| where | when it runs | instruction pair |
|---|---|---|
| S1 filter 0x0C001C28 (`filter_asm`) | every scope touch-down, both styles | `bra` tap step; `mov.l` state-byte address → r1 |
| New frame routine 0x0C0C9A2C… (`frame_asm`) | every scope draw under NEW | five `bsr 50f`; `mov.l` routine address → r11 |
| New sweep 0x0C0C9BC0 (`sweep_asm`) | under NEW, menu 118 outside 1-7 | `bra 5f`; `mov.l` default palette literal → r1 |

The T2 bench images (S1 alone, before PR 3b) and W have none [verified, same scan].

**Why that locks the radio [inferred].** Our interpreter computed such a load from the
slot's own address. The real CPU does not:

- the SH-1/SH-2 and SH-2E manuals compute a PC-relative load in a delay slot from the
  *branch target* + 2 (the MOVA note; binutils bug 20714 cites the SH-2E text);
- the SH-3 and SH-4 manuals forbid it: on SH-4 it raises the slot illegal instruction
  exception;
- the stock compiler does not emit it: a scan of 0x0C000800-0x0C060000 finds only 16 byte
  pairs that look like a delayed branch with a PC-relative load after it; the four read
  (0x0C006274-0x0C00628E, 0x0C006EE6, 0x0C02D3C4) are literal-pool words, and the rest are
  repeated data patterns such as 0xAAAA and 0xB4B4 [inferred];
- the SH-2A manual's own text was not to hand [unverified which of the two the SH-2A does].

Either way TF ran something else on the radio. With target + 2, the filter's r1 becomes the
word at 0x0C001BA0 (0x7001001C, tap-step code) instead of 0x0C001B80, and the tap step
reads its jump cell from 0x70010058; the frame routine calls through a word read from its
own code. With a slot illegal instruction exception, the stock handlers are a bare
`rte; nop` (slot illegal, vector 6, at 0x0C000884; CPU address error, vector 9, at
0x0C00088C; VBR = 0x0C000010 set at reset 0x0C000806 [verified]): the
`rte` returns to the branch, which faults again for ever. Interrupts still run, so the radio
keeps working behind a frozen display, and nothing resets it. That matches all three
symptoms [inferred; the bench confirms].

**MAIN's part.** The tap lock-up needs no MAIN change: the filter runs on any scope tap.
The NEW lock-ups need the final MAIN: only `menu-display` sets byte 0x52 bit 3. At power-on
MAIN's first frame 0x21 carries it, so the first scope draw runs the frame routine, before
the main screen replaces the start screen. No other MF byte (tx-status-bit, rx-state-bits,
scope-frame, po-in-tx, menu-waterfall, tile-keys) reaches the three sites [inferred from
the table above: none of them gates the filter, and the frame routine runs under NEW
whatever they hold].

**The fix [verified by emulation].** Each load moves before its branch (the filter's slot
becomes a `nop`, its pool stays at 0x0C001C30; the frame routine's slot sets r4 = the
context, which its helper did before; the sweep takes a `bt` past the indexed load).
`tests/sh2a_emu.py` now raises `ModelError` for a PC-relative load in a delay slot, so the
old images fail every emulated tap and NEW draw (filter at 0x0C001C2A, frame routine at
0x0C0C9A2E) and the fixed ones pass; `tests/test_sh2a_delay_slots.py` reads every `sh2a`
source in every patch set. **Rule for all SH-2A code we write: never a `mov.w`/`mov.l
@(disp,PC)` or `mova` in a delay slot.**
