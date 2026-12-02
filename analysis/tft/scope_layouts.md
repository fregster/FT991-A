# Scope layouts: tap to cycle (WS8, TFT V02-00, MAIN V02-07)

Design note for the maintainer's decision of 2026-12-02: one tap on the scope cycles
through four layouts. This note covers stage S1, which makes no visible change, and plans
S2 and S3.

| state | name | meter | scope split (WATER FALL mode) | SPECTRUM mode |
|---|---|---|---|---|
| 1 | Original (stock) | 38 rows | spectrum 29 / waterfall 29 | 59 rows |
| 2 | Compact | 30 rows | spectrum 20 / waterfall 50 | 71 rows |
| 3 | Full screen | hidden | original proportions (1 : 1) | full height |
| 4 | Full screen, compact | hidden | compact proportions (2 : 5) | full height |

- A single tap on the scope cycles 1 → 2 → 3 → 4 → 1.
- While transmitting, state 3 shows the state 1 layout and state 4 shows the state 2 layout.
  The chosen state comes back after transmit.
- Menu item 158 sets the power-on state. The default is 1, which is the stock screen.
- Everything ships as one opt-in patch set, `patches/scope-layout/`. If the set is absent,
  or the state is 1, the screen is stock.

Every claim is tagged **verified** (read in the stock image or disassembly), **inferred**
or **unverified**, as `CLAUDE.md` requires. The patch relies only on the sections tagged
verified.

## Credit: FT991A-Waterfall-Envy

The compact layout (state 2) follows the layout that **M0OAI** published and bench-tested
in [FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy), MIT licence:
"Patch C" for TFT V02-00. Our implementation is written from scratch (hard rule 5). Their
code, `.ips` and HTML patcher were not used, run or copied. Only their README, `docs/*.md`
and `tools/*.py` were read, as text.

We checked each of their facts used here against our own disassembly before relying on
it. The checked facts are:

- the image table at 0x0C0F34F8 and its lookup function 0x0C037354;
- the image header (type, w, h, size, data pointer);
- the frame-image chain 0x0C098A20–0x0C0E3F80;
- the scope buffers and their descriptors;
- all 65 opcode and literal sites their patch edits (§3);
- the digit routine 0x0C0136AC and its glyph table.

Two claims are still **unverified (third-party)**:

- the details of the type 1 and type 10 row codec (we did not decode images);
- "the digit glyphs contain no transparent pixels".

Credit them in any patch README built from this note.

## 1. Stock main-screen geometry [verified]

Every position and size on the TFT is a literal in the code or the size of a bitmap. MAIN
sends content, not geometry. This comes from a census of all 309 calls to the blitter
0x0C025A00 (`ctx`, image, x, y, then w, h and a flag on the stack).

| rows (y) | what | drawn by |
|---|---|---|
| 0–58 | top bar: 320×59 theme background (images 11–17). Main digits 32×31 at y = 18, x = 45, 79, 113, dot at 146, then 157, 191, 225. Small digits 22×21 at y = 28, x = 259 and 282. Bar 255×4 at (45, 53). The left column of labels runs down to y = 57 | 0x0C009562, 0x0C009B50, 0x0C0136AC, 0x0C013C04 |
| 59–86 | info row: sub-VFO digits 19×21 at y = 63; labels at y = 62 and y = 74 | 0x0C009B50, 0x0C0147AA |
| 87–135 | meter box: image 124, 320×115, drawn at (0, 87). The meter is 314×38 at (3, 90); the scale labels are 36×14 at (7, 94) and (7, 110) | 0x0C00AC28, 0x0C014EBE |
| 129–135 | R/T markers 9×7 at y = 129 (images 153–158, 168: in span or off the edge) | 0x0C01518A |
| 137–197 | scope frame 316×61 at (2, 137): images 825–832 (by span) or 159 (SPECTRUM mode) | 0x0C01584C |
| 138–166 | WATER FALL mode spectrum: 299×29 at (10, 138), buffer 0x0C318A76 | 0x0C01584C |
| 168–196 | waterfall: 299×29 at (10, 168), buffer 0x0C3146B8 | 0x0C01584C |
| 138–196 | SPECTRUM mode: 299×59 at (10, 138), buffer 0x0C374888 | 0x0C01584C |
| 187 | span labels 29×10 at x = 10 and x = 280 | 0x0C01518A |
| 206–239 | soft-key bar 320×34 at (0, 206); keys 71×28 at y = 209 | 0x0C00AA28 |

- **Call chain for the main screen:** 0x0C008A04 calls 0x0C009B50 (top bar), 0x0C00A082
  (info row), 0x0C00AA28 (soft keys), then 0x0C00AC28. 0x0C00AC28 draws the meter box,
  calls 0x0C01518A (scope labels and markers, which calls 0x0C01584C for the frame and
  buffers), then calls 0x0C014EBE (meter).
  - 0x0C008A04 gets the 81-byte common record from 0x0C019D02(0x20), a copy at
    0x0C31D661 whose byte 0 is frame byte 1.
  - It gets the 19-byte scope record from 0x0C019D02(0x21), a copy at 0x0C31D920.
- **Buffers.** Each is 299 px wide with a row stride of 598 bytes. Descriptors (type 12, a
  RAM image) sit in ROM .data at 0x0C26939C (SPECTRUM mode, h = 59), 0x0C2693B4 (waterfall,
  h = 29) and 0x0C2693CC (WATER FALL mode spectrum, h = 29). They are copied to RAM at
  0x0C37D25C.
  - The waterfall scrolls in 0x0C015E98 with a loop of 28 = rows − 1.
  - The painters use the row counts as immediates: 29 in 0x0C015C54, 59 and 58 in
    0x0C015A12.

## 2. Touch input on the main screen [verified]

- **Driver.** 0x0C01CF70 is a state machine; its state is at 0x0C37FEBC.
  - It reads each axis ten times through the 10-bit getter 0x0C00250A and averages the
    samples.
  - It scales the result to 320×240 using float constants in the pool at 0x0C01D71A–0x0C01D73E.
  - It calls the press handler 0x0C01D6CE with (x, y, pressed).
