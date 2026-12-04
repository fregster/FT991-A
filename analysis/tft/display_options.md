# FT-991A display improvements: feasibility and selection (WS8 D8.1)

Static analysis of TFT V02-00 (`TFT_AH067M_V02-00.bin`, SH-2A, linked at 0x0C000000) and MAIN
V02-07. Nothing was executed and no radio was touched. Every claim is tagged **verified** (read
directly from code or data), **inferred** (strong reasoning from the code) or **unverified** (a
guess or an assumption that needs a check). TFT addresses are absolute (0x0C……); MAIN addresses
are flat ROM offsets. `NOTES.md` in this directory has the scope pipeline; this file answers
the maintainer's question "what can we improve on the display?".

## TL;DR

- **The panel is driven at 320 × 240 in RGB565 (16-bit, 65 536 colours)** with two
  on-chip-RAM frame buffers flipped on vertical sync and a third, off-screen buffer that the
  UI is composed in. [verified: full-frame copy of 153 600 bytes = 320 × 240 × 2, row stride
  320 px × 2 bytes; inferred: the double-buffer and VSync roles]
- **The colour depth is not what limits the waterfall. The palette length is.** Each of the
  8 waterfall palettes has **29 colours**, and the 8-bit detector value is squeezed into those
  29 steps linearly (`28 − clamp(floor(29·v/255) − 1, 0, 28)`). [verified, by emulation for every v and every
  menu 118 value: `tests/golden/test_new_scope.py`] RGB565 can carry a
  smooth ramp of about 60–110 distinct colours, so a **64-step palette is a 2.2× richer
  waterfall** with no hardware change. Going past ~110 steps buys nothing visible on RGB565.
- **The second limit is the detector, not the ADC width.** The TFT keeps 8 of the 10 ADC bits
  [verified]. 8 bits are plenty for 29, 59 or even 64 levels; 10 bits only matter if we add a
  *zoom* (reference level plus range), where the extra resolution keeps the zoomed-in display
  from banding.
- **The scope area is small and fixed:** a 316 × 61 panel at (2, 137) holding either a
  299 × 59 spectrum or a 299 × 29 spectrum over a 299 × 29 waterfall. [verified blit
  coordinates] A taller waterfall or a bigger scope means taking space from the rest of the
  UI, which the TFT draws from MAIN's text frames; that is a large redesign.
- **Spare resources are ample** (about 0.36 MB of on-chip RAM unused, several MB of SDRAM
  probably unused, an idle-looking CPU), but **in-image free flash is tiny** (3.7 KB of
  padding at 0x0C001174) and the loader's copy length is unknown, so new code must be small
  or the image must be extended with care. [see §5]
- **MAIN data:** MAIN measures PO, SWR, ALC, COMP, ID and VDD (plus S-meter), but **no meter
  value crosses the serial link**: the bar meter is an analogue voltage from MAIN's D/A into the
  TFT's ADC [inferred, strong]. Only the meter selector and a high-SWR bit go serially. There is
  no temperature, fan or time-on-air value in MAIN at all [verified absence]. A multi-meter
  panel is possible but needs a new data path (§8).
- **The scope sample is not smoothed:** the 6-sample boxcar described in earlier notes is never
  called; the ISR takes one raw conversion [verified], which makes averaging more useful.
- **Update and recovery:** the TFT update path is MAIN-driven (F + BAND + MODE at power-on),
  and the receiver/flash writer lives in a separate TFT loader that is not in the `.bin`. A bad
  TFT application should therefore be recoverable with the official TFW tool, as long as a
  patch never touches the NOR flash. There is no whole-image checksum anywhere. [§6]

**Recommended selection (for the maintainer to approve), details in §9:**

1. **Richer waterfall: 64-step palettes with a reference-level/contrast window** (TFT, plus a
   small MAIN menu change for the window).
2. **Unlock the 5/10/20 kHz spans** (MAIN only, three clamps plus the EX range).
3. **Peak-hold / averaged spectrum trace** (TFT, with an on/off carried in a spare settings bit).

## 1. Display hardware

| fact | value | tag |
|---|---|---|
| CPU | Renesas SH-2A with FPU, SH7262/SH7264 class | verified ISA, inferred part |
| Panel | 3.5-inch colour TFT (operating manual) | verified (manual) |
| Resolution driven | **320 × 240** | verified: `movi20 #153600` full-frame copy (0x0C00327E) and `mulr #320` row stride (0x0C0031AE) |
| Pixel format | **RGB565**, 2 bytes/pixel; all artwork and palettes are RGB565 with colour key 0xF81F | verified (stride, artwork, palette words) |
| Frame buffers | **0x3C000000 and 0x3C040000** (display, 256 KB-aligned) and **0x3C080000** (compose buffer) in the non-cached mirror of the on-chip large RAM | verified addresses (0x0C003150–0x0C003168, 0x0C003218–0x0C003246) |
| Buffer use | UI composed in 0x3C080000; rows or the full frame are DMA-copied into the hidden buffer (helper 0x0C00262E, wait 0x0C0027AA, descriptor fields 4096/16384/0x80000000/8/1024); the flip is requested by 0x0C003026 (sets 0x0C2A0080 = 1 or 2) and performed by the VDC3 interrupt handler 0x0C003036 (called from the vector stub at 0x0C000A58) | verified code; DMA and VSync roles inferred |
| VDC3 registers touched by the app | only the per-layer control words at **0xFFFF2800** and **0xFFFF3000** (bits 0, 1 and 31) and an interrupt flag at **0xFFFF3804** bit 0 | verified (5 `movi20 #0xFFFF2000` bases, offsets 0x800/0x1000/0x1804) |
| VDC3 / panel set-up | **not in the application.** No panel timing, layer format, base-address or SDRAM-controller writes exist in the code; reset (0x0C000800) only sets VBR/FPSCR, pins (0x0C01BE90), module clocks (0x0C01BFE4), `_INITSCT` and main. The loader that runs first must do it | verified absence; inferred owner |
| Layers | two graphics layers, one per display buffer; the flip toggles bits 0/1 of each layer's control word and latches with bit 31 | inferred (no SH7264 register manual was consulted; names not confirmed) |
| On-chip RAM | ≥ 0x3C0C0000 + is used (ADC copy at 0x3C0C0000), which needs the 1 MB part (SH7264) rather than the 640 KB SH7262 | inferred |
| Panel interface width (16- or 18/24-bit) | unknown: set by the loader's pin set-up | unverified |

**Can we go deeper than RGB565?** Not usefully.

- The panel is an RGB TFT of unknown bit depth; the VDC3 output and the panel interface are
  configured by the loader, which we do not have. [verified that the app does not configure
  them]
- A 32-bit layer format would double the buffers to 300 KB each (3 × 300 KB = 900 KB) and
  would have to be configured in registers the app never touches, and every RGB565 artwork
  blit would need converting. Effort and risk are high, for a benefit only visible on the
  waterfall. [inferred]
- **Ordered dithering inside RGB565** gives the eye more apparent steps at zero risk, if a
  256-step ramp ever proves banded. Not needed for 64 steps. [inferred]

So "a wider colour spectrum" is bounded by RGB565 at roughly 100 distinct colours along a
smooth monotonic ramp (the `palette_mockup.py` count: 62–63 of 64 steps distinct, 102–114 of
256). That is still four times the stock 29.

## 2. Scope and waterfall rendering (TFT)

### 2.1 Data path [verified unless tagged]

1. MAIN pulses TFT IRQ1 once per synthesiser step (201 per sweep).
2. The IRQ1 ISR (0x0C00348C) skips the point unless the gate pin (0xFFFE391B bit 7) is low,
   then reads ADC channel 1 through **0x0C0024F0, a raw getter that returns the top 8 of the
   10 bits of the latest conversion** (`>> 8`). The value goes to `0x0C2A0084[idx]` and idx
   (0x0C3747E4) is incremented. **Correction to NOTES.md:** the 6-sample boxcar at 0x0C0023F0
   has no caller (no literal or `bsr` reference), so the scope sample is *not* smoothed. The
   10-bit getter 0x0C00250A (`>> 6`) is used only by the touch-panel readers
   (0x0C01CFC4, 0x0C01D084, 0x0C01D192).
3. The ISR calls the renderer 0x0C0159E0(array, idx), which runs three column painters
   **for every point, in interrupt context**.
4. The settings record is fetched by 0x0C019D02(0x21). Byte 0 bit 6 selects waterfall mode
   and byte 15 holds the colours (high nibble spectrum, low nibble waterfall). [verified code;
   field meaning matches menu items 115/117/118]

