# TFT facts for the CW decoder: font 4 glyphs and the header text field (WS8 D8.5, plan F0.9)

Static analysis of the stock TFT V02-00 (`TFT_AH067M_V02-00.bin`, SHA-256 `7df2119c…4582fd4`)
with GNU objdump (`-m sh2a`, big-endian) and `scripts/font_cover.py` (run with `python -I`).
Nothing was executed. Claims are tagged **verified**, **inferred** or **unverified**.

The CW decoder plan (`docs/plans/swr-and-cw-decode.md`, item F0.9, and
`analysis/dsp/cw_decode.md` §3.5 and §4.3, both on unmerged branches) shows decoded text in the
12-character header field with a MAIN-only patch (C5). It asked two things of the TFT: which
characters font 4 can draw, and whether the field is drawn outside C4FM.

## 1. Summary

- **Font 4 is a 12 × 15 anti-aliased bitmap font with 83 glyphs** (space, 82 visible). It has
  `0–9`, `A–Z`, `a–z` and **`. , ? / = + - ' ( ) : " @ !`**. Of the CW punctuation set only
  **`;` is missing**. Also missing: `< > [ \ ] ^ _ { | ~` and the backtick [verified].
- **A byte without a glyph draws a blank cell**, not a box: the driver falls back to the
  space glyph. There is **no character-set mapping** anywhere on the TFT path; every byte
  indexes the glyph table directly [verified, except where tagged in §2.3].
- **The 12-character field is frame bytes 44–55, not 20–29.** F0.9's "frame bytes 20–29"
  is the 10-character C4FM station field on the sub display; the plan's header ticker
  (C5) uses bytes 44–55 (`cw_decode.md` §4.3 has it right).
- **Bytes 44–55 are drawn in every header state and on every page that draws the header**
  (all but the opening, version, panel-test and 0x73 pages). The only condition is
  **frame byte 44 ≠ 0**. The TFT does not look at the mode, C4FM or memory state [verified].
  So the ticker needs no TFT patch.
- **Bytes 20–29 are drawn only when sub-display mode (frame byte 8 bits 3–0) is 3**, which
  MAIN sets only in C4FM. They are not usable for CW text [verified TFT side; MAIN side
  verified in `status_block.md` §2.3].

## 2. Font 4

### 2.1 From font number to glyph table [verified unless tagged]

- 0x0C018F08 (the text routine, `ext_tx_label.md` §5) passes the font number to 0x0C037314,
  which returns the 41-byte font record. 0x0C0289AC copies record byte 33 (the size: 12 for
  font 4) into words 0 and 2 of a 24-byte font descriptor (0x0C0289F4–0x0C028A10). The face
  name in the record (MS Gothic) is never used to find glyphs: no font file is in the image.
