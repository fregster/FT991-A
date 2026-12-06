# Scope layouts (`patches/scope-layout/`, WS8)

Tap-to-cycle scope layouts, approved by the maintainer on 2026-12-02. TFT (display) only.
It ships in stages, one pull request each:

- **S1 (this set):** a tap on the scope is caught inside the TFT and cycles a state byte.
  Nothing is drawn differently, and nothing new is sent to MAIN.
- **S2:** a run-time layout engine with state 1 (stock) and state 2 (compact).
- **S3:** states 3 and 4 (full screen), and the meter coming back during transmit.

| file | what |
|---|---|
| `scope-layout.toml` | S1: hit area over the scope, the hit-path filter, and the state byte |
| `scope-layout-s2.toml` | S2, built up in pieces. (a) repacks the WATER FALL frames 825-832 and derives the 27 state-2 images into the freed space. (b1) adds the engine's blit hook, and (b2a) our own painter for both scope painters, and (b2b) the waterfall scroll hook; (c1) a scope-mode gate in the painter and seven 20-row WATER FALL fill sprites; state 1 only, which draws exactly as stock. Since c2, 5-lite, S3a and S3b, the engine draws states 2 to 5 (see below). |
| `bench-trace.toml` | **bench only, never released**: the same set with the counter moved onto `tft-waterfall`'s trace-mode byte (0x0C001802), so each scope tap visibly steps the trace (averaged, peak-hold, raw, raw). Build it *instead of* `scope-layout.toml`, with `../tft-waterfall/tft-waterfall.toml`. It sets the settings lock (byte 3 of 0x0C001800), so the frame-0x21 settings refresh skips its copy and the taps stay. Not with `bench-window.toml` or `bench-averaged.toml`: all three write the settings block, so `ft991a build` refuses them together. |

The design, the geometry of all four states, the touch path and the evidence are in
[`analysis/tft/scope_layouts.md`](../../analysis/tft/scope_layouts.md).

## Credit

