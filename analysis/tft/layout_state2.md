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
  `tests/test_layouts_model.py::test_state_2_gives_patch_c_published_values` asserts this for
  all 46 record-driven sites, and `test_meter_row_maps_give_the_overlay_and_bar_sites` asserts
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
  `level = round(29·v/255)` (`mulr` with the 0x80808081 reciprocal). 0x0C015D2E is the clamp
  `level ≥ 29 → 28`, stored to 0x0C31CE70. 0x0C015D88/DF6/E14/E7E are `cmp/ge` loop bounds over
  the rows. 0x0C015D92/E1E multiply the row by 29 to index the 29 × 29 fill sprite, so they are
  the **sprite stride**: in state 2 the sprite must be S × S, which is why the fill-sprite
  pointers change too (§3).
- **SPECTRUM mode painter 0x0C015A12.** The same pattern with 59 and 58 (clamp stored to
  0x0C31CE68).
- **Waterfall scroll 0x0C015E98.** 0x0C015F46/F82 bound the loop of rows − 1. 0x0C015F4E and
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
| 0x0C01513C | `mov` r12 | 112 | 107 | bar-zone clear, bottom y (exclusive) | 107 | verified stock, role |

- Overlay 144 is drawn from source rows 4–17 of the meter, and overlay 131 from rows 20–33.
  Each loses one row to the label-column map, so h = 13. The new y is 90 + the row's index after
  the drop: 91 and 106.
- The overlays are cropped to 35 px. Column 35 is blank in both images [verified with our
  decoder, `ft991a.tft_images`].
- The bar zone is meter rows 16–21. The scale map drops rows 17 and 20, so 4 rows remain, at
  indices 13–16: y 103 up to 107.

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

The painters' and the waterfall scroll's row counts (§2, 20 sites) and the bar-zone clear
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

## 9. Open items

- The timer unit, and therefore the redraw period: unverified (bench: time to the new layout
  after a tap).
- Whether the blitter uses a type-12 descriptor's size field: unverified. Write h × 598.
- Box 145 at 36 or 42, and the other pages stock or compact (option (a) recommended): for the
  maintainer.
- A lossless or different scale row map for the background images: bench decision, data only.