- The font driver is the block 0x0C05B4E0–0x0C05B9D0. Its entry points are returned by the
  procedure-address switch that ends at 0x0C049F70 (0x0C05B4E0, 0x0C05B516, …, 0x0C05B67E,
  …). The descriptor is copied into the font object by 0x0C05B596 [inferred: reached through a run-time hook, like §2.1's last point].
- **Glyph selection, 0x0C05B67E.** It switches on descriptor word 0 (0x0C05B6BA–0x0C05B73E):
  7 or 8 → table RAM 0x0C383310, cell 8 × 15; **12 → table RAM 0x0C38716C, cell 12 × 15**;
  13 → table RAM 0x0C38CBC0, cell 13 × 20; 15, 17, 20, 22, 26, 45, 100 → a second switch on
  word 1 with other tables. Each of these three table addresses is referenced only there
  (0x0C383310 has a second literal for the word-1 switch, in the same routine).
- It takes the next byte of the string, `& 0xFF`, and loads `table[byte]`. **If that entry is
  NULL it uses `table[0x20]`** (`mov.l @(128,r4)`, 0x0C05B7FE–0x0C05B818). Glyph format: 8-bit
  coverage, width × height bytes, row-major. Advance = cell width + font-object byte 21.
- The tables are in .data: RAM 0x0C38716C is ROM 0x0C2732AC (`_INITSCT` copies ROM
  0x0C260920–0x0C2A0010 to RAM 0x0C3747E0, `NOTES.md` §2). Every non-NULL entry of the
  12-pixel table is 180 bytes (12 × 15) from the next, and no two bitmaps are equal.
- **Inferred (strong):** that the text drawer reaches 0x0C05B67E through the function
  pointer at RAM 0x0C37FF7C (0x0C025D58). That pointer is filled at run time, so the store
  was not seen. Supporting it: the iterator the drawer passes (string pointer at +0, advanced
  pointer written to +4) is exactly what 0x0C05B67E reads and writes, and no other code in the
  image selects a glyph table.

### 2.2 Coverage [verified]

`font_cover.py` lists the entries; the bitmaps were rendered (outside the repository) and
checked by eye. All are real, distinct glyphs in an italic sans style; only 0x20 is blank.

| font size | cell | glyphs | printable ASCII missing | CW set missing |
|---|---|---|---|---|
| 8 (font 3) | 8 × 15 | 0x0A, 0x0D, 0x20–0x7E except the backtick, 0x80, 0xFE, 0xFF | backtick | none |
| **12 (font 4)** | **12 × 15** | **0x20–0x3A, 0x3D, 0x3F–0x5A, 0x61–0x7A, 0x7D** | **`; < > [ \ ] ^ _ { \| ~`, backtick** | **`;`** |
| 13 (font 2) | 13 × 20 | as font 4, plus 0x7E, 0x7F | `; < > [ \ ] ^ _ { \|`, backtick | `;` |

CW set checked: `. , ? / = + - ' ( ) : ; " @ !`. Note that font 3's cell is 8 × 15 although
its size is 8; the routine places the pen at y and draws 15 rows.

Consequences for the decoder [inferred]:

- MAIN (C4/C5) should map `;` to a character that exists (for example `:`), or accept a
  blank cell. Prosigns that are usually written with `<…>` cannot use `<` or `>`; the common
  single-character forms `+` (AR) and `=` (BT) exist.
- Lower case exists, so MAIN may send either case. Upper case matches the CW convention.
- This corrects `scope_layouts.md` §7.10, which expects a fallback box for bytes without a
  glyph: the stock TFT draws a blank cell, and the memory-tag set is not full printable ASCII
  in font 4.

### 2.3 Character-set handling [verified unless tagged]

- 0x0C018F08 draws each byte on its own: it copies byte i (`extu.b`) into a 2-byte buffer
  cleared to zero and calls the string drawer 0x0C025C8C on it (0x0C019036–0x0C019052). The
  pen position comes from the loop counter, not from the glyph, so every cell is size + spacing
  wide (13 px for the header).
- No table, case conversion or Shift-JIS decoding sits between the frame byte and the glyph
  index. Bytes 0x01–0x1F, 0x7F–0xFF and the missing printable characters all draw the blank
  space glyph in font 4.
- A **0x00 byte inside the field** gives an empty string; 0x0C025C8C returns without drawing at
  its first-byte test (0x0C025D3C) on the path where the context hook at +108 is NULL, so the
  cell stays blank [inferred: the hook path was not traced].

## 3. The header text field

### 3.1 Which bytes [verified]

| frame bytes | record offset | content | drawn by | condition |
|---|---|---|---|---|
| 20–29 | 19–28 | 10 chars, C4FM station / call | sub display 0x0C00A082 → 0x0C00A3E2: font 4, 10 chars, white, (127, 66) | frame byte 8 bits 3–0 = 3 only; no first-byte test |
| 41–43 | 40–42 | 3 chars, memory channel | header 0x0C009A4C: font 4, (41, 0) | normal path only; frame byte 41 ≠ 0 |
| **44–55** | **43–54** | **12 chars, memory tag or C4FM `R:` + ID** | header 0x0C009882 and 0x0C009A7E: font 4, 12 chars, white, (102, 0), spacing 1 | **frame byte 44 ≠ 0**, both paths |

The plan's F0.9 wording ("frame bytes 20–29") should read 44–55 for the header ticker.

### 3.2 Bytes 44–55 in every header state [verified]

The header 0x0C009562 has two paths, chosen by frame byte 35 bit 7 (record byte 34,
`bld #7` at 0x0C009734):

- **Bit 7 set (icon path):** it draws images 864, then 863, 861, 862 for bits 6, 5, 4, and
  reaches 0x0C009858: if frame byte 44 ≠ 0 it draws the 12 characters at (102, 0), then
  branches to the clock call 0x0C009A8A. The state label, channel and mode label are skipped.
- **Bit 7 clear (normal path):** the state switch on frame byte 5 (`cmp/hi #10`, cases 0–10,
  0x0C009892) and the default case all reach 0x0C00991C; the mode-label switch on frame byte 9
  bits 7–4 (cases 0–11 and a default) all reach 0x0C0099EE. Then the channel (frame byte 41
  test) and at 0x0C009A58 the same frame byte 44 test and 12-character draw.

So every value of frame bytes 5, 9 and 35 draws the field when byte 44 is non-zero, and none
draws it when byte 44 is zero. The census in `status_block.md` §4.2 finds no other reader of
bytes 44–55. The header runs on every page frame except 0x70, 0x71, 0x73 and 0x74
(`ext_tx_label.md` §2: 24 `bsr 0x0C009562` sites and one `jsr`), with the latest common block.

What the TFT does not decide [MAIN side, not re-checked here]: in VFO mode the stock MAIN
builder does not write bytes 44–55. `cw_decode.md` §4.3 says the frame buffer is cleared first
(so byte 44 is 0 and nothing draws); `scope_layouts.md` §7.10 says the bytes are inferred to be
stale. Either way the C5 patch writes all 12 bytes, so it does not matter for the ticker; it
matters only for what stock shows, and stays for WS3/WS7 to settle.

### 3.3 Bytes 20–29 outside C4FM [verified]

- The sub display 0x0C00A082 switches on frame byte 8 bits 3–0; only value 3 draws box 823 and
  the 10 characters (`status_block.md` §2.3). MAIN sets 3 only when 0xFF202A bit 0 is set and
  0xFF205A bit 7 is clear (C4FM, 0x2CD5E).
- Forcing value 3 outside C4FM would replace the VFO-B frequency or clarifier display with the
  box and also draw the distance or EMERGENCY from bytes 30–37. Not recommended [inferred].

## 4. Geometry for the ticker [verified, from §3.1 and `ext_tx_label.md` §4]

Twelve cells of 13 px from x 102: the last cell ends at x 257, clear of the clock (x 270–312)
and the EXT TX label (264, 1). The glyph cell is 15 rows from y 0, so it covers y 0–14,
inside the 41 × 15 state-label height and above the mode label at y 18.

## 5. Open points

- The run-time store of the glyph-selection pointer (RAM 0x0C37FF7C) [inferred, §2.1]. A
  bench photo of a memory tag containing `;` (blank cell expected) would settle it, and fits
  the C6 CW bench.
- Whether the panel shows the italic look described here is visual only and does not affect
  the decoder [verified glyph data; appearance on the panel unverified].