### 2.2 The 201 → 299 px mapping (resolved) [verified code, effect inferred]

Every painter writes one column per point and **a second, identical column when the point
index is odd** (`bld #0,r13` at 0x0C015BCA and 0x0C016070). 201 points give
201 + 100 = 301 columns; x wraps at 299, so the last two columns land on x = 0 and 1 until the
next sweep starts (x is reset when idx = 0). The horizontal scale is therefore 1.5 px per
step with alternating 1- and 2-px columns. A 299-step sweep would give 1 px per step and make
the doubling unnecessary (candidate "more points", §7).

### 2.3 Screen layout of the scope [verified coordinates; roles inferred]

Routine 0x0C01584C draws the scope area with the blitter 0x0C025A00(ctx, x, y, image, w, h):

| element | position | size | notes |
|---|---|---|---|
| backdrop/frame image | (2, 137) | 316 × 61 | one of image IDs 825–832, chosen by the waterfall colour (0x0C0158A0–0x0C0158F0); ID 159 in spectrum mode. Probably the frame plus a colour legend [inferred] |
| full spectrum (spectrum mode) | (10, 138) | 299 × 59 | descriptor 0x0C37D25C → buffer 0x0C374888 |
| half spectrum (waterfall mode) | (10, 138) | 299 × 29 | descriptor 0x0C37D28C → buffer 0x0C318A76 |
| waterfall (waterfall mode) | (10, 168) | 299 × 29 | descriptor 0x0C37D274 → buffer 0x0C3146B8 |

Image descriptors are 24 bytes: `{u16 type=0x000C, u16 w, u16 h, u16 bpp=16, u32 0, u32 size,
u32 pointer, u32 0}` [verified layout of these six; generality inferred]. The scope buffers sit
in .data/BSS in SDRAM, so resizing one means changing its descriptor and moving the buffer.

The scope uses rows 137–197 of 240. The rest (frequency, mode, meters, touch keys) is drawn by
the TFT from MAIN's frames. [inferred]

### 2.4 Spectrum painter 0x0C015A12 [verified]

- `level = clamp(round(59·v/255) − 1, 0, 58)`.
- **Fill bitmaps:** each colour has a 59 × 59 RGB565 image (descriptor type 0x000C, size 6962
  bytes). Column row r takes `bitmap[r][level]`; 0xF81F means "background" and is written as 0.
  Default (BLUE) at 0x0C08B4B4, six more at 0x0C08D000, 0x0C08EB4C, 0x0C090698, 0x0C0921E4,
  0x0C093D30, 0x0C09587C (GRAY … SKY BLUE in menu order).
- **The trace style is data:** because each column is copied from a per-level bitmap, a
  *line-only* or *outlined* trace can be made by editing the bitmaps (keep only the top few
  rows of each level column opaque) without touching code. Connecting adjacent columns would
  need code. [inferred]
- The half-height painter 0x0C015C54 is the same with 29 rows and tables at
  0x0C0E3F80…0x0C0E69BC.

### 2.5 Waterfall painter 0x0C015E98 [verified]

- At idx = 0 it scrolls the buffer down one row with 28 calls to memmove 0x0C01DEFC
  (598 bytes each), so the waterfall has **29 rows** (0–28); NOTES.md said 28.
- `i = clamp(floor(29·v/255) − 1, 0, 28)` (floor: the magic multiply 0x80808081 and
  `shad` −7; an earlier note said round), then `palette[|i − 28|]` (abs helper 0x0C01DEF0),
  so palette[0] is the strongest signal.
- **Palettes:** 8 RGB565 tables, each **29 colours + a 0x0000 word + a 24-byte image
  descriptor** (`000C 0001 001D 0010 … 003A <self pointer>`), i.e. a 1 × 29 image; 0x54 bytes
  apart. NOTES.md's "42 entries" counted the descriptor. Order matches menu 118: BLUE
  0x0C0989CC, then GRAY, GREEN, ORANGE, PURPLE, RED, SKY BLUE, MULTI at 0x0C0E4628 + 0x54·k.
  Each single-colour ramp runs from white (strong) through the hue to near-black; MULTI runs
  red → yellow → green → cyan → blue → black.
- The palettes are referenced only from this painter (literal pool at 0x0C015FD8–0x0C015FF4)
  and from their own descriptors, so **a palette can be replaced or repointed with no other
  code noticing**. [verified for literal references]

### 2.6 What the mapping means for "richer" [inferred]

- The detector is a log amplifier, so `v` is roughly proportional to dB. The stock mapping is
  therefore already "linear in dB"; a further log curve is not what is missing.
- The waterfall shows the full 0–255 detector range in 29 steps: about 8.8 counts per colour,
  and the noise floor and strong signals share the same fixed scale. What makes modern
  waterfalls look rich is (a) more colour steps and (b) **a window**: a reference level (what
  maps to black) and a range (what maps to full scale), so the noise floor sits just above
  black and weak signals get most of the colours.
- So the improvement is: 64-step palettes + a window `t = clamp((v − ref)/range, 0, 1)` +
  optionally a gamma. The 10-bit ADC value becomes worthwhile once the window is narrow (a
  64-step palette over a 64-count window would otherwise use every count).
- The mock-up `scripts/palette_mockup.py` shows this on synthetic data (no firmware read):
  stock-like 29 steps vs our "ember" and "tide" ramps at 64 steps, with and without a window.

### 2.7 How a new palette would be added [inferred; patch design for D8.3]

- **Same length (29), new colours:** replace the words in place, or add a 9th palette and map
  an unused nibble value (8–15) to it in the painter's switch at 0x0C015ECC. Pure data plus a
  few instructions. Very low risk.
- **Longer (64-step):** the index computation at 0x0C015F88–0x0C016036 must change
  (`v·29/255` → our window function, abs/reverse dropped). That is a code patch of a few dozen
  instructions in the painter, plus 128 bytes per palette in free space.
- **Window values** (ref, range) must come from MAIN (menu) or be fixed at build time. A fixed
  window is a reasonable first step; MAIN control needs settings-frame space (§4).
- The palettes are defined by us as data (`palette_mockup.py` `RAMPS`): a few control points,
  linear sRGB interpolation, RGB565 quantisation. No colour map is copied from other software.

## 3. Alternative display options

| option | TFT change | MAIN change | data path | notes |
|---|---|---|---|---|
| 64-step palettes | painter index math + new tables | none (reuse menu 118 values) or a new item for more palettes | existing settings byte | §2.7 |
| Reference level / contrast window | painter | menu item(s) and a field in frame 0x21 | settings frame | 10-bit getter 0x0C00250A available |
| Peak-hold trace | painter: per-column peak array (299 B), decay timer, draw a marker pixel row per column | on/off (spare bit) | settings frame | RAM trivial; CPU tiny |
| Averaged trace | per-point IIR on `0x0C2A0084[]` before painting | on/off or factor | settings frame | smooths noise; slows response |
| Line/outline trace style | edit the fill bitmaps (data only) | optional selector | settings frame | §2.4 |
| Grid / centre marker / passband overlay | draw into the scope buffer after the painter, or bake into the backdrop image | the centre and marker frequencies already reach the TFT in frame 0x21 (NOTES.md §3.1); filter width would be new | settings frame | the TFT already draws the TX/RX markers [inferred] |
| Waterfall-only (59 rows) | new 299 × 59 waterfall buffer and descriptor, layout branch in 0x0C01584C | a third display-mode value (menu 115) | settings frame | buffer 35 KB in free RAM |
| Taller waterfall / bigger scope | layout of the whole screen | none | — | takes space from the frequency/meter area; high effort |
| Full-screen scope | new full-screen layout and touch handling | a mode switch | settings + touch | very high effort |
| More points (201 → 299) | drop odd-column doubling | sweep count 0xC9 and step table | IRQ1 pulses | sweep 49 % slower unless dwell shortens |
| Faster sweep | none | dwell reload 0xFF9982 | IRQ1 timing | MAIN tick period unknown; synthesiser lock and detector settling unknown |
| 5/10/20 kHz spans | axis labels check | three clamps + EX116 range (`analysis/main/menu.md` §3) | settings frame (span kHz) | TFT must label the axis |
| Multi-meter panel (PO/SWR/ALC/ID/VDD at once) | new widgets and layout | send values serially (none are sent today) | new or extended frame | §8.3 |
| Numeric readout of the selected meter | text widget, per-meter scale | none | analogue meter line + selector nibble | §8.3; accuracy needs a bench check |
| RX voltmeter (VDD) | widget | 1 byte (reserved byte) | settings frame | §8.3 |
| Stronger high-SWR warning | widget | none (bit already sent) | common block offset 0x24 bit 7 | §8.2 |

