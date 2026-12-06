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
- all 75 opcode and literal sites their patch edits (§3; 58 immediates, 17 pool words);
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
  - The waterfall line painter 0x0C015E98 scrolls with a loop of 28 = rows − 1
    (`layout_state2.md` §9).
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
sites and 17 literal-pool words (this note first said 7; `layout_state2.md` §1), all with the
expected stock values (0 mismatches). The per-site state-2 values are in `layout_state2.md`.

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
    touch-down), it also advances the state byte at 0x0C001B80. The first version did
    0 → 1 → 2 → 3 → 0 (`and #3`). Since 5-lite it reads the next state from a table at
    0x0C001B81, one byte per state byte 0-4 (`layout_state2.md` §16).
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

**Binary record (S2a) [design; host model `tools/display/layouts.py`, tests
`tests/test_layouts_model.py`].** The SH-2A engine reads one 20-byte record per state. The
records sit back to back, indexed by the state byte (record n = state n + 1). Every y and h is
below 256, so each field is one unsigned byte. The frame's x = 2 and w = 316, and the buffers'
x = 10 and w = 299, are fixed and not stored.

| offset | field | meaning |
|---|---|---|
| 0 | `meter_style` | 0 stock bar (38 rows), 1 compact bar (row maps), 2 hidden; 3 arc reserved |
| 1 | `meter_y` | meter top (0 when hidden) |
| 2 | `meter_h` | meter rows (0 when hidden) |
| 3 | `box_y` | background box 124 top |
| 4 | `box_h` | background box height |
| 5 | `rt_y` | R/T marker row (markers are 7 high) |
| 6 | `frame_y` | scope frame top |
| 7 | `frame_h` | frame height H |
| 8 | `spec_y` | WATER FALL mode spectrum buffer top |
| 9 | `spec_h` | spectrum rows S |
| 10 | `wf_y` | waterfall buffer top |
| 11 | `wf_h` | waterfall rows W |
| 12 | `full_y` | SPECTRUM mode buffer top (also the centre marker lines) |
| 13 | `full_h` | SPECTRUM rows N (also the centre marker line length) |
| 14 | `label_y` | span labels |
| 15 | `touch_y` | scope hit-area y |
| 16 | `touch_h` | scope hit-area h (inclusive hit test, so H − 1) |
| 17 | `tx_layout` | record index to show while transmitting |
| 18 | `digits_style` | 0 stock; others reserved for the New layout |
| 19 | pad | 0 |

- **Derived, not stored:**
  - off-span arrows at frame y + 3;
  - painter level counts and clamps (S − 1, N − 1);
  - the waterfall scroll count W − 1;
  - the hit area's x = 2, w = 315.
- **Meter-art sites** (scale-label overlays, the bar-zone clear) follow `meter_style` and its
  row maps, not the record (`layout_state2.md` §3.1).
- **Not in the record:** the `digits_y`/`info_y` fields above and the `touch` list. They wait
  for the New layout, which will need a longer record or a second table.

The four records (§6):

| state | bytes (hex) |
|---|---|
| 1 Original | `00 5a 26 57 73 81 89 3d 8a 1d a8 1d 8a 3b bb 89 3c 00 00 00` |
| 2 Compact | `01 5a 1e 57 76 79 81 49 82 14 97 32 82 47 bf 81 48 01 00 00` |
| 3 Full screen | `02 00 00 57 76 58 60 6a 61 33 95 34 61 68 bf 60 69 00 00 00` |
| 4 Full screen, compact | `02 00 00 57 76 58 60 6a 61 1d 7f 4a 61 68 bf 60 69 01 00 00` |

| state | meter style, y, h | box y, h | R/T y | frame y, H | spectrum y, S | waterfall y, W | SPECTRUM y, N | labels y | touch y, h | TX record |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0, 90, 38 | 87, 115 | 129 | 137, 61 | 138, 29 | 168, 29 | 138, 59 | 187 | 137, 60 | 0 (itself) |
| 2 | 1, 90, 30 | 87, 118 | 121 | 129, 73 | 130, 20 | 151, 50 | 130, 71 | 191 | 129, 72 | 1 (itself) |
| 3 | 2, 0, 0 | 87, 118 | 88 | 96, 106 | 97, 51 | 149, 52 | 97, 104 | 191 | 96, 105 | 0 (state 1) |
| 4 | 2, 0, 0 | 87, 118 | 88 | 96, 106 | 97, 29 | 127, 74 | 97, 104 | 191 | 96, 105 | 1 (state 2) |

- States 1 and 2 are verified: stock, and Patch C checked site by site in `layout_state2.md`.
- States 3 and 4 are the §6 proposal. Their box (87, 118) is the background to clear down to
  the frame bottom + 3, as in state 2. [design]
- **The model tests these invariants for every record:**
  - H = S + W + 3;
  - N = H − 2;
  - spectrum y = SPECTRUM y = frame y + 1;
  - waterfall y = spectrum y + S + 1;
  - label y = frame y + H − 11;
  - the touch rectangle is the frame;
  - frame and box end at or above y 206 and start below the info row;
  - the frame lies in its box;
  - the R/T markers sit between the meter and the frame;
  - a hidden meter has y = h = 0;
  - `tx_layout` is a valid index, and states 3 and 4 map to 1 and 2.
- State 1's record reproduces every stock immediate Patch C edits; this is checked against
  the real image when it is present. State 2's reproduces every published Patch C value.

### 7.2 How the engine draws

- **Blit arguments go through one hook (S2b piece b1).** The frame, buffer, label, marker,
  meter, box and overlay sites are all arguments of the stock blit 0x0C025A00. The engine
  points the seven literal-pool words that call it at a hook of our own, which writes the
  record's y, w and h for the call it finds by return address
  (`layout_state2.md` §7). The routines that set these sites are therefore not rewritten.
  Only the painters and the waterfall line painter's scroll, whose row counts are loop
  bounds, need our own code (`layout_state2.md` §8-§9).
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
- **The frames are derived whole at build time (S2b, accepted by WS8).** Each stock frame
  (825–832, 159) is made of a few distinct row patterns [verified, counted on all eight
  825–832; 159 checked by decoding]:
  - top border;
  - second row;
  - interior;
  - quarter-line;
  - divider;
  - waterfall interior;
  - bottom border.

  Instead of composing a frame in RAM on a switch, `scope-layout-s2.toml` derives each
  frame at the record's height as an `[[image]]` row map of the user's stock file, and the
  engine blits it like any other image. Preflight T7 checks the pixels. Nothing of Yaesu's
  is committed. The same transform builds the compact meter (Patch C's row maps, done our
  way). This replaces the earlier plan to compose frames at run time: there is no
  composition code and no frame buffer.
- **TX fallback (S3)** uses the MAIN bit from §4.
- **Redraw on switch.** The next main-screen draw uses the new record. Before it, the
  engine clears the waterfall buffer, and resets our trace accumulators (0x0C001804).
  - **No flag is needed [verified, `layout_state2.md` §6].** The dispatcher 0x0C007778 calls
    the whole-screen routine 0x0C008A04 on every tick of the periodic timer 0x1234 (period
    40, armed at 0x0C007F6C) while the screen frame is 0x20 or 0x21. There is no "changed"
    test, so the next tick draws the new record. The timer's time unit is unverified.

### 7.3 Buffer plan

The buffer plan and the space budget for both looks are in §7.4. In short:

- The buffers live in the freed frame block and in the stock scope buffers.
- One scope area is shared by both scope modes and both looks, and is cleared on every
  switch.
- The fill sprites are rebuilt at run time for the current height and colour from two
  pieces of data: a per-row colour gradient and a white cap that grows with the bar (§7.6).
- The frames are derived whole at build time (§7.2); no frame buffer is needed.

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

Each stock frame has exactly 7 distinct rows [verified, counted on all eight], so any
height can be derived from them (S2b derives the frames whole at build time, §7.2).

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
| VFO-A digits | x 172–318, y 4–28 | Saira Semi Condensed Italic 30 px/em (#169): 8 tabular digits and 2 points in 140 px, 22 ink rows |
| VFO-B digits | right-aligned to x 318, y 33–49, grey | |
| tiles (drawn) | 78×20 at x = 2 + 79·i, y 55–74 | label and value on one line, same size, e.g. `ATT OFF` |
| status line | y 76–87, text at y 77 | |
| scope frame | (2,89)–(317,203) | spectrum 40 rows (y 90–129), divider y 130, waterfall 71 rows (y 131–201) |
| R/T markers | y 92 | |
| soft keys | stock, y 206 / 209 | unchanged |

- **VFO-A digits at run time (PR 2).**
  - The stock routine 0x0C0136AC draws eight 32×31 digit images and two points at y 18
    [verified, `status_block.md` §2]. Its only caller, 0x0C009B3C, loads it from the
    literal-pool word 0x0C009C24 with one `mov.l` and a `jsr/n`, r4 = the common block. No
    other word in the image holds 0x0C0136AC [verified, golden test on the stock file].
  - When frame byte 2 bit 4 (DG-ID text) is set, the caller calls 0x0C013B86 instead
    [verified, code at 0x0C009B2E]. The hook is then not called, so the New layout's DG-ID
    tag needs its own hook (it comes with the memory tag, §7.10).
  - `new-layout.toml` points that word at our hook at 0x0C0D8E00, which uses the meter
    hook's style test: a frame-0x21 record with byte 0 bit 3 set means 159 = NEW.
    - **Classic:** the hook jumps to the stock routine with r4 unchanged.
    - **New:** it fills x 172–318, y 4–28 black, through the needle routine with a one-step
      block. It then blits each non-blank slot of `MMM.kkk.hh`. A nibble of 10 or more, or a
      leading MHz zero, is blank, as `vfo_a_slots`.
  - The stock blit 0x0C025A00 draws a whole image from its cell. It passes the header's
    data pointer to the draw call 0x0C052C30 and takes no source offset [verified, code at
    0x0C025A9E]. Each character is therefore its own image (`nl-a-0` … `nl-a-dot`, at
    0x0C0CC000–0x0C0CCD20).
  - `tests/test_new_layout_needle.py` runs the hook in the emulator over 16 frames, including
    keypad blanks and the po-in-tx nibbles. It checks the blits pixel for pixel against the
    model's `digits:vfo-a` ink. The stock calls are stubbed, so what the blit draws on the
    real screen is unverified until the bench.
  - The stock leading-zero rule (fb8 b6) is not copied yet: the hook blanks leading MHz
    zeros as the model does [inferred to match the stock look; bench].

- **Status line at run time (PR 3a).**
  - **Site [verified, golden test `test_the_sub_display_literal_is_only_called_through`].**
    The stock sub display 0x0C00A082 draws y 59–86 (VFO-B, CLAR, C4FM text, §1). The
    literal-pool word 0x0C008BEC holds it and is read only by five `mov.l @(disp,PC)` each
    followed by `jsr/n` on the same register: 0x0C008A66, 0x0C008ABA, 0x0C008AE4 and
    0x0C008B0E (the four fb1 branches of the main screen 0x0C008A04) and 0x0C008B96 (the
    MENU routine 0x0C008B58). Nothing else reads it with a PC-relative load or `mova`. The
    only other holder of 0x0C00A082, 0x0C008EE0, is read only after 0x0C008B58. The clock
    literal 0x0C009C1C stays `ext-tx-label`'s.
  - **Gate.** Rule P0 first: the screen-frame byte 0x0C37D30C must be 0x20 or 0x21, so the
    MENU call (and every other page) stays stock. Then the style test of the other hooks: a
    frame-0x21 record with byte 0 bit 3 set. Otherwise the hook jumps to the stock routine
    with r4 unchanged.
  - **Overdraw, not skip.** With 159 = NEW the hook calls the stock routine first, so all its
    side effects happen exactly as in Classic. This includes the blit-area counter
    0x0C37FEF4, which the blit 0x0C025A00 accumulates; its only other reader, 0x0C0259F8,
    has no caller [verified, literal and `bsr` census]. The hook then sets its own clip to
    x 0–319, y 59–86 and fills it black, which covers every stock sub-display and icon-band
    pixel of those rows. That is checked by emulation in `tests/test_new_layout_status.py`.
    The status line follows, in the same call of 0x0C008A04, before the soft keys and the
    meter box [verified, code order].
    - That the pass draws to a back buffer, which 0x0C0279E4 / 0x0C0279C0 present, is
      **inferred** (`layout_state2.md` §6). Bench `new-layout` 5.6 step 7 watches for
      flicker, and a failure there is a stop condition.
  - **Drawing context [verified, `layout_state2.md` §21].**
    - SET_CLIP stores only the clip rect at ctx + 24 (8 bytes, through the copy
      0x0C056B48). SET_COLOUR stores only ctx + 640 (the colour as given) and ctx + 36 (the
      colour, or its converted form).
    - The fill 0x0C025B1C writes the context too: its outline step clears ctx + 50, and a
      wide pen uses ctx + 452 to + 604 as scratch. (An earlier version of this note said
      the fill writes nothing in the context, tagged inferred. That was wrong.)
    - The context is 684 bytes. After the stock call the hook copies all of it to a save
      area at 0x0C0D5D00 and copies it back after the overdraw, so the context ends exactly
      as the stock sub display left it, whatever our calls write inside it. The soft keys
      and the meter box therefore inherit the stock state, and no proof about their own
      setup is needed. This makes the fill's own context writes irrelevant [verified].
    - The hook reads each saved word back. If one did not stick (an image that is not
      writable at run time, which is **inferred** not to happen, as for the scope state
      byte), it returns before drawing, so the stock sub display stays.
  - **Text.** The `nl-text-9` strip becomes a mask font (`mask_font`): per glyph, its
    advance and its ink as rects relative to the pen and the baseline. Each rect is one
    stock fill in the colour of the moment, so one table serves every text colour and the
    stock blit is not used.
    - The model's `glyph_rects` is checked to be exactly the strip's ink.
    - About 40–60 fill rects per badge string; a busy status line takes a few hundred fills
      per redraw. Whether that costs visible time is **unverified** until the bench.
  - **Content.** As `_status_line`:
    - the accent rule;
    - `RF` / `MLT`;
    - the 32-segment bar, with the §7.9 zones from five 8-byte entries and two lit-segment
      tables;
    - the VFO-B text in memory states, else the AGC/NB/DNR badges;
    - the tone and REC/PLAY badges (HI-SWR moved to the meter box on 2026-12-05, below);
    - VOX, and the GPS mark;
    - the clock. Until 2026-12-05 `EXT TX` (magenta) replaced it; the maintainer asked to
      keep the clock, so `EXT TX` is now drawn by the meter labels (entry +12), bottom right
      of the arc art on the inner band's baseline.
    - Since 2026-12-05 the meter labels also draw HI-SWR: the red badge at (91,2)–(126,11),
      top right of the arc art, so the tone and REC/PLAY badges no longer give way to it
      (maintainer). It is clear of every needle position and of the S, ALC, SWR and ID
      scales; on PO, COMP and VDD it covers the top-right scale numbers while it is lit.

    A clock nibble over 9 draws blank, in the model and the hook alike.
  - **Data encoding (PR 3c).** The colour words and the bar tables are plain values, so
    they sit in a `kind = "bytes"` section of their own at 0x0C0D8A00 (`status_tables`),
    in their natural encoding: 12 colour words (0x00RRGGBB), the five bar entries, then the
    lit-segment count of every meter value. The hook reaches them through one pool pointer
    each. Preflight's bytes-section rules apply (patches/README.md): T7 does not read its
    words as pointers and T6 does not read its halfwords as loads, and a test regenerates
    the bytes from the model (`tests/test_patch_set_files.py`). Until PR 3c they were in the
    code section, with each lit count stored plus 0x80 and the yellow word placed last, only
    so preflight would not read them as code or pointers; both workarounds are gone.
  - **Proof.** `tests/test_new_layout_status.py` runs the hook in `tests/sh2a_emu.py` over
    182 frames, each as frame 0x20 and 0x21, with the stock calls stubbed and a fill that
    paints. Every pixel of y 76–86 must equal the model's `render`, and y 59–75 must be
    black. Other pages and Classic must reach the stock routine with r4 unchanged, without
    drawing. The fill stub scribbles on all 684 context bytes, and every one must come back
    as the stock routine left them; a save area that does not keep its words must leave the
    stock sub display. The callee-saved registers and the stack must be preserved.
    `tests/golden/test_stock_fill_ctx.py` runs the real stock fill (`layout_state2.md` §21).

- **Tiles at run time (PR 3c).**
  - **Drawing.** The status hook's band now starts at y 54 (never higher: y 53 is the arc
    box's bottom edge), and after the clear it draws the four tiles of `_tiles` (y 55–74,
    x 2 + 79 i, 78 wide): the fill, the accent outline (menu 006, values 7–15 as BLUE), the
    label in the accent's label colour and the value white when active, else grey, in a
    second mask font from the `nl-text-11` strip at 0x0C0CD000 (`kind = "bytes"`). The 17
    (label, value) records are `tile_records`; the hook picks one per tile from frame
    bytes 36 and 37 exactly as `tiles` does.
  - **Draw order [verified, disassembly of 0x0C008A04].** On the main screen (fb1 = 0) the
    header 0x0C009562 and the top bar 0x0C009B50 are drawn before the sub display (our
    hook), and the soft keys and the meter box after it. So nothing stock draws over the
    tiles later in the same pass. For fb1 = 1, 2 or 3 the lower-page routines draw from
    y 87 and select their own touch tables (0x0C01D31E) [verified].
  - **Taps.** The engine's tap-area routine (`touch_asm`) calls a tile routine
    (0x0C0B2100, `tiles_asm`) once it has the layout index. Under NEW it copies four
    entries (x 1 + 79 i, y 52, 78 × 27; codes 5 ATT, 6 IPO, 7 TUNER, 8 SPLIT/RPT) from a
    `kind = "bytes"` section at 0x0C0B2180 into table 0 after its five stock entries, sets
    entry 8's code to 9 (VOX) by `tile_code`, and raises the count from 5 to 9. On Classic it
    puts the count back to 5 and zeroes the four entries. The hit test reads the count at
    0x0C01DA8E and 0x0C01DB5E, after the hook at 0x0C01DA20 [verified], so the change takes
    effect on the same tap. Codes 5–9 are a bare `rts` in stock MAIN; they act only with
    the MAIN patch `tile-keys` (above, `tile_codes.md` §8).
  - **Proof.** `tests/test_new_layout_status.py` checks every tile state (ATT × preamp ×
    tuner, and the 32 tile-4 cases) pixel for pixel against `render` over y 54–86;
    `tests/golden/test_scope_touch.py` checks every New tap against the model's touch table;
    the Classic hit-test grid (`hits`, pinned before PR 3c) is unchanged.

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
size** (11 px), centred in the tile. The **label takes the menu 006 accent colour** (§7.12; light grey with the RED accent), superseding the earlier red label. The **value is white when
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
- Tile 2 reads `IPO IPO` (grey) in the IPO state. The maintainer decided to keep the label
  `IPO` (2026-12-02).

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
- What a tap does is below ("Tap to toggle").