- **Touch record.** The handler keeps a record at 0x0C31F1D4. Each event first copies the
  16 bytes at +0 to +16 (0x0C01D77E–0x0C01D788), then stores the new event.
  - At +0: u32, 1 if pressed.
  - At +4 and +6: x and y.
  - At +12: the index of the matched entry.
  - The copy at +16 is the previous event, and +24 holds the previous matched code.
- **Hit-area tables.** They start at 0x0C258E50: 25 screens of 408 bytes each, read in
  place (not copied to RAM).
  - Each screen begins with u32 screen id and u32 count, then up to 40 entries of 10 bytes.
  - An entry is: code (u8), a second byte (u8), then x, y, w, h (u16 each).
  - Every table has zeros after its last entry.
  - A screen picks its table by calling 0x0C01D31E(id), which stores the id at 0x0C37FED4.
- **The main screen uses table 0.** 0x0C00AA28 (the main-screen soft-key bar) calls
  0x0C01D31E(0) at 0x0C00AA6A. It is the only place that selects id 0, and 0x0C008A04 is
  its only caller.
  - Table 0 has four entries, the soft keys: codes 0x00–0x03, each 71×28 at y = 209 and
    x = 3, 84, 165, 246.
  - Its count is at 0x0C258E54 and its first free entry is at 0x0C258E80.
  - **No entry covers the scope, so a tap on the scope matches nothing today.** There is no
    touch-to-tune on this radio to preserve.
- **Hit test.** 0x0C01D9F0(x, y, r6 = &index, r7 = &code) chooses the table with base =
  0x0C258E50 + 408·id, held in r6 inside the function. It keeps r10 = &index and r11 =
  &code.
  - It walks the entries with the running index at 0x0C31FC0C. A point matches when
    x ≤ tx ≤ x + w and y ≤ ty ≤ y + h.
  - **Hit path** (0x0C01DB34–0x0C01DB52): it stores the code byte at entry +8 into `*r11`,
    the index into `*r10`, and returns 0.
  - **Miss** (0x0C01DB64): `*r11 = 0` and it returns −1.
  - It is a leaf function: it saves r9–r14 but not `pr`, and returns with `rtv/n r2`.
- **Callers of the hit test.** There are two, both in the press handler.
  - 0x0C01D7D4: pressed, and the previous event was also pressed (a finger sliding onto
    another key). A new code goes to 0x0C01BBE8(2, code).
  - 0x0C01D924: pressed, and the previous event was not (touch-down). The code goes to
    0x0C01BBE8(1, code).
  - Both callers take a miss the same way: they call 0x0C01DB7A(0, 0) and return, which is
    exactly what a tap on the scope does on stock.
- 0x0C01BBE8 queues the code at 0x0C31EB28; that the queue goes to MAIN is **inferred**.
- **Long press.** The driver's state 5 counts to 100 polls at 0x0C37FEC0 (0x0C01D2EA).
- No hit-area table entry uses code 0xF0.

## 3. Compact layout sites (Waterfall-Envy Patch C) [verified]

We checked every site Patch C edits against stock V02-00: 42 `mov #imm` sites, 16 `movi20`
sites and 7 literal-pool words, all with the expected stock values (0 mismatches).

They fall into these groups:

- the painters' row counts:
  - WATER FALL mode 0x0C015D02–0x0C015E7E (29);
  - waterfall scroll 0x0C015F46–0x0C015F82 (28);
  - SPECTRUM mode 0x0C015AFE–0x0C015C3A (59/58);
- frame and buffer y/h in 0x0C01584C (0x0C015902–0x0C0159C8) and 0x0C00A6B8/0x0C00A6C8;
- labels, centre marker lines and R/T markers in 0x0C01518A (0x0C01539E–0x0C015806);
- the meter height of 38 at 0x0C00A63C, 0x0C00AD82, 0x0C014FD0 and 0x0C0150DC;
- the box heights at 0x0C00AC96 (115) and 0x0C00A596 (50);
- the overlay positions at 0x0C014EF8–0x0C014F5C;
- the bar-zone clear at 0x0C01513C/0x0C015144;
- the buffer literals 0x0C015FC8 and 0x0C015D48;
- the fill-sprite literals 0x0C015D54–0x0C015D6C and 0x0C015AC4–0x0C015ADC (and
  0x0C015D38).

Other checked facts:

- **Free block.** The eight frame images 825–832 are stored raw (type 3, 316×61, 38 552
  bytes plus a 20-byte header each) as one contiguous chain from 0x0C098A20 to 0x0C0E3F80
  (308 576 bytes).
  - An aligned-word scan of the whole image finds only the image table (entries 825–832)
    and the headers inside the chain pointing into it.
  - The six other matches lie inside the pixel data of images 248, 340, 360, 488, 532 and
    655.
- **No byte collides with our merged patches.** Our patched bytes are:
  - `tft-waterfall`: 0x0C0159E4+12, 0x0C015F88+12, 0x0C015FD8+32, 0x0C0034D8+4, and pad
    0x0C001180–0x0C0017FF;
  - #62: pad 0x0C001290.
  - Patch C's nearest sites are 0x0C015F82 and the literal 0x0C015FC8. That literal is
    read by spectrum code at 0x0C015DB6–0x0C015E60, outside the stretch our waterfall hook
    skips.

## 4. Transmit state on the TFT

The maintainer asked for this to be verified in S1. **It is not verified yet.** This
section says what is known.

- **[verified]** MAIN sets bit 7 of 0xFF200B in its transmit entry sequence (0x3546E,
  together with 0xFF2011 bit 6 and 0xFF200C bit 7). It clears the bit in the exit
  sequence (0x358C8). The meter D/A selection (0x30B8E) and the scope sweep gate (0x2C000,
  0x2C0DC, 0x2C17C, 0x2C27C) test this bit.
- **[inferred, strong]** 0xFF200B bit 7 means "transmitting".
- **[verified]** Frame 0x21 is not sent while that bit is set. The sender 0x2C6E6 first
  calls 0x2C0D2, which returns carry clear when 0xFF200B bit 7 is set (0x2C0DC). The frame
  is then skipped (`bcc` at 0x2C6EA). So a transmit flag in frame 0x21 would never arrive:
  the frame stops during transmit.