## 4. MAIN → TFT settings frame

### 4.1 Frame 0x21 '!' on MAIN [verified unless tagged]

Built in 0xFF263C by 0x2F8AE; the scope part comes from the shared routine 0x2F8C2.

| offset | content | source / encoding |
|---|---|---|
| 0 | 0x21 | constant |
| 0x01–0x51 | 81-byte common status block (also the body of frame ' ' 0x20) | 0x2CBAA |
| 0x52 | flags: **only bit 6 used** (waterfall mode, from 0xFFB445 bit 7, menu 115); bits 0–5 and 7 always 0 (buffer pre-cleared by 0x2CB7C) | 0x2F8C2 |
| 0x53–0x54 | span in kHz, big-endian | 0x2C2FE, table 0x2C328 indexed by the 0xFFB448 low nibble |
| 0x55–0x58 | 32-bit frequency from 0xFF23CC | source verified; VFO-A/RX meaning inferred |
| 0x59–0x5C | 32-bit frequency from 0xFF23D0 | source verified; second VFO inferred |
| 0x5D–0x60 | 32-bit scope centre from 0xFF9984 | source verified; meaning inferred |
| 0x61 | colours: high nibble menu 117 (0–6), low nibble menu 118 (0–7) | 0xFFB44A |
| **0x62–0x64** | **3 reserved bytes, always 0** (skipped by `inc.l #1` + `inc.l #2` at 0x2F936) | |
| 0x65 | 8-bit sum of bytes 0–0x64 | 0x2C6D2 |

- **Sending** is change-driven: the sender 0x2C6E6 compares only the 19 scope bytes
  (0xFF268E–0xFF26A0, which include the reserved bytes) with a shadow at 0xFF26F4 and sends
  when they differ. A new value in a reserved byte therefore triggers a resend by itself.
- The same 19 bytes also travel in frame 'p' 0x70 (113 bytes, a full refresh, builder
  0x2F93C).
- **Rate:** the scheduler 0x2C460 sends at most one frame per 50 main-loop ticks, change-driven,
  and waits for an ACK (0x06) or NAK (0x15) with a retry count of 3 (0xFF25E0, inferred). At
  115200 8N2 (about 10.47 kB/s) frame 0x21 takes about 9.7 ms on the wire [inferred]. The tick
  period is still unknown (1 ms is inferred in `analysis/main/code_placement.md`), so the real
  frame budget is open.

### 4.2 Frame 0x21 on the TFT [verified unless tagged]

- The MAIN link is SCIF driver channel 2 (descriptor 0x0C374840, receive vector 246), opened
  at 0x0C01A7FE with callback 0x0C01AC52. The generic receive ISR 0x0C003C48 fills a 2 KB
  ring; the callback appends to a 512-byte parse buffer.
- The parser 0x0C01AF78 recognises IDs from a compare chain. **The length is fixed per ID**
  by the table at 0x0C0F4EE0 (`u16 ID<<8, u16 length`; 0x21 → 0x66 at 0x0C0F4EFA). The
  frame itself carries no length. After the sum check (0x0C01BD0A) it ACKs or NAKs.
- 0x0C01A00A copies bytes 1–81 to the common record 0x0C31CF78 and bytes 82–100 (the 19
  scope bytes) to 0x0C31CFC9. 0x0C019D02(33) returns a copy at 0x0C31D920.
- The parser discards a byte that is not a known ID and tries the next one [per the
  sub-agent trace; inferred], so an unknown frame's payload bytes could be mistaken for frame
  starts (the sum check should then fail). Separately, the dispatcher helper **0x0C01A568
  ends in a `while (1)` loop for any ID outside its own list** [verified: compare chain
  0x0C01A57x–0x0C01A64C, default branch 0x0C01A65A–0x0C01A668]. A MAIN patch must therefore
  never send an ID the TFT does not already handle.
- **Readers of the 19-byte scope record:** byte 0 bit 6 (mode), bytes 1–14 (span and the
  three frequencies, by 0x0C01518A and 0x0C01584C), byte 15 (colours, by the three painters
  and the backdrop choice). **Bytes 16–18 and byte 0 bits 0–5, 7 are never read** [inferred:
  no reader found]. Out-of-range colour nibbles fall to the default case, so they are safe.

### 4.3 Spare capacity [inferred from the above]

- **Without changing the frame length:** 3 bytes (frame 0x62–0x64) + 7 bits (frame 0x52) +
  unused colour-nibble codes (8–15 for the waterfall, 7–15 for the spectrum). Enough for a
  peak-hold/average selector, a display-mode value, a palette index 8–15, a reference level
  and a range.
- MAIN can store new menu values in the free bits 0–6 of 0xFFB445 and bytes 0xFFB468–0xFFB46D
  (`analysis/main/menu.md` §4.2, both inferred free).
- **Order of deployment:** a stock TFT ignores the reserved bytes, so a patched MAIN is
  harmless on a stock TFT; a patched TFT reading zeros from a stock MAIN must treat 0 as
  "stock behaviour". This makes MAIN and TFT patches independently installable.
- **Lengthening frame 0x21 or adding a frame ID** touches both sides (MAIN: 0x2CB7E, 0x2C6FE,
  0x2C72E/0x2C738 and the shadow 0xFF26F4 that abuts 0xFF2707; TFT: the length table, three
  19-byte memcpys at 0x0C01A176/0x0C01A3A0/0x0C019E46, the 'p' layout, the parse chain and the
  `while (1)` trap). Both sides must then be updated together, and a mismatch makes the TFT
  NAK or hang. Avoid unless a feature needs more than 3 bytes.

### 4.4 Span labels for 5/10/20 kHz [verified]

- The span labels (0x0C0152B2) exist only for 50–1000 kHz; at 5/10/20 kHz **the two labels are
  not drawn** (no crash).
- The TX/RX marker x position (0x0C01559E: `(f − (centre − span·500))·301/(span·1000) + 9`)
  is generic and works at any span.
- An unreferenced getter at 0x0C01A70A accepts {5, 10, 20, 50 … 1000}, so the narrow spans
  were probably planned once [inferred].
- So the span unlock works with a MAIN-only patch and missing labels; adding labels is a
  small optional TFT patch.

## 5. Free resources on the TFT

| resource | free | tag |
|---|---|---|
| Flash inside the image | 0x0C001174–0x0C001FFF (3 724 bytes of zeros between the last `rte` stub and the code at 0x0C002000) | verified zeros; no literal-pool or aligned pointer into it (11 unaligned byte matches are instruction or artwork bytes). Three aligned words do hold pad values, and none is a pointer: `movi20` instructions at 0x0C024F84 and 0x0C04B030 (immediates 0x1302 and 0x1802, used as 16-bit arguments) and pixel data at 0x0C16F850 (`layout_state2.md` §13) [verified]; inferred free |
| Flash beyond the image | the image is 0x2A0010 bytes; NOR size and how many bytes the loader copies are unknown | unverified |
| .data/BSS | .data ROM 0x0C260920–0x0C2A0010 → RAM 0x0C3747E0; BSS 0x0C2A0010–0x0C3747E0; the 35 KB zero run at 0x0C2609AC is the initial value of the spectrum buffer, not free | verified |
| SDRAM above 0x0C3B3ED0 (end of .data in RAM) | no code references to it (one stray constant) | verified absence of references; size of SDRAM unverified |
| On-chip RAM | 0x3C0A5800–0x3C0BFFFF (~106 KB) and 0x3C0C0010–0x3C0FFFFF (~256 KB) unreferenced, if the part has 1 MB | inferred |
| CPU | per sweep point: three column painters (59 + 29 + 1–2 pixel writes) and, once per sweep, a 17 KB memmove. A few thousand cycles per point at up to 144 MHz (SH7264 maximum; actual clock set by the loader) | inferred; actual load unverified |

New code therefore fits in the 3.7 KB pad, or by extending the image if WS9 proves the loader
copies the whole file. Both need a bench check.

The painters run inside the IRQ1 interrupt (§2.1), so added work there delays other
interrupts; peak-hold and averaging add only a few hundred cycles per point.

## 6. Update and recovery risk

### 6.1 How the TFT is updated

- **Entry** [verified, update manual 2405-C p. 7 and 1612-B]: hold F(M-LIST) + BAND + MODE and
  press POWER; connect USB (Enhanced COM port) and run TFW.exe at 115200 baud. The TFT display
  is not used in this mode; a front-panel LED shows the state.