**Tap to toggle (maintainer requirement).** Evidence: `tile_codes.md`.

- **What stock MAIN accepts from the touch screen [verified].**
  - A touch frame `[0xE0, type, code]` becomes MAIN key index 48 + code. Only type 1 counts
    as pressed, and a long press is MAIN's own timer between (1, code) and the (0, 0)
    release.
  - **No stock touch code means ATT, IPO, TUNER or SPLIT on the main screen.**
    - ATT, IPO and VOX are reachable only through a user-assigned SWAP soft key (codes 0–3),
      or through the F-menu codes 80–87. Those codes run whatever function the *last shown*
      F page left in RAM. On F page 2, code 80 is **MOX and keys the transmitter**.
    - **TUNER and SPLIT have no touch path at all**: only front-panel keys 9 and 26, and
      CAT AC / FT.
  - So, under the rule "no new MAIN command without a MAIN patch", the tiles cannot be
    fixed-function with a stock MAIN. **The F-menu codes must never be sent by a tile.**
- **TUNER safety [verified for the touch path].**
  - On the panel, a short press of TUNER toggles the tuner on and off (0xA938, no transmit).
    A **hold starts a tune cycle and transmits** (long slot 0xAA64, which sets 0xFF2021
    bit 7 via 0x33638 / 0x34820). CAT AC2 is the only other route to it.
  - No touch code reaches 0xAA64 today.
- **Proposal: MAIN patch "tile-keys" (five key indices and three gate stubs) [design; slots verified,
  `tile_codes.md` §8].** Point the spare touch codes 5–9 (MAIN keys 53–57, which are a bare
  `rts` in all six key tables) at the existing front-panel and function handlers:

  | tile | touch code | press | short release | long / held / multi / release |
  |---|---|---|---|---|
  | ATT | 5 | ATT function handler 0xEC64 (`bnot #0,@0xFF206D`) | `rts` | `rts` |
  | IPO | 6 | IPO function handler 0xECF4 (steps IPO → AMP1 → AMP2) | `rts` | `rts` |
  | TUNER | 7 | 0xA856 (panel TUNER checks) | 0xA938 (tuner on/off) | **`rts`: a hold can never tune** |
  | tile 4 | 8 | as the role shown: SPLIT → 0xB8DC; VOX → the VOX handler 0xFBC8 | SPLIT → 0xB954 | **`rts`** (no quick split) |

  - Tile 4's action follows the role it shows: SPLIT (and RPT) toggles split; VOX toggles
    VOX. It can't use one code for two actions, so tile 4 uses code 8 for SPLIT and code 9
    for VOX. The TFT picks the code from the role on screen.
  - [verified, `tile_codes.md` §9.2] The function handlers 0xEC64 / 0xECF4 / 0xFBC8 are
    entered by the same switch helper as key handlers, with the same stack, and read no
    entry register. But 0xE544 refuses every function while 0xFF2048 bit 7 is set, and the
    handlers do not test it, so `tile-keys` calls them through three small gate stubs
    (0x3E240–0x3E273) that do.
  - [verified, `tile_codes.md` §9.3] None of the panel lock (0xFFB312 bit 5), 0xFF2048
    bit 7 or 0xFF2014 bit 6 is read by the key state machine. The lock blocks neither the
    panel TUNER/SPLIT keys nor the tiles; 0xFF2048 bit 7 blocks all five tiles (in the
    TUNER and SPLIT press handlers, and in the stubs); 0xFF2014 bit 6 gates only the soft
    keys.
  - Built as `patches/tile-keys/`; bench `docs/bench/tile-keys.md`.
  - **Golden test:**
    - the long, held, multi and release entries of keys 53–57 stay `rts`;
    - 0xAA64 and 0xB990 remain referenced only from keys 9 and 26 and CAT;
    - no other table entry changes.
  - **Without this MAIN patch** the New layout ships with display-only tiles. ATT, IPO and
    VOX stay on the stock SWAP soft keys.
- **Bench plan (New-layout procedure, later).**
  - Tap each tile and check that the right function toggles (ATT, IPO steps
    IPO → AMP1 → AMP2, TUNER on/off, SPLIT, VOX), with the tile and the stock indicators
    agreeing.
  - **TUNER safety, transmit into a dummy load only, wattmeter on:** hold the TUNER tile for
    5 s, and slide onto it and hold. Expect **no tune and 0 W**. A front-panel TUNER hold
    still tunes, as stock.
  - Hold every tile for 5 s and expect nothing beyond the tap action. Slide between tiles and
    the scope and expect no action on release.
  - With MOX assigned to a SWAP soft key, check that no tile transmits.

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
| memory channel and tag (41,0), (102,0) | superseded by §7.10: blue channel badge at x 134–168, y 31–47; tag large, light blue, right-aligned to x 318 in the VFO-B row; VFO-B moves to the status line | bytes 5, 41–55 |
| HI-SWR (0,33) | meter box top right, red badge (91,2) 36×10, while set (status line (228,77) until 2026-12-05) | byte 36 bit 7 |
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
  `level = clamp(floor(H·v/255) − 1, 0, H − 1)` for H = 59 or 29 (the magic multiply
  0x80808081 with `shad` −7; `layout_state2.md` §8), then copies column `level`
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

**S2b decision (WS8, 2026-12-02): row-mapped sprites, no run-time builder for now.**
State 2's sprites are build-time `[[image]]` row maps of the stock sprites: 71 rows × 59
columns for SPECTRUM, and 20 × 29 for WATER FALL. The painter picks a column at run time,
nearest-neighbour, through a column map in its parameter block (`layout_state2.md` §8).
The reason is that a run-time builder needs a writable sprite buffer. The pad and the freed
block are only inferred writable, and the stock-written RAM is already used for the scope
buffers. The cost is the same nearest-neighbour look as Patch C. The gradient-plus-cap
builder above stays the design for the New layout, once writable space is verified.

### 7.7 New layout: level-coloured spectrum fill (design, not built)

Maintainer decision (2026-12-02). In the **New layout only**, each filled spectrum pixel is
coloured by its own level, the level its row represents:

- **Below the floor:** dark grey, RGB565 (4, 8, 4). It was the floor colour of the stock BLUE
  gradient until 2026-12-05, when the maintainer found it showed as a bright violet band
  under the noise once menu 155 set a reference level.
- **Above the floor:** the same 64-step waterfall palette and mapping as the waterfall. A
  peak's top pixel then has the colour of that signal's waterfall trace.

The fill is **always on in the New layout, with no menu option**. **Classic keeps the stock
spectrum shading, untouched**: H = 59 and H = 29 use the stock sprites, other Classic heights
use the §7.6 builder. The waterfall is the same in both looks: our 64-step palettes and the
ref/range window.

**Why it fits the stock painter at no cost per sweep [verified painter; design].**

- **The stock fill routine is the painter (0x0C015A12 / 0x0C015C54), and it already copies
  one pixel per row.** For a bar of level l it writes `sprite[r][l]` into each row r (§7.6).
- **The new colour depends only on the row.** A level-coloured fill colours each pixel by the
  height of its row, not by its column, so it is again a per-row table. For row height
  h = 0 … H − 1 above the floor, the row stands for the 8-bit sample
  `v_h = ⌈(h + 1) · 255 / H⌉`, the lowest sample whose `level = floor(H·v/255) − 1`
  reaches row h. Its colour is
  `palette[clamp(((4·v_h − 4·ref) · (16 + k)) >> 8, 0, 63)]`, the waterfall formula from
  `patches/tft-waterfall/` (`display_options.md` §13–§14), with 4·v_h in place of the 10-bit
  sample. Index 0, which covers everything below `ref`, uses the floor colour (dark grey).
- **So the feature is just a different H×H sprite.** Column l holds the row colours for rows
  0 … l, and 0xF81F above. The painter itself is unchanged; the New-layout record points it at
  this sprite with H = 40.
  - Per-sweep cost: **the same as stock**, one table read and one pixel write per filled
    pixel.
  - Rebuild cost: 40 × 40 = 1 600 pixel writes, done only when ref, k or the palette
    (menu 118) changes, or when the New layout is entered. That is well under a millisecond
    [estimate]. Classic's stock sprites are never touched.
  - Memory: none extra. It is the same run-time sprite buffer as §7.6, since one style and one
    height are live at a time.
- **Per-pixel or per-row lookup.** A per-row table (40 colours) fits the stock painter as
  the sprite above, with zero added cost per sweep. A per-pixel palette lookup in a custom
  painter (index = f(row) for each pixel) gives the same pixels, at up to 299 × 40 =
  11 960 lookups per sweep. That costs about the same as the stock copy, but it needs new
  painter code. Per-row is chosen while the floor is fixed.
