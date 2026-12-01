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
  - The receiver lives in a TFT boot ROM or loader that is not in this image. The TFT-side check was
    not located [unverified].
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

- **RTOS and graphics library:**
  - No RTOS or graphics-library signatures [verified absence of strings and known kernel patterns].
  - It looks like a bare-metal main loop plus ISRs [inferred].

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
   - It reads channel 1 via 0x0C0023F0. That routine smooths the reading with a 6-sample boxcar
     (5 history samples plus the current one, ×0xAAAAAAAB = ÷6) and **keeps only the top 8 of the 10
     ADC bits** [verified]. An unused 10-bit getter exists at 0x0C00250A [verified].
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
     - At x = 0 it scrolls 28 rows of 598 bytes down by one row with memmove (0x0C01DEFC) in the
       buffer at 0x0C3146B8.
     - It maps v × 29 / 255 to a 29-step palette index and writes one RGB565 pixel per point
       [verified].
   - Colour selection comes from the settings record fetched by 0x0C019D02(33): the high nibble picks
     the spectrum colour and the low nibble the waterfall colour [verified code; field meaning
     inferred].
5. **Waterfall palettes** (RGB565, 42 entries, 0x54 bytes apart) [verified data]:
   - default at 0x0C0989CC;
   - 7 more at 0x0C0E4628 … 0x0C0E4820;
   - the last is a red→yellow→green→cyan→blue rainbow, which is the MULTI colour [inferred].

   That gives 8 palettes in total, matching the 8 colours in the menu. Each is a monotonic ramp,
   white at the top.
6. **No peak hold, max-hold or trace averaging** beyond the 6-sample ADC boxcar was found
   [inferred: none seen in the painters].
7. **Rate:**
   - The display width is 299 px, but MAIN takes 201 steps per sweep [verified both]. How the x
     index relates to the step index (scaling or a partial width) is not resolved [unverified].
   - Sweep time is 201 × dwell × the MAIN tick, and the tick period is unknown [open].
   - Each point is an 8-bit value delivered in hardware (IRQ1 plus ADC), not over a serial link.

### 3.4 Summary

The chain runs:

1. MAIN steps the synthesiser LO 201 times and pulses IRQ1 once per step.
2. On each pulse the TFT samples the detector with its ADC: 10 bits, 6-sample smoothing, keeping 8
   bits.
3. The TFT draws one column into the spectrum buffer (59 px or 29 px high).
4. On the waterfall it adds one pixel per point and scrolls 28 rows per sweep.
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

Calibration note: service item "01-15 SCOPE" sits in the VCO-adjust group. It is a scope LO alignment
and is **dangerous**; none of the above should touch it.

## 5. Open questions

- Synthesiser chip and the exact units of the tuning word.
- MAIN tick period and therefore sweep time and update rate.
- How x maps between 201 steps and 299 px.
- Which TFT SCIF is the MAIN link, and where the TFT parses frame 0x21.
- TFT-side flash/update checksum (in boot ROM?).
- Exact SH-2A part number.

## 6. Scripts (analysis/tft/scripts) and outputs (out/, git-ignored)

- `sh_dis.py`, `sh_scan.py`: capstone helpers. Superseded because capstone 5.0.7 segfaults on some
  SH-2A 32-bit opcodes.
- `pcrel_census.py`: census of PC-relative literals over objdump output.
- `periph_census.py`: raw I/O-address census (noisy).
- `find_palettes.py`, `find_ramps.py`: colour-ramp search. They found nothing; the palettes were found
  through code references instead.
- `tfw_dotnet_dump.py`: .NET metadata dump of the flasher.
- Main disassembly: GNU objdump 2.43.1 (sh-elf), with
  `-b binary -m sh2a -EB --adjust-vma=0x0C000000`, written to `out/tft_sh2a.dis`.