- **MAIN detects the key combination and becomes a serial bridge** [verified]: the key scan
  0x15444 keeps a snapshot at 0xFF2450, compared at 0x13E6 with 14 patterns at 0x1472;
  pattern 10 leads via 0x15AC to the TFT bridge 0x2FEF0. That routine sets SCI5 (TFT link) and
  SCI4 (USB) to 8N2, drives 0xFFFF5A bit 2 low, pulses bit 1 (probably the TFT reset line,
  inferred: normal boot pulses it with the DSP reset at 0x93C), then copies bytes both ways
  until a line error. A warm restart into the same table is also reachable from a CAT
  service command (deny-listed; not documented here).
- **The receiver is not in the TFT application** [verified for the checks made]: no handler
  for commands 0x11/0x12/0x13; the AMD-style NOR driver at 0x0C002A86–0x0C002F10 (sector erase
  with 128 KB sectors, chip erase, word and 512-byte buffer program, base 0x20000000) is dead
  code (only internal calls, no pointer anywhere in the image); nothing else touches
  0x20000000.
- **Boot chain** [inferred, strong]: the application never sets up SDRAM, PLL, VDC3 timing or
  its own stack, and sets VBR to 0x0C000000 itself. A loader in CS0 flash (not in the `.bin`)
  must initialise the hardware, copy the image to SDRAM and jump to 0x0C000800. The same loader
  very probably holds the update receiver. How the TFT tells "update" from "normal boot"
  (0xFFFF5A bit 2 as a strap, or listening after reset) is unverified.
- NOTES.md §1 said the receiver might be in an SH7264 boot ROM. That ROM only boots from serial
  flash or NAND, so a separate loader is the better explanation [inferred].

### 6.2 Integrity checks

- **None on the image** [verified absence]: no CRC, signature, version or size check in the
  application; TFW.exe reads the file whole with no checks, sends it with an 8-bit sum per
  frame, and never reads back. Whether the loader checks anything is unknown [unverified].
- After 0x13 (write) the 0x14 replies drive TFW's progress bar, so 0x14 is most likely
  write-progress, not only "resume" [inferred]. TFW quirks: a 0x14 during the data phase
  would leave the tail unsent; a 0xFF reply ends the transfer silently [verified in the
  decompiled source].

### 6.3 Rollback and risk class

- **A broken TFT application should be recoverable** with F + BAND + MODE and the stock
  `TFT_AH067M_V02-00.bin`, because entry is decided by MAIN and the loader runs before the
  application [inferred]. Conditions: MAIN firmware is working (keep MAIN stock while testing
  TFT patches), and the loader's flash area is not erased by an update [unverified].
- **The unrecoverable case** is a TFT patch that writes the NOR flash (calls the dead driver or
  writes 0x00000000/0x20000000): it could erase the loader, after which only a hardware
  programmer or debug access would help [unverified]. Our patch tooling must refuse that.
- Power loss during the write phase: loader behaviour unknown [unverified].
- A MAIN patch that sends a new frame ID to a stock TFT risks mis-parsing or the `while (1)`
  trap (§4.2): a frozen display until MAIN is restored. The display would look bricked, but
  recovery is via the MAIN updater. This is why new options go in the reserved bytes.

### 6.4 What the WS9 bench procedure must cover

1. Start from stock MAIN V02-07 and keep MAIN stock while testing a TFT patch (and vice
   versa).
2. Prove the path first: one stock-to-stock TFT reflash with TFW (Windows, CP210x driver,
   Enhanced COM port), recording TFW's messages.
3. Pre-flight static checks on every patched TFT image (to be automated by WS1 tooling):
   identical size (0x2A0010) unless image growth has been proven safe; vector table intact
   (reset PC 0x0C000800, SP 0xFFF80400); the diff confined to the intended ranges; no new
   reference to the flash driver 0x0C002A86–0x0C002F10, to 0x20000000–0x23FFFFFF or to
   0x00000000–0x03FFFFFF.
4. Stable bench supply, no USB sleep, never interrupt the write phase; wait for "TFT firmware
   update complete".
5. Watch for silent stalls (0xFF reply; 0x14 during the data phase).
6. Rollback drill: DC off, F + BAND + MODE, flash stock, check the versions (A=B + POWER).
7. Write down the escalation path if the loader is lost.
8. Functional checks for the feature itself (scope in both display modes, every colour, all
   spans, sweep in manual and continuous modes, menu and touch keys still respond, no frozen
   display after 30 minutes of continuous sweep).

## 7. Ranked options

Value: what an operator would notice. Effort: L (bytes or data), M (a patch of tens of
instructions), H (new subsystems or layouts). Risk: the chance of a broken or misleading
display, plus the update risk class (TFT patches carry the TFT class of §6).

| rank | option | value | effort | risk | limiting factor | needs |
|---|---|---|---|---|---|---|
| 1 | **64-step waterfall palettes + reference-level/range window** (our own ramps, §2.6) | high: the most visible "richer" change | M (TFT painter index math, 1 KB tables; MAIN menu + 2 reserved bytes for the window) | low–medium (TFT class) | palette length (29) and the fixed full-range mapping; RGB565 caps a ramp at ~100 colours | both (TFT alone with a fixed window) |
| 2 | **5/10/20 kHz spans** | high for CW/digital | L (three MAIN clamps + EX116 range) | low (MAIN class); labels missing on the TFT | detector bandwidth and synthesiser settling at narrow spans (bench) | MAIN (optional TFT labels) |
| 3 | **Peak-hold or averaged spectrum** | medium–high | M (TFT: 299–402 B state, marker drawing in the spectrum painter; MAIN: menu + spare bit) | low–medium (TFT class); ISR time grows slightly | TFT CPU in the IRQ1 ISR (ample, inferred) | both |
| 4 | Multi-meter panel (PO, SWR, ALC, ID, VDD together) | medium | H: meter values do not cross the serial link today (§8); new frame data plus new TFT widgets and screen space | medium | screen space and the link's one-frame-per-50-ticks scheduler | both |
| 5 | New colours in the existing 29-step format (extra or replaced palettes) | medium | L (data; a 9th+ palette needs a few instructions and a reserved byte or nibble code) | low (TFT class) | 29 steps | TFT (+ MAIN menu for extra entries) |
| 6 | Line/outline trace style | medium | L–M (fill bitmaps are data, §2.4) | low (TFT class) | 59 × 59 bitmaps per colour | TFT (+ MAIN selector) |
| 7 | Full 10-bit ADC (and optional smoothing) | low alone; needed by 1 when the window is narrow | L (call the 10-bit getter 0x0C00250A instead of 0x0C0024F0) | low | 59/29-px heights; detector noise | TFT |
| 8 | Waterfall-only 59-row mode | medium | M–H (new buffer, descriptor, layout branch, menu 115 value) | medium | screen layout code 0x0C01584C | both |
| 9 | Numeric meter readout / RX voltmeter / stronger HI-SWR warning (§8.3) | medium | M (TFT widget; VDD in RX needs 1 MAIN byte) | low–medium | meter scaling is alignment-dependent; screen space | TFT (VDD-in-RX: both) |
| — | Temperature, fan state, time on air | — | — | — | **not measured or kept by MAIN** (§8.1) | not feasible without new hardware sensing or new MAIN code |
| 10 | Faster sweep | medium | L code, unknown behaviour | medium–high (MAIN tick, synthesiser lock, detector settling unknown) | analogue settling | MAIN |
| 11 | 299 points per sweep (1 px per step) | low–medium | M (MAIN count + step table; TFT doubling) | medium | sweep time grows 49 % unless dwell shortens | both |
| 12 | Grid / passband overlay | low–medium | M | low | filter width not sent today | both |
| 13 | Taller waterfall / bigger or full-screen scope | high (if done well) | H (whole-UI layout) | high | screen space owned by the rest of the UI | both |
| 14 | Deeper colour (RGB888 layers) | low | H (loader-owned VDC3 set-up, 2× buffers, artwork conversion) | high | panel/interface depth unknown; not needed for rank 1 | TFT (+ loader) |

## 8. MAIN data available for display

Read-only analysis of MAIN V02-07 (WS3 has finished; nothing in `analysis/main/` was edited).
Live measurements only: alignment and calibration values are out of scope and not described.

### 8.1 How MAIN measures [verified unless tagged]

- **ADC sampler 0x30A2C:** the H8SX ADC (ADCSR 0xFFFFA0, results 0xFFFF90–0xFFFF96, upper 8 bits
  kept) reads AN0–AN3. Direct reads every pass of main-loop stage 0x300A4; a 16-slot cycle
  through a 4-way analogue mux (port 0xFFFF5C bits 5:4) every 5 ticks, each slot averaged as
  (old + new)/2 into `0xFF24BF + 4·mux + channel` (0x30AC6, 0x30B3C).