The compact layout (state 2, S2) follows **M0OAI**'s bench-tested "Patch C" in
[FT991A-Waterfall-Envy](https://github.com/M0OAI/FT991A-Waterfall-Envy), MIT licence.

- We used their documentation to find the layout and checked every fact against our own
  disassembly.
- Our code is written from scratch (hard rule 5). None of their code, patch files or
  derived images are in this repository.

## What S1 changes

- **Hit-area table 0** (main screen, 0x0C258E50) gets a fifth entry: code 0xF0 over the
  stock scope frame (x 2…317, y 137…197). Its count at 0x0C258E54 goes from 4 to 5. The
  four soft keys are unchanged, and no other table changes.
- **Hit path of the hit test 0x0C01D9F0** (16 bytes at 0x0C01DB34): it calls a 64-byte
  filter at 0x0C001C00, then returns through the stock epilogue.
  - For any other code, the filter gives exactly the stock hit result.
  - For 0xF0 it gives the stock **miss** result. Both press paths then do what they do on
    stock for a scope tap: nothing is queued for MAIN.
  - On touch-down only, it also advances the state byte at 0x0C001B80 to the next state in
    the table at 0x0C001B81 (today 0 → 4 → 0, i.e. state 1 ↔ state 5; see 5-lite below).
    Holding or sliding a finger does not advance it again.
- **State byte 0x0C001B80:** 0 at power-on (state 1, stock). S1 alone never reads it.
- **Pad allocation:** 0x0C001B80–0x0C001FFF belongs to this set. S1 uses 0x0C001B80, the
  table 0x0C001B81–0x0C001B85 and 0x0C001C00–0x0C001C3F.

Combined with `tft-waterfall`, no bytes overlap and the order does not matter.

## What S2 piece (a) adds

`scope-layout-s2.toml` changes only image data, so on its own the radio draws exactly as
stock (no code reads the new images until the S2 engine lands).

- **`[[repack]]`** of the WATER FALL frame images 825-832 (0x0C098A20, 0x4B560 bytes),
  re-encoded as row-RLE with the same pixels; this frees about 0x45000 bytes.
- **27 `[[image]]` records**, row maps of stock images, re-derived at build time (no image
  bytes are committed), from `analysis/tft/layout_state2.md` §4-§5:
  - six meter backgrounds and six meter bars at 30 rows (the label column and the scale
    area drop different rows, as Patch C does);
  - the two 13-row meter overlays (144, 131);
  - box 124 at 118 rows and box 145 at 36 rows;
  - the centre marker lines 152 and 167 at 71 rows;
  - the nine scope frames (825-832 and 159) at 73 rows.
- The row maps lose a few detail rows (rows 11, 26 and 28 of the six meter backgrounds'
  scale area). This is a known cosmetic loss, revisited only if the bench finds it
  unreadable.
- The frames are derived whole, not composed at run time; the pixels are the same and T7
  checks them.

`tests/test_layouts_model.py` checks that every row map follows from the state-2 record.

## What S2 piece (b1) adds

The layout engine's first part, with **state 1 only**: the image still draws exactly as stock.

- **A blit hook at 0x0C001C40.** We wrote this code ourselves; it is 80 bytes, plus a 256-byte
  table.
  - The frame, buffer, label, marker, meter, box and overlay sites are arguments of one stock
    blit (0x0C025A00). There are 32 such sites, in 21 calls.
  - The seven literal-pool words that hold the blit's address in those routines now point at
    the hook.
  - The hook finds the call by its return address and writes the state's y, w and h. For
    state 1 these are the stock values. It then jumps to the blit.
  - Any other call through those words reaches the blit unchanged.
- The table is generated by `tools/display/layouts.py` (`hook_table`). Every state byte value
  selects state 1 until piece (c) adds state 2.
- `tests/test_layouts_model.py` proves on the stock image that state 1 is identical to stock:
  - each site's value lands in the blit argument the table writes;
  - the table's state-1 values are the stock immediates;
  - every load from the seven words is a call to the blit.

  The evidence is in `analysis/tft/layout_state2.md` §7.
- The painters' row counts and the bar-zone clear are not blit arguments. They come in a
  later piece.

## What S2 piece (b2a) adds

- **One painter of our own at 0x0C001D90** replaces both stock scope painters.
  - The SPECTRUM painter 0x0C015A12 and the WATER FALL painter 0x0C015C54 differ only in
    constants. Our painter takes those constants from a 48-byte parameter block per
    painter and state: rows, buffer, column and level variables, and sprites.
  - Each stock entry now jumps to our painter with its blocks, so every caller reaches it
    unchanged, including tft-waterfall's ISR hook. None of tft-waterfall's bytes are
    touched.
- Only state 1 exists, so the image still draws exactly as stock.
- `tests/golden/test_scope_painters.py` proves this by **differential emulation**:
  - our SH-2A interpreter (`tests/sh2a_emu.py`) runs the stock painters and ours on every
    level, on column and index edge cases, and on every sprite selection;
  - the two runs must write the same bytes and leave the same callee-saved state.

  This is the `docs/PROGRAM.md` phase 3d gate. The evidence is in
  `analysis/tft/layout_state2.md` §8, which also states the painter interface for WS10.

## What S2 piece (b2b) adds

- **A scroll hook at 0x0C001EF0** (our own code, 144 bytes, plus a table of waterfall rows per
  state).
  - The waterfall line painter 0x0C015E98 scrolls the waterfall by calling the copy routine
    0x0C01DEFC once per row, through the literal at 0x0C016004. That word now points at the
    hook.
  - For the stock height (state 1) the hook passes every call straight through. For another
    height (piece c) it does the whole scroll on the first call and skips the rest.
  - tft-waterfall patches the line painter's body, so the engine leaves the body alone and
    none of tft-waterfall's bytes are touched.
- `tests/golden/test_scope_scroll.py` proves it by differential emulation in two pairings:
  stock against S2 alone, and tft-waterfall against S1 + S2 + tft-waterfall. It also checks
  the state-2 path with a test-only table entry. The evidence is in
  `analysis/tft/layout_state2.md` §9.
- `analysis/tft/layout_state2.md` §10 is the brief for piece (c).

## What S2 piece (c1) adds

State 2 is still not selectable: every state count stays 1, so the image draws exactly as
stock. The buffer fit for state 2 and the space for its tables are open
(`analysis/tft/layout_state2.md` §12).

- **A scope-mode gate in our painter.** The high byte of a parameter block's row count is a
  mode: 0 paints always (state 1), 1 only in WATER FALL mode, 2 only in SPECTRUM mode
  (bit 6 of byte 0 of the frame-0x21 record, the bit the stock scope blit tests). The
  renderer calls every painter on every sweep point in both modes, so state 2 can share
  the stock buffers between the modes only if the painters stop where they are not shown.
- **The parameter blocks moved** to the end of the pad (0x0C001F84 and 0x0C001FB4) so the
  painter can grow to 288 bytes. The blocks' bytes are unchanged.
- **Seven `[[image]]` WATER FALL fill sprites at 20 x 29**, raw: nearest-neighbour row maps
  of images 833 and 841-846 (the painter's default and six sprites). Nothing uses them yet.
- `tests/golden/test_scope_painters.py` re-proves state 1 against stock with the state byte
  at 0, 1 and 255, checks the gate, and paints a 20-row column from a derived sprite
  against the host model (`sprite_rows`, `column_map`).

## What 5-lite adds (Classic state 5, SPECTRUM ONLY, interim)

A tap on the scope now switches between state 1 (stock) and **state 5, SPECTRUM ONLY**.
State 5 is the stock SPECTRUM display, whatever menu 115 says: stock code drawing the stock
59-row buffer, with the meter kept. The full-screen version comes with S3. Details are in
`analysis/tft/layout_state2.md` §16.

- **S1:** the tap cycle becomes a table.
  - The filter's `and #3,r0` becomes `mov.b @(r0,r1),r0`, which reads the next state from
    0x0C001B81 + state byte.
  - The table is 04 00 00 00 00, so taps go 1 ↔ 5. c2 and S3 widen it as data.
- **S2:** every state has a scope path byte (0x0C001B88 + state byte): 0 = auto (stock,
  record byte 0 bit 6), 1 = force WATER FALL, 2 = force SPECTRUM.
  - The stock mode test at 0x0C015850 (14 bytes) calls a 22-byte path routine at
    0x0C001BC0.
  - States 1-4 are auto; state 5 forces SPECTRUM.
- **Pad:** 32 bytes, plus the 14 bytes replaced in place. 187 bytes of the pad are left.
- **Proof:** `tests/golden/test_scope_path.py`.
  - Static: the replaced bytes are the stock mode test, and the pool word holds the blit
    hook.
  - Differential emulation against stock: every auto state takes stock's path for every
    record byte 0, with the same registers; state 5 always takes SPECTRUM; a forced
    WATER FALL state takes WATER FALL.
  - Our filter, emulated: 1 ↔ 5 on touch-down only, other codes pass through.
- **S1's and S2's pins change** (below). The previous pins were:
  - `scope-layout.toml`: `a2f825c608d7fb26c0755bddfaa7077e4ec59dd7451c5b092ef9997f64baa7db`;
  - with `tft-waterfall`: `3c1cae694188379b5799e3f37056d3f72cfa7818cb3195897dfa547bdbfec440`;
  - `scope-layout-s2.toml`: `f0c3e076052d6b53c56f54858486605806cba227b293b271ecd81ff5319f2faa`;
  - S1 + S2: `618c304c525e6a5f8c5160b1fa1be36957e15958ceb1e16b2b446b814beffc2b`;
  - S1 + S2 + `tft-waterfall`: `9bb698c6764dd817a75f3a182040be89ab8b3b2a0cf5daac5aa22b7850047c3a`.
- `bench-trace.toml` is unchanged. It keeps `and #3`, because its counter is the trace mode.
- Menu 158 value 5 is WS7's (#159). Until it lands, state 5 is reachable only by tap.

## What c2 adds (state 2, Compact, is live)

A tap on the scope now cycles **state 1 (stock) → state 2 (Compact) → state 5 (SPECTRUM
ONLY) → state 1**. State 2 is M0OAI's Patch C layout drawn by our engine: a 30-row meter,
a 73-row frame, in WATER FALL mode a 20-row spectrum over a 50-row waterfall, and in
SPECTRUM mode the stock 59-row spectrum at the frame bottom (y 142). Details are in
`analysis/tft/layout_state2.md` §17.

- **S1:** the tap-cycle table becomes 01 04 00 00 00.
- **S2, engine:** every generator counts two states. State byte 4 (state 5) is state 1 to
  the engine; only its path byte differs.
  - The blit hook (rewritten in place, 144 bytes) also writes the buffer calls' RAM
    descriptors (h and buffer; the size word stays stock) and swaps r5 for the derived art
    (frames, meter, box, overlays) through a cell map. Rule P0: on any screen but frame IDs
    0x20 and 0x21 it uses state 1.
  - The painter blocks grow to 60 bytes (split and fill fields, both 0 here). State 2's
    SPECTRUM block paints only in SPECTRUM mode; its WATER FALL block paints 20 rows into C
    only in WATER FALL mode, from the derived sprites through the column map.
  - The scroll hook moves 49 rows in state 2.
  - The bar-zone clear (the rectangle routine 0x0C03740C, its literal at 0x0C015348) goes
    through a small hook that writes the compact meter's rows (103-107) in state 2.
  - Buffers stay in RAM the stock code writes: the waterfall in A rows 0-49, both spectra in
    C (§15).
- **Freed tail:** the hook table, the cell map, the painter blocks, the column map, the
  scroll rows, the bar-zone rows and the bar-zone hook are `[[section]]` records at
  0x0C0B2000-0x0C0B2468, after the derived images. The pad tables at 0x0C001C90,
  0x0C001F80 and 0x0C001F84 are gone.
- **Art:** the two 71-row centre lines leave the set; SPECTRUM mode uses the stock lines.
- **Proof:** `tests/golden/test_scope_state2.py` (differential emulation of the scope blit
  routine and the meter routine against stock: state 1, every state byte the engine counts
  as state 1, and state 2 off the scope screens are stock; state 2 is the host model), and
  the painter and scroll tests run state 2's real blocks.
- **Pins change.** The previous pins (5-lite) were:
  - `scope-layout.toml`: `a3a876397fbd941213b9b6530b22ac59359d2fa60d65a6c4419e46470d8218bf`;
  - with `tft-waterfall`: `37d3eff596c70b6470db1c83afa30f942d24e969e1d2b23fd076076215349e14`;
  - `scope-layout-s2.toml`: `66337903f469d745b7ca133a0e821c03bc5280c04a469df55f7b87f43df96d28`;
  - S1 + S2: `efc68cb5458cfc3fa698e2d417e4c5c47b74fe17a866babc5f10ebec3f2253d3`;
  - S1 + S2 + `tft-waterfall`: `f21d2f398ad61d4ecba4612e289baaf0feaccccb769d9ea704a11a291c4f727c`.

## What S3a adds (the split-buffer mechanism)

Nothing visible changes: no state uses the new fields yet (S3b does). The painter, scroll
hook and hook all keep proving states 1 and 2 against stock and the c2 model. Details are in
`analysis/tft/layout_state2.md` §18.

- **The painter moves** from the pad (0x0C001D90, 288 bytes) to the freed tail at
  0x0C0B3000 (416 bytes, a `[[section]]`), so it can grow. The two entry stubs point there.
- **The general column** (§15.2). A block may split its N rows at k (rows from k go to the
  second part), read its sprite through a row map (`source_rows` sprite rows for N rows),
  or fill from a row table (fill 1: height h takes table[h] up to the level, else 0). A
  block with split 0, fill 0 and no row map takes the c2 loop unchanged.
- **Scroll across the join.** Each state's scroll record is W, the split k and the tail
  Q (8 bytes). Logical waterfall row j is A + B row j below k and tail row j - k from k;
  the hook moves rows W - 2 down to 0 one row down, bottom-up, so A + B row k - 1 lands in
  tail row 0 and nothing is lost. The scroll hook grows to 192 bytes (its pad region to
  0xC0, still clear of the ext-TX label). It tests the row count before its loop, so W = 0
  and W = 1 move nothing.
- **The extra blit.** Hook kind 3: a buffer call whose word points at a record (main
  buffer; extra cell, y, h, buffer). The hook points the main descriptor as kind 1 does,
  then draws the extra part first through the idle cell (its descriptor pointed at the
  extra buffer and h) with the call's x, w and flag, restores PR, r0, r4-r7 and the stack,
  and jumps to the main blit. The hook grows to 228 bytes (inside its 0x150 region).
- **Model:** `params_block` takes the split, fill, source rows, second part and row map,
  and checks that they agree; `paint_column` is the host model of one column.
- **Proof:** `test_scope_scroll.py` (a 74-row waterfall split at 58 scrolls every row once
  across the join), `test_scope_state2.py` (a kind-3 entry adds exactly one blit through
  the idle cell and leaves the main call as before), and `test_scope_painters.py`:
  test-only blocks (split or not, more or
  fewer rows than the sprite through a row map and column map, and fill 1) paint what
  `paint_column` says, in both painters; every state-1 and state-2 test still passes.
- **Pins change** (S2 sets only). The previous (c2) pins were:
  - `scope-layout-s2.toml`: `6bc71c44c8a5b0f5e5a60e7c3a1abb646a510dadfac1654527624026540c1439`;
  - S1 + S2: `d5bc5531fdbd1ebe88c552bb7e4620503edf89b9890aacf8f03ef0f9bac7934d`;
  - S1 + S2 + `tft-waterfall`: `9fa904d495691c778862f9b7be5cda43cab00881cb38be92448b11081e5033e4`.

## What S3b adds (states 3, 4 and 5-full; the meter states in transmit)

A scope tap now cycles 1 → 2 → 3 → 4 → 5 → 1. States 3, 4 and 5 hide the meter and give
the scope 104 rows (y 97-201), all in the stock buffers (`analysis/tft/layout_state2.md`
§15 and §19).

- **State 3** (Classic 3): WATER FALL mode shows a 51-row spectrum over a 52-row
  waterfall; SPECTRUM mode a 104-row spectrum.
- **State 4** (Classic 4): WATER FALL mode shows a 29-row spectrum over a 74-row
  waterfall, split across A + B and a tail in C (S3a's scroll join); SPECTRUM mode as
  state 3.
- **State 5** (5-full): state 3's frame with SPECTRUM forced, the 104-row spectrum.
- **The 104-row spectrum** is split: A + B rows 1-45 drawn through the idle waterfall cell
  at y 97 (S3a's extra blit), then C rows 0-58 at y 142. The scroll hook is gated by the
  mode (frame 0x21 byte 0 bit 6), so the waterfall never scrolls the spectrum's rows.
- **The meter is hidden** by skipping its blits (hook kind 4); its bar-zone clear moves to
  row 205 alone, which the screen redraw clears anyway.
- **Transmit**: a 16-byte state map sends states 3 and 4 to 1 and 2 while TX is on (frame
  byte 2 bit 1), so the meter is back for transmit; state 5 keeps its SPECTRUM display in
  state 1's geometry. **This needs MAIN's `tx-status-bit` patch (#85)**; with stock MAIN
  the full-screen states stay meterless in TX.
- **Art**: 19 more derived images (the 106-row frames for states 3 and 4, frame 159 at 106
  rows, centre lines 152 and 167 at 104 rows) in the freed block from 0x0C0B3800.
- **Code moves**: the scroll hook leaves the pad for the freed tail (0x0C0B3200, a
  `[[section]]`), and the engine tables grow to 2784 bytes from 0x0C0B20A0.
- **Tap areas** (maintainer decision 2026-12-03): states 1 and 2 keep stock's area
  (y 137-197); states 3-5 take their whole frame (y 96-201); in transmit every state takes
  stock's. 20 bytes of the stock hit test (0x0C01DA20) call a routine in the freed tail
  that rewrites S1's table entry before every scan (§19); `test_scope_touch.py` proves
  states 1 and 2, transmit and other screens identical to S1 for every y.
- **Proof**: every state, both modes and TX are emulated against stock or the host models
  in `test_scope_state2.py`, `test_scope_painters.py`, `test_scope_scroll.py` and
  `test_scope_path.py`.
- **Pins change**, S1's too (its wrap table is now `0102030400`). The previous (S3a) pins:

| build | S3a (old) | S3b (new) |
|---|---|---|
| `scope-layout.toml` | `a012af96e07f4400515c4147717165eac3e6a9f1b1b89643be78d8aef8c58451` | `ae1b6f8e02af5f55096af061a3a69976f233534e700c52db24752345185cbb03` |
| S1 + `tft-waterfall` | `7a200702466cc8f2c6961cdb69821f2f453ac6ee2a2badef5cef0bbd483b3f10` | `a7eca10339870c3f2e9d8336aa08085d74da4dac16a3164127e8c6143c9fa738` |
| `scope-layout-s2.toml` | `9abd7aa11a80e606e753109f9238992c2b9b8ec8285b4372ff466ab54b96df55` | `9c4d5326c25d9ddbe01bb9857ceab156c802725f1febd3440e7bd8150d6e8ba2` |
| S1 + S2 | `b343c5211a4da0c5e12a88cd7754fee79622b998df8d6e500c1fc4d77c2cf586` | `610bb6e4673c4c7ef911253eb96b059881442c855d0172c7bae4765036e234f9` |
| S1 + S2 + `tft-waterfall` | `6bc1561d81eb3f15299b651a1e195edf9d01d35f2e43c014d697669b98e524c3` | `0e36451fbff847dc151e107cc571e990a5ff16ebf4687486f105548ee02530bc` |

## What PR 3b adds (the New layout's scope, menu 159 = NEW)

Design and evidence: `analysis/tft/scope_layouts.md` §7.13; allocation:
`analysis/tft/layout_state2.md` §20.

- The engine has seven state indices: Classic 0-4, New SPLIT 5 and New SPECTRUM ONLY 6.
  Under NEW a scope tap toggles SPLIT / SPECTRUM ONLY (not in transmit), the path is
  forced by the sub-state, and menu 158 sets the start state in both styles.
- The frame call runs our frame routine (accent outline, SPLIT divider, through the stock
  fill with the drawing context saved and restored). The RX and TX frequency marker lines
  are drawn over the New spectrum from lines derived at its height (40 and 113 rows).
- The spectrum fill is coloured per row from the waterfall's palette and window, rebuilt
  every sweep; a toggle clears the history once, at the next sweep.
- Classic is unchanged: `tests/golden/test_scope_classic_unchanged.py` pins its blits,
  bar rows, taps, start state and path from the engine before 3b. One intended change: a
  state byte of 5 or more (never written by our code) now always taps to 0. Before 3b the
  step read past the wrap table for some such bytes (for example 0x7F gave 0xD1, and 0xFF
  stayed 0xFF), and with S2 for more of them.

## What the delay-slot fix changes (round-C lock-up)

The round-C image locked the display on the radio: at once on a scope tap, and at once
under menu 159 = NEW. Three places in our code had a PC-relative load (`mov.l label,rN`)
in the delay slot of a branch, which the TFT CPU does not run the way our interpreter did
(`analysis/tft/layout_state2.md` §23):

- **S1's filter** (0x0C001C28, every scope tap in both styles): `bra` to the tap step with
  `mov.l` of the state byte's address in its slot. The load now comes before the `bra`,
  whose slot is a `nop`; the literal pool stays at 0x0C001C30.
- **The New frame routine** (0x0C0C9A00, every New scope draw): five `bsr` calls to its
  call helper loaded the routine's address into r11 in the slot. r11 is now loaded first,
  and the slot sets r4 = the context, which the helper did before.
- **The New sweep routine** (menu 118 outside 1-7): `bra` with the default palette's load in
  its slot, now a `bt` past the indexed load.

`tests/sh2a_emu.py` now refuses a PC-relative load in a delay slot, so every emulated test
would have caught these, and `tests/test_sh2a_delay_slots.py` reads every `sh2a` source in
every patch set for the form. The previous pins were:

- `scope-layout.toml`: `11e805f1ef14fa152eb7178999e6873a83b948d5ee098c800041120c99adc46f`;
- with `tft-waterfall`: `652f8b9f358bbe449ec2e3dbd302895b24b324b748289ca936fb4a6a90e30dd0`;
- `scope-layout-s2.toml`: `94fb773e6db3ea8dbe44d1b4b815b2f83e90c7a8bc6970594a9ec9f51dc58cbb`;
- S1 + S2: `6693858a54acd26a4a6d9deaed98c821c654670cb3f6a8fbd1a7f6f7dcfe61e8`;
- S1 + S2 + `tft-waterfall`: `6d5bf44e868c564bb4884736caaba5f4c27f24a9c96fc26078a278c11871b598`;
- tft-final (TF): `040aee77b6cf21bf4fcacf333981bbe762bd7e01463fae2a6fdda27ea5fc6cc5`.

## Pins (TFT V02-00)

| build | SHA-256 |
|---|---|
| `scope-layout.toml` | `97ebdca2e353d83a3eac0723397d28d7206a32f1a9473ec9051757545c5c91a8` |
| `scope-layout.toml` + `../tft-waterfall/tft-waterfall.toml` | `d2c5e2657bae481d8ee75c1514d43278ff18a7a7d356d5865a9b1dd3e0c761c2` |
| `scope-layout-s2.toml` | `d8bba2e14cf633fb061755a6dc2abd897284fac9b993499f7e4c0e5f99af2ddf` |
| `scope-layout.toml` + `scope-layout-s2.toml` | `56d9057977e635e42c0ae2883df682cf34809ff19fdef344be6341233dba34af` |
| `scope-layout.toml` + `scope-layout-s2.toml` + `../tft-waterfall/tft-waterfall.toml` | `f34cdf7d5a71586198e93be7eeb21b8553cd91ff064d192148668b591b8a42df` |
| `bench-trace.toml` + `../tft-waterfall/tft-waterfall.toml` (bench only) | `e645633d2abda20158cc1cb1e6bddf73f165454da874427e5be0aa0bfdb9e87b` |

The golden test `tests/golden/test_scope_layout.py` checks these pins, and checks the
table against a model of the stock hit test. It also checks that `bench-trace.toml` differs
from `scope-layout.toml` only in the 4-byte state-address literal at 0x0C001C3C and in the
wrap instruction (`and #3,r0` instead of the table read), and lacks the wrap table.
`tests/golden/test_scope_layout_s2.py` checks the S2 pins, that the diff stays inside the
declared regions, and that every image keeps or derives its pixels.

## Bench

[`docs/bench/scope-layout.md`](../../docs/bench/scope-layout.md) (draft). It confirms that
taps on the scope are caught and that nothing else changes, then checks every state
(5.6-5.8; 5.8 needs #85 for its transmit steps).

## Not yet known

- **Transmit state on the TFT**: S3b reads frame byte 2 bit 1 (0x0C31CF79), which only
  MAIN's `tx-status-bit` patch (#85) sets; that the bit reaches the TFT in time on the
  radio is unverified until the bench run.
- That the pad is writable at run time is inferred, as for `tft-waterfall`'s settings.