- **[verified]** The 81-byte common block (frames ' ' 0x20, '!' 0x21 and 'p') is built
  by 0x2CBAA. It contains no bit derived from 0xFF200B bit 7, 0xFF2011 bit 6, 0xFF200C or
  0xFF2008. This was checked by a census of every RAM read in 0x2CBAA–0x2D58A.
  - Frame byte 2 holds bits 2–7 only.
  - The TFT meter routine 0x0C014EBE reads common byte 1 (frame byte 2) bit 0, which
    stock MAIN never sets.
- **[unverified]** Whether frame ' ' 0x20 keeps flowing during transmit, and what else the
  TFT could use.
- **Plan for S3:** a small WS8 MAIN hook copies 0xFF200B bit 7 into a spare bit of the
  common block. The candidate is frame byte 2 bit 1, which needs a TFT reader census
  first. Avoid bit 0, which the meter reads. The TFT then reads that bit through the
  common record.
  - This needs the bench to confirm that frame ' ' is sent during transmit.
  - Until that is done, states 3 and 4 must not ship.

## 5. S1: catch scope taps inside the TFT [verified]

Patch set `patches/scope-layout/scope-layout.toml`. Nothing is drawn differently.

- **A fifth entry in table 0**, at 0x0C258E80: code 0xF0, x = 2, y = 137, w = 315, h = 60.
  That is the stock scope frame (2…317, 137…197) and does not overlap the soft keys.
  - The count at 0x0C258E54 goes from 4 to 5.
  - Only the main screen uses table 0 (§2).
- **Hit-path hook.** The 16 bytes at 0x0C01DB34 become: save `pr`, call 0x0C001C00,
  restore `pr`, branch to the stock epilogue 0x0C01DB6A. The rest of the hit path,
  0x0C01DB44–0x0C01DB53, stays in place and is no longer reached.
- **0x0C001C00 (in the pad):** reads the matched entry's code exactly as the stock path does.
  - For any code other than 0xF0, it does what the stock path did (`*r11 = code`,
    `*r10 = index`, returns 0).
  - For 0xF0 it reports a miss (`*r11 = 0`, returns −1). Both press paths then do exactly
    what they do for a stock scope tap: nothing is queued and MAIN sees no difference.
  - When the previous event was "not pressed" (touch record +16 is zero, which means
    touch-down), it also advances the state byte at 0x0C001B80: 0 → 1 → 2 → 3 → 0.
  - A finger held or slid onto the scope does not advance the state again.
- **State byte 0x0C001B80** is a zero byte in the pad: state 1 (stock) at power-on. Nothing
  reads it in S1.
  - Like the `tft-waterfall` settings at 0x0C001800, it assumes the pad is writable SDRAM at
    run time (`display_options.md` §5: inferred free; the image runs from SDRAM).
- **Pad allocation for `scope-layout`:** 0x0C001B80–0x0C001FFF (1 152 bytes). S1 uses the
  state byte and 64 bytes of code at 0x0C001C00. The rest is kept for S2 and S3. The
  layout engine itself goes into the freed frame block (§7).

## 6. Geometry of the four states (target; S2 and S3)

All four states share these:

- the frame width is 316 at x = 2;
- the buffers are 299 wide at x = 10;
- in WATER FALL mode, the frame is: border row, spectrum S rows, divider row, waterfall W
  rows, border row (H = S + W + 3);
- in SPECTRUM mode, N = H − 2 rows;
- span labels sit at y = frame top + H − 11;
- the touch rectangle is the frame.

States 1 and 2 are verified layouts: stock, and Patch C as bench-tested by M0OAI. States
3 and 4 are our proposal: the frame starts under the info row, and the R/T markers move up
with it.

| | state 1 | state 2 | state 3 | state 4 |
|---|---|---|---|---|
| meter box top / meter rows | 87 / 38 (90–127) | 87 / 30 (90–119) | hidden | hidden |
| R/T markers y | 129 | 121 | 88 | 88 |
| frame y / H | 137 / 61 (to 197) | 129 / 73 (to 201) | 96 / 106 (to 201) | 96 / 106 (to 201) |
| WATER FALL: spectrum y / S | 138 / 29 | 130 / 20 | 97 / 51 | 97 / 29 |
| WATER FALL: waterfall y / W | 168 / 29 | 151 / 50 | 149 / 52 | 127 / 74 |
| SPECTRUM: y / N | 138 / 59 | 130 / 71 | 97 / 104 | 97 / 104 |
| span labels y | 187 | 191 | 191 | 191 |
| touch rectangle (x, y, w, h) | 2, 137, 315, 60 | 2, 129, 315, 72 | 2, 96, 315, 105 | 2, 96, 315, 105 |
| during transmit | itself | itself | state 1 | state 2 |

- **Trade-off:** in state 2 the WATER FALL mode spectrum drops from 29 to 20 rows, so its
  peaks look flatter. State 4 keeps 29 spectrum rows and has 74 waterfall rows.
- **The digits and info row (y 0–86) do not move in any of the four states.** Shrinking
  the digits is parked: see the WS8 brief's backlog.

## 7. Layout engine plan (S2, S3)

### 7.1 Layouts are data

The maintainer's long-term target is an FTDX10-style compact layout: an arc meter, large
VFO-A digits, a smaller VFO-B, function tiles, then our scope. So the engine draws from a
**layout record**, never from per-state code. The four states are its first four records.
A new style is a new record plus any new drawing primitive it needs.

| field | meaning |
|---|---|
| `meter_style` | 0 stock bar, 1 compact bar (row maps), 2 hidden; later 3 arc |
| `meter_y`, `meter_h`, `box_y`, `box_h` | meter and its background box |
| `digits_style`, `digits_y`, `info_y` | top bar and info row. 0 = stock positions; reserved for the FTDX10-style record |
| `rt_y` | R/T marker row |
| `frame_y`, `frame_h` | scope frame (x = 2, w = 316) |
| `spec_y`, `spec_h`, `wf_y`, `wf_h` | WATER FALL mode buffers |
| `full_y`, `full_h` | SPECTRUM mode buffer |
| `label_y` | span labels |
| `touch` | list of rectangles: code, x, y, w, h (the scope tap, later tiles) |
| `tx_layout` | the record to show while transmitting (itself, or another index) |