- **Meter maths** 0x30B48 every 10 ticks; DSP queries for the S-meter (0xA1, every 30 ticks,
  RX), a signed word (0xA2, every 50 ticks, RX) and COMP (0xA5, every 30 ticks, TX with the
  processor on).
- **Tick = 1 ms** [inferred, strong]: the TX timeout timer (0x306DC, on the 10-tick gate) reloads
  0xFF241A = 6000 per menu minute (0x30744: `mov.w #0x1770`). This also settles the open tick
  question in `analysis/main/code_placement.md` (for WS3 to confirm).
- **CAT `RM` selector** 0x30CBC (handler 0x23AE8) maps P1 0–8 to these variables.

| quantity | MAIN variable (raw → display value) | units / scaling | rate | tag |
|---|---|---|---|---|
| S-meter | DSP 0xFF2C26 → 0xFF9768 (RM1), bar 0xFF24D9; FM RSSI 0xFF24C0 in FM-type modes | 0–255 | 30 ticks | verified path; RSSI name inferred |
| PO (forward) | 0xFF24CF (AN1) → 0xFF242A, 0xFF976B (RM5) | 0–255, scaled by alignment data | direct/10 ticks | verified |
| REF / SWR | 0xFF24D0 (AN0) → 0xFF2D80; SWR×10 by 0x310C0 → 0xFF9769 (RM6), bar 0xFF24DB | SWR×10, clamped to 0x5A | 10 ticks, TX only | verified |
| ALC | 0xFF24CC → 0xFF24DA (bar), RM4 via 0x3109E | 0–255 | 5/10 ticks | verified |
| COMP | DSP 0xA5 reply → 0xFF2C2B (dB, clamped to 30) → RM3 via 0x30FBA | dB | 30 ticks | verified |
| ID (PA drain current) | 0xFF24C1 → 0xFF24DD (bar), RM7 via 0x3103E | 0–255 | 5/10 ticks | verified |
| VDD (PA drain voltage) | 0xFF24C9 → 0xFF24DC (bar), 0xFF976A (RM8) | 0–255; nominal 13.8 V per the manual | 5/10 ticks; available in RX and TX | verified |
| High-SWR flag | 0xFF200D bit 3 (this pass ≥ 4.0:1 or overflow), bit 4 latched after 5 consecutive passes (0xFF242E) | flag | 10 ticks | verified |
| TX timeout countdown | 0xFF241C minutes, 0xFF241A sub-count | min / 10 ms | 10 ticks, only when menu 036 TOT is on | verified |
| Front-panel knobs | AF gain 0xFF24C4 → 0xFF24D5, RF/SQL 0xFF24C3 → 0xFF24D4 | 0–255 | knob scan | verified; already shown as settings |
| MAIN and DSP versions | MAIN string at 0x3D802; DSP BCD at 0xFFB1F0/1 | text | start-up | verified |
| PA / heatsink temperature, fan | **not measured by MAIN**: no ADC slot or port bit with a temperature or fan role; "TEMP"/"FAN" exist only as service-menu names | — | — | verified absence in MAIN; probably on the PA board [inferred] |
| Time on air | **not kept** (only the TOT countdown exists) | — | — | verified |
| Supply warnings | **none** (no low/high VDD threshold outside the meter maths) | — | — | verified |

Unused mux slots: 0xFF24C5–C7, CA, CB, CD, CE have no reader [verified]. 0xFF24BF and 0xFF24C0
(FM noise squelch and RSSI) and the direct AN0/AN1 reads (REF/FWD) share physical inputs, so
the hardware probably switches them between RX and TX [inferred; schematic or bench needed].
No high-SWR power foldback or over-temperature inhibit exists in MAIN code [verified reader
census]; any such protection is in hardware or the ALC loop [inferred].

### 8.2 What already reaches the TFT [verified unless tagged]

- **No serial frame carries any meter value.** No MAIN→TFT frame builder (0x2C000–0x2FFFF)
  reads the meter variables, and the TFT link has a single transmit path (0x2FE94).
- **The bar meter is analogue:** MAIN writes the one selected meter (RX: S-meter; TX: the menu
  choice 0xFFB35F, order 0 PO, 1 ALC, 2 SWR, 3 COMP, 4 ID, 5 VDD) to its D/A DA0 at 0xFFFF68
  every 10 ticks (0x30B86–0x30BC0); the TFT reads its ADC channel 0 (0x0C014EC4, getter
  0x0C0024F0) into 0x0C31CEA4 and applies the menu 009 peak hold (0x0C01504E). [MAIN and TFT
  code verified; the wire between them inferred]
- **Serially, in the 81-byte common block** (frames ' ', '!', 'p'): the TX meter selector
  (frame offset 3, high nibble; forced to SWR on high SWR) and the HI-SWR flag (frame offset
  0x24 bit 7). So the TFT already knows *which* meter to label and already has a high-SWR
  indication bit.
- **Frame 'q' 0x71** (builder 0x2F9E8) already carries the DSP version (ASCII at offsets
  0x31–0x32, 0x34–0x35) and related version bytes, sent for about 1 s after start-up
  [verified builder; trigger inferred].

### 8.3 What a new MAIN-data display element would need

- **One analogue value (the existing bar):** already there; anything else must go serially.
- **Multi-meter panel (PO + SWR + ALC + ID + VDD, or COMP):** 5–6 bytes of values. The 3
  reserved bytes in frame 0x21 are not enough for all of them and are reserved for the scope
  options. Options: (a) a TX-only rotating pair (2 values per frame); (b) lengthening a frame
  (both sides, §4.3); (c) reusing a frame the TFT already accepts with spare bytes (not
  surveyed). Sending changing values in a change-driven frame competes with the scope and menu
  frames in the one-frame-per-50-ms slot (about 20 frames/s total at a 1 ms tick). At 5 values
  × 10 Hz the bandwidth is trivial (≈ 1 % of 10.47 kB/s); the scheduler slot is the limit.
  Screen space: the meter area under the S-meter shows one bar today; a multi-meter view needs
  a new layout there or a TX-time overlay on the scope area. **Effort high, value medium.**
- **VDD in receive (a voltmeter):** one byte; VDD is sampled in RX too. A reserved byte would
  carry it, or the TFT could show the analogue bar's value numerically when VDD is selected.
  Low-medium effort, low-medium value.
- **High-SWR / status warnings:** the HI-SWR bit already crosses; a more prominent warning is a
  TFT-only change. Low effort, medium value, but check what the stock UI already does with it.
- **Numeric readout of the selected meter** (e.g. "SWR 1.4", "13.6 V"): TFT-only, using the
  value it already samples from the analogue meter line plus the selector nibble. Needs a
  per-meter scale that matches MAIN's maths (which uses alignment-scaled values), so accuracy
  must be checked on the bench. Medium effort.
- **Temperature, fan, time on air:** not available in MAIN; out of reach without new
  measurements (temperature) or new counting code (time on air, easy in MAIN but needs a
  frame field). **Not recommended.**
- A menu item to enable any of these follows the pattern in `analysis/main/menu.md` §4 (free
  storage bits in 0xFFB445 or 0xFFB468–0xFFB46D).

## 9. Recommended selection (at most three; maintainer to approve)

1. **Richer waterfall (rank 1).** Replace the 29-step lookup with a 64-step lookup through a
   reference-level/range window, and ship our own ramps (e.g. "ember", "tide", plus 64-step
   versions of the stock hues so existing menu choices keep their look).
   - Stage A (TFT only): fixed window, menu 118 values unchanged. Stage B: MAIN menu item(s)
     for reference level and range, carried in reserved bytes 0x62/0x63 of frame 0x21; a zero
     byte means "stock mapping", so the two halves install independently (§4.3).
   - Gate (D8.3): host model of the index math against the disassembled stock mapping
     (byte-exact for the stock case); WS1 patch-set guards; bench: every colour in both
     display modes, weak-signal visibility compared with stock on a signal generator or the
     band, no frozen display after 30 minutes, rollback drill (§6.4).
2. **5/10/20 kHz spans (rank 2).** MAIN-only, the lowest-risk item: decrement clamp
   0x17F80/0x17F84 and EX-set check 0x1DD2C (`analysis/main/menu.md` §3); the TFT marker maths
   already works; labels are blank (optional TFT label patch later).
   - Gate: bench check of trace shape at 5/10/20 kHz against a known carrier (does the
     detector bandwidth smear it?), markers at the right x, EX116 00–07 round trip over CAT.
