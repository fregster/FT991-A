# FT-991A TFT (display) firmware and scope pipeline

Static analysis only. Input: `TFT_AH067M_V02-00.bin` from the official Yaesu download, plus the
flasher `TFW.exe`, which was decompiled with ILSpy and never run. MAIN references are to stock
V02-07 (`analysis/main/out/stock.bin`). Every claim carries a tag: **verified** (read directly from the
code or data), **inferred** (strong reasoning from the code), or **unverified** (a guess).

## 1. Container and flashing

- **Raw flat image** [verified]:
  - no header, and not obfuscated with the KEY;
  - the vector table is at offset 0;
  - size 0x2A0010; last non-zero byte at 0x29FCF7;
  - SHA-256 `7df2119c…4582fd4`.
- **Flasher** `TFW.exe` ("TFW V01-01", C++/CLI) [verified from decompiled source]:
  - Sends the file unmodified at 115200 baud, 8N2.
  - Frame layout: `STX(02) CMD LEN [offset32be + ≤246 data] ETX(03) SUM8`. SUM8 is the 8-bit sum of
    every preceding byte.
  - Commands:

    | code | meaning |
    |---|---|
    | 0x11 | mode |
    | 0x12 | data |
    | 0x13 | write |

  - Responses:

    | code | meaning |
    |---|---|
    | 0x81 | mode OK |
    | 0x82 | data ACK |
    | 0x83 | write started |
    | 0x14 + idx32 | resume from index |
    | 0x15 | done |
    | 0xFF | error |

- **Checksum:**
  - The per-frame SUM8 is the only checksum on the PC side. There is no whole-image CRC [verified].
    TFW never reads back [verified, decompiled source].
  - The receiver is **not in this image**: no handler for 0x11/0x12/0x13, and the NOR driver at
    0x0C002A86–0x0C002F10 (AMD command set, base 0x20000000, 128 KB sectors) is dead code with no
    pointer to it [verified]. It lives in a separate TFT loader in CS0 flash that also sets up
    SDRAM and the display and copies this image to 0x0C000000 [inferred, strong]. The SH7264 boot
    ROM is not it (that ROM boots only from serial flash or NAND) [inferred].
  - After the 0x13 write command, 0x14 replies drive TFW's progress bar, so 0x14 is most likely
    write progress rather than only "resume" [inferred].
  - Update mode is entered by MAIN (F + BAND + MODE at power-on; MAIN resets the TFT and bridges
    USB to the TFT link at 0x2FEF0) [verified MAIN code]. Recovery and the bench procedure are in
    `display_options.md` §6.
  - Acceptance test (any checksum validates): **the algorithm is known, but it has not been validated
    against a captured frame.**

## 2. Architecture

- **CPU:**
  - Renesas SH-2A with FPU, big-endian [verified]: movi20, jsr/n, rts/n, rtv/n, movmu and FPSCR
    operations decode correctly and consistently.
  - The part is SH7262/SH7264 class [inferred from the vector numbers and peripheral addresses].
  - The exact part number is unverified.
- **Memory map:**
  - Reset PC 0x0C000800, SP 0xFFF80400 [verified]. Load/link address 0x0C000000 (SDRAM, CS3)
    [verified: all absolute pointers are consistent].
  - Code is about 0x0C000000–0x0C070000. Most of the rest is RGB565 artwork using the colour key
    0xF81F [verified].
  - Renesas SHC `_INITSCT` [verified]: .data ROM 0x0C260920–0x0C2A0010 is copied to RAM 0x0C3747E0;
    BSS is 0x0C2A0010–0x0C3747E0. The init routine is at 0x0C01DD4C and its tables at 0x0C26090C.
  - The image contains no UI strings: text arrives from MAIN [verified absence; source inferred].
- **Peripherals in use** [inferred from the SH7264 map]:

  | block | address | notes |
  |---|---|---|
  | BSC | 0xFFFC0000 | |
  | CPG/WDT | 0xFFFE0000 | |
  | INTC | 0xFFFE0800 | |
  | DMAC | 0xFFFE1000 | |
  | PFC/ports | 0xFFFE38xx | |
  | MTU2 | 0xFFFE4000 | |
  | CMT | 0xFFFEC000 | tick on vector 175 |
  | VDC3 | 0xFFFF2000 | |
  | RSPI0/1 | 0xFFFF8000 / 0xFFFF8800 | RSPI1 is TX-only, a 64 × 16-bit queue, probably panel control |
  | ADC | 0xFFFF9800 | vector 206 |
  | SCIF0/2/3 | | generic driver; descriptor table at .data 0x0C260928 |
  | on-chip RAM | 0x3C0C0000 | non-cached mirror |