The current record is selected by the state byte (0x0C001B80). In transmit it is replaced
by `tx_layout`.

### 7.2 How the engine draws

- **Our own routines take over the scope drawing.** They replace frame/buffer drawing,
  labels and markers, and the three painters. They take every y and h from the record.
  - They are re-implementations of what the stock routines do (§1, §3), written by us. The
    stock immediates cannot become variables in place.
  - Call sites:
    - 0x0C00AC28 calls 0x0C01518A and 0x0C014EBE;
    - 0x0C01518A calls 0x0C01584C;
    - our ISR hook 0x0C001180 already calls the painters 0x0C015A12 and 0x0C015C54, so
      `tft-waterfall` and the engine meet in one place.
- **The descriptors at 0x0C37D25C are RAM.** On a switch the engine rewrites their height,
  size and buffer pointer.
- **The frame image is composed at run time.** Each stock frame (825–832, 159) is made of
  seven distinct row patterns:
  - top border;
  - second row;
  - interior;
  - quarter-line;
  - divider;
  - waterfall interior;
  - bottom border.

  On a switch the engine writes a frame of the record's height into one RAM image
  (type 12) and blits that. This holds for frames 825–832 and is **inferred** for 159;
  Patch C's assertions encode it.
- **The row patterns are derived at build time.** The derived-image transform (§8)
  extracts the seven row patterns per frame from the user's stock file, so nothing of
  Yaesu's is committed. The same transform builds the compact meter (Patch C's row maps,
  done our way).
- **TX fallback (S3)** uses the MAIN bit from §4.
- **Redraw on switch.** The next main-screen draw uses the new record. Before it, the
  engine clears the waterfall buffer, resets our trace accumulators (0x0C001804), and
  marks the frame for recomposition.
  - Which stock flag forces a full main-screen redraw is **unverified**; S2 must find it.
  - If none exists, the change can wait for the next frame ' ' redraw, which is
    change-driven on MAIN and frequent.

### 7.3 Buffer plan

The buffer plan and the space budget for both looks are in §7.4. In short:

- The buffers live in the freed frame block and in the stock scope buffers.
- One scope area is shared by both scope modes and both looks, and is cleared on every
  switch.
- The fill sprites are rebuilt at run time for the current height and colour from two
  pieces of data: a per-row colour gradient and a white cap that grows with the bar (§7.6).
- The frame is composed at run time from its 7 row patterns.

### 7.4 One image: Classic and New layout, with a space budget

**The maintainer's preference is one TFT image.** A MAIN menu item switches between two
looks:

- **Classic:** the stock layout, its features, and the four tap states of this note.
- **New layout:** an FTDX10-style single-receiver screen.

Two separate images are the fallback, only if both looks do not fit. **Verdict: they fit
in one image**, provided the buffers are shared as described below. Tags are given per
line.

#### Space available (all in the image, which runs from SDRAM)

| source | bytes | tag |
|---|---|---|
| Frame block 0x0C098A20–0x0C0E3F80 (images 825–832, raw type 3) | 308 576 | verified |
| … less the same frames re-encoded as type 10 (they must stay, because three other screens blit them through the image table) | −24 484 | inferred: our encoder of the documented row codec, run on the stock frames |
| **Freed by re-encoding** | **≈ 284 000** | inferred |
| Stock scope buffers, free once the engine draws the scope: 0x0C3146B8–0x0C31CE34 (58 rows) and 0x0C374888 (59 rows), 598-byte rows | 34 684 + 35 282 = 69 966 | sizes verified; free once the engine owns them: inferred |
| Pad 0x0C001B80–0x0C001FFF (`scope-layout`'s share) | 1 152 | verified zeros, inferred free (`display_options.md` §5) |
| SDRAM above 0x0C3B3ED0 | unknown | unverified: no references, size unknown; not counted |

Each stock frame has exactly 7 distinct rows [verified, counted on all eight], so the engine
composes any height from them.

#### Classic needs

| item | bytes | tag |
|---|---|---|
| Compact meter: 12 meter images at 30 rows (copies; the 38-row originals stay for state 1) | ≈ 31 400 (30/38 of the stock 39 713) | inferred |
| Boxes 124/145 at new heights, overlays 131/144, marker lines 152/167 at three heights | ≤ 6 000 (stock total 4 564) | inferred |
| Frame row patterns, 9 frames × 7 rows, type 10 (or decoded at run time from the re-encoded frames: 0) | ≤ 3 000 | inferred |
| Engine code and the four layout records | ≈ 10 000 | estimate |
| **Static total** | **≈ 50 000** | |

#### New layout needs

| item | bytes | tag |
|---|---|---|
| VFO-A digits from an OFL font, about 25 px: 12 glyphs (0–9, point, minus) about 18×25, RGB565 raw | ≈ 10 800 | estimate |
| VFO-B digits, about 16 px: 12 glyphs about 12×16 | ≈ 4 600 | estimate |
| Arc scale 128×56, our own artwork, RGB565 raw (the needle is code plus a sin/cos table of about 0.4 KB) | ≈ 14 700 | estimate |
| Tiles and labels: tiles drawn as filled rectangles by code; a small OFL label font of about 40 glyphs at 8×12 | ≈ 7 700 | estimate |
| New-layout code and its layout record | ≈ 12 000 | estimate |
| **Static total** | **≈ 50 000** | |

All glyph and arc sizes are for raw RGB565 (worst case). Type 10 encoding of the same art
is typically several times smaller.

#### Run-time buffers (shared: only one layout and one scope mode is live at a time)

| item | bytes | tag |
|---|---|---|
| Scope buffers: the larger of WATER FALL mode (spectrum 51 + waterfall 74 rows = 74 750) and SPECTRUM mode (108 rows = 64 584). The two modes and the two layouts share one area, cleared on every switch | 74 750 | arithmetic on §6 and the New-layout figures |
| Composed frame image: the larger of 316×106 and 316×110, ×2 bytes | 69 520 | arithmetic |
| Fill sprites at the current height and colour, resampled at run time by our code from the stock sprites already in the image (one variant at a time, because menu 117 picks one) | 104² + 51² pixels × 2 ≈ 26 800 | upper bound; §7.6 shows the sprites reduce to a gradient plus a cap rule, so a 40-row sprite is 3.2 KB [verified structure; build: design] |
| **Total** | **≈ 171 000** | |

Fill sprites are built at run time, not stored, because storing all of them at the new
heights would take about 264 KB. Each column c of a stock sprite is a bar of height c + 1:
a white cap over a colour that depends only on the row; the unfilled pixels are the 0xF81F
key [verified; details in §7.6].

#### Result

| | bytes |
|---|---|
| Static (Classic + New layout) | ≈ 100 000 |
| Run-time buffers placed in the freed block (the rest, 69 966, in the stock scope buffers) | ≈ 101 000 |
| **Used in the freed block** | **≈ 201 000 of ≈ 284 000** |
| Margin | ≈ 83 000 (about 29 %) |

- **RAM limits:** everything above is SDRAM. It is either the image's own range (written
  at run time, as `tft-waterfall` already does in the pad) or the stock BSS buffers. Nothing
  needs SDRAM beyond what the stock image already occupies.