3. **Peak-hold / averaging (rank 3).** One TFT patch adding a 299-byte peak array (decaying)
   or an IIR on the 201 samples, drawn into the spectrum painter; on/off and decay in a spare
   bit or nibble of frame 0x21 byte 0x52/0x64, driven by a new MAIN menu value.
   - Gate: ISR time stays bounded (the patch adds no loops beyond one column); bench: peak
     marker tracks a keyed carrier, resets on span or band change.

Not selected now: the multi-meter panel (rank 4) is the most attractive MAIN-data feature,
but the meter values never cross the serial link today, so it needs a new data path and
screen space (§8); it is a good D8.x follow-up once the reserved-byte path is proven.

Items 1 and 3 share one TFT patch set and one bench session; item 2 is independent and can
ship first.

## 10. Open questions

For WS3 (MAIN; noted here instead of editing `analysis/main/`, to be raised as a
`[WS8→WS3]` issue):

1. Confirm the 1 ms tick (§8.1) and find the scope dwell reload value (0xFF9982) so the sweep
   time is known.
2. Confirm that DA0 0xFFFF68 is the H8SX/1653 D/A data register and that it drives the TFT's
   ADC channel 0.
3. Confirm the RX/TX switching of AN0/AN1 (FM noise/RSSI vs REF/FWD).
4. Survey the other MAIN→TFT frames ('q', 'r', 't', 'u', '0'…'T') for spare bytes that could
   carry meter values (§8.3).

For WS8 / WS9:

5. The TFT loader: location, size, whether it checks the image, and how update mode is
   signalled to it (0xFFFF5A bit 2?). Determines whether the image can grow and whether a bad
   update can damage it (§6).
6. Panel interface width and SDRAM size (both set by the loader).
7. Real TFT CPU load (needs a bench measurement or a patch that counts idle loops).
8. Detector bandwidth and synthesiser settling at 5/10/20 kHz spans (bench).
9. What the stock TFT does with the HI-SWR bit (frame offset 0x24 bit 7).
10. The meaning of the backdrop images 825–832 (frame or colour legend?) for a 64-step palette
    legend.

## 11. Span unlock patch sites, MAIN V02-07 [verified]

Read from the decoded stock image (`ft991a` `MainFirmware`) and the h8sx disassembly (GNU
objdump, binutils 2.43.1). This complements `analysis/main/menu.md` §3, which lists the
sites; this section records the exact instructions the patch set `patches/scope-spans/`
changes and why the decrement needs more than a new immediate. [verified]

- **Storage:** the span index is the low nibble of 0xFFB448; every writer keeps the high
  nibble. Only eight absolute references to 0xFFB448 exist: 0x173B8 (increment), 0x17F6E
  (decrement), 0x18A14 (is-default), 0x19468 (default), 0x1A282 (formatter), 0x1DD1E (EX set),
  0x1EA84 (EX read) and 0x2C2FE (scope tables). [verified]