- **Display** (details in `display_options.md` §1):
  - 320 × 240 RGB565 [verified: 153 600-byte frame copy, 320-pixel stride].
  - Display buffers 0x3C000000 and 0x3C040000, compose buffer 0x3C080000 (on-chip RAM, non-cached
    mirror) [verified addresses]; flip on the VDC3 interrupt 0x0C003036 [inferred].
  - The application touches only the VDC3 layer control words 0xFFFF2800/0xFFFF3000 and the
    flag 0xFFFF3804; panel timing, layer format and SDRAM are set up before it runs [verified
    absence; inferred owner: the loader].
- **RTOS and graphics library:**
  - No RTOS or graphics-library signatures [verified absence of strings and known kernel patterns].
  - It looks like a bare-metal main loop plus ISRs [inferred].
- **Text fonts:** pre-rendered 8-bit anti-aliased bitmap fonts in .data, one 256-entry glyph
  table per size, selected by size in the font driver 0x0C05B67E; a byte without a glyph draws
  the space glyph. Font 4 (12 × 15) lacks `;` and `< > [ \ ] ^ _ { | ~` and the backtick [verified]. Details
  and the header text field: `cw_text_facts.md`.

## 3. Scope and waterfall pipeline

### 3.1 MAIN side (H8SX) [verified unless tagged]

- **Settings:**
  - waterfall flag: bit 7 of 0xFFB445;
  - span index: low nibble of 0xFFB448;
  - colours: 0xFFB44A.
- **Span lookup 0x2C2FE**, with three tables indexed by span 0–7:
  - span in kHz: 5, 10, 20, 50, 100, 200, 500, 1000;
  - step: 56 … 11102;
  - start word.

  The units are about 2.22 per Hz [inferred], with step = span/200.
- **Menu clamps:**
  - Increment at 0x173B8 clamps the index to ≤7. Decrement at 0x17F6E clamps it to ≥3.
  - So **5/10/20 kHz exist in the tables but the menu locks them out** [verified].
- **Sweep state machine 0x2BFD4:**
  - 201 steps (0xC9).
  - The tuning word 0xFF997A moves down by one step each time.
  - Each word is written to a **bit-banged serial synthesiser** (register 0x22 plus 3 bytes, routine
    0x2A2B0). The chip is unidentified.
  - The dwell counter 0xFF9982 runs on the main-loop tick 0xFF23FA. That tick comes from the timer
    ISR at 0x3232A; its period is unknown.
  - Each step pulses port 0xFFFF5E bit 2. The sweep-active gate is 0xFFFF5A bit 7.
  - ±0x1A04 (about 3 kHz) offset depending on mode flags.
  - Spans of 500 kHz and above take an extra pre-offset.
- **Config to the TFT:**
  - Frame 0x21, built at 0x2F8AE, carries: the waterfall flag, span in kHz, centre and marker
    frequencies, and the colour byte.
  - The link is SCI5 at 115200 8N2 with a trailing 8-bit sum. It is change-driven: unchanged frames
    are not resent.
  - **No MAIN frame carries spectrum data** [verified for the frame builders examined].

### 3.2 Analogue path [inferred, strong]

- A scope detector, the output of a log amplifier behind the swept LO, feeds **TFT ADC channel 1**.
- MAIN does not digitise the trace. The **DSP is not in the scope path**.
- The step pulse reaches TFT IRQ1, and the gate reaches the TFT port pin 0xFFFE391B bit 7.

### 3.3 TFT side