- The on-chip display RAM (0x3C000000–0x3C0BFFFF, double buffer and compose buffer) is not
  touched.
- **What would break the budget:** keeping separate buffers per scope mode and per layout
  (+62 KB), or storing the fill sprites at every height (+264 KB). Both are avoided by
  design.
- If the bench shows the freed block or the pad is not writable at run time, the buffers
  move to the stock BSS buffers and SDRAM above 0x0C3B3ED0. That SDRAM's size must be
  verified first.

#### Selecting the look

- **Menu item 159, "DISPLAY STYLE":** CLASSIC (default) or NEW. MAIN stores it in EEPROM
  and sends it to the TFT in **frame 0x21 byte 0x52 bit 3** (0 = Classic, 1 = New).
  - [verified] Only bit 6 of byte 0x52 is set by stock MAIN (built by 0x2F8C2; the buffer
    is cleared by 0x2CB7C).
  - Bit 0 is proposed for the extended-TX indicator (#53, #74), and bits 1–2 for the
    power-on tap state (item 158).
  - [inferred] No TFT code reads bits 0–5 or 7 (`display_options.md` §4.2).
  - A stock MAIN sends 0, so a fresh install looks stock.
- **When the switch takes effect.** The TFT reads the bit when frame 0x21 arrives
  (change-driven, so at once). It switches on the next main-screen redraw: clear the
  shared buffers, reset the trace accumulators, select the record set.
  - Frame 0x21 is not sent during transmit (§4), so the look cannot change while
    transmitting.
- **Tap states in the New layout.** The four tap states belong to Classic. In the New
  layout a scope tap can toggle a full-height scope (one more record) or do nothing; this
  is for the maintainer to decide.
- **New-layout data the TFT may lack.** Answered by the common-block map
  (`status_block.md`, PR #88): AGC, NB and DNR have no dedicated bits; they reach the TFT only
  as SWAP-key values when assigned to a key. The tiles therefore show known states first
  (§7.5).
- **Geometry.** The coordinator's research figures (arc 128×56, tiles y 59–80, status line
  y 82–93, waterfall 66 rows) are superseded by the maintainer's v2 in §7.5 (arc box to y 53,
  tiles drawn at y 55–74, status line y 76–87, scope (2,89)–(317,203) with 40 + 71 rows).
- The New-layout digits are rasterised at build time from an open font (Saira or a close
  SIL OFL 1.1 font), shipped with its licence. Yaesu glyphs are never traced.

### 7.5 New layout v2: geometry, tiles, touch areas and the displaced stock items (design)

