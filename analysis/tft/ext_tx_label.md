# Extended-TX label on the TFT (issue #53, WS8)

Static analysis of the stock TFT V02-00 (`TFT_AH067M_V02-00.bin`, SHA-256 `7df2119c…4582fd4`)
with GNU objdump 2.43.1 (`-m sh2a`, big-endian), plus the MAIN facts already in
`tx_status_bit.md`, `status_block.md` and `scope_layouts.md` §4 and §7.11. Nothing was
executed except the stock header routine in our own SH-2A interpreter (`tests/sh2a_emu.py`,
allowed for official hash-pinned firmware by rule 2 since PR #162), with every callee
stubbed. Claims are tagged **verified**, **inferred** or **unverified**. The patch set
`patches/ext-tx-label/` relies only on the sections tagged verified.

`SAFETY.md` requires an on-screen indicator while extended TX (menu item 154, WS7) is on, and
no release of extended TX without it. This note answers the three questions of issue #53 and
gives the evidence for the label.

## 1. Summary

- **The scope panel is not on screen in every view where the radio can transmit**, and frame
  0x21 (which carries byte 0x52) is sent only for the main screen. A label in the scope path,
  driven by byte 0x52 bit 0 alone, would be missing or stale on the MENU, F menu, memory list
  and C4FM pages, and on the main screen while the band, mode or keypad page covers the scope.
- **The label therefore goes in the header**, the 320 × 59 band at the top that every
  operating page draws, and it is driven by a **common-block bit**, which every page frame
  carries. WS8 takes **frame byte 37 bit 5** (common record offset 36), the bit #99 had
  proposed as the AGC/NB/DNR "valid" flag. WS7 sets it in MAIN (a new `[WS8→WS7]` request);
  the scope-frame bit 0x52 bit 0 from #74 is no longer needed by the TFT.
- **Where:** top right, where the clock is. While the bit is set, `EXT TX` is drawn in
  magenta at (264, 1) in the stock 8-pixel font **instead of** the clock; with the bit clear
  the header is drawn exactly as stock. Approved as designed (EXT TX in magenta in place
  of the clock while ext-TX is on): maintainer, 2026-12-03.
- **Transmit:** the header is not part of the meter or the scope, so the TX meter swap and the
  frame-0x21 pause in TX do not touch it. Every frame that redraws the screen carries the
  current bit.
- **Menu item count (Q3):** the TFT does not use it. The MENU page draws three text lines from
  MAIN and has no scroll bar or position indicator.

## 2. Where the radio can transmit, and what is on screen [verified unless tagged]

- **One whole-screen routine per frame ID** (`scope_layouts.md` §7.11, verified there). MAIN
  picks the frame with a priority chain at 0x2C4DC: panel test 0x74, version 0x71, service
  list 0x72, opening 0x70, clock set 0x75, WIRES-X 0x34/0x35, GM 0x32/0x33, DP-ID 0x36,
  DG-ID 0x37, text entry 0x50–0x5B, MENU 0x40, memory list 0x41, CW TEXT 0x42, GPS 0x43,
  F menu 0x30, and only otherwise the main screen (0x21, then 0x20).
- **Frame 0x21 is the main screen's frame.** It is sent only at the end of that chain, and
  never while transmitting (0x2C0D2 returns carry clear when 0xFF200B bit 7 is set, and the
  sender 0x2C6E6 skips the frame; `scope_layouts.md` §4).
- **The scope panel is drawn only by the main-screen frames** (0x0C008A04 → 0x0C00AC28 →
  0x0C01518A → 0x0C01584C). The MENU frame routine 0x0C008B58, for example, draws the
  header 0x0C009562, the icon band 0x0C009B50, the sub display 0x0C00A082, the meter strip
  0x0C00A4F6 and the menu page 0x0C00B300, and no scope.
- **On the main screen the scope can also be covered:** while frame byte 1 is 1, 2 or 3, the
  band list, mode list or keypad page is drawn from y 87 in its place (`scope_layouts.md`
  §7.11, verified there for the drawing; the page meanings inferred).
- **That the radio can transmit on those pages** (PTT, MOX or CAT `TX` while the MENU or F
  menu is open, for example) is **unverified**: MAIN's transmit entry was not searched for a
  gate on the page state. It is the conservative assumption, and the label design does not
  depend on the answer.
- **Pages that draw no header:** 0x70 opening, 0x71 version, 0x74 panel test, and 0x73 (no
  MAIN sender found). None is an operating page [inferred]. Every other page frame calls the
  header: 24 `bsr 0x0C009562` sites in the frame routines and one `jsr` from the clock-set
  flow (0x0C018922).

## 3. The header and its common record [verified]

- **Entry.** 0x0C009562(r4 = common record) keeps the record in r14 for the whole routine
  (`mov r4,r14` at 0x0C009566, never reassigned). Record byte 0 is frame byte 1, so frame
  byte *n* is at offset *n* − 1; for example HI-SWR, frame byte 36 bit 7, is read as
  `mov.b @(35,r14)` / `bld #7` at 0x0C009AE0.
- **Every caller passes the current block.** A frame routine gets the pointer from
  0x0C019D02(0x20), which copies the 81 bytes at 0x0C31CF78 to 0x0C31D661 and returns the
  copy (0x0C019E32–0x0C019E3E). Every received frame that carries the block copies it into
  0x0C31CF78 first (`tx_status_bit.md` §1). The MENU routine 0x0C008B58 does exactly this
  (0x0C008B5C–0x0C008B78). So the header on every page shows the block of the latest frame,
  whatever its ID. That each of the other 23 frame routines also fetches with ID 0x20 is
  **inferred** from the shared header; the MENU and main-screen paths were read.
- **Frame byte 37 bit 5 is free.** The TFT never reads it and the stock MAIN builder never
  writes it (`status_block.md` §4.1, the #99 census). #99 had proposed it as the "valid" flag
  for AGC/NB/DNR; §6 below reallocates it.

## 4. The clock call and the free corner [verified]

- **The call.** The header calls the clock with `mov r14,r4` (0x0C009A8A), `mov.l
  0x0C009C1C,r3` (0x0C009A8C), `jsr/n @r3`. Every path through the header reaches it
  (0x0C009864 and 0x0C00988E branch to 0x0C009A8A, and the rest falls through). The literal
  0x0C009C1C (`0c014192`) is loaded nowhere else.
- **The clock routine 0x0C014192 only draws.** Its stores all go to its own stack frame; its
  only callees are abs (0x0C01DEF0), the image lookup 0x0C037354 and the blitter
  0x0C025A00. All seven of its blits pass y = 1 (`mov #1,r7`) at x = 270 to 312 (7 × 7 digits).
  Skipping it changes nothing but the pixels it would draw.
- **What else is drawn at x ≥ 258, y ≤ 9 in the header.** Nothing: the other header elements
  are the state label (0,0) 41×15, the channel and tag text at x 41 and x 102 (font 4, 12 px,
  pitch 13: the twelfth tag character ends at x 257), the mode label (0,18), the C4FM
  sub-mode (260,18), the GPS icon (302,10), HI-SWR (0,33), the MULTI label and bar (0,45),
  (45,53), and the frequency digits from y 18 (`status_block.md` §2.2 and §3, and the blit
  arguments in 0x0C009562).
- **Background.** Rows 0–15 of all seven header gradients (images 11–17, menu 006) are black
  at x 258–319 (decoded with `ft991a.tft_images`; the test checks it).

## 5. The stock text routine [verified unless tagged]

0x0C018F08(r4 = font, r5 = text, r6 = count, r7 = colour, stack: x, y, spacing) draws
`count` characters at x + i · (size + spacing), y. The header itself uses it for the channel
and tag text (font 4, colour 0xFFFFFF, spacing 1).

- **Fonts.** The font record is 0x0C037314(font): a 41-byte entry of the table that RAM
  0x0C37D2EC points at (initial value in `.data`, 0x0C0F4E0C). Byte 33 is the pixel size: 13,
  8 and 12 for fonts 2, 3 and 4. The name in all three is MS Gothic (Shift-JIS). Font 3 is
  used by stock with spacing 1 (for example 0x0C011AB0–0x0C011AC8).
- **Pitch.** The loop at 0x0C019010–0x0C01905E moves the pen to x + i · (r10 + spacing),
  where r10 is the size (0x0C018F80–0x0C018FF4). With font 3 and spacing 1, `EXT TX` takes
  6 cells of 9 px: x 264 + 54 = 318.
- **No other effect.** It sets the drawing context's clip, font and colour (0x0C02886C,
  0x0C0289AC, 0x0C028898, 0x0C0288B0), as the stock tag text does in the same routine just
  before the clock call. That nothing later in the header depends on those context fields
  is **inferred** (the same calls happen in stock whenever a tag is shown).
- **Colour format.** 0x0C0288B0 splits the colour into bits 23–16, 15–8 and 7–0 and shifts
  each by a per-channel amount from the context. Which channel is red is **unverified**
  (it is set at run time by 0x0C065A60). The label uses **0xFF00FF**, which is the same
  colour, magenta, whichever of the outer bytes is red. Magenta follows the colour rules of
  `scope_layouts.md` §7.12: it is not red (red is reserved for TX and HI-SWR), and it is not
  the white of the clock and tag.
- **Glyph height** [inferred]: an 8-pixel font fills at most rows 1–8 at y = 1, above the
  GPS icon (y 10) and the digits (y 18).

## 6. The patch [verified]

`patches/ext-tx-label/ext-tx-label.toml`, TFT only.

- **Literal 0x0C009C1C:** `0c014192` → `0c001eb0`. The header's clock call now reaches our
  routine with the same r4.
- **0x0C001EB0–0x0C001EDF (48 bytes):** `mov.b @(36,r4),r0`; `tst #0x20,r0`. If frame byte
  37 bit 5 is clear it jumps to the stock clock 0x0C014192 with every argument register and
  the stack untouched (a tail call). If it is set it calls 0x0C018F08(3, "EXT TX", 6,
  0xFF00FF, x 264, y 1, spacing 1) instead and returns.
- **0x0C001FE4–0x0C001FF5 (18 bytes):** the literals 0x0C014192, 0x0C018F08, 0x00FF00FF and
  the six characters `EXT TX`.
- **Pad.** Both ranges are zero in stock and in every merged TFT set, and are outside every
  range a TFT set writes, including scope-layout S2 since #168 (`layout_state2.md` §13); the
  build with S1 + S2 + `tft-waterfall` is pinned (**verified**). 0x0C001EE0–0x0C001EEF and 0x0C001FF6–0x0C001FFF stay free.
- **Proof.** `tests/golden/test_ext_tx_label.py` runs the stock header and the patched one
  in our interpreter, with every callee stubbed, on many common records. With bit 5 clear
  the two runs make the same calls with the same arguments and return the same registers;
  with it set, the only difference is the text call in place of the clock call.

## 7. Transmit (issue #53 Q2) [inferred unless tagged]

- **The label is not in the scope path,** so it does not matter that frame 0x21 stops in TX
  [verified MAIN, `scope_layouts.md` §4].
- **The TX meter swap** is drawn by the meter routine 0x0C014EBE in the meter box from y 87
  [verified geometry]. The header (y 0–58) is not touched by it.
- **Redraws in TX.** Frame 0x20 is sent when its block changes (0x2C676 compares it with the
  shadow 0xFF28FB) [verified MAIN]. TX start changes the meter selector, so the block is
  resent at TX start and the header, with the label, is redrawn from that frame's block.
  Between frames the screen is not redrawn and keeps the label. That frame 0x20 keeps
  flowing during a long transmission is unverified (`tx-status-bit` bench, step 5.4); the
  label does not need it.
- **Is the bit current?** Each page frame builds the block afresh from MAIN's RAM, so the
  bit is as current as the frame. WS7's bit must be written from the live flag both ways
  (§8).

## 8. What MAIN must do (for WS7)

- **Set frame byte 37 bit 5 from the item-154 flag** (0xFFB468 = 0xA5) in the shared
  common-block builder 0x2CBAA, both ways (`bst`, never only `bset`: some of the 25 builder
  callers reuse buffers without clearing them; `status_block.md` §4.5). Frame byte 37 is
  built at 0x2D0FE–0x2D1CA, which writes bits 7, 6 and 4–0 only [verified there]. The hook
  site is WS7's choice; it must not collide with `tx-status-bit` (0x2CC74) or `scope-frame`
  (0x2F936).
- **Then every page carries it,** and a change of the flag changes the block, so frame 0x20
  (or the current page's frame) is resent by MAIN's compare-and-send [inferred for the
  page frames].
- **No blink and no resend in TX are needed.** The label is steady.
- **Byte 0x52 bit 0** (#74) is no longer read by the TFT. WS7 may keep it (it is harmless) or
  drop it.
- **#99 allocation:** AGC (3 bits) frame byte 35 bits 2–0, NB on frame byte 38 bit 5, DNR on
  frame byte 38 bit 4, as #99 proposed. The "valid" flag is dropped: WS7's AGC encoding should
  reserve the value 0 for "no data", so a patched MAIN always sends a non-zero AGC field and
  the TFT infers validity from it.

## 9. Menu item count (issue #53 Q3) [verified]

- The MENU page routine 0x0C00B300 (called from the MENU frame routine 0x0C008B58 with the
  frame-0x40 record) reads record byte 0 (bits 0–2: the selected line; bit 3: a page style)
  and byte 1 (the highlight: colour 0x6464FF or 0xFFFFFF at 0x0C00B95A–0x0C00B9C4), and three
  56-byte text lines.
- Its only multiplications are the line pitch (21 px) and the 56-byte line stride; it has no
  division. No item number or item count is read, and nothing like a scroll bar or position
  indicator is drawn. The item number the operator sees ("154") is text that MAIN sends.
- So extending the menu past 153 needs no TFT change. Not checked: the frame-0x41 memory list
  and the other list pages, which item 154 does not touch.

## 10. The New layout

The New layout replaces drawing only for frames 0x20 and 0x21 (rule P0, `scope_layouts.md`
§7.11). On every other page it keeps the Classic header, so this patch shows the label there
too. On its own main screen the New layout must draw the label itself, from the same bit
(record offset 36, bit 5):

- **Where:** a badge on the status line, next to the HI-SWR badge (228, 77), so it sits
  with the other TX-related cues. The New layout's clock is on the status line too and stays.
- **Art:** the `nl-text-9` strip (`patches/scope-layout/new-layout.toml`) already holds
  `E`, `X`, `T` and space; no new art is needed.
- **Colour:** magenta, as here, outline-only like the RED accent rule, so the badge is never
  a filled red shape (§7.12).
- This is part of New-layout PR 2; nothing in this patch set depends on it.

## 11. Open items for the bench

- That the radio transmits on the MENU, F menu and C4FM pages (§2), and that the label is
  visible there while transmitting.
- The glyph height and the look of `EXT TX` in font 3; that the clock comes back as soon as
  item 154 is turned off.
- That magenta is what appears (§5).