1. **ADC ISR (vector 206, 0x0C002224)** copies ADDRA–D into 0x3C0C0000 [verified].
2. **IRQ1 ISR (vector 65, 0x0C00348C)**, one interrupt per sweep step:
   - It only acts while the gate is active.
   - It reads channel 1 via **0x0C0024F0, a raw getter returning the top 8 of the 10 ADC bits**
     (`>> 8`) [verified, call at 0x0C0034A0]. **Correction:** earlier notes said it went through
     the 6-sample boxcar at 0x0C0023F0; that routine has no caller (no literal-pool or `bsr`
     reference), so the scope sample is not smoothed [verified]. The 10-bit getter 0x0C00250A is
     used only by the touch-panel readers 0x0C01CFC4/0x0C01D084/0x0C01D192 [verified callers;
     touch role inferred].
   - It stores the byte at `0x0C2A0084[idx]` and calls the renderer 0x0C0159E0(array, idx)
     [verified].
3. **MTU2 ISR (vector 187)** resets idx to 0 at each sweep start [verified].
4. **Renderer 0x0C0159E0** calls three column painters for each point [verified]:
   - **0x0C015A12, the full-size spectrum:**
     - 59 px high; level = v × 59 / 255;
     - per-colour fill bitmaps at 0x0C08B4B4 (default) and 0x0C08D000 … 0x0C09587C (6 colours);
     - pixels equal to the 0xF81F colour key are transparent;
     - written into a 299-px-wide buffer (stride 598 bytes) at 0x0C374888;
     - x is held in 0x0C31CE6C and wraps at 299.
   - **0x0C015C54, a half-height (29 px) spectrum:** same scheme; colour tables at
     0x0C0E3F80 … 0x0C0E69BC; buffer 0x0C318A76 [verified]. Probably the compact or split layout
     [inferred].
   - **0x0C015E98, the waterfall:**
     - At idx = 0 it scrolls the buffer at 0x0C3146B8 down one row with 28 memmoves of 598 bytes
       (0x0C01DEFC), so the waterfall is **29 rows** (0–28) [verified].
     - Index `i = clamp(round(29·v/255) − 1, 0, 28)`, colour `palette[|i − 28|]`, so palette[0]
       (white) is the strongest signal; one RGB565 pixel per point [verified].
   - **All three painters write a second, identical column when the point index is odd**, so 201
     points span 301 columns (1.5 px per step) and x wraps at 299 [verified code]. This resolves
     the 201 → 299 question.
   - Colour selection comes from the settings record fetched by 0x0C019D02(33): the high nibble picks
     the spectrum colour and the low nibble the waterfall colour [verified code; field meaning
     inferred].