- **Superseded by a per-row colour table (WS8 director, 2026-12-02).** The H×H sprite needs
  RAM: 3.2 KB at H = 40 and 25.5 KB at H = 113 (SPECTRUM ONLY, §7.13). The verified-writable
  buffers A+B and C are fully used by the scope rows, so no verified RAM is left for a
  sprite. The New layout's painter therefore reads a **row colour table** instead: row h of a
  column is `colour[h]` when h ≤ level, else 0. That gives exactly the sprite's pixels (host
  test `test_the_row_table_painter_matches_the_sprite`) at the same cost per pixel, one read
  and one write. The tables are 2 bytes per row (80 + 226 bytes) and live in the spare buffer
  rows of §7.13 [verified writable]. `level_sprite` stays in the host model as the reference.
- **The cap.** The stock white cap (§7.6) would hide the matching colour at the top of the
  bar, so the New layout draws **no cap**. A 1 px light cap is a bench option. [proposal]
- **Accuracy.** A spectrum row covers 255/H counts of the 8-bit sample, so the top-pixel
  colour matches the waterfall colour of the same sample to within one row's step. At
  H = 40 and the full range (k = 0) that is about 1.6 palette steps. In a narrow window
  (large k) one row spans more palette steps, so the match is coarser in colour though still
  one row in level. [design; to be judged on the bench]

**The floor.**

- **The waterfall window's low edge**, `ref` (item 155; the window comes from items 155–157
  through frame 0x21 bytes 0x62–0x64, PRs #69 and #62). The spectrum and the waterfall share
  one mapping, and no extra computation is needed. With `ref` = 0 and `k` = 0 (the defaults)
  every filled pixel takes the palette, from index 0 up.
- **Later variant (not planned): an auto floor**, the median of the current sweep. The
  40-entry table would then change every sweep. Rebuilding the sprite (1 600 writes per
  sweep), or the per-pixel painter above, would cover it.

**Bench plan (later, with the New-layout procedure).**

- Check the colour match with a steady carrier at several levels, comparing the peak top
  pixel with its waterfall trace in a photo.
- Check that changing items 155/156 or the menu 118 palette rebuilds the fill at once, with
  no change in the sweep rate (the sweep-count check in `tft-waterfall`).
- Check that Classic's spectrum still matches stock exactly.

### 7.8 New layout in transmit: trigger, meter source and split needles (design)

Maintainer's mock-up (`new_layout(tx=True)`):

- the PO label turns red, with " TX" after it;
- the upper arc swaps from S to a TX meter;
- the upper and lower bands have **separate needles**, each with its own sweep position.

**What reaches the TFT in transmit [verified MAIN; wire inferred].**

- **One analogue value only.** Every 10 ticks MAIN writes one meter value to its D/A DA0
  (0xFFFF68), and the TFT reads it on ADC channel 0 (`display_options.md` §8.2). The value is
  chosen at 0x30B78–0x30BC6:
  - in receive (0xFF200B bit 7 clear), the S-meter (0x30CA2, 0xFF24D9);
  - in transmit, the meter chosen with the METER soft key, 0xFFB35F (0x30C10 → 0x30C24 table):

    | value | meter | source |
    |---|---|---|
    | 0 | PO | 0xFF242A |
    | 1 | ALC | 0xFF24DA |
    | 2 | SWR | 0xFF24DB |
    | 3 | COMP | 0x30C76 |
    | 4 | ID | 0xFF24DD |
    | 5 | VDD | 0xFF24DC |

  - **forced to SWR** while the ATAS (0xFF204E bit 5) or the internal tuner (0xFF2021 bit 7)
    is tuning (0x30C10–0x30C22).
- **The TFT is told which meter it is.** The selection reaches the TFT as frame byte 3, high
  nibble (`status_block.md` §2.6), forced to SWR while tuning, the same rule as the D/A.
- **PO is not sent serially.** No frame builder (0x2C000–0x2FFFF) references 0xFF242A. So in
  transmit the TFT has PO only when PO is the selected meter.
- **Frame 0x21 stops in transmit** (§4). Frame 0x20 is assumed to keep flowing; that is
  inferred, and bench `tx-status-bit` step 5.4 checks it.

**Trigger.** The swap to the TX look happens on **frame byte 2 bit 1** (PR #85, a copy of
0xFF200B bit 7, the flag that also switches the D/A source), never on a heuristic. The bit and
the D/A switch come from the same flag. The TFT sees the bit when frame 0x20 arrives, so the
needle may lag the label by up to one frame interval at key-up and key-down. That is checked
on the bench. [design]

**What stock shows in transmit.**

- The stock bar meter keeps both scales on screen, S/PO on top and the selected meter
  underneath.
- One bar shows the D/A value. In transmit that is the selected meter, so with METER = SWR the
  bar shows SWR.
- The stock meter routine 0x0C014EBE reads the selector nibble [verified] to label the
  scale. Stock has no transmit bit (§4).

**Proposal for the New layout.**