- **Decrement 0x17F6E** (`68 18 0c 80 e0 f0 e8 0f 06 fe b8 01 a8 03 44 02 f8 03 14 08 68 98
  54 70`): `andc #0xFE,ccr; subx #1,r0l` computes n − 1, then `cmp.b #3,r0l` (0x17F80),
  `bcc +2` (0x17F82) and `mov.b #3,r0l` (0x17F84) clamp to ≥ 3. [verified]
  - Changing only the immediates to 0 would **not** work: from n = 0, `subx` gives 0xFF, which
    passes an unsigned `≥ 0` test and would be OR-ed into the high nibble (menu 115's byte).
    [verified by reading the instruction sequence]
  - The patch replaces the 6 bytes at 0x17F80 with `cmp.b #0x10,r0l; bcs +2; mov.b #0,r0l`
    (`a8 10 45 02 f8 00`): any result ≥ 0x10 (the wrap from 0) becomes 0, so the dial stops at
    index 0 (5 kHz). Results 0–6 pass unchanged. [verified: assembled and disassembled with
    binutils 2.43.1; the stored value can only be 0–7 because the increment clamps to ≤ 7]
- **Increment 0x173B8:** `add.b #1; and.b #0xF; cmp.b #8; bcs; mov.b #7` clamps to ≤ 7. Not
  changed. [verified]
- **EX set 0x1DD1E:** `cmp.w #3,r3` at 0x1DD2C (`79 23 00 03`) then `bcs` to the `?;` path, and
  `cmp.w #8,r3` / `bcc` for the upper bound. The patch makes the lower bound `cmp.w #0,r3`
  (`79 23 00 00`), so `EX11600;`–`EX11607;` are accepted; the upper bound stays. [verified]
- **Formatter:** the 16-byte strings at 0x1C858 are `5kHz`, `10kHz`, `20kHz`, … for indices
  0–7, so the menu shows the new values without change. [verified bytes]
- **Scope tables:** 0x2C2FE indexes three 8-entry tables at 0x2C328/0x2C338/0x2C348 that
  already hold entries for indices 0–2 (span 5/10/20 kHz). [verified, `analysis/main/menu.md`
  §3]
- **TFT:** frame 0x21 carries the span in kHz (§4.1); the TFT draws no span labels for 5/10/20
  but positions markers correctly (§4.4). [verified]
- **Not known statically:** whether the swept detector's bandwidth and the synthesiser settle
  well enough for a useful trace at 5–20 kHz. That is the bench procedure's job
  (`docs/bench/scope-spans.md`). [unverified]

## 12. Ranges a TFT patch must never touch [verified]

`ft991a build` refuses these for the display target (`src/ft991a/display_fw.py`). Every item
below was read from the stock image `TFT_AH067M_V02-00.bin` (SHA-256 `7df2119c…4582fd4`).
[verified]

- **Reset vectors 0x0C000000–0x0C000007**: the reset PC (0x0C000800) and the initial stack
  pointer (0xFFF80400). The reset code 0x0C000800–0x0C00084E never loads `r15`, so the
  application depends on these two words. [verified]
- **The NOR flash command driver 0x0C002A84–0x0C002F33**: a lone `rts/n` at 0x0C002A84, the
  driver code 0x0C002A86–0x0C002F11, and its literal pool 0x0C002F12–0x0C002F33 (0x20000AAA,
  0x20000554 and pointers to its variables at 0x0C2A00xx). It implements sector erase, chip
  erase, word program and 512-byte buffer program, using the AMD unlock sequence 0xAA →
  0x20000AAA, 0x55 → 0x20000554, with base 0x20000000 (literal at 0x0C002D4C). It is dead
  code: no aligned word anywhere in the image holds an address in 0x0C002A80–0x0C002F33, and
  no `bra`/`bsr`/`bt`/`bf` outside it lands in it. Any call into it could erase the flash that
  holds the TFT loader, which is the only unrecoverable failure identified in §6.3. [verified
  code and reference census]
- **The non-cached CS0 window 0x20000000–0x23FFFFFF**, where that driver writes: a patch must
  not make a PC-relative `mov.l` load a value in this range. The build checks literals, not
  every word, because ordinary instructions (`0x20xx`–`0x23xx`: `mov.l Rm,@Rn`, `tst`, `and`,
  `or`...) form aligned words in this range thousands of times. Outside the driver, live code
  loads 0x20000000 only as a **bit mask** (`tst r1,r2` at 0x0C06CFE8 and 0x0C06D166, literal at
  0x0C06D1A8), never as an address. A patch that needs that mask must build it another way
  (for example `mov #1,Rn` and shifts). [verified]
- **Pointers or branches into the driver**: a patch must not leave an aligned word, a
  `mov.l` literal or a `bra`/`bsr`/`bt`/`bf` (with or without `/s`) that points into
  0x0C002A84–0x0C002F33. The branch rule is conservative: data that happens to decode as such
  a branch is refused too and must move. [verified driver range]

The cached CS0 window 0x00000000–0x03FFFFFF (§6.4 item 3) is not a refused literal target.
Small constants (sizes, masks, counts) are literals in that range all over the code, so
refusing it would block ordinary patches. A NOR flash ignores plain writes: only the
unlock-and-command sequence the driver issues can erase or program it [inferred, AMD
command-set NOR behaviour]. That driver and its command addresses are refused above. A
patch that builds such a sequence itself would be caught in review, not by the build.

These checks catch accidental references only. They cannot see an address computed at run
time, so every TFT patch is still reviewed by hand. SH-2A `movi20`/`movi20s` cannot reach
either target (their range ends below 0x08000000). [verified, SH-2A encoding]

The image has no whole-image checksum and TFW sends it unchanged, so the build changes only
the patched bytes; the file size (0x2A0010) never changes. [verified, §6.2]

## 13. Waterfall and trace patch sites, TFT V02-00 [verified]

The facts `patches/tft-waterfall/` relies on. Every address and byte below was read from the
stock image `TFT_AH067M_V02-00.bin` (SHA-256 `7df2119c…4582fd4`) and its disassembly.
[verified]

**Renderer 0x0C0159E0** (called by the IRQ1 ISR once per sweep point):

| address | bytes | instruction | role |
|---|---|---|---|
| 0x0C0159E0 | `4d f0` | `movmu.l r13,@-r15` | saves r13, r14 and PR |
| 0x0C0159E2 | `6e 53` | `mov r5,r14` | r14 = point index |
| 0x0C0159E4 | `6d 43` | `mov r4,r13` | r13 = sample array (0x0C2A0084) |
| 0x0C0159E6–ED | `64 d3 65 e3 b0 12 00 09` | `mov r13,r4; mov r14,r5; bsr 0x0C015A12; nop` | full-height spectrum painter |
| 0x0C0159EE–F5 | `02 6a d7 2d 22 79 42 6a` | `sts fpscr,r2; mov.l (0xFFE7FFFF),r7; and r7,r2; lds r2,fpscr` | FPSCR fix-up |
| 0x0C0159F6–0x0C015A05 | | the same for the half-height painter 0x0C015C54, then the fix-up | |
| 0x0C015A06–0D | | `mov r13,r4; mov r14,r5; bsr 0x0C015E98; nop` | waterfall painter |
| 0x0C015A0E | `4d f4 00 6b` | `movmu.l @r15+,r13; rts/n` | restores r13, r14, PR |

Nothing branches into 0x0C0159E8–0x0C015A05 from outside (branch census). The patch replaces
0x0C0159E6–ED with `mov.l @(literal),r3; jsr/n @r3; nop; .long hook` (0x0C0159E4 is kept as
it is). The hook calls both spectrum painters itself, does both FPSCR fix-ups, and jumps to
0x0C015A06, so the waterfall painter still runs on the raw samples. [verified]

**Spectrum painters 0x0C015A12 and 0x0C015C54** read the sample once, `mov.b @(r0,r4),r2` with
r0 = index (0x0C015A1E, 0x0C015C60), and then overwrite r4 (`mov #33,r4` at 0x0C015A26,
0x0C015C68). So giving them a different array in r4 changes only the value they draw.
[verified]

**Waterfall painter 0x0C015E98:**

- It stores the sample as a byte at `@(4,r15)` (0x0C015EAA). The palette base goes in r12,
  chosen by the low nibble of settings byte 15, from the literal pool: 0x0C015FD8 (nibble 1),
  0x0C015FDC (2), 0x0C015FE0 (3), 0x0C015FE4 (4), 0x0C015FE8 (5), 0x0C015FEC (6), 0x0C015FF0 (7),
  and 0x0C015FF4 (0, other values, or no settings record). The stock values are 0x0C0E4628 +
  0x54·(n−1) and 0x0C0989CC. These literals are loaded only by this switch. [verified]
- The index block 0x0C015F88–0x0C016037 computes `|clamp(floor(29v/255)−1, 0, 28) − 28|`
  through the variable 0x0C31CE78, then `shll` gives the byte offset in r0. At 0x0C016038,
  `mov.w @(r0,r12),r4` loads the colour. 0x0C015F88 is entered only from 0x0C015F36 (`bt`),
  0x0C015F4A (`bt`) and by falling through from 0x0C015F86. No branch from outside lands in
  0x0C015F8A–0x0C015FC3. 0x0C31CE78 is referenced only inside this painter (six loads).
  From 0x0C01603A on, the painter reloads every register it uses (r1, r2, r5, r6, r7) except
  r4 (the colour), r12 and r13. [verified]
- The patch overwrites 0x0C015F88–0x0C015FBB with its own index code. That code ends with
  `bra 0x0C016038` and has its own literal. It leaves the stock literal pool at 0x0C015FC4 and
  after unchanged, except for the 8 palette pointers above. [verified bytes]

**Free pad 0x0C001174–0x0C001FFF:**

- All 3724 bytes are zero.
- No aligned word in the image points into the pad, and no PC-relative `mov.l`, `mov.w` or
  `mova` loads from it.
- No branch lands in it. Two halfword pairs, at 0x0C0023D4 and 0x0C00252C, decode as `bra`
  into the pad. They are not code: each is the literal 0xAAAAAAAB (the divide-by-3 constant),
  loaded by `mov.l` at 0x0C0022CA and 0x0C002424.
- The patch uses it as follows:
  - hook code at 0x0C001180–0x0C001213;
  - 8 palettes of 64 RGB565 words at 0x0C001400–0x0C0017FF;
  - a state block at 0x0C001800–0x0C001B03:
    - settings bytes 0–3;
    - a u16 accumulator per point at +4;
    - the drawn trace (u8 per point) at +0x204.

  The state starts zero because the pad is zero in the image. [verified: zero bytes and
  reference census. That the loader copies these bytes to SDRAM is inferred, as for the whole
  image, §6.1]

**Point index range:** the hook only uses its state when the index is below 256. At 256 or above it
draws the raw sample. The sweep has 201 points (§2.1). [verified code; the bound is our own guard]

## 14. Full 10-bit samples, TFT V02-00 [verified]

The facts D8.4 (`patches/tft-waterfall/`) relies on, read from the stock image
`TFT_AH067M_V02-00.bin` (SHA-256 `7df2119c…4582fd4`) and its disassembly. [verified unless
tagged]

**The two getters read the same register.** Both take the channel in r4 and load the halfword
at `0x3C0C0000 + 2·r4` (literal 0x0C002548):

| getter | after the load | returns |
|---|---|---|
| 0x0C0024F0 (8-bit) | `extu.w`; `shad #-8`; `and #255` | `(u >> 8) & 0xFF` |
| 0x0C00250A (10-bit) | `extu.w`; `shad #-6`; `and #1023` | `(u >> 6) & 0x3FF` |

So for the same conversion `((u >> 6) & 0x3FF) >> 2 == (u >> 8) & 0xFF`: the top 8 of the
10-bit value is exactly the stock sample. Neither getter has side effects.

**Scope ISR 0x0C00348C** (vector at 0x0C000D00):

- `mov #1,r4` (0x0C00349E); `mov.l 0x0C0034D8,r3` (0x0C0034A0, literal 0x0C0024F0);
  `jsr/n @r3`; `mov r0,r2`.
- It stores `extu.b` of the result at `0x0C2A0084[idx]`, idx from 0x0C3747E4.
- It calls the renderer 0x0C0159E0(array, idx) with the **same** idx, then increments idx.
- After the call the ISR reloads r1, r2, r3, r4, r5, r6 and r7 before using them; only r0
  carries the result.
- The literal word 0x0C0024F0 occurs twice in the image: 0x0C0034D8 (this ISR) and
  0x0C015008 (loaded at 0x0C014EC6, `mov #0,r4`, another channel, left stock). Only the
  `mov.l` at 0x0C0034A0 loads 0x0C0034D8, and no aligned word in the image points at it.

**Pairing.** The renderer 0x0C0159E0 is called only from the ISR (0x0C0034C2), and the
waterfall painter 0x0C015E98 only from the renderer (`bsr` at 0x0C015A0A). The painter keeps the
point index in r13 (`mov r5,r13`, 0x0C015EA0) and the sample at `@(4,r15)`. So when the painter
runs, the last sample the ISR read is the one it draws. The patch still checks this: the window
routine uses the kept 10-bit value only if its top 8 bits equal the painter's sample, and
`4 · v` otherwise.

**Painter call site.** The painter's prologue `movmu.l r12,@-r15` saves r12–r14 and PR, and it
already calls 0x0C019D02 with `jsr/n`, so a further `jsr/n` at 0x0C015F88 is safe. The routine
leaves r12, r13 and r14 alone and returns the palette byte offset in r0. Since D8.3 the code
from 0x0C015F94 to 0x0C015FC3 is no longer reached; the patch leaves those stock bytes as they
are.

**Patch layout (D8.4):**

- ISR literal 0x0C0034D8 → sampler wrapper 0x0C001220–0x0C001237. The wrapper calls
  0x0C00250A, stores the u16 at 0x0C001B04 and returns `v10 >> 2`.
- Waterfall index 0x0C015F88–0x0C015F93 → `jsr` to the window routine 0x0C001240–0x0C00128B,
  then `bra 0x0C016038`.
- The window is `clamp(((w − 4·ref) · (16 + k)) >> 8, 0, 63)`, with ref and k in settings
  bytes 0 and 1. With k = 0 it equals D8.3's `clamp((v − ref) >> 2, 0, 63)` for every ref. The
  window spans `4096 / (16 + k)` 8-bit counts: 256 at k = 0, 16 at k = 240.
- **k encoding change:** D8.3 used `64 + k` on the 8-bit sample. The bench overlay's
  128-count window is now k = 16, not 64.
- 0x0C001B04 is in the zero pad, past the D8.3 state block (§13), and nothing in the image
  refers to it.

**Cost per sweep point** [counted from the code; the bench measures the time]: the wrapper
adds 8 instructions and a call in the ISR. The window routine is 33 instructions against
about 25 in the stock index block it replaces, which ran on every point too.

**Why only the waterfall** [inferred]: the spectrum painters draw at most 59 px from the sample,
so 10 bits add nothing visible to the trace. The sample array, the trace hook and both spectra
keep the stock 8-bit value, so a full-range window draws exactly what D8.3 drew.

## 15. Settings from MAIN (frame 0x21 bytes 0x62–0x64), TFT V02-00 [verified]

D8.3 item 4, TFT side. Read from the stock image (SHA-256 `7df2119c…4582fd4`) and its
disassembly. [verified unless tagged]

**Where the bytes land.**

- Frame 0x21 is copied by 0x0C01A00A:
  - bytes 1–81 go to 0x0C31CF78 (`mov #81,r6` at 0x0C01A15A);
  - bytes 82–100 go to **0x0C31CFC9**, 19 bytes (`add #82` at 0x0C01A166, `mov #19,r6` at
    0x0C01A176).
- The 'p' path does the same at 0x0C01A390/0x0C01A3A0.
- Frame byte 0x52 is record byte 0, so frame bytes **0x62, 0x63 and 0x64 are record bytes 16,
  17 and 18, at 0x0C31CFD9–0x0C31CFDB**.
- The accessor 0x0C019D02(33) copies those 19 bytes to 0x0C31D920 and returns that pointer
  (`rtv/n r5`). It never returns 0 for ID 33.
- 0x0C019C74, called at 0x0C01A82E in the MAIN-link set-up, clears the record. It calls the
  fill routine 0x0C01E22C with r4 = 0x0C31CFC9, r5 = 0 and r6 = 19 (0x0C019CA8–0x0C019CB6).
  Until MAIN's first frame the three bytes therefore read 0. [verified code; that the set-up
  runs once at start-up is inferred]