5. **Waterfall palettes** (0x54 bytes apart) [verified data]:
   - each is **29 RGB565 colours, a 0x0000 word and a 24-byte image descriptor** (a 1 × 29
     image; earlier notes counted 42 entries by including the descriptor);
   - default (BLUE) at 0x0C0989CC; GRAY, GREEN, ORANGE, PURPLE, RED, SKY BLUE and MULTI at
     0x0C0E4628 + 0x54·k, in menu 118 order [verified order against the manual's list];
   - MULTI is a red→yellow→green→cyan→blue→black rainbow; the others run white → hue → near
     black.

   That gives 8 palettes in total, matching the 8 colours in the menu. Only the waterfall painter
   references them.
6. **No peak hold, max-hold or trace averaging** was found, and the ADC sample is not smoothed
   either [inferred: none seen in the painters; the boxcar routine is unused, verified].
7. **Rate:**
   - The display width is 299 px and MAIN takes 201 steps per sweep [verified both]; odd steps are
     drawn twice (item 4 above) [verified].
   - Sweep time is 201 × dwell × the MAIN tick. The tick is 1 ms [inferred, strong: the MAIN TX
     timeout reloads 6000 per minute on a 10-tick gate; see `display_options.md` §8]; the dwell
     value is still open.
   - Each point is an 8-bit value delivered in hardware (IRQ1 plus ADC), not over a serial link.
8. **The bar meter is analogue too** [inferred, strong]: MAIN writes the selected meter value to
   its D/A (DA0, 0xFFFF68) every 10 ticks, and the TFT reads ADC channel 0 with 0x0C0024F0 at
   0x0C014EC4 into 0x0C31CEA4 (peak-hold logic at 0x0C01504E). No serial frame carries meter
   values. See `display_options.md` §8.

### 3.4 Summary

The chain runs:

1. MAIN steps the synthesiser LO 201 times and pulses IRQ1 once per step.
2. On each pulse the TFT reads the detector from its ADC: one 10-bit conversion, top 8 bits kept,
   no smoothing.
3. The TFT draws one column into the spectrum buffer (59 px or 29 px high).
4. On the waterfall it adds one pixel per point and scrolls the 29-row buffer once per sweep.
5. Separately, a UART frame 0x21 carries the scope settings from MAIN.

## 4. Improvement candidates (ranked)

| # | candidate | where | effort | limiting factor |
|---|---|---|---|---|
| 1 | Unlock the 5/10/20 kHz spans | MAIN: clamp at 0x17F6E, plus the menu/EX 116 range | low (byte patch) [inferred] | synthesiser step granularity is fine (~0.45 Hz/unit). The detector bandwidth may smear narrow spans [unverified], and the TFT axis labels need checking |
| 2 | Keep 10-bit ADC resolution and add scaling/reference-level control | TFT 0x0C0023F0 and painters | low–medium | the display height of 59/29 px makes the gain small. Mainly useful for auto-level/offset |
| 3 | Peak-hold / averaging / max-hold traces | TFT painters (per-column history buffer) | medium | TFT CPU and RAM headroom is ample [inferred]. Needs a UI toggle (a new menu field via MAIN) |
| 4 | Better or extra waterfall palettes and gamma | TFT data at 0x0C0E4628.. (in place) | low | none significant: palettes are plain data. Contrast mapping (v×29/255) could be made non-linear |
| 5 | Faster sweep (shorter dwell) | MAIN 0xFF9982 reload | low code, unknown risk | synthesiser lock time and detector time constant. Tick period unknown |
| 6 | Trace over CAT (new read command) | MAIN can't see the samples; would need TFT→MAIN return path | high | the trace exists only on the TFT. Needs the TFT TX path to MAIN, plus a new frame |
| 7 | More points per sweep (201 → 299 to match the width) | MAIN 0xC9 count, step table; TFT x mapping | medium | step table rescale, sweep time, TFT index semantics (open) |

This list is superseded by the ranked table and selection in `display_options.md` (WS8 D8.1),
which adds MAIN-data display options and corrects item 4 (palettes are 29 colours) and item 7
(the 201 → 299 mapping is resolved).

Calibration note: service item "01-15 SCOPE" sits in the VCO-adjust group. It is a scope LO alignment
and is **dangerous**; none of the above should touch it.

## 5. Open questions

- Synthesiser chip and the exact units of the tuning word.
- MAIN tick period: 1 ms [inferred, strong]; the sweep dwell value, and so the sweep time, is still
  open.
- ~~How x maps between 201 steps and 299 px~~: resolved (odd steps drawn twice).
- ~~Which TFT SCIF is the MAIN link, and where the TFT parses frame 0x21~~: resolved, see
  `display_options.md` §4.2 (SCIF channel 2, parser 0x0C01AF78, length table 0x0C0F4EE0).
- TFT-side update checksum: not in the application; the loader is not in the `.bin`
  (`display_options.md` §6).
- Exact SH-2A part number (1 MB on-chip RAM suggests SH7264, inferred).
- Panel interface width and the loader's VDC3 set-up.

## 6. Scripts (analysis/tft/scripts) and outputs (out/, git-ignored)

- `sh_dis.py`, `sh_scan.py`: capstone helpers. Superseded because capstone 5.0.7 segfaults on some
  SH-2A 32-bit opcodes.
- `pcrel_census.py`: census of PC-relative literals over objdump output.
- `periph_census.py`: raw I/O-address census (noisy).
- `find_palettes.py`, `find_ramps.py`: colour-ramp search. They found nothing; the palettes were found
  through code references instead.
- `tfw_dotnet_dump.py`: .NET metadata dump of the flasher.
- `font_cover.py`: glyph coverage of the stock text fonts (`cw_text_facts.md` §2); `--show`
  prints glyphs as ASCII art to stdout only.
- `palette_mockup.py`: our own waterfall colour ramps (data, RGB565-quantised) rendered on
  synthetic data to a local PNG; reads no firmware. See `display_options.md` §2.6.
- Main disassembly: GNU objdump 2.43.1 (sh-elf), with
  `-b binary -m sh2a -EB --adjust-vma=0x0C000000`, written to `out/tft_sh2a.dis`.