- **Upper (outer) band.** In receive it is the S scale with the S needle. In transmit it is
  the selected meter's own scale, from frame byte 3's high nibble: PO, ALC, SWR, COMP, ID or
  VDD. The needle shows the D/A value. This is exactly what stock measures, so every
  selection works. SWR is the example in the mock-up, and the forced-SWR rule while tuning
  comes for free. The arc generator (WS1 #82) draws six TX scales plus S, all under the
  labels-inside-the-box rule (§7.5).
- **Lower (inner) band: PO.** The label turns red with " TX" on the TX bit.
  - **Stage N2, no MAIN change.** In transmit the PO needle is drawn only when the selected
    meter is PO, from the D/A value. The outer band then shows PO as well, or stays on the
    last S reading, whichever the maintainer prefers. With any other selection the inner
    needle is hidden or parked at 0, because the TFT has no PO value. **This is a parity gap
    against the mock-up.**
  - **In receive the PO needle is hidden (parked), not drawn at zero** (maintainer decision).
    It appears only while the TX bit is set. [design]
  - **Stage N3, MAIN patch `patches/po-in-tx/` (built; evidence `po_in_tx.md`).** In TX,
    MAIN puts PO7 = 0xFF242A >> 1 into the two common-block nibbles the stock TFT never reads:
    frame byte 14 bits 3–0 (PO7 bits 3–0) and frame byte 10 bits 7–5 (PO7 bits 6–4), with
    frame byte 10 bit 4 as a marker. The TFT draws the PO needle only when frame byte 2 bit 1
    (TX) and that marker are both set. In receive the frame is stock. [verified MAIN and TFT
    census; emulated]
    - 0xFF242A is computed on every meter pass whatever METER is selected, and is the D/A
      value stock sends for METER = PO. [verified]
    - Bytes 80–81, the earlier candidate, were dropped: they are drawn when frame byte 2
      bit 4 is set, whose meaning is unknown. Frame 0x21 stops in TX. [verified]
    - Cost: frame 0x20 is resent when PO7 changes. Whether a stock TFT flickers then is a
      bench item (`docs/bench/po-in-tx.md`). [unverified]
- **Split needles are drawn by code.** Each band has its own needle: a line from the inner
  to the outer radius of its band, drawn over a fresh blit of the scale art. [design] How
  it is drawn and where its positions come from are below.

#### Needle calibration: the stock bar meter's own table and scales

Read statically from stock TFT V02-00; `tests/golden/test_meter_calibration.py` checks every
step on the user's image (found by hash, skipped when absent).

- **The value [verified].** The meter routine 0x0C014EBE reads ADC channel 0 through
  0x0C0024F0(0) and keeps the byte v at 0x0C31CEA4.
- **The table T [verified].**
  - T is 256 u32 words at RAM 0x0C37D3C0, in .data. The start-up section-copy entry at
    0x0C260914 copies ROM 0x0C260920–0x0C2A0010 to RAM 0x0C3747E0. The init routine refers
    to that entry by literal (0x0C01DE24/28), so T's initial image is ROM 0x0C269500.
  - T rises from 1 at v = 0 to 75 at v = 255.
  - The only words in the image equal to 0x0C37D3C0 are two literal-pool entries,
    0x0C015010 and 0x0C01532C. Both are loads inside 0x0C014EBE, so no stock code writes T
    by literal. A computed write is not excluded, but none is known [inferred none]. Our
    code reads T at run time, as stock does, so it follows T whatever happens.
- **The bar [verified].**
  - The routine blits the bar art (images 129, 135, 143) at (3, 90), 38 rows high, clipped
    to 3 (T[v] − 1) + 49 columns (0x0C014FAA and 0x0C0150B6: −1, ×3, +49).
  - The art is 75 segments, 2 px wide on a 3 px pitch from column 46. So exactly T[v]
    segments light, and the bar ends at column 46 + 3 (T[v] − 1).
- **The printed scales [verified: measured on images 136–141; values read from the art].**
  - Each scale image carries the S scale on top and one TX scale below.
  - S: S1, S3, S5, S7, S9 at columns 58, 82, 106, 130, 154 (12 px, 4 segments, per two S
    units), and +20, +40, +60 at 190, 226, 262.
  - PO: 0, 10, 50, 100, 150 W at 46, 100, 172, 217, 262.
  - SWR: 1.0, 1.5, 2.0, 3.0, 5.0 at 46, 91, 115, 154, 190 (∞ is a label only).
  - COMP: 0, 5, 10, 15, 20 dB at 46, 91, 133, 175, 217.
  - ID: 0, 5, 10, 15, 20 A at 46, 96, 146, 196, 246.
  - VDD: 0 and 10 V at 46 and 172; the 13.8 V wedge is centred on 229.5.
  - ALC: a wedge from 44 whose top row ends at 164 (the ALC zone).
  - The table is `STOCK_SCALES` in `tools/display/new_layout.py`.
- **The rule [verified chain].** Every arc puts its ticks and labels at the fraction
  (column − 46) / 216 of the stock column for the same value. The S arc already did; the
  TX arcs were regenerated for this. The needle sits at

  `at = min(T[v] − 1, 72) / 72`

  73 positions, the last two segments staying at the scale's end. So the needle points
  wherever the stock bar would end on the same printed scale, for every meter, with no
  calibration constant of our own.
  - The golden test checks it end to end: for each label on a segment, the stock bar can
    end there, and the needle's fraction then equals the label's fraction.
  - ID ticks (10 px pitch) and the VDD marker do not fall on segments, so the needle shows
    them to within one segment (3 columns of 216), as the stock bar does.
- **Final visual check** at the single bench round: steady signals and the PO, SWR and
  VDD meters against the stock bar meter (Classic look).

#### Needle drawing (design for PR 2)

- **Positions are data.** For each band, the build computes the needle's two end points at
  each of the 73 positions from the band's own arc geometry, then rasterises the 1 px line
  into row spans (y, first x, last x), at most one per row. The host model
  (`needle_spans`) and the TFT code use the same table.
- **Drawing uses the stock fill path, the one the meter routine uses** to clear the bar
  zone (0x0C015128–0x0C015182) [verified call sequence, roles inferred from the code]:
  - 0x0C0287BC(ctx, rect) sets the clip: the rect intersected with the surface, or the
    whole surface for rect = 0;
  - 0x0C0288B0(ctx, colour) sets the fill colour, 0x00RRGGBB;
  - 0x0C025B1C(ctx, rect) fills the rect intersected with the clip;
  - ctx is the word at 0x0C31CEA0, as for every meter blit.
- **Per update:** blit the band's arc art, set the clip to the band's box, set the needle
  colour, fill one rect per span, then reset the clip with rect = 0. Stock leaves the clip
  on its bar-zone rect, so our routine always sets its own clip first.
- **Why not plot pixels directly:** the fills go through the same path and ordering as
  every stock draw, so they cannot race a blit.
- **The rect's far edges are inclusive [verified].** The stock chain 0x0C03740C →
  0x0C025B1C → 0x0C053AC8 fills w = x1 − x0 + 1 and h = y1 − y0 + 1 (the other path,
  0x0C05380C, is the same, verified static), so (t, t) fills exactly row t, and the bar
  clear's (106, 112) clears 7 rows. Proven by emulating the stock fill:
  `test_the_stock_fill_includes_the_far_edges` (the engine's S3a work; `layout_state2.md`
  §3.1, §18). `band_block` writes inclusive rects (`RECT_FAR_EDGE` = 0).
- **The routine** is `needle_asm` (our code; r4 = band block, r5 = step, clamped to 0..72).
  It saves r10–r14 and PR and applies stock's FPSCR mask after every call.
  `tests/test_new_layout_needle.py` runs it in `tests/sh2a_emu.py` with the three stock
  calls stubbed: every step of both bands makes exactly the model's calls, in order
  (clip, colour, one fill per span, clip reset), and keeps r8–r15. It is placed by
  `new-layout.toml` at 0x0C0D9400, with the band blocks at 0x0C0D9500 and 0x0C0DAA08, below
  the art.
- **The meter hook** (`meter_asm`, our code, 0x0C0D9200). The stock meter routine 0x0C014EBE
  has two callers, each loading it from one literal-pool word (0x0C00A704, 0x0C00AF2C) for
  one `jsr/n`, with r4 = the common block [verified on the image:
  `test_the_meter_literals_are_only_called_through`]. Both words now hold the hook.
  - **Gate:** it asks 0x0C019D02 for the frame-0x21 record, as the painters do. With no
    record, or with record byte 0 bit 3 clear (159 = CLASSIC), it jumps to the stock routine
    with r4 and the return address untouched, so Classic draws exactly as stock.
  - **New:** it reads v through 0x0C0024F0(0) and stores it at 0x0C31CEA4, as stock does.
    It blits the outer arc (S in receive; in transmit the meter in frame byte 3's high
    nibble, an unknown value showing PO) and draws its needle at T[v] − 1. It then blits
    the PO arc and, in transmit, draws the PO needle at T[PO7 << 1] − 1 when MAIN's marker
    is set (#172), else at T[v] − 1 when METER = PO (stage N2); otherwise that needle stays
    hidden. The needle routine clamps every step to 0..72.
  - **Proof:** `tests/test_new_layout_needle.py` runs the hook, the needle routine and the
    band blocks in `tests/sh2a_emu.py` with the stock calls stubbed. In receive, TX, N2,
    #172 and unknown-selection cases the calls (record, ADC, blits with cell, x, y, w, h and
    flag, then each needle's clip, colour, fills and clip reset) are exactly the model's
    `_meter`. r8–r15 are kept, v is stored, and with the Classic gate the only other call is
    the stock routine.
  - **Preflight T6 has nothing to review:** the cells are stored as offsets from 0x0C0D9400
    and T's address is computed with `movi20`, so no literal-pool halfword reads as a
    `mov.l` (0xDnxx) with a low-window slot.
  - **Labels (PR 3c).** The meter hook now saves the whole drawing context first (the status
    hook's entry +8, each word read back; if one does not stick, the stock meter routine
    runs instead) and, after the needles, calls entry +12: the outer scale's name at (4, 10)
    in grey (`S` in receive, the selected TX meter in transmit), and `PO` at (4, 50), grey
    in receive or `PO TX` in red on the TX bit, in the `nl-text-9` mask font, clipped to the
    arc art (2, 2)–(127, 51). Then the context is copied back. Checked pixel for pixel
    against `_meter`'s `scale-name` and `tx-cue` roles for every selection, RX and TX.
  - **Not done here:** the rest of the New screen. In New mode stock's bar width and peak-hold state are not updated;
    Classic redraws them when it is selected again [inferred; bench `new-layout` step 5.4,
    since emulating the stock redraw needs S3a's emulator extension].
- **PO in transmit.** The inner needle takes its position from one accessor, `po_step`:
  1. MAIN's po-in-tx value (#172, `analysis/tft/po_in_tx.md`) when frame byte 2 bit 1 (TX)
     and byte 10 bit 4 (marker) are both set: PO7 = (byte 10 bits 7–5) << 4 | byte 14
     bits 3–0, and the position is from T[PO7 << 1]. That is the PO bar stock would show,
     so with METER = PO both needles agree (bench check);
  2. otherwise stage N2: METER = PO, from the same T[v];
  3. otherwise parked (hidden).
- **Masking.** In transmit the New layout masks byte 10 bits 7–4 and byte 14 bits 3–0 out of
  the VFO-A frequency and the band decode (§7.9), with one helper (`vfo_a_bytes`). Those
  are the 1 GHz and 1 Hz digits, which the New layout never shows.

### 7.9 New layout RF-P bar: what stock shows, and band/mode zones (design)

Maintainer-approved targets:

- zones on HF/50 MHz: normal up to 80 W, yellow 80–90 W, red 90–100 W;
- ticks at 5 W, 25 W and 50 W;
- in AM, anything above 25 W is red;
- 144/430 MHz full scale is 50 W.

The optional "licence limit" marker is **dropped**, because menu items 137–140 (TX MAX
POWER) already cover it.

**What the stock bar shows [verified unless tagged].**

- **It shows the setting, not measured output.** Frame byte 6 is the MULTI-knob function
  (0x14408) and byte 7 its value (0x2DF08, switch via 0x2C38E). Function 1 goes to 0x2E050:
  - `jsr 0x3140C` picks the stored power byte for the current band and mode;
  - `jsr 0x31460` returns min(that byte, the TX MAX POWER byte for the band).

  So byte 7 is the RF PWR setting in watts, already capped by the band's TX MAX POWER. No
  meter or ADC value is involved.
- **Per-band and per-mode store.** 0x3140C chooses the band group from 0xFF2072 bits 0–2:
  - none set: HF, 0xFFB345;
  - bit 0: 50 MHz, 0xFFB348;
  - bit 1: 144 MHz, 0xFFB34B;
  - bit 2: 430 MHz, 0xFFB34E.

  Each group holds three bytes for three modes:
  - +0 for modes 0/1 (LSB/USB; predicate 0x996E);
  - +1 for mode 4 (AM; predicate 0x99A6);
  - +2 for all other modes.

  The mode coding is the one in `status_block.md` (frame byte 9: 4 = AM). Which 0xFF2072 bit
  is which band is inferred from the limit table below, where only the bit 1 and bit 2
  groups top out at 50 W.
- **Knob limits: table 0x1457C.** Each entry is a (min, max) pair in watts, indexed by band
  group × 9 + mode slot × 3 + variant. Code 0x14528 reads the table and caps max with
  0x31460 again.

  | band | SSB | AM | other modes |
  |---|---|---|---|
  | HF | 5–100 | 5–40 | 5–100 |
  | 50 MHz | 5–100 | 5–40 | 5–100 |
  | 144 MHz | 5–50 | 5–20 | 5–50 |
  | 430 MHz | 5–50 | 5–20 | 5–50 |

  The table above is variant 0, selected when 0xFF2005 bits 6–5 = 11. The other two
  variants cap at 50 and 10/20 W; presumably lower-power models [inferred].
- **The AM cap is 40, not 25.** The knob allows up to 40 in AM on HF/50 MHz. The published
  spec says 25 W AM carrier. Whether 40 is a carrier figure, a PEP figure or a raw drive
  scale is **unverified**; it is a bench item.
- **TX MAX POWER (menus 137–140)** is held at 0xFFB40A (HF), 0xFFB40B (50), 0xFFB40C (144)
  and 0xFFB40D (430), selected by the same 0xFF2072 bits. The clamp itself is verified; that
  these bytes are menu items 137–140 is **inferred** (it fits the per-band order and the
  menu block at 0xFFB310).
- **The stock bar scale is fixed at 100 [verified, TFT 0x0C013DF4–0x0C013EBE].**
  - The frame value v (record byte 6) is clamped to 100.
  - The fill width is round(251·v/100) px (multiply by 251, then divide by 100 through
    0x51EB851F with a shift of 5).
  - It is one white fill rectangle from x 46–47 to 47 + width, at y 54–55, over the bar
    image 52 at (45,53).
  - Nothing depends on band, mode or TX MAX POWER.

  So stock does **not** follow the per-band maximum. On 144/430 MHz a full 50 W fills half
  the bar. With TX MAX POWER at 50 on HF, the knob stops at half the bar.

**Proposal for the New layout bar** (32 segments, §7.5) [design].

The zones apply only when frame byte 6 = 1 (RF PWR). For any other MULTI function the bar
is plain, as now.

- **Full scale by band.** The TFT gets the band from the VFO-A frequency (frame bytes 10–14,
  BCD) and the mode from byte 9. Both are already sent, so no MAIN change is needed.
  - HF/50 MHz: full scale 100 W.
  - 144/430 MHz: full scale 50 W.
  - Lit segments are round(32·v/FS), with v ≤ FS.
- **Zones.**
  - HF/50 MHz non-AM: up to 80 W normal, 80–90 W yellow, 90–100 W red.
  - Any band in AM: segments above 25 W are red. On 144/430 MHz the AM cap is 20 W, so red
    never lights there.
  - 144/430 MHz non-AM: no 80/90 zones. The maintainer decision is that full scale is 50 W.
- **Ticks** at 5 W, 25 W and 50 W. On 144/430 MHz the 50 W tick is the end of the bar.
- **Honouring TX MAX POWER (menus 137–140).**
  - The value is already capped by MAIN, so the bar can never show more than the menu allows
    [verified].
  - Stock does not scale to the menu, and the TFT never receives the TX MAX POWER byte.
    No frame builder sends 0xFFB40A–D [inferred: not in the `status_block.md` map].
  - So the zones scale with the **band ceiling** (100 or 50 W), not with the menu value.
  - Scaling the zones to the menu value needs a MAIN patch that sends the effective maximum
    (one byte). Proposed for the backlog only; nothing is invented on the MAIN side now.
  - The model variant (0xFF2005) is not sent either. On a 50 W or 10/20 W variant the bar
    uses the 100/50 W ceilings and simply never fills [inferred].
- **Per-segment colour costs about the same as stock.**
  - Stock draws one fill rectangle each time frame 0x20 changes (`fill` via 0x0C02886C and
    0x0C0288B0).
  - The New bar draws 32 small rectangles. Each takes its colour from a 32-entry table that
    is rebuilt only when the band, mode or function changes.
  - Frame 0x20 is change-driven, so this happens only when the value moves.
  - This is the same pattern as the §7.7 per-row spectrum table, with no per-sweep cost.

**Bench items.**

- In AM on HF, set RF PWR to 25 and to 40, and measure the carrier into a dummy load. This
  settles what the AM value means.
- Set menu 137 to 50 and confirm that the knob and the bar stop at 50. This confirms the
  0xFFB40A mapping.
- On 144 MHz, confirm that the stock bar fills half at 50 W.

### 7.10 New layout in memory states: channel badge and large tag (design)

This replaces the earlier plan to put `M001 TAG…` in 8 px on the status line. It follows the
maintainer's mock-up (`new_layout(mem=…)`).

**What stock sends and draws [verified unless tagged].**

- **Bytes 41–43: channel text** (MAIN 0x2D27E–0x2D2DE). It starts as three spaces. It is
  filled only when 0x9858 returns carry, which happens for 0xFFB310 bit 6 (memory) with none
  of bits 1–5 set. Channel 0xFFB471:

  | 0xFFB471 | text | built by |
  |---|---|---|
  | 0x00–0x62 | two digits of channel + 1, then a space (`01 `…`99 `) | 0x2E696 |
  | 0x63–0x74 | PMS `1L`…`9U`, then a space | 0x2D2C4 |
  | 0x75–0x81 | two digits from 0x9032 (`01`…`09`, `10`) | 0x2D2AA |
  | 0x82 and above | spaces | |

  - Which state each range belongs to is inferred from the frame byte 5 coding (≥ 0x75 is
    state 8 "5MHz", ≥ 0x82 is state 9 "EMG").
  - In the MT, QMB, PMS and HOME states the bytes stay spaces, so stock sends **no QMB slot
    number**.
- **Bytes 44–55: tag** (MAIN 0x2D2E2–0x2D366).
  - In C4FM (0xFF202A bit 0 and 0xFF2053 bit 4) they hold `R:` + 10 bytes from 0xFF9B46.
  - Otherwise, when 0xFFB310 bit 6 or bit 4 is set, they hold a 12-byte copy of the tag at
    0xFF20BE.
  - Otherwise the bytes are not written; what they then hold is inferred to be stale.
  - The copy, 0x2C41A, is a plain byte loop with **no filtering**.
- **Stock drawing** (TFT 0x0C009A26–0x0C009A8A).
  - Channel: 3 characters in font 4 (12 px advance), white, at (41,0), drawn only if byte 41
    ≠ 0.
  - Tag: 12 characters at (102,0), drawn only if byte 44 ≠ 0.
  - All 12 characters are drawn, so trailing spaces are just blank cells.
- **Character set.**
  - MAIN passes any byte through.
  - CAT manual 1711-D, MT command: "TAG Characters (up to 12 characters) (ASCII)".
  - Operating manual p. 106 ("Labeling Memories"): 12 characters of "letters, numbers, or
    symbols", entered on an alphabet screen and a `123#$` number-and-symbol screen.
  - So the glyph set must cover **printable ASCII 0x20–0x7E (95 glyphs)**. Any other byte
    draws a fallback box.
  - Lower case: the front-panel alphabet screen may be upper case only, but CAT MT can write
    lower case, so it stays in the set. Whether the panel offers lower case is unverified.
- **No tag.** Stock still shows the channel at (41,0); the tag cells are blank. The memory
  frequency stays in the main digits (frame 10–14).
  - Is a blank tag 0x20 spaces or 0x00? The TFT skips the whole tag on 0x00 but draws
    spaces on 0x20; which one a blank tag holds is **unverified**.
- **Stock sub display in memory states** (frame byte 8 = 2) shows frame 15–19. In that
  state MAIN fills them from **0xFF23A8, not the VFO-B buffer 0xFF23A2** (0x2CF08–0x2CF16).
  - 0xFF23A8 is a BCD display buffer built from a different frequency than 0xFF23A2:
    0x279C0 takes 0xFFB1F8 after 0xFF23B8/0xFF23D0 are loaded from 0xFF2398, while 0xFF23A2
    is built after 0xFF23C4.
  - That it is the VFO frequency behind the memory channel is **inferred**, and it may not be
    VFO-B. Bench item below.
- **SPLIT beats memory in stock.** 0x2CD5E picks sub display 0 (VFO-B) for split
  (0xFFB313 bit 4) **before** 2 (memory) (`status_block.md` §2.3). So stock shows VFO-B while
  split is on, even in memory mode.

**New layout design** (coordinates from the mock-up) [design].

- **State badge** (top right, (132,3)) reads `MEM` for frame byte 5 = 2, 8 or 9. The other
  states keep their names: MT, QMB, PMS, HOME, MCK.
- **Blue channel badge** at x 134–168, y 31–47, in place of the VFO-B label and mode badge.
  Its text comes from byte 5 and bytes 41–43, with trailing spaces trimmed:

  | state | example |
  |---|---|
  | memory, channel 01–99 | `M-12` |
  | memory, PMS channel | `P-1L` / `P-1U` |
  | 5 MHz channel (byte 5 = 8) | `5M-01` |
  | EMG (byte 5 = 9) | `EMG` |
  | QMB (byte 5 = 6) | `QMB`, no slot number, because stock does not send one |
  | HOME | `HOME` |
  | MT (byte 5 = 3 or 7) | `MT` |

  The text must fit inside the badge, checked by the same host test as the arc labels (§7.5).
- **Tag** from bytes 44–55, trailing spaces trimmed, up to 12 characters.
  - Drawn light blue, about 16–17 px tall, **right-aligned to x 318** in the grey VFO-B row
    (box x 178–318, y 31–49), fitted to 140 px.
  - The font comes from the same OFL rasteriser as the digits and labels (WS1 #82), with the
    95-glyph printable-ASCII set.
  - [estimate] The glyph set at 17 px is about 95 × 10 × 17 px: about 2 KB at 1 bpp, about
    8 KB with 4-bit anti-aliasing. It is shared with any other large text.
- **No tag** (all 12 bytes 0x20 or 0x00): the channel badge only.
  - The VFO-B row shows frame 15–19 in grey, exactly as stock does in memory states. Nothing
    stock shows is lost.
  - The digits are labelled only once the bench has settled what 0xFF23A8 is.
- **VFO-B moves to the status line** (`B 14.200.000`, grey, at about x 194, y 77) in memory
  states.
  - **Parity caveat:** in memory states without split, frame 15–19 carries 0xFF23A8, not
    0xFF23A2 (see above). If the bench shows 0xFF23A8 is not VFO-B, the TFT has **no VFO-B
    frequency in memory states**. The status-line text is then labelled for what it is, or a
    MAIN patch sends VFO-B (backlog).
  - Stock has the same limit, so this is not a regression; it is only a gap against the
    mock-up.
- **SPLIT in memory mode: VFO-B wins the VFO-B row**, matching the stock order (split before
  memory).
  - The frame then carries VFO-B in bytes 15–19 (byte 8 = 0), so the row shows the VFO-B
    digits and mode badge, as in VFO mode.
  - The channel badge stays at x 134–168, now above the VFO-B mode badge, compressed to
    y 31–38 [to be checked in the preview].
  - The tag moves to the status line: 8 px text from x 128, truncated to fit before the
    badges.
- **C4FM.** When byte 8 = 3, the C4FM station text owns the VFO-B row (§7.5 table). In that
  state bytes 44–55 hold `R:` + ID rather than a tag. They go to the status line in the same
  8 px style, as the stock (102,0) text does.

**At run time (PR 3c).** In the status hook, after the tiles, when frame byte 8 bits 3–0
are 2 (memory):

- **Channel badge** for state bytes 2–9 only (no badge, and so no tag, for 0, 1 or ≥ 10):
  the fill in CHANNEL_FILL over x 134–168, y 31–47, then the text white, centred, baseline
  43, in the `nl-text-11` mask font. The text is a fixed string per state (`CHANNEL_TEXTS`,
  `CHANNEL_STRING`), plus for states 2 and 8 the channel bytes 41–43, trimmed; state 2
  takes `P-` when the last character is `L` or `U`. Every channel text stock sends
  (01–99, 1L–9U, 5 MHz 01–10) has its ink inside the badge (host test); the advance of the
  widest (`5M-08`, 36 px) is 1 px over the box, but its first column is blank.
- **Tag** when bytes 44–55 hold any non-space after `printable` (every byte outside
  0x20–0x7E becomes a space, as the stock DG-ID routine leaves the cell empty for a byte it
  has no image for [verified, 0x0C019292]; trailing spaces trimmed): x 169–318, y 31–49 is
  cleared, then the tag is drawn light blue, right-aligned to x 318, baseline 45, in the
  large `nl-tag` mask font (0x0C0CE000, `kind = "bytes"`), or in `nl-text-11` when wider
  than the 141 px tag box (`_fitted_tag`). The model (`render`) draws the tag only with a
  channel badge, as the hook does.
- **Not drawn yet:** the VFO-B digits in the row when there is no tag, and the right-column
  badges (state, mode); stock still draws its sub display there before the hook.

**DG-ID text (fb2 b4) at run time (PR 3c).** The top bar 0x0C009B50 calls the stock DG-ID
routine 0x0C013B86 instead of the VFO-A digits when fb2 bit 4 is set [verified]. Its only
holder is the literal-pool word 0x0C009C28, read only by the `mov.l` at 0x0C009B46 and the
`jsr/n` after it (golden census `test_the_dgid_literal_is_only_called_through`). The stock
routine draws eight 27 × 31 images at x 45 + 29 i, y 18, and two font-4 characters at
(278, 34) [verified by emulating the pinned image], which would land outside the New VFO-A
box. So the word now points at the status hook's entry +4. With rule P0 and 159 = NEW it
saves the context (read back; on failure, the stock routine), clears the VFO-A box
x 172–318, y 4–28, and draws `dgid_text` (bytes 72–79 unless byte 72 is 0, then 80–81 unless
byte 80 is 0, `printable`, trimmed) light blue, right-aligned to x 318, baseline 24, in the
fitted tag font; then it restores the context. Otherwise it jumps to the stock routine with
r4 unchanged. Emulated against `render` (`tests/test_new_layout_status.py`).

**Bench items.**

- Recall a memory with a 12-character tag that uses `-` and `/`; check every character is
  drawn.
- Write a tag with lower case and symbols over CAT MT. This is a maintainer step: no agent
  sends CAT to a radio.
- Clear a tag and check whether stock draws spaces or nothing (0x20 vs 0x00).
- In memory mode, without split, set VFO-B to a distinct frequency and note what the stock
  sub display shows. This settles what 0xFF23A8 is.
- Turn on SPLIT in memory mode and confirm the sub display switches to VFO-B.

**Built in PR 3d (top section, `new_layout.top_asm`).**

- A memory state with a channel badge (frame byte 5 = 2–9) and a tag shows the badge and
  the large tag, as PR 3c. **Without a tag** (bytes 44–55 all spaces or 0 after trimming)
  the VFO-B row shows frame bytes 15–19 in grey, as stock's sub display does. What those
  bytes hold in memory mode (0xFF23A8) is still the bench item above; the New layout shows
  them whatever they are [inferred: same bytes as stock draws].
- **SPLIT beats memory.** With SPLIT on (sub display 0) and a valid channel, the right
  column shows a compressed channel badge (`channel-badge-split`, 35 × 10, CHANNEL_FILL,
  `nl-text-9` white) in place of the VFO-B label, then the VFO-B mode badge; the VFO-B row
  shows the VFO-B digits; the tag, truncated to 78 px, goes on the status line in the
  DSP-badge box (x 128–205) in TAG_BLUE, replacing the AGC / NB / DNR badges.
- Emulation: `tests/test_new_layout_status.py::test_hook_draws_the_model_right_column_and_vfo_b_row`
  (split + memory in states 1, 2, 3, 8, 9 and 10, four tags each; receive and transmit)
  and `tests/golden/test_new_layout_screen.py` (`memory`, `memory-no-tag`,
  `split-memory` on the composed screen).

### 7.11 Parity: every stock state and where the New layout shows it

**Maintainer requirement.** Everything the stock (Classic) screen shows or changes, in any
state, appears on the New layout in some form. A row with no New-layout equivalent is a
**gap** and must be resolved before release.

**How the list was built.** It comes from the TFT code: every frame ID in the length table
0x0C0F4EE0, every reader of the common block, and every whole-screen routine. It is not
taken from the manual. MAIN's frame choice was traced through its priority chain.

"fb n" means frame 0x20 byte n. Bit and address evidence is in `status_block.md` (PR #88)
unless the row gives it.

**How stock draws [verified].**

- **One whole-screen routine per frame ID.** The TFT dispatcher 0x0C007778 calls it from the
  last screen-frame ID (0x0C37D30C). There is no overlay layer, so every stock "popup" is a
  separate frame that redraws the whole screen.
- **MAIN chooses the frame** with a priority chain at 0x2C4DC. It runs at most every 50 loop
  ticks, and the first set condition wins:
  - 0x74 panel test;
  - 0x71 version;
  - 0x72 service list;
  - 0x70 opening;
  - 0x75 clock set;
  - WIRES-X 0x34/0x35;
  - GM 0x32/0x33;
  - DP-ID 0x36;
  - DG-ID 0x37;
  - text entry 0x50–0x5B;
  - MENU 0x40;
  - memory list 0x41;
  - CW TEXT 0x42 and GPS 0x43;
  - F menu 0x30;
  - otherwise the main screen: 0x21, then 0x20.
- **Shared routines.** The header (0x0C009562) is drawn by every page frame except
  0x70/0x71/0x73/0x74. The icon band (0x0C009B50), the sub display (0x0C00A082) and the meter
  strip (0x0C00A4F6) are also drawn by frames 0x30, 0x34, 0x40–0x43 and 0x72.

**Design rule P0** [design]. The New layout replaces drawing **only for frame IDs 0x20 and
0x21**. Every other page keeps the Classic header, icons, sub display and meter strip, exactly
as stock. The New-layout hooks test the current frame ID (0x0C37D30C) first. Without this
gate, patching the shared routines would change the MENU, memory list, F menu and other pages
too.

**Parity table.** The New-layout column points to the design sections; **GAP** marks the
rows still to resolve.

| stock event / state | frame / bit source [tag] | Classic shows | New layout shows |
|---|---|---|---|
| **Header and frequency** | | | |
| VFO/memory state (VFO-A, MEM, MT, HOME, PMS, QMB, 5MHz, EMG, MCK) | fb5 (0x2CCD6) [verified] | 41×15 label at (0,0) | state badge (132,3); `MEM` for 2/8/9 (§7.10) |
| Memory channel | fb41–43 [verified MAIN; §7.10] | text (41,0) | blue channel badge x 134–168, y 31–47 (§7.10) |
| Memory tag / C4FM `R:`+ID | fb44–55 [verified MAIN] | text (102,0) | large light-blue tag in the VFO-B row; `R:` on the status line (§7.10) |
| VFO-A mode (12 modes) | fb9 b7–4 [verified] | label (0,18) | mode badge (132,15) |
| VFO-A frequency | fb10–14 BCD [verified draw] | 32×31 digits, y 18 | OFL digits to x 318, y 4–28 |
| Scan paused on a signal: MHz dot blinks | fb8 b7, cleared on the blink phase (0x2CD96–0x2CDBE: 0xFF2020 b7, b5, not b0; 0xFF200B b0) [verified] | dot 35 drawn only when b7 | the New MHz dot is drawn only when fb8 b7 is set; MAIN supplies the blink |
| Keypad frequency entry | 0xFF2016 b6: fb10–14 = keypad buffer, nibble 0xA = blank; cursor digit blanked on the blink phase (0x2CE34) [verified] | digits blank or blink in place | New digit renderer draws nibble 0xA as blank |
| Leading-zero / digit flags | fb8 b6 (VFO-A), b5/b4 (VFO-B) [inferred] | leading-zero rule (0x0C01378C) | copy the rule; bench |
| DG-ID memory tag replaces the frequency every 3 s | fb2 b4 (0xFF2065 b3, toggled at 0x3BF68 in C4FM when a DG-ID memory is set); 8 chars fb72–79 + 2 digits fb80–81 [verified code + manual] | 0x0C013B86 draws text instead of the digits | the VFO-A digit box shows the 8 characters and 2 digits in the tag font, light blue, right-aligned to x 318 (PR 3c: the DG-ID literal 0x0C009C28 hooked, §7.10) |
| C4FM sub-mode DN / VW / AN | fb2 b7–5 [verified] | 27×7 at (260,18) | (136,48) (§7.5) |
| WIRES-X / GM header icons | fb35 b7–4 [inferred; meanings open] | WIRES-X logo 39×32 over the state and mode labels; "X", "P", "(R)" at (45,5) | **GAP → proposal:** a `WX` / `GM` badge in place of the state badge (132,3) while fb35 is non-zero, plus the small X/P/(R) marks to its right. Meanings are to be settled with WS7. |
| MULTI-knob function (18 codes) | fb6 [verified TFT switch] | label (0,45) | status line label (4,77) (§7.5) |
| MULTI level, three bar styles | fb7 [verified] | level bar (1,2,9,16,19,23,30,32,34,39); centre-style for NOTCH/CONT/APF (0x0C013EC2); SHIFT/WIDTH style (0x0C014038); no bar for CH-D, MCH, GRP | level style: 32-segment bar (§7.5, §7.9). **GAP → proposal:** a centre-marker variant of the segment bar for NOTCH/CONT/APF and SHIFT/WIDTH, using the stock arithmetic, and no bar for CH-D/MCH/GRP |
| RF-P setting | fb6 = 1, fb7 = watts [verified] | fixed 100 W bar | band/mode zones (§7.9) |
| HI-SWR (steady) | fb36 b7 [verified] | 39×10 at (0,33) | red badge at the meter box's top right (91,2) (2026-12-05; was the status line (228,77), §7.5); stays visible in TX |
| Clock and suffix | fb39–40, fb38 b2–0; clock set by frame 0x75 [inferred] | x 270–318, y 1 | status line right, x 282–318 (§7.5); copy the suffix rule (bench) |
| GPS fix | fb38 b3 [inferred] | 18×18 at (302,10) | 10×10 glyph (269,77) (§7.5) |
| Header colour (menu 006) | fb3 b3–0 → image 12/13/14/15/16/17/11 (0x0C009568–0x0C00960E) [verified TFT] | header gradient | **Honoured as an accent colour** (maintainer sign-off): badges and outlines are tinted, §7.12 |
| Backlight (menu 008) | fb4 b3–0 → 0x0C018EDA, called from the header [inferred] | brightness | **Requirement:** the New header path still calls 0x0C018EDA |
| **Icon band** | | | |
| TUNER / ATAS (blinks while tuning) | fb36 b6–5 [verified / ATAS inferred] | (0,62) | tile 3 (§7.5); the blink comes from MAIN |
| ATT | fb36 b4 [verified] | (41,62) | tile 1 |
| IPO / AMP1 / AMP2 | fb36 b3–2 [verified] | (0,74) | tile 2 |
| SPLIT / DUP / − / + | fb37 b2–0 [verified / inferred] | (64,62) | tile 4 |
| VOX / D.VOX | fb36 b1–0 [verified / inferred] | (31,74), shown together with SPLIT | tile 4 only when no split/shift. **GAP → proposal:** while tile 4 shows SPLIT/DUP and VOX is on, a `VOX` badge on the status line next to the tone badge |
| ENC / DEC / DCS | fb37 b4–3 [inferred] | (64,74) | status line badge (228,77) (§7.5) |
| REC (blinks) / PLAY | fb38 b7–6 [inferred] | (88,74) | status line badge (248,77) (§7.5) |
| BUSY, LOCK | not in any frame builder (0xFF2011 b1, 0xFFB312 b5) [verified absence] | not on screen (front-panel LEDs) | nothing needed |
| NB, DNR, DNF, NAR, CONTOUR, APF, AGC | no dedicated bits in stock [verified]; WS7 adds AGC byte 35 bits 2–0 ("AGC as applied", MAIN RAM 0xFF2044: 0 no data, 1 FAST, 2 MID, 3 SLOW, 4 OFF, 5–7 AUTO-FAST/MID/SLOW), NB byte 38 bit 5, DNR byte 38 bit 4: per WS7 rx-state-bits (pending merge); MAIN side verified by WS7 | SWAP keys and the MULTI label | **Approved as designed (maintainer, 2026-12-03):** AGC/NB/DNR badges on the status line, right-aligned in x 128–205, only when AGC ≠ 0 (AGC 0 = no data: nothing shown, as stock). In memory states (approved, maintainer, 2026-12-03) the VFO-B text keeps that space and the badges are not shown. Badge texts: AGC-F, AGC-M, AGC-S, AGC-OFF, AGC-AF, AGC-AM, AGC-AS (AUTO = "A" + the speed); the widest group, AGC-OFF + NB + DNR, is 76 px of the box's 78 (nl-text-9, 4 px gaps). One decode (`dsp_state`) feeds tiles later; no touch codes beyond 5–9 |
| **Sub display** | | | |
| VFO-B (split) | fb8 = 0; fb9 b3–0; fb15–19 (0xFF23A2) [verified] | (110,62)–(304,84) | grey VFO-B row, digits to x 318; mode badge (§7.5) |
| CLAR (default sub display) | fb8 = 1; fb2 b3/b2; `±dddd` [verified] | CLAR, RX/TX, offset | badges plus offset in the VFO-B row (§7.5) |
| Memory states | fb8 = 2; fb15–19 from 0xFF23A8 [inferred meaning] | frequency only | grey VFO-B row when there is no tag; VFO-B text on the status line. Caveat in §7.10 |
| C4FM station info | fb8 = 3; callsign fb20–29; distance fb30–34; unit fb37 b7 shown if b6; EMERGENCY if fb35 b7 and b3 [inferred] | box (118,62), distance, km/mile, EMERGENCY | VFO-B row: callsign left, distance and unit right; EMERGENCY as a red badge in the same row. This adds distance, unit and EMERGENCY to the §7.5 entry |
| **Meter** | | | |
| TX meter selection, forced to SWR while tuning | fb3 b7–4 [verified] | S scale + selected TX scale | arc outer band swaps on the TX bit (§7.8) |
| Meter value | analogue, TFT ADC ch 0 [verified] | one bar | needle from the same ADC value (§7.8) |
| PO-selected colour rule | fb3 hi = 0 → bar red and "PO" label red, also in RX [verified code; colours by eye] | red bar / label | the inner band label is red with " TX" on the TX bit (§7.8). The stock RX-red-when-PO rule is **dropped** (maintainer sign-off): red PO only while transmitting, so red always means TX |
| Peak hold (menu 009) | fb4 b5–4 × 500 ms [inferred] | held bar segment | **GAP → proposal:** a 1 px peak tick on the arc, held for the same time |
| PO needle in RX | — | — | hidden (parked), not drawn at zero (§7.8) |
| Stale bit fb2 b0 | never set by stock [verified] | dead "S" style | never used |
| **Scope** | | | |
| Spectrum/waterfall, colours, fill | 0x21 bytes 0x52, 0x61 [verified] | 59 or 29+29 rows | SPLIT: 40 + 71 rows, level-coloured fill (§7.5–§7.7); SPECTRUM ONLY: 113-row level-coloured fill (§7.13) |
| SPECTRUM / WATER FALL mode | 0x21 byte 0 bit 6 [verified] | frame 159 + 59 rows, or frames 825–832 + 29 + 29 rows | **Approved deviation (coordinator, 2026-12-02):** the New layout ignores bit 6. Its sub-state comes from a scope tap and, at power-on, menu 158 (§7.13) |
| Scope tap | TFT-local, the S1 catch [verified §5] | Classic: the four (five) tap states | toggles SPLIT / SPECTRUM ONLY in receive; a no-op in transmit (§7.13) |
| Span labels | 0x21 bytes 0x53–54 [verified] | (10,187), (280,187) | status line from x 128 outside memory states (§7.5), and at the frame corners |
| RX / TX markers and off-span arrows | 0x21 frequencies [verified / TX inferred] | R/T at y 129, lines, edge arrows | markers at y 92; the **off-span arrows are kept** at the frame edges |
| Before the first 0x21 | **no guard** [verified, corrected 2026-12-04]: 0x0C019D02(0x21) always returns 0x0C31D920, so the test at 0x0C008A96 never skips; the scope draws from the BSS-zero record (`layout_state2.md` §22) | scope drawn from a zero record | same: a power-on state must be set on receipt of the frame (§22), not at the first draw |
| Frozen in TX / ATAS tune | 0x21 suppressed (0x2C0D2) [verified MAIN] | last trace stays | same; optional "TX" over the scope on the TX bit |
| Scope HOLD / off | does not exist in stock [verified absence] | — | nothing needed |
| **Soft keys and lower pages** | | | |
| SWAP keys, value lines, unavailable overlay, `1234` keys, pressed feedback | fb56–71; code b7; 0xFF201E b7; TFT-local [verified / `1234` inferred] | strip (0,206) | unchanged (stock routine) |
| Band list / mode list / keypad page | fb1 = 1/2/3 [inferred / verified / inferred] | lower page from y 87, with the icon band and sub display still drawn | **GAP → proposal:** while fb1 ≠ 0 the New layout keeps its header rows (y 0–49). The stock lower page is drawn in place of the tiles, status line and scope (y 50–205), moved up by 37 px, and its touch table is offset to match. The stock page draw routine is reused; only its origin changes. Bench check of the touch offsets |
| **Other frames** | | | |
| F menu, MENU, memory list, CW TEXT, GPS, service list | 0x30, 0x40–0x43, 0x72 [verified / inferred] | header + icons + sub + meter + page | stay Classic by rule P0 |
| GM, WIRES-X, DP-ID, DG-ID, text entry and their message boxes | 0x32–0x37, 0x50–0x5B [inferred] | header + page; 254×76 boxes | stay Classic by rule P0 |
| Opening, version, panel test, clock set | 0x70, 0x71, 0x74, 0x75 [inferred / 0x75 verified] | full screen or header | unchanged; 0x75 feeds the clock |
| Main-screen error / "please wait" messages | none in stock [verified by image census] | — | nothing needed |
| **Transmit** | | | |
| TX state | no stock bit; fb2 b1 with PR #85 [verified] | front-panel LED only | "PO TX" red at (4,50) and the outer scale name at (4,10), arc swap (§7.8; labels drawn by the meter hook since PR 3c) |
| Frame 0x20 during TX | change-driven [inferred] | — | do not rely on a steady flow; bench (`tx-status-bit` 5.4) |
| Tuner tune | TUNER blink, SWR forced [verified] | blinking icon, SWR | tile 3 blinks; arc on SWR |
| Split TX | 0x970E copies the VFO-B record in TX [verified]; effect on fb10–14 and icons [unverified] | — | bench item; the New layout draws whatever the frame carries |
| Extended TX enabled (safety) | fb37 b5 = (0xFFB468 == 0xA5), written both ways, per WS7 ws7-ext-tx-label (agreed; pending merge) | Classic: magenta "EXT TX" in place of the header clock | magenta `EXT TX` (nl-text-9) in place of the status-line clock, whenever the bit is set, in RX and TX (approved as designed, maintainer, 2026-12-03) |

**Gaps to resolve before release.** Each has a proposal above, and the maintainer **approved all seven as written** (2026-12-02):

1. DG-ID tag text mode in the VFO-A box.
2. WIRES-X / GM header badge.
3. MULTI centre-style and SHIFT/WIDTH bar variants.
4. VOX badge while split.
5. Arc peak-hold tick.
6. Lower pages 1–3 moved under the New header.
7. The frame-ID gate (rule P0) in every New-layout hook. Done for the meter and VFO-A
   digits hooks on 2026-12-05 (`frame_gate`): without it they drew the New arcs and digits
   over the Classic MENU page [verified on the radio by the maintainer, photo].

Signed off by the maintainer: menu 006 is honoured as an accent colour (§7.12), and the stock
receive-time red PO is dropped.

**Open items carried to the bench:**

- the frame 0x20 flow in TX;
- split TX values;
- the clock suffix flags;
- the leading-zero rule;
- what 0xFF23A8 holds;
- frames 0xF0–0xF2 (not traced);
- frame 0x73, which no MAIN sender was found for.

**PR 3d: the composed screen [verified by emulation unless tagged].**
`tests/golden/test_new_layout_screen.py` boots tft-final (the pinned stock image plus every
tft-final set) to the display set-up and runs the real main-screen routine 0x0C008A04 with
only the scope blit routine 0x0C01584C stubbed. Before PR 3d that run showed, on a NEW frame:

- the stock header gradient (image 0x0C0F3528, 320 × 59) behind the New art in y 0–53, and
  stock's "VFO-A" label (0,0), mode text (0,18) and "RF-P" (0,45) through the gaps;
- the stock clock at the top right, stray marks near x 200–265, y 1–5, and the stock bar
  line at y 53 (x ≈ 130–299), plus stock pixels in column 0 and rows 52–53 beside the arc;
- no accent outline round the arc box (nothing drew it at run time);
- the VFO-A box filled **white**, hiding the digits, and the tile interiors black instead
  of #2D2D34: the fill paints a rect's interior in ctx + 60, not the pen colour, and the
  stock MULTI bar leaves ctx + 60 white (`layout_state2.md` §21.1).

Which routines draw y 0–53 [verified, call census of the pinned image]: the header
0x0C009562 and top bar 0x0C009B50 are called only from page routines (0x0C008A04 for frame
0x20, and 0x0C0188A6 via the literal at 0x0C0189B4, for another frame's page). Under rule
P0 only 0x0C008A04 draws on frames 0x20 / 0x21, and there the status hook (through the sub
display literal 0x0C008BEC) runs after both in the same pass, so its clear always follows
them [inferred from the one-page-routine-per-frame rule; the composed run verifies the
frame-0x20 pass].

PR 3d clears y 0–53 (but for the arc art, which the meter hook blits opaquely later in the
pass, and the VFO-A box, which the digits hook owns) in black, draws the arc box outline in
the accent, the right-column badges and the VFO-B row, and sets the interior colour for
every New fill. After it, **y 0–86 of the composed screen is the model's `render`, pixel
for pixel**, for SPLIT (RX), CLAR (TX), memory with and without a tag, SPLIT + memory, C4FM
and C4FM EMERGENCY. With Classic the whole composed screen, scope included, is stock's
pixel for pixel. The C4FM header calls a scaled-glyph blend (0x0C049B98) that uses the FPU;
the interpreter gained the single-precision subset it needs (`tests/sh2a_emu.py`, unit
tests in `tests/test_sh2a_emu.py`).

**C4FM station text [verified, static: TFT 0x0C00A3A0–0x0C00A4F0].** Stock draws the
callsign (frame bytes 20–29) at (127,66). If byte 35 has bits 7 and 3 set it blits image
869 (EMERGENCY, red text) at (254,62) and no distance. Otherwise, if byte 37 bit 6 is set,
it draws the distance (bytes 30–34) at (254,72) and a unit image: 858 when byte 37 bit 7
is set, else 857. 857 decodes to "km" [verified]; 858 is therefore the mile unit
[inferred]. The New layout puts the callsign in the VFO-B row (`nl-text-11`, x 172,
baseline 41) and the distance and unit (`nl-text-9`, right-aligned to x 318, baseline 48)
or a filled red EMERGENCY badge (258,40)–(318,49) under it, with the same gating. The
C4FM sub-mode (frame byte 2 bits 7–5: DN, VW, AN) is drawn in the 27 × 6 box under the
mode badges, and the `R:` tag on the status line as for SPLIT + memory.

### 7.12 Menu 006 DISPLAY COLOR as the New layout's accent colour (design)

**Maintainer decision:** honour menu 006 on the New layout as an accent colour. Badges and
outlines take the chosen colour.

**Stock [verified TFT 0x0C009568–0x0C00960E].**

- The header routine reads frame byte 3 bits 3–0 and picks one 320×59 gradient image:

  | fb3 b3–0 | 0 | 1 | 2 | 3 | 4 | 5 | 6 | other |
  |---|---|---|---|---|---|---|---|---|
  | image | 12 | 13 | 14 | 15 | 16 | 17 | 11 | 12 |
  | gradient, mid → bottom row | #000048 → #0000F8 | #282828 → #888888 | #003800 → #00C800 | #280C08 → #883018 | #300030 → #F800F8 | #300000 → #F80000 | #202458 → #E0E4F8 | as 0 |

- The colours were sampled from the decoded images; nothing is copied into the repository.
- The value order matches the manual list exactly: BLUE (default), GRAY, GREEN, ORANGE,
  PURPLE, RED, SKY BLUE.
- That the menu value maps straight to the nibble is **inferred**: the order and the
  default agree, and MAIN's source is 0xFFB3CD (`status_block.md`).
- The same routine reads frame byte 4 bits 3–0 for the backlight (0x0C018EDA). The New
  header path keeps that call (§7.11).

**Which New-layout elements use the accent** [design]:

| element | use |
|---|---|
| state badge (132,3) (`VFO-A`, `MEM`, `QMB`…; `WX`/`GM` in WIRES-X/GM states) | filled with the accent, text in the accent's text colour |
| tile outlines (four tiles, 1 px) | accent |
| arc meter box outline (1,1)–(129,53) | accent |
| scope frame outline | accent |
| status line top rule (1 px, y 76) | accent |

**What never uses the accent:**

- the TX cues ("PO TX", any TX text);
- HI-SWR;
- tile values (white or grey, §7.5 v3 rule); tile labels use the label tone in the table below, not the outline accent;
- the blue memory channel badge and the light-blue tag (§7.10);
- the level-coloured spectrum (§7.7) and the RF-P zones (§7.9);
- the R/T markers, needles and scale text.

So the accent can never hide a state.

**Our accent values and contrast [design; WCAG 2.x contrast, computed].**

- The stock bottom-row colours are not all usable as accents. Dark blue and orange reach
  only 2.4–2.5:1 against black, so we define our own tones in the same hue family.
- Rule: an outline must reach ≥ 3:1 against the black background (non-text contrast), and
  badge text ≥ 4.5:1 against the accent fill.

| menu 006 | accent | outline vs black | badge text | text vs fill |
|---|---|---|---|---|
| BLUE | #3C64FF | 4.5:1 | white | 4.7:1 |
| GRAY | #A0A0A0 | 8.0:1 | black | 8.0:1 |
| GREEN | #00C800 | 9.3:1 | black | 9.3:1 |
| ORANGE | #FF8C28 | 9.0:1 | black | 9.0:1 |
| PURPLE | #C850FF | 6.0:1 | black | 6.0:1 |
| RED | #FF4040 | 6.1:1 | see below | — |
| SKY BLUE | #78C8FF | 11.5:1 | black | 11.5:1 |

**RED and "red always means TX".**

- With RED selected the accent outlines are red in receive.
- To keep red filled shapes for TX only, the RED accent is **outline-only**: the state badge
  becomes a 1 px red outline with white text on black (21:1), not a red fill.
- The TX cue keeps both its red colour and the word "TX", so it is still distinct.
- The maintainer confirmed the outline-only RED accent (2026-12-02). Red text and filled
  red shapes appear only for the TX and HI-SWR cues.
- **One documented exception** (maintainer, 2026-12-02): the RF-P bar's red zone segments
  (§7.9) may be red in receive. That covers 90–100 W on HF/50 MHz, and above 25 W in AM.
  They concern transmit power, so the red keeps its meaning.

**Tile labels take the accent (maintainer, 2026-12-02)** [design].

- Labels are drawn in the accent family on the tile fill #2D2D34; values stay white when
  active and grey when off.
- A label needs at least 4.5:1 on the fill.
- BLUE (2.9:1) and PURPLE (3.9:1) fail that at their outline tone, so the label uses a
  lighter tone of the same family.
- With the RED accent, labels fall back to light grey, so red text never appears outside
  the TX and HI-SWR cues.

| menu 006 | label tone | label vs #2D2D34 |
|---|---|---|
| BLUE | #7896FF (lighter than the #3C64FF outline) | 4.95:1 |
| GRAY | #A0A0A0 | 5.23:1 |
| GREEN | #00C800 | 6.03:1 |
| ORANGE | #FF8C28 | 5.88:1 |
| PURPLE | #D278FF (lighter than the #C850FF outline) | 5.12:1 |
| RED | #C8C8C8 (grey fallback) | 8.17:1 |
| SKY BLUE | #78C8FF | 7.49:1 |

- Active value white: 13.7:1.
- Off value grey: the mock-up's #787880 is only 3.1:1 on the fill, so the design uses
  **#96969E** (4.66:1). It is still clearly darker than white (2.9:1 between the two), so
  on and off remain distinct.

**Mode badges must not be filled red** [design].

- The mock-up fills the VFO-A mode badge (134,15)–(168,25) red (210,30,30) with white text,
  and the VFO-B mode badge (134,37)–(168,46) dark red (110,20,20).
- Both are filled red shapes outside TX, which breaks "a filled red shape only means TX".
  Proposal:
  - **VFO-A mode badge**: neutral fill #4A4A55, white text (8.7:1), and a 1 px accent
    outline (outline-only also under RED). The accent then frames the main mode without
    colouring it.
  - **VFO-B mode badge**: darker neutral fill #3C3C46 with light grey text #DCDCDC (7.95:1)
    and no outline, so it reads as secondary, like the grey VFO-B digits.
- The mode is still readable at a glance from the text. No mode is colour-coded, so nothing
  is lost.

**Host test** (with the WS1 #82 tooling) [design].

- For each of the seven values, compute the contrast of every accent pair in the tables
  and assert the thresholds:
  - outline vs black ≥ 3:1;
  - badge text vs fill ≥ 4.5:1;
  - tile label vs #2D2D34 ≥ 4.5:1;
  - tile values (white, #96969E) vs #2D2D34 ≥ 4.5:1;
  - mode-badge text vs fill ≥ 4.5:1.
- Assert that no filled red shape and no red text is produced outside the TX and HI-SWR
  cues, for every accent. The only whitelisted exception is the RF-P zone segments of
  §7.9, and only for the red-zone segment indices. Any other red pixel fails.
- Assert that no element in the "never" list takes its colour from the accent table.
- Assert that nibble values 7–15 fall back to BLUE, as stock does.

**Bench.** Step through all seven colours in menu 006 on the New layout and photograph each
one. Check the outlines are visible and the badge text is readable in daylight at the
lowest backlight setting (menu 008 = 0).

**PR 3d: EMERGENCY.** The C4FM EMERGENCY cue is a filled red badge with white text, a
second whitelisted red role beside HI-SWR (`RED_ROLES`, never from the accent). Stock draws
it as red text. This is a design choice that needs the maintainer's confirmation against
the "no red outside TX and HI-SWR" rule above.

### 7.13 New layout: scope tap toggles SPLIT / SPECTRUM ONLY (design, accepted)

Maintainer requirement (2026-12-02). In the New layout a tap on the scope area toggles the
waterfall:

- **SPLIT** (default): spectrum 40 rows (y 90–129), divider y 130, waterfall 71 rows
  (y 131–201).
- **SPECTRUM ONLY:** the level-coloured fill (§7.7) takes the whole scope interior,
  113 rows (y 90–202).

**Control.**

- The tap is the S1 catch (§5, touch code 0xF0, the same area). The sub-state is a **state of
  the New-layout record** (state count 2) in the S1 state byte 0x0C001B80, so it needs no
  new RAM. The `tft-waterfall` settings block 0x0C001800 and the trace state are untouched.
- **In transmit the tap is a no-op.** Frame 0x21 is suppressed in TX (§4), so the scope is
  frozen, and a toggle would blank the waterfall until receive. The meter swap (§7.8) is
  drawn only in the arc and bar areas, outside the scope box, so it is the same in both
  sub-states.
- **History is cleared on every toggle.** SPECTRUM ONLY overwrites the waterfall rows, so
  the engine clears both buffers on a toggle and the waterfall restarts on re-show (PR 3b:
  deferred to the next sweep, below).
- **The stock SPECTRUM / WATER FALL bit (frame 0x21 byte 0 bit 6) is ignored** in the New
  layout: the engine blits by sub-state. Parity table §7.11: an approved deviation candidate
  for the coordinator to confirm.
- **Menu 158 (power-on).** When 159 = NEW, 158 = 5 starts in SPECTRUM ONLY; every other
  value starts in SPLIT (values 2–4 are Classic-only states). There are no New-specific
  values, so one 158 encoding (1–5, value 5 also being Classic's SPECTRUM ONLY state 5)
  covers both looks. The single WS7 proposal for that encoding is owned by the S2b piece (c)
  work; WS8 raises no separate WS7 issue.
- **Built (PR 3b, engine step 1) [verified by emulation, `tests/golden/test_new_layout_engine.py`
  and `test_scope_start_state.py`].**
  - *Index.* The engine has seven state indices: Classic 0-4, New SPLIT 5 and New
    SPECTRUM ONLY 6. Its map is 32 bytes: Classic RX, Classic TX, NEW RX, NEW TX. Under NEW,
    state byte 4 maps to 6 and every other byte to 5, receiving and transmitting alike. The
    NEW test is bit 3 of 0x0C31CFC9, the source of the frame-0x21 record [verified, §7.5 /
    `layout_state2.md` §22: 0x0C019D02(0x21) always copies those 19 bytes to 0x0C31D920
    and returns that copy]. It is the same bit as #222's byte 0x52 bit 3.
  - *Tap.* S1's filter now branches to a tap step in the pad (0x0C001B90). That step jumps
    to the word at 0x0C001BBC when it is not 0; S2 sets that word to its tap rule
    0x0C0B20A0. Classic keeps S1's cycle, and a state byte of 5 or more now goes back to 0.
    Under NEW a tap toggles the byte between 0 and 4, and does nothing while transmitting.
    S1 alone never sees the New rule.
  - *Path.* Under NEW the path routine takes SPECTRUM for byte 4 and WATER FALL for any
    other, ignoring the mode bit.
  - *Menu 158.* The start-state routine applies a 158 change in both styles. So under NEW,
    158 = 1-4 powers on in SPLIT and 158 = 5 in SPECTRUM ONLY. A tap's state holds until 158
    next changes, and a 159 change re-applies 158 in both directions. This closes the gap
    #222 left, where NEW never wrote the state byte.
  - *Tables (step 2) [verified by emulation, `tests/golden/test_new_scope.py`].* Indices
    5 and 6 are records like Classic's (`NEW_STATES`), with their own painter blocks,
    scroll rows, extra records (SPLIT through 0x0C37D2A4, SPECTRUM ONLY through
    0x0C37D2A8) and tap area (the frame, y 89-203). They are derived from
    `new_layout.engine_data`. The stock scope routine draws each sub-state's segments
    where `buffer_map` puts them, through the forced path, whatever bit 6 says. The meter
    and box calls keep state 1's entries.
  - *Frequency marker lines.* The marker routine 0x0C01518A draws a 1 px line at the RX
    frequency (image 152, green) and at the TX frequency (image 167, red) whenever each
    lies on the span, in both scope modes, at stock's SPECTRUM rows (y 138, 59 rows)
    [verified by emulation]. Under NEW the two calls (returns 0x0C01560E / 0x0C015654)
    go through a cell map (kind 2) to lines derived at the sub-state's spectrum height,
    as Classic states 3-5 do: SPLIT 40 rows and SPECTRUM ONLY 113 rows, both at y 90, with
    the stock line's period-6 dash pattern continued and its lit end row. The four derived
    images are at 0x0C0C9D00-0x0C0CA49F (`layout_state2.md` §20). Emulated against the
    model (`new_layout.marker_x`, `marker_pixels`) in both sub-states and modes, receiving
    and transmitting; Classic's lines are unchanged (the `markers` grid of
    `test_scope_classic_unchanged.py`). The TX line stays red as stock's: the host model's §7.12
    red-pixel rule gains the role `tx-marker` for it (parity, §7.11).
  - *Frame (kind 6, a call).* The hook's new kind 6 jumps to a routine of ours in place of
    the frame blit (0x0C015924 / 0x0C0159AE), with PR = the stock caller's return. The
    routine 0x0C0C9A00 (SPLIT) / 0x0C0C9A04 (SPECTRUM ONLY) copies the whole 684-byte
    drawing context to its own save area 0x0C0D5A00 and reads each word back (if one
    does not stick it hands over to the stock blit, below), clips to the frame (2,89)-(317,203), fills it black,
    draws the accent outline (menu 006, 0x0C31CF7A bits 3-0, 7-15 as BLUE) and, for
    SPLIT, the divider row y 130 in 0x50505A through the stock fill, then copies the
    context back. Pixel for pixel it is the model's frame, for both sub-states and every
    accent value, through the real stock clip, colour and fill on a context the stock
    start-up built. Deviation from the director's (b) wording: there is no blank frame
    image; the routine fills the interior itself, which needs no art.
  - *Row-colour tables.* The painter calls a sweep routine (0x0C0C9B80) at column 0 of a
    fill-1 block, which only the New blocks have. It rebuilds that block's table in C
    rows 56-58 on every sweep, in the painter's own call, so the column it paints next
    already uses it and nothing can race it. The palette is the one the waterfall itself
    uses (the stock literal 0x0C015FD8 + 4 (v − 1), else 0x0C015FF4, by menu 118). If that
    pointer lies in `tft-waterfall`'s palettes (0x0C001400-0x0C0017FF), the table is
    `row_colours` with its (ref, k) at 0x0C001800; otherwise it is the stock 29-step
    mapping (`row_colours_stock`), floor not round [verified by emulating the stock
    painter for every v and every menu 118 value]. Checked against the model for every
    (ref, k) menus 155 and 156 allow, ref = k = 0 included, and every menu 118 value, with
    and without `tft-waterfall`.
  - *History clear, deferred.* A New toggle sets the flag 0x0C001B86 (`layout_state2.md`
    §13); the next sweep clears A+B rows 0-57 and C rows 0-55 and resets it, so the clear
    runs once per toggle, in the painter's call. Classic never sets it, and a Classic
    painter never runs the sweep, so Classic's buffers are untouched.
  - *Frame fallback.* If a save word does not read back, the routine draws nothing and
    jumps to the stock blit 0x0C025A00 with the caller's r4-r7 and stack arguments (it
    reads back into r9, a saved register), so the stock frame is drawn as before
    [verified by emulation]. That the freed block is writable at run time stays
    **inferred** (`layout_state2.md` §21); the routine does not rely on it.
  - *Cost in the IRQ1 path [verified by emulation, instruction counts;
    `test_the_sweep_costs_what_the_notes_say`].* The painters run in the IRQ1 interrupt
    (`display_options.md` §2.1), and so does the sweep routine, inside the painter's call.

    | work | when | instructions | stores |
    |---|---|---|---|
    | stock line painter at column 0 (its 28-row scroll), for comparison | once per sweep, stock | 33 536 | 4 711 |
    | table rebuild, SPLIT (40 rows) | once per sweep, New | 2 256 | 48 |
    | table rebuild, SPECTRUM ONLY (113 rows) | once per sweep, New | 4 445 | 121 |
    | history clear (68 172 bytes) plus the rebuild | once per toggle, New | about 55 600 | 17 165 |

    So the per-sweep rebuild is 7-13 % of the stock scroll that already runs in that path,
    and the clear is about 1.7 times it, once per toggle. The TFT's CPU clock is
    **unverified** (the loader sets it; SH7264 maximum 144 MHz, `display_options.md`
    §5), so no time is given; the counts are instructions in our emulator, not cycles.
    The bench (`docs/bench/scope-layout.md` 5.11 step 8) checks rapid toggles.

**Buffers: only RAM that stock writes [mixed; tagged per line].** Rows are 598 bytes
(299 pixels). This replaces §7.4's run-time buffer plan for the New layout, which placed the
buffers in the freed frame block (only inferred writable).

- **Verified writable** (`layout_state2.md` §12.2–§12.3): A+B, 58 rows (0x0C3146B8–
  0x0C31CE34), and C, 59 rows (0x0C374888–0x0C37D25A): 117 rows. Neither can grow.
  [verified]
- **A row 0 is never free.** The stock line painter 0x0C015E98, which `tft-waterfall`
  patches and the engine does not gate, writes it on every sweep point in every mode, and
  the waterfall's base is fixed at A by its literals (`layout_state2.md` §9, §12.1).
  [verified]

| sub-state | segment | buffer rows | screen y | rows |
|---|---|---|---|---|
| SPLIT | spectrum | C 0–39 | 90–129 | 40 |
| SPLIT | waterfall head (row 0 = the stock line) | A+B 0–57 | 131–188 | 58 |
| SPLIT | waterfall tail | C 40–52 | 189–201 | 13 |
| SPLIT | spare (colour tables) | C 53–58 | — | 6 |
| SPECTRUM ONLY | fill, top | A+B 1–57 | 90–146 | 57 |
| SPECTRUM ONLY | fill, bottom | C 0–55 | 147–202 | 56 |
| SPECTRUM ONLY | spare (colour tables) | C 56–58 | — | 3 |

The host model computes this map (`buffer_map` in `tools/display/new_layout.py`). Its test
checks that every segment lies in A+B or C, that none overlap, that SPECTRUM ONLY leaves
A row 0 alone, and that the colour tables fit in the spare rows.

**The run-time part (PR 2) uses the engine's split-buffer mechanism; it does not build its
own.** The mechanism (split painter, scroll across the join, extra blit, descriptors written
at blit time) is one engine feature for Classic states 4 and 5 and the New layout, built in
S2b piece (c2) / S3. Its interface is `layout_state2.md` §15–§15.2 on branch
`ws8-scope-layout-s2c`. The New layout supplies data for it:

| New sub-state (path byte) | painter block (§15.2, fill 1) | scroll record (W, k, Q) | blits |
|---|---|---|---|
| SPLIT, spectrum (1, force WATER FALL) | N 40, k 0, buffer C row 0, table C row 56 + 226 | — | spectrum call (kind 1): C rows 0–39 at y 90 |
| SPLIT, waterfall | the stock line painter | 71, 58, C + 40·598 | waterfall call (kind 3): A+B 0–57 at y 131, extra C 40–52 at y 189 through 0x0C37D2A4 |
| SPECTRUM ONLY (2, force SPECTRUM) | N 113, k 57, buffer A + 598, second C, table C row 56 | 0, 0, 0 (no scroll, below) | spectrum call (kind 3): A+B 1–57 at y 90, extra C 0–55 at y 147 through 0x0C37D2A8 (corrected, below) |
| either | the other painters off (mode 3) | | |

The host model derives this table from the buffer map (`engine_data`), and
`tests/test_new_layout_model.py` checks it against S3a's rules (`layout_state2.md` §18).
A scratch run of S3a's own `params_block`, `scroll_record`, `extra_record` and
`paint_column` accepts the data, and every painted row, at all 256 levels, lands at the
screen row the model draws. That run becomes a committed test once S3a merges. Each call
needs only one extra blit, so the one idle cell is enough. Both row tables sit in C
rows 56–58, which neither sub-state uses, so a toggle never rebuilds them. They depend on
the waterfall colour settings (ref, k), so the run-time code rebuilds them (PR 3b: on
every sweep).

**SPECTRUM ONLY's scroll record is W = 0.** The stock line painter still writes A row 0
and scrolls in every mode, so SPECTRUM ONLY needs a record that moves nothing. S3a tests
the count before its loop, so W = 0 and W = 1 are explicit no-ops (its host model
`scroll_moves` and tests; lands with the S3a PR).

**Two additions to that interface for the New layout** (accepted by the WS8 director; the
engine owner builds both in c2):

1. **The row colour table is a painter mode, not a sprite.** §15.2's pixel is
   `sprite[row_map[r]][colmap[level]]`. The New fill's pixel is `table[h]` (h = N − 1 − r) when h ≤ level,
   else 0. That depends on r and the level together, which a column map cannot express
   without an N×N sprite, and there is no verified RAM for one (§7.7). Proposal: the
   reserved byte `row_step` (+49) becomes `fill`. 0 = sprite (as now). 1 = row table: the
   default-sprite word points at N RGB565 words in a spare buffer row (index h = N − 1 − r,
   0 = the floor), and the level uses N = rows (113 steps), not `source_rows`. Built in
   S3a (§18).
2. **The New layout picks the blit path by its sub-state, not by bit 6.** §15.1 writes the
   descriptors at blit time because the menu can change the mode under Classic. The New
   records need the hook to take the WATER FALL path for SPLIT and the SPECTRUM path for
   SPECTRUM ONLY, whatever bit 6 says. Its painter blocks use modes 0 and 3 only. This
   becomes a per-state path field: auto, force WATER FALL or force SPECTRUM. Classic
   state 5 needs force SPECTRUM as well.

The §15 table's two New rows are corrected in PR 2. SPLIT uses A+B rows 0–57, because the
waterfall's newest line is row 0. SPECTRUM ONLY uses C rows 0–55, and rows 56–58 hold the
colour tables.

- **How PR 2 proves it.** The maintainer has approved emulating official, hash-pinned Yaesu
  firmware in our own emulator (`tests/sh2a_emu.py`). Third-party firmware is never
  emulated and vendor tools are never run.
  - **Primary: differential emulation against stock.** The stock bytes come from the local
    image, found by hash, and the test skips when it is absent. This includes the extra blit
    through the descriptor/cell 0x0C37D2A4.
  - Also: static checks of the stock bytes and immediates it relies on.
  - Also: build diffs confined to the declared regions.

  **Result (PR 3b) [verified, `tests/golden/test_new_layout_kind3.py`].** The test runs the
  stock scope routine 0x0C01584C with S1, S2 and the waterfall applied, and gives one state a
  kind-3 entry carrying the New layout's data. SPLIT (WATER FALL path) blits the tail through
  0x0C37D2A4, then makes the main call unchanged, and every other blit is unchanged.
  SPECTRUM ONLY may **not** use 0x0C37D2A4: on the SPECTRUM path it is the main call's own
  cell, so the main blit would draw the extra part again (the test pins this failure). Its
  extra part borrows the waterfall cell 0x0C37D2A8, which that path leaves idle, and passes.
  The earlier table row naming 0x0C37D2A4 for SPECTRUM ONLY was wrong and is corrected above
  (`new_layout.EXTRA_CELLS`).
- **Rejected:** painting the fill per column with no stored rows. It would need writes to
  the compose surface or the display RAM, which are not verified.

**Classic SPECTRUM ONLY (state 5) and the stock path.** Stock SPECTRUM mode is the painter
0x0C015A12 at N = 59 into C, frame 159, cell 0x0C37D2A4 [verified, `layout_state2.md` §8,
§12.1]. The New layout reuses C, that cell and the blit routine, but not the 59-row height
or the stock sprites: stock alone gives at most 59 rows, which would shrink the approved
design. The extra rows come from A+B rows 1–57.

**Host model.** `Screen.scope` (`split` / `spectrum`), `power_on_scope`, `after_scope_tap`
and `buffer_map`; the preview set adds `rx-spectrum`.

**Bench (with the New-layout procedure).** Tap the scope in receive: it toggles and the
waterfall restarts empty. Tap it in transmit: nothing changes, and the meter swap works in
both sub-states. Power on with 158 = 5 and 159 = NEW: SPECTRUM ONLY. Change the scope mode
from MAIN: the New layout does not change.

**PR 3d [verified by emulation].** The scope frame routine's interior fill now sets the
interior colour (SET_FILL 0) as well as the pen; before, it was black only because ctx + 60
still held its boot value when the routine ran (`layout_state2.md` §21.1). The composed
main-screen test (§7.11) runs the frame routine inside the real 0x0C008A04 pass; it
compares y 0–86 only, so the frame itself stays covered by
`tests/golden/test_new_scope.py`.

### 7.14 The New MENU page (stage 1, built)

The maintainer found the MENU page in NEW showing the Classic meters under the New top,
with the DNR text behind the meter, and asked for the New top to stay and the menu list to
take the scope's place, ideally six rows (2026-12-05). Stage 1 is this TFT-only page with
the three lines MAIN sends; six rows need MAIN to send six (stage 2, below).

**What stock does.**
- The MENU frame routine 0x0C008B58 draws the header 0x0C009562, the top bar 0x0C009B50,
  the sub display 0x0C00A082, the meter strip 0x0C00A4F6 (which calls the meter routine
  through 0x0C00A704) and, if 0x0C019D02(0x40) is non-null, the page routine 0x0C00B300
  with r4 = the frame-0x40 record. It loads the page routine from the literal 0x0C008C10,
  read by one `mov.l` at 0x0C008BC6 and no other instruction [verified, disassembly and
  the golden literal test].
- The page routine 0x0C00B300 selects touch table 13 (0x0C01D31E). Table 13 has two entries,
  the soft keys (3, 209, 98, 28) and (110, 209, 206, 28), so the lines are not tappable
  [verified, table dump]. It draws the title image 230 at y 133, the lines on 19-row
  images 268–270 at y 143 + 21 i, and the soft-key images 271–276 from y 206 [verified].
- The record: byte 0 bits 0–2 are the selected line and bit 3 is "value being changed";
  byte 1 bit i makes line i's value 0x6464FF, else white; then three 56-byte lines. The page
  draws the number (3 characters at +0, x 7), the name (18 at +16, x 44) and the value (11
  at +40, x 215), each without trailing spaces [verified, 0x0C00B804–0x0C00BA5E].
- MAIN builds the record at 0x2E292 (frame `@`, 252 bytes): the cursor 0xFFB317, then the
  is-default bits from 0x1817E, then three lines from item 0xFFB316 − cursor, wrapping at
  153. The cursor is clamped to 0–2 at 0x1698A (`cmp.b #2`) [verified, MAIN disassembly].

**The New page.**
- Rule P0 is widened to frame 0x40 in every New hook (`s_new`, `frame_gate`): on the MENU
  page with 159 = NEW the top (y 0–86) is the New main screen's, meter included.
- The hook at 0x0C0D0800 (`menu_asm`) replaces the literal. It always calls the stock page
  routine first, so the touch table and the soft keys stay stock. Then, on frame 0x40
  with 159 = NEW, the status hook's menu entry (`e_menu`, after the helper table) saves the
  context and calls the drawing routine: y 87–205 black, the accent frame (the scope
  frame's box) and three rows 37 px apart from y 91. The selected row is a tile-coloured box
  with the accent outline. The number is grey and the name white in `nl-text-11`; the value
  is right-aligned at x 309 in `nl-tag`, or in `nl-text-11` when the large value would come
  within 8 px of the name. The value is yellow while it is being changed, light blue at its
  default (stock's 0x6464FF cue) and otherwise white.
- Like the status hook, the page draws over what the stock routine has just drawn in the
  same pass. Whether that shows as flicker is a bench item.
- With Classic, or on any other page, only the stock routine runs.

**Stage 2 (not built): six rows.** MAIN must send six lines: the loop counts at 0x2E2EC and
0x2E2F4 (3 → 6), the cursor clamp at 0x1698A (2 → 5), the frame length 0xFC → 0x1A4 at
0x2C78A, 0x2C796 and 0x2C7A0, and a flag bit in record byte 0 so the TFT knows six lines
came. 0x1A4 bytes is longer than any frame stock sends (the largest is 0x16C), so the MAIN
compare buffer after 0xFF28FB and the TFT receive path must be checked first [unverified].

### 7.15 The clock frame 0x75 and the Classic header flash

Bench report (maintainer, 2026-12-05): with the New layout, roughly once a minute the top
bar flashes Classic for under half a second.

- **Cause** [verified, static; reproduced in `tests/golden/test_new_layout_screen.py`].
  - MAIN sends frame 0x75 (the clock). The receive path (0x0C01ACF2) stores its id in the
    screen frame id 0x0C37D30C. The dispatcher (0x0C0077EA) branches to 0x0C007DB4.
  - That branch calls 0x0C009294, then restores the screen id to the frame dispatched
    before (0x0C37D2B4, through 0x0C01A568 at 0x0C007DC4).
  - 0x0C009294 sets the clock (0x0C018E5E). When the display state 0x0C374874 is 2
    (0x0C00873C returns 0, as before every page draw), it then looks up the frame-0x20
    record (0x0C00935A, through the literal 0x0C00946C) and calls the stock header
    0x0C009562 directly (`bsr` at 0x0C009370).
  - No New hook is on that path, so the Classic header (gradient, labels, clock) is
    painted over the New top. It stays until the next frame 0x20 redraws the New top.
- **Fix** [built]. The literal 0x0C00946C now calls the MENU section's entry +8
  (`c_record`) in place of the record lookup 0x0C019D02. Its ten readers (0x0C0091FC to
  0x0C00944C) are all `mov.l` + `jsr/n`, with no `mova` and no `mov.w`.
  - For every call, `c_record` tail-jumps to the stock lookup with r4 and pr unchanged.
  - The one exception is the call that returns to 0x0C00935E with r4 = 0x20, made while
    the previous screen was New-drawn (0x20, 0x21 or 0x40) and menu 159 = NEW. That call
    gets no record, so 0x0C009294 skips the header redraw.
  - The clock is still set. The New status-line clock shows it at the next frame 0x20.
  - Classic, and the pages that stay Classic (the F menu and the others under rule P0),
    get the stock redraw pixel for pixel.
- **Bench** [unverified]. With NEW, watch the top bar for two minutes: no flash. Check
  that the status-line clock still advances each minute.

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