- No stock code reads record bytes 16–18 (§4.2, inferred there; nothing in this patch relies on
  that beyond "a stock TFT ignores them").

**When the copy runs.**

- The renderer keeps the point index in r14 (`mov r5,r14`, 0x0C0159E2).
- The ISR's index 0x0C3747E4 is cleared only at 0x0C003470, at sweep start; the scope ISR
  increments it.
- So "r14 = 0" happens once per sweep, before point 0 is drawn.

**Patch (TFT side of item 4).**

- The renderer's hook literal now points at a refresh routine (0x0C001290–0x0C0012BB).
- When r14 = 0 and settings byte 3 is 0, the routine copies 0x0C31CFD9–0x0C31CFDB into
  settings bytes 0–2. It then jumps to the D8.3 trace hook (0x0C001180) as before.
- It uses only r0, r6 and r7, which the hook sets before reading them.
- The ISR reads the record without a lock, as the stock painters already do per point through
  the accessor. A frame arriving mid-copy could mix old and new bytes for one sweep [inferred,
  harmless: the next sweep corrects it].

**Encoding (frame bytes = settings bytes):**

| byte | meaning | 0 means |
|---|---|---|
| 0x62 / settings 0 | `ref`, reference level in 8-bit detector counts | window starts at 0 |
| 0x63 / settings 1 | `k`, window span `4096 / (16 + k)` counts (D8.4) | full range |
| 0x64 / settings 2 | trace mode: 0 raw, 1 averaged, 2 peak-hold, 3–255 raw | raw, the stock trace |
| settings 3 | build-time lock: non-zero keeps bytes 0–2 as built (bench overlays) | follow MAIN |

**Trace-mode encoding change from D8.3 item 3:** item 3 had 0 averaged, 1 peak-hold, 2+ raw.
Now 0 is raw, so a stock MAIN (zeros) gives the stock trace. The trace hook changed two
compares (`cmp/eq #1` for averaged and `cmp/eq #2` for peak-hold). Its branch offsets are
unchanged.

## 16. Frame bytes 0x62–0x64 on MAIN V02-07 (item 4, MAIN side) [verified unless tagged]

Read from the decoded stock MAIN V02-07 and its disassembly. The MAIN patch set is not built
yet: it needs MAIN `[[section]]` support (WS7 PR #46).

**The hook site.**

- The scope bytes come from 0x2F8C2. The frame-0x21 builder 0x2F8AE falls into it, and the 'p'
  builder 0x2F93C calls it (`jsr @0x2F8C2` at 0x2F952).
- 0x2F8C2 writes byte 0x52 (only `bset #6`), the span, three frequencies and the colours with
  `mov.b …,@er2+`.
- It ends `inc.l #1,er2` (0x2F936, `0B 72`), `inc.l #2,er2` (0x2F938, `0B F2`), `rts`
  (0x2F93A). So bytes 0x62–0x64 keep the zeros the clear routine left (0x2CB7C for 0x21,
  0x2CB88 for 'p').
- After the return the 'p' builder uses er2 as its write pointer and copies the 19 scope bytes
  to the shadow 0xFF26F4. Only er2 (+3) must survive; er0 is already clobbered by 0x2F8C2.
- Planned patch:
  - 0x2F936 `0B 72 0B F2` → `5E 03 E2 00` (`jsr @0x3E200:24`);
  - at 0x3E200, three `mov.b @0xFFB469+i:32,r0l; mov.b r0l,@er2+`, then `rts`. That is 32
    bytes, `6a2800ffb469 01736ca8 … 5470`, assembled with binutils 2.43.1.
- One patch covers frames 0x21 and 'p'. A changed value changes the 19 compared bytes, so the
  sender resends by itself (§4.1).

**The RAM bytes 0xFFB469–0xFFB46B (EEPROM 0x27E–0x280).**

- **No reference.** No absolute operand or 32-bit literal in the image equals 0xFFB465–0xFFB46D;
  the byte census finds none. Every per-item base address loaded into a register lies elsewhere.
  The neighbours are 0xFFB464 (a 4-byte `mov.l er0`, 0x70AA, saved as EEPROM 0x279–0x27C)
  and 0xFFB46E/0xFFB46F (outside the menu block).
- **Block operations that cover them:**
  - 0x8420/0x8434 save and load the whole 200-byte menu block 0xFFB3A6 ↔ EEPROM 0x1BB, so the
    values persist;
  - the default image ROM 0x74FF–0x7501 is `00 00 00`, so a reset gives 0, which means stock
    behaviour;
  - 0x98A zeroes RAM at boot, before the EEPROM load.
- **The indexed walks from 0xFFB3A6 (0x150AC, 0x15116, 0x1522C)** only ever read the first few
  bytes:
  - 0x15116 (inside 0x150FA) sums bytes from offset 0 until the sum exceeds a value below
    0x63. Its count is the bound for the other two walks.
  - 0x150AC reads at most 5 bytes (it runs only when that count is ≤ 5).
  - 0x1522C reads at most 6 bytes when called from 0x1518C (count + 1 below 7) or 0x2BD48
    (count below 6). From 0x151E6 it reads up to count − 1, so it too is bounded by the
    0x15116 walk.
  - The default bytes 0–4 are `13 14 14 14 14` (sum 0x63), so the walk stops by offset 4.
    [verified for the defaults]
  - Reaching offset 0xC3 (0xFFB469) would need bytes 0–194 to sum below 0x63. [inferred
    impossible: the five leading bytes look like widths summing to 99]
- **Caveat** [unverified]: a radio that once ran a third-party MAIN might hold non-zero bytes at
  EEPROM 0x27E–0x280. The TFT treats every value safely (any ref/k is just a window; modes ≥ 3
  are raw), and a menu reset or a later menu edit fixes them.
- **Allocation (to be recorded in WS7's registry in `analysis/main/menu.md` once it exists):**
  - 0xFFB468 / EEPROM 0x27D is WS7's extended-TX flag;
  - 0xFFB469–0xFFB46B / 0x27E–0x280 are WS8's ref, k and trace mode;
  - code 0x3E000–0x3E1FF is WS7's, and 0x3E200–0x3E2FF is WS8's.