Maintainer decisions (2026-12-02): **known states first** for the tiles, the v2 geometry
below (arc box 4 px shorter, inline tiles, a finer bar, the saved rows given to the
waterfall), and v3 tile styling (same-size label and value; white active, grey off). AGC, NB and DNR come later with a MAIN patch (WS8 backlog). Frame bytes and tags
are from `status_block.md` §2; TX from `tx_status_bit.md` (PR #85). Coordinates are
inclusive pixel ranges on the 320×240 screen.

**Geometry (v2).**

| element | position | notes |
|---|---|---|
| arc meter box | (1,1)–(129,53) | art 126×50 at (2,2); radius about 104 px, sweep narrowed until every label fits (rule below) |
| right column | x 132–170, badges 39×10 at y 3, 15, 27, 38; C4FM sub-mode (136,48) 27×5 | state, mode, VFO-B / CLAR |
| VFO-A digits | x 172–318, y 4–28 | Saira italic, fitted to the width |
| VFO-B digits | right-aligned to x 318, y 33–49, grey | |
| tiles (drawn) | 78×20 at x = 2 + 79·i, y 55–74 | label and value on one line, same size, e.g. `ATT OFF` |
| status line | y 76–87, text at y 77 | |
| scope frame | (2,89)–(317,203) | spectrum 40 rows (y 90–129), divider y 130, waterfall 71 rows (y 131–201) |
| R/T markers | y 92 | |
| soft keys | stock, y 206 / 209 | unchanged |

- **The stock clear of y 201–205 must go.** The routine 0x0C00AC28 clears those rows
  (`status_block.md` §3). In v2 they hold waterfall rows 201 and the frame, so ending the
  frame at y 200 is no longer the alternative: the New-layout record skips that clear.

**Rule: every arc-scale label inside the box.** The maintainer found v1's `+60` and `150`
outside it. The arc art is generated at build time (WS1 #82, arc-scale generator), so the
rule is a test on the generator, run on the host:

- for every scale label and tick, the rendered glyph bounding box lies inside the art
  (126×50) with at least 1 px margin, so nothing is clipped and nothing reaches the box
  border at (1,1)–(129,53);
- the needle's two end points stay inside the art at both ends of the sweep;
- no two label bounding boxes overlap. In the v2 mock-up `+20`, `+40` and `+60` touch once
  the sweep is narrowed, so this rule may force a smaller label font or fewer labels
  (for example `+20` and `+60` only);
- a golden test on the built TFT image then checks that the arc image has the pinned size and
  is placed at (2,2), so the host test covers what the radio shows.

**Tiles: known states first (v3).** One line per tile: label and value in the **same font
size** (11 px), centred in the tile. The **label is always red**. The **value is white when
the state is active and grey when it is off or not available.** The rule, from the frame
bytes (`status_block.md` §2.1):

| tile | bits | value shown | active (white) | off (grey) | tag of the source |
|---|---|---|---|---|---|
| 1 `ATT` | 36 bit 4 | `ON` / `OFF` | bit 4 = 1 | bit 4 = 0 | verified |
| 2 `IPO` | 36 bits 3–2 | 1 → `AMP1`, 2 → `AMP2`, 3 → `IPO`, 0 → `-` | 1 or 2 (a preamp is in) | 3 (IPO: preamp bypassed, counts as off); 0 (not available: MAIN's `jsr 0x281DA` ≠ 0) | verified |
| 3 `TUNER` | 36 bits 6–5 | 1 → `ON`, 2 → `ATAS`, 0 → `OFF` | 1 or 2 | 0 (3 is never sent) | TUNER verified, ATAS inferred |
| 4 | 37 bits 2–0, then 36 bits 1–0 | see below | | | SPLIT and VOX verified, DUP/shift and D.VOX inferred |

Tile 4, in order of precedence:

1. byte 37 bits 2–0 = 1: label `SPLIT`, value `ON`, white;
2. byte 37 bits 2–0 = 2, 3 or 4: label `RPT`, value `DUP`, `-` or `+`, white;
3. otherwise byte 36 bits 1–0 = 1 or 2: label `VOX`, value `ON` or `D.VOX`, white;
4. otherwise: label `SPLIT`, value `OFF`, grey.

- Blinking follows the bits. MAIN already toggles the TUNER bits with its blink phase while
  tuning (`status_block.md` §2.1), so the tile needs no timer of its own [inferred].
- The tile redraws only when byte 36 or 37 changes; frame 0x20 is change-driven (§4 of
  `tx_status_bit.md`).
- Open, for the maintainer: tile 2 reads `IPO IPO` (grey) in the IPO state. The label could be
  `PRE` or `AMP` instead; the v3 mock-up uses `IPO`, so the design keeps it.

**Touch areas larger than the drawn tiles.** Touch-table entries are {code u8, u8, x, y, w,
h u16} and the hit test matches x ≤ tx ≤ x + w and y ≤ ty ≤ y + h, inclusive (§2)
[verified]. The stock soft keys are entries (3 + 81·i, 209, 71, 28), so 72×29 px; the stock
function-menu keys use 71×28 and 104×34 entries [verified, tables 3–8 at 0x0C258E50].

| area | entry (x, y, w, h) | covers | |
|---|---|---|---|
| tile i (i = 0..3) | (1 + 79·i, 52, 78, 27) | x 1+79i … 79+79i, y 52–79: 79×28 px, spanning the 1 px gaps and 3 px above and 5 px below the drawn tile | no overlap with each other, the scope area or the soft keys |
| scope (New layout) | (2, 89, 315, 114) | the v2 frame | replaces S1's (2,137,315,60) entry in the New look |
| soft keys | stock | | unchanged |

- Nine entries in table 0 with the four tiles; a table holds up to 40 (408-byte stride)
  [verified]. The New-layout record selects its own entries (§7.1 `touch`).
- What a tile tap does is open: reuse the code that the stock function-menu key for ATT,
  IPO, TUNER or SPLIT sends, so MAIN needs no change [unverified: those codes are not yet
  identified], or make the tiles display-only.

**Bar: finer gradation.** The RF-P / MULTI bar in the status line is 32 segments, each 2 px
wide with a 1 px gap (x 28 + 3·k, k = 0..31, so x 28–123), y 79–84. Lit segments =
round(32 · value / 100) from frame byte 7 (MULTI value 0–100) [the scale of byte 7 is
inferred].

**Where the displaced stock items go (re-checked for v2).**

| stock item (stock position) | v2 position | source |
|---|---|---|
| VFO/memory state label (0,0) | right column badge (132,3) | byte 5 |
| VFO-A mode label (0,18) | right column badge (132,15) | byte 9 high nibble |
| VFO-B label and mode (110,62), (110,72) | right column (132,27) and (132,38), grey; CLAR and RX / TX / RX TX in the same badges when byte 8 low nibble = 1 | bytes 8, 9; byte 2 bits 3–2 |
| VFO-B digits (147–304, 63–84) | grey digits to x 318, y 33–49; the clarifier offset `±dddd` there in CLAR; C4FM station text there in C4FM | bytes 15–19, 20–29 |
| C4FM sub-mode icon (260,18) | (136,48) 27×5, below the right column, above the tiles (y 55) | byte 2 bits 7–5 |
| MULTI-knob label and bar (0,45), (45,53) | status line left: label at (4,77), bar x 28–123; shows RF-P when idle | bytes 6–7 |
| memory channel and tag (41,0), (102,0) | status line from x 128: `M001 TAG…` in memory states, otherwise the scope span | bytes 41–55 |
| HI-SWR (0,33) | status line, red badge (228,77) 38×10, in place of the tone/REC badges while set | byte 36 bit 7 |
| ENC / DEC / DCS, REC / PLAY (64,74), (88,74) | status line, 18×10 badges at (228,77) and (248,77) | byte 37 bits 4–3; byte 38 bits 7–6 |
| GPS icon (302,10) 18×18 | status line, our own 10×10 glyph at (269,77) | byte 38 bit 3 |
| clock (270–312, y 1) | status line right, x 282–318, y 77 | bytes 39–40; byte 38 bits 2–0 |
| meter selection, peak hold | arc meter's lower scale label (PO, ALC, SWR, …) | byte 3 high nibble; byte 4 bits 5–4 |

Notes:

- Every stock item keeps a home; none is dropped. Every status-line item sits in y 77–86,
  inside y 76–87.
- The status line is the crowded part: in memory states with HI-SWR it holds about 18
  characters of 8 px text plus a badge and the clock (fits at about 5 px a character).
- In transmit the arc meter shows the TX meter and the tiles stay; TX comes from frame byte
  2 bit 1 (PR #85).
- [estimate] Extra art: a 10×10 GPS glyph; badge text uses the label font budgeted in §7.4.

**Preview.** A host-side preview (our own drawing; Saira digits, OFL) was rendered from the
coordinator's v2/v3 mock-up script for three cases: receive with ATT off, AMP2 and the tuner on;
memory with CLAR and the MULTI knob turning; transmit with SPLIT and HI-SWR, with the touch
rectangles outlined. It is illustrative and not committed (the preview tool waits for
WS1 #82's rasteriser). The tables above are the design; the bench compares them with photos.

### 7.6 Spectrum fill: how stock draws it, and the New layout's 40 rows

Maintainer requirement (both looks): the **spectrum keeps the stock shaded fill**. The waterfall
uses our 64-step palettes and the ref-level window (`patches/tft-waterfall/`).

**How stock draws it [verified].**

- **The painter.** The full-height painter is 0x0C015A12 (59 rows); the half-height painter is
  0x0C015C54 (29 rows, WATER FALL mode). Each computes
  `level = clamp(round(H·v/255) − 1, 0, H − 1)` for H = 59 or 29, then copies column `level`
  of an H×H RGB565 sprite into the scope column: row r takes `sprite[r][level]`, and 0xF81F
  is written as 0 (`display_options.md` §2.4).
- **Seven sprites per height**, one per menu 117 colour:
  - 59 rows: 0x0C08B4B4 (blue) and six more;
  - 29 rows: from 0x0C0E3F80, through the literals 0x0C015D54–0x0C015D6C.
- **The sprites are not free 2-D art.** Measured on all seven 59-row sprites and the blue
  29-row one, each sprite is exactly two pieces of data:
  1. **A colour per row, by height above the floor.** Below the cap, every filled pixel in
     row r has the same colour in every column. So the colour depends on the **absolute row**
     (height above the scope floor), not on the fraction of the bar. In blue it runs from
     dark blue (RGB565 components 10,20,27) at the floor to light blue (26,53,31) about 45
     rows up. The top 13 rows of the 59-row sprite are white in every column (5 rows in the
     29-row one).
  2. **A white cap that grows with the bar.** The top k pixels of a bar of level l are white:
     - 59 rows: k = 1 at level 0, otherwise k = 2 + ⌊l/5⌋ (2 for levels 1–4, 3 for 5–9,
       … up to 13);
     - 29 rows: k = 1 at level 0, otherwise k = 2 + ⌊(l − 1)/8⌋ (2 for 1–8, … up to 5).
     The cap is not proportional to the height: its maximum is 13/59 of the height in one
     and 5/29 in the other.
     All seven colours use the same cap rule.
- **The 29-row gradient spans the same range as the 59-row one; it is not cut off.**
  - It runs from the same dark blue at the floor to light blue (25,50,31) about 22 rows up,
    with white above. So stock scales the gradient with the **painter height**, roughly as
    colour = f(row / H). Within one height it is an absolute-row gradient. [verified
    endpoints and shape]
  - It is **not an exact index resample** of the 59-row gradient: the best simple rule,
    `G_59[⌊r·59/29⌋]`, matches only 17 of the 29 rows. The white band is also relatively
    smaller (5/29 against 13/59). [verified] The two were probably drawn separately.
    [inferred]

**New layout (40 rows) and Classic states 2–4 (20, 51, 29, 71 and 104 rows).**

- **Reuse the stock painter algorithm, with a sprite built for the height.** The engine's
  painter takes H from the layout record, computes `level` with H, and copies from an H×H
  sprite built at run time when the layout or menu 117 changes:
  - `G_H[r] = G_59[round(r · 58 / (H − 1))]`, the stock gradient by fraction of the height;
  - the cap is a step rule per height. It is the stock rule for H = 59 and H = 29. For other
    heights the step is interpolated between the two stock steps (5 at 59, 8 at 29). For
    H = 40 that gives k = 1 at level 0, otherwise 2 + ⌊(l − 1)/7⌋, up to 7. This is a design
    choice for the maintainer to tune on the bench [proposal];
  - pixels above the bar stay 0xF81F, written as 0, as in stock.
- **So the gradient scales with the taller spectrum.** It is neither clipped nor stretched:
  - Taking the bottom 40 rows of the 59-row sprite would clip it, losing the light blue and
    the white top.
  - Stretching the 29-row sprite to 40 rows would repeat rows.
  - Both are avoided by resampling `G_59` by fraction, which is exactly what stock does
    between 59 and 29.
- **Cost.** One 40×40 sprite is 3.2 KB in RAM, rebuilt in well under a frame. The source is
  the stock 59-row sprite already in the image; no new art.
- **Heights 59 and 29 keep the stock sprites unchanged**, since the 29-row one is not an
  exact resample. Every other height is built from `G_59` by fraction.
- **Host test (with WS1 #82 tooling):**
  - the builder reproduces the 59-row stock sprites exactly for H = 59 (identity);
  - for H = 40 and the Classic heights, the gradient is monotonic from floor to top, ends at
    the stock top colour, and the cap stays within the stock maximum fraction;
  - a golden test pins the painter's H and its sprite address per layout record.

### 7.7 Proposed feature: level-coloured spectrum fill (design, not built)

Maintainer idea (2026-12-02). Each filled spectrum pixel is coloured by its own level, the
level that its row represents:

- **Below the noise floor:** one plain colour, the floor colour of the selected stock scope
  colour (menu 117), for example dark blue in BLUE.
- **Above the floor:** the same 64-step waterfall palette and the same mapping the waterfall
  uses. A peak's top pixel then has the colour of that signal's waterfall trace.

**Why it fits the stock painter at no cost per sweep [verified painter; design].**

- **The stock painter already copies one pixel per row.** For a bar of level l it writes
  `sprite[r][l]` into each row r (§7.6).
- **The new colour depends only on the row.** A level-coloured fill colours each pixel by the
  height of its row, not by its column, so it is again a per-row table. For row height
  h = 0 … H − 1 above the floor, the row stands for the 8-bit sample
  `v_h ≈ (h + 1) · 255 / H`, the inverse of `level = round(H·v/255) − 1`. Its colour is
  `palette[clamp(((4·v_h − 4·ref) · (16 + k)) >> 8, 0, 63)]`, the waterfall formula from
  `patches/tft-waterfall/` (`display_options.md` §13–§14), with 4·v_h in place of the 10-bit
  sample. Index 0, which covers everything below `ref`, uses the plain floor colour.
- **So the feature is just a different H×H sprite.** Column l holds the row colours for rows
  0 … l, and 0xF81F above. The painter itself is unchanged.
  - Per-sweep cost: **the same as stock**, one table read and one pixel write per filled
    pixel.
  - Rebuild cost: H×H pixel writes, done only when ref, k, the palette (menu 118), the scope
    colour (menu 117), H or the fill mode changes. That is 1 600 writes at H = 40 and 3 481
    at 59, well under a millisecond [estimate].
  - Memory: none extra. It is the same run-time sprite buffer as §7.6, since one style and one
    height are live at a time.
- **A per-pixel palette lookup in a custom painter** (index = f(level of the pixel)) would
  give the same pixels, at 299 × H lookups per sweep. It is not needed while the floor is
  fixed.
- **The cap.** The stock white cap (§7.6) would hide the matching colour at the top of the
  bar, so level mode draws **no cap**. A 1 px light cap is a bench option. [proposal]
- **Accuracy.** A spectrum row covers 255/H counts of the 8-bit sample, so the top-pixel
  colour matches the waterfall colour of the same sample to within one row's step. At
  H = 40 and the full range (k = 0) that is about 1.6 palette steps. In a narrow window
  (large k) one row spans more palette steps, so the match is coarser in colour though still
  one row in level. [design; to be judged on the bench]

**The floor.**

- **Proposed: the waterfall window's low edge**, `ref` (item 155; the window comes from items
  155–157 through frame 0x21 bytes 0x62–0x64, PRs #69 and #62). The spectrum and the
  waterfall then share one mapping, and no extra computation is needed. With `ref` = 0 and
  `k` = 0 (the defaults) every filled pixel takes the palette, from index 0 up.
- **Later variant: an auto floor**, the median of the current sweep. The per-row table then
  changes every sweep. Rebuilding the H-entry table is cheap; rebuilding the whole sprite is
  1 600 writes per sweep. Either do that, or switch to the per-pixel painter above. Not
  proposed now.

**Selecting it: an option, stock shading or level colour.** Recommended: **a new menu item
via WS7**, "SCOPE FILL" (STOCK default, LEVEL), the next free item (160 if 158 and 159 are
taken as planned). MAIN sends it to the TFT in **frame 0x21 byte 0x52 bit 4**.

- **Why bit 4 of byte 0x52 [inferred].**
  - Byte 0x52 already carries the other look flags: bit 0 the extended-TX indicator (#74),
    bits 1–2 the power-on tap state (item 158), bit 3 the display style (item 159).
  - Stock MAIN sets only bit 6 [verified, §7.4].
  - No TFT code reads bits 0–5 or 7 [inferred, §7.4].
  - The same census as for bit 3 is needed before the patch relies on it.
- **Why not a value on item 157 (trace mode).** Fill style and trace mode are independent, so
  folding them together means six combined values. The trace hook in `tft-waterfall` treats
  any value other than 0 and 1 as raw, so a stock-unaware build would misread them. A
  separate item is clearer and costs WS7 one EEPROM bit. Fallback if WS7 cannot add an item:
  item 157 values 3–5 = averaged / peak-hold / raw with level fill, masked by our TFT code.
- **Default STOCK.** A stock MAIN sends 0, so the fill stays stock.

**Both looks.** The option applies wherever the engine draws a spectrum: Classic states 1–4
(H = 59, 29, 20, 71, 51 and 104; §6) and the New layout (H = 40), in both scope modes.

- In STOCK mode, H = 59 and H = 29 use the stock sprites and other heights use the §7.6
  builder.
- In LEVEL mode, every height uses the level builder above.
- The waterfall is unchanged in both: our 64-step palettes and ref/range window.

**Bench plan (later).**

- Check the colour match with a steady carrier at several levels, comparing the peak top
  pixel with its waterfall trace in a photo.
- Check that changing items 155/156 or the menu 117/118 colours rebuilds the fill at once,
  with no sweep-rate change (the WS8 sweep-count check in `tft-waterfall`).

## 8. Requests to other workstreams

- **WS7 (menu and frame bits, issue #81):** menu item 158, "SCOPE LAYOUT", values 1–4, default 1. It
  is sent to the TFT as value − 1 in **frame 0x21 byte 0x52 bits 1–2**.
  - **[verified]** Only bit 6 of byte 0x52 is used today (`display_options.md` §4.1).
    Bit 0 is proposed for the extended-TX indicator (#53, #74).
  - **[inferred]** The TFT reads no other bit of that byte (§4.2 there).
  - Frame 0x21 is change-driven, so a new value is sent at once. It is not sent during
    transmit (§4), which does not matter for a setting.
  - The TFT applies the value at power-on and whenever it changes; a tap overrides it
    until the next change.
- **WS7 (second item):** menu item 159, "DISPLAY STYLE", CLASSIC (default) or NEW, sent in
  **frame 0x21 byte 0x52 bit 3** (§7.4). Same evidence as above.
- **WS1 (derived-image tooling)**, needed before S2, plus an OFL font rasteriser and our
  own arc-scale artwork generator for the New layout (issue #82):
  - a codec for image types 1 and 10 (row RLE with colour key 0xF81F, row-offset table,
    the 0x00FF empty-row marker), with round-trip tests;
  - a patch-record kind that derives image bytes at build time from the user's stock file,
    using our parameters (row maps, target heights, row extraction), and edits the image
    table and headers;
  - an allocator for the freed block 0x0C098A20–0x0C0E3F80, with the pointer-scan check
    from §3;
  - golden tests that pin output hashes only.

  Nothing derived from Yaesu images is committed. The firmware guard should explicitly
  allow hashes and refuse image bytes.

## 9. Open questions for the bench

1. Do taps on the scope still do nothing visible, with no beep or key action that differs
   from stock? This is what S1's bench procedure checks.
2. Does sliding a finger from a soft key onto the scope, or the reverse, behave as on
   stock?
3. Do pop-ups drawn over the main screen select their own touch tables? (Inferred: yes,
   each calls 0x0C01D31E.)
4. Is frame ' ' sent during transmit (needed for S3)?
5. Can the pad and the freed frame block be written at run time? This is inferred from the
   image running in SDRAM.
