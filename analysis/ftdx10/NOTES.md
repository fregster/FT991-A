# FTDX10 firmware set (2024-02 bundle): static analysis for FT-991A porting

Static analysis only. Nothing from the firmware was executed, nothing was flashed, and no input
file was modified. Every claim is tagged **[verified]** (checked directly in bytes or code),
**[inferred]** (strong reasoning, not fully traced) or **[unverified]** (plausible, not checked).
Decoded images and full disassembly are in `out/` (git-ignored). The scripts in `scripts/` read the
untrusted inputs as data only; run them with `python3 -I`.

Inputs: `firmware/ftdx10/extracted/FTDX10_{MAIN_V0115,IFDSP_V0120,AFCPU_V0100,DISPLAY_V0106,SDR_V0100}.SFL`.

## TL;DR

- **Format.** The new `.SFL` is a 9-line, 64-byte-per-line text header (8 boxed `*` lines plus an ID line),
  followed by a body shifted with the **same 43-entry rolling key** as the FT-991A codec. `k` = 0 at file
  offset 0x240, with one step per byte, and CR/LF inside the body are encoded as ordinary bytes.
  The ID-line checksum is a **salted CRC-32 of the raw, still-encoded body**. **It validates for all 5 files.** [verified]
- **IFDSP is the same platform as the FT-991A DSP.** It is a TI C674x booted from a TI AIS image. Its two
  high-entropy blocks are byte-identical to the FT-991A's, 66 .cinit tables are byte-identical, and the
  MAIN→DSP parameter block has the same field offsets. FTDX10 IFDSP code can be compared directly with
  the FT-991A DSP. [verified]
- **DNR is the same 128-tap leaky-LMS line enhancer**, with these changes:
  - retuned tables for levels 1–8;
  - −10 dB input scaling and +10 dB make-up gain around the LMS;
  - a 15000-sample fast-adapt "kick" (24000 on the FT-991A);
  - half the fade-in rate.

  The third-party FT-991A "custom" DNR table is **the FTDX10 table with three entries missed**. [verified]
- **AF CPU** is a small Renesas RX (RXv2+, FPU) with ADC, DAC, an FFT library (16–8192 points) and
  sin/cos/atan2. It does not run the receive NR or EQ chain; the DNR is in the IFDSP. [verified: peripherals and
  tables; inferred: role]
- **Spectrum / 3DSS.** The IFDSP has **no FFT twiddle tables**, whereas the FT-991A DSP does. The PANEL CPU has
  none either. The SDR file is a **Xilinx Artix-7 XC7A50T bitstream**, which the PANEL CPU loads over SPI.
  So the scope spectrum is produced in the FPGA (direct-sampling path). **Not portable.** [verified: absence of
  tables, bitstream identity; inferred: FPGA produces the spectrum; unverified: FFT size]

## 1. Container format and checksum

### 1.1 Layout [verified]

| file offset | content |
|---|---|
| 0x000–0x1FF | 8 text lines × 64 bytes (CRLF included): `****`, title (`IFDSP FIRMWARE`, `PANEL CPU FIRMWARE`, `AF CPU FIRMWARE`, …), `[FILE NAME]`, `[PRODUCT NAME]`, `[FIRM VERSION] Vxx-yy`, `[DATE]`, `COPYRIGHT`, `****` |
| 0x200–0x23F | ID line, 64 bytes: `<2-char tag>`, decimal **file size**, 8 hex digits **checksum**, padded with spaces, CRLF |
| 0x240–EOF | body, encoded `enc = (plain + KEY[k]) mod 256`, `k = (offset − 0x240) mod 43` |

Points to note:

- `KEY` is the FT-991A key from `src/ft991a/sfl.py`.
- The body has **no line structure** at the container level. For S-record bodies, the CRLF bytes are encoded
  like any other byte, so `k` keeps running across them.
- This differs from the FT-991A `.SFL`, where only the S-record characters were shifted and line breaks were literal.

Tags and decoded body types:

| file | tag | body after key removal |
|---|---|---|
| MAIN V01-15 | `MC` | Motorola S-records (S0 `HEW     mot`, S1/S2, S9), CRLF. Image 0x00000–0x3F653, 259,668 bytes; all S-record checksums good |
| IFDSP V01-20 | `ID` | binary: Yaesu wrapper around a **TI AIS** boot script (§1.3) |
| AFCPU V01-00 | `AD` | Motorola S-records (S0 `AH_076H_mot`, S3, S7 entry 0xFFF8959B). Data at 0xFE7F5D00 (option-setting memory), 0xFFF80000–0xFFF9422F and 0xFFFFFF80–0xFFFFFFFF |
| DISPLAY V01-06 | `PC` | raw ARM binary, 3,373,532 bytes, linked at 0x20100000 |
| SDR V01-00 | `SR` | **one line of lowercase ASCII hex** (4,392,216 chars → 2,196,108 bytes): a 4-byte prefix `7cfe2858`, 0x101C bytes of 0xFF padding, then a Xilinx bitstream (§2.5) |

### 1.2 ID-line checksum: acceptance test PASSED [verified]

The algorithm comes from the PANEL CPU firmware, which reads the SD card and checks each file:

- The checker at 0x20114E64 reads 9 × 64 bytes of header.
- It then calls **0x20114C28**:
  - `crc = 0xFFFFFFFF`;
  - it runs the CRC-32 table step over the remaining file in 256-byte `fread` chunks (raw bytes, still
    encoded, from offset 0x240 to EOF);
  - it runs the same step over the 4 bytes of the literal word at 0x20114CA0 (`A6 EC 9E 13`, LE 0x139EECA6);
  - it returns `~crc`.
- The table is built at 0x20100A34 (reflected polynomial 0xEDB88320) and updated at 0x20100A7C.
- The caller re-reads the header, parses the ID line, converts the third token from hex and compares it
  with the computed value.

In Python, this is `zlib.crc32(SALT, zlib.crc32(raw[0x240:]))`, with `SALT = A6 EC 9E 13`.

| file | stored | computed | size field | result |
|---|---|---|---|---|
| AFCPU | 917F68A5 | 917F68A5 | 248734 = actual | OK |
| DISPLAY | 8B764DC9 | 8B764DC9 | 3374108 = actual | OK |
| IFDSP | 695023C7 | 695023C7 | 139036 = actual | OK |
| MAIN | DEE1F62A | DEE1F62A | 738986 = actual | OK |
| SDR | 77AC2625 | 77AC2625 | 4392794 = actual | OK |

The output is in `out/checksum_validation.txt`; the script is `scripts/sfl2_verify.py`. The header text is not
covered by the CRC. The file-name prefixes `FTDX10_MAIN_V`, `_DISPLAY_V`, `_IFDSP_V`, `_SDR_V` and `_AFCPU_V`,
plus `.sfl`, are matched by name (strings at 0x2010D47C–0x2010D4D8).

### 1.3 IFDSP inner container [verified]

| off | meaning |
|---|---|
| 0x00 | u32 LE total size = body length (0x21CDC) |
| 0x04 | u32 LE **sum of all bytes from 0x08 to end** = 0x00B3CE3A. This is the same rule as the FT-991A `.dat` |
| 0x08 | u32 0x21 (meaning unknown) |
| 0x0C | `TIPA` = 0x41504954, the TI **AIS** magic |
| 0x10… | AIS commands `0x585359xx` |

The AIS commands, in order:

1. Function-Execute `0x5853590D`, index 5, args `3FFFFFFD 0 0 0 0` (ROM function meaning [unverified]).
2. Section-Load `0x58535901` × 8, all in L2 (0x11800000–0x11832A5C):

   | load addr | len |
   |---|---|
   | 0x11800000 | 0x200 (vectors) |
   | 0x11800200 | 0x18EA0 (.text) |
   | 0x11827CE0 | 0x4674 (.cinit) |
   | 0x1182C358 | 0x2680 |
   | 0x118309D8 | 0x18DC |
   | 0x118322B8 | 0x450 (const: CTCSS, DNR tables, EDMA templates) |
   | 0x118328B8 | 0xCC |
   | 0x118329A0 | 0xBC |

3. Jump-and-Close `0x58535906`, entry **0x11818C20**.

AIS is the ROM boot format of the C674x, OMAP-L13x and AM1x family, which independently confirms the device class.
The script is `scripts/parse_ifdsp.py`, with output in `out/ifdsp_container.txt`.

## 2. Processors (from instruction and memory-map evidence)

### 2.1 MAIN: Renesas H8SX, big-endian [verified ISA; inferred part]

- Reset vector 0x00000754, with other vectors at 0x400, the same vector layout as the FT-991A.
- The reset code uses `ldc er0,vbr` and `ldc er0,sbr`, which **exist only on H8SX**. It also sets
  SP = 0xFFC000 and touches 0xFF2000, the same on-chip RAM region as the FT-991A's R5F61653.
- The image was built with HEW (`HEW mot` S0).
- GNU objdump (`h8300sx`) decodes it cleanly.
- MAIN holds the **menu and service-mode text**: RX DSP/TX/CW/SCOPE menus and service adjustments such as
  `SCOPE SDR REF` and `SCOPE IFR REF`. It also holds the **scope span table** 1k…1M Hz at 0x130CA.

### 2.2 IFDSP: TI TMS320C674x, little-endian [verified]

- GNU objdump (tic6x) decodes 0x11800000–0x118190A0 with no unknown opcodes.
- There are 2,476 C674x floating-point or C64x+ SPLOOP/`callp` instructions.
- The memory map is L2 0x118xxxxx, as on the FT-991A.
- The EDMA template uses McASP0 data port 0x01D02000, and there are EMIFA CS2 FIFO addresses
  0x60180000–0x60500000 (const 0x118325C8). Both are identical to the FT-991A.
- GPIO set/clear at 0x01E26090/94 (bank 6/7) is new.

**It shares a code base with the FT-991A DSP** [verified]:

- the blobs at 0x1182C358 (0x2680) and 0x118309D8 (0x18DC) are **byte-identical** to the FT-991A's
  0x1181A8F0 and 0x11833528 blocks;
- 66 of 168 .cinit records are byte-identical (`out/ifdsp_vs_ft991a_cinit.txt`), including:
  - the 291/189/101/91-tap FIR sets;
  - the 81-step dB table 10^(k/20);
  - LMS μ = 4.0;
- function matching by instruction-sequence similarity (`scripts/c6x_funcmatch.py`,
  `out/funcmatch_audio_chain.txt`) pairs these functions:

  | FT-991A | FTDX10 | similarity |
  |---|---|---|
  | 0x1180CA8C | 0x1180D328 | 0.82 |
  | 0x1180692C | 0x11805818 | 0.68 |
  | 0x118072C0 | 0x118061F0 | 0.50 |

**MAIN→DSP parameter block** [verified]:

- The FTDX10 field address is the FT-991A field address − 0xBAB8; the FT-991A window starts at 0x11832000.
- Matched functions read the same offsets. Examples:

  | field | FT-991A address | FTDX10 address |
  |---|---|---|
  | DNR level | 0x11832096 | 0x118265DE |
  | CW shape | 0x118320C0 | 0x11826608 |
  | FIR/IF filter function | 0x118320DE | 0x11826626 |

- Full cross-reference: `out/param_block_xref.txt`.
- A few fields exist in only one of the two images: +0x064, +0x0A0, +0x0C2, +0x0D0, +0x0E0 and +0x0FA are
  FTDX10-only; +0x052, +0x092, +0x0A2 and +0x0BE are FT-991A-only.

**Audio sample rate 12 kHz** [inferred]:

- Both images use 8.33333e-5 = 1/12000, 12000 (with 1500/3000 Hz and π/4 in the FIR/IF-shift functions),
  and 12000/2π = 1909.86.
- The audio block is 48 samples, so 4 ms.
- The CW envelope table lengths also fit (§3.6).
- This applies to the **FT-991A** too and fills the "[unverified] sample rate" gap in `analysis/dsp/NOTES.md`,
  but not yet to Phase 2's "verified" standard. To verify it, trace the McASP clock setup.

### 2.3 AF CPU: Renesas RX (RXv2 or later, with FPU), little-endian [verified ISA; inferred part]

- The fixed vector table at 0xFFFFFF80 has reset 0xFFF8959B, NMI, and privileged, access, undefined and FPU
  exception vectors.
- Option-setting memory is at 0xFE7F5D00 and code flash at 0xFFF80000. That map fits RX65N/RX651-class parts.
- Code is 0xFFF886B0–0xFFF9422F (about 48 KB). GNU objdump (`rx:v3`) decodes it with about 25 unknown sites.
  The code uses `fsqrt` and `maclo` (RXv2 or later) plus `fmul`/`fadd`/`fdiv`.
- **Peripherals used**:

  | peripheral | address |
  |---|---|
  | S12AD0/1 (ADC) | 0x89000/0x89100 |
  | D/A converter | 0x88040–0x88045 |
  | DMAC | 0x82000–0x82200 |
  | MTU | 0xC1200 |
  | RSPI0 | 0xD0100 |
  | SCI1 | 0x8A020 |
  | ports | 0x8C000 |
  | ICU | |

  There is **no SSI/I2S**: it is not in the codec stream path.
- Data at 0xFFF80000:
  - a **1024+1-entry cos(2πk/4096) table** used by a sin/cos lookup at 0xFFF8AE77 (period 4096) and an
    atan2 at 0xFFF8AED3 that returns angles in the same 4096-per-turn units;
  - a generic FFT initialiser at 0xFFF93154 accepting 16…8192 points (error −87 otherwise);
  - log10(e);
  - a 19-tap FIR and a ~177-tap half-band-like FIR;
  - a 447-point rising table (a window?).
- **Role** [inferred]: an audio-side auxiliary processor. Likely tasks are the AF-FFT display, the CW/RTTY/PSK
  decoders (phase via atan2) and PSK/RTTY tone generation via the DAC.
- **It does not run the DNR** (that is in the IFDSP, §3.1). No NR- or EQ-type adaptive structures were seen.
- The PANEL firmware still references `I:\AH068_AFDSP_V0000.dat` and `I:\AH068H_HEW.mot`. Its updater is shared
  with another model, code AH068, which had an AF *DSP*. [verified strings; model identity unverified]

### 2.4 PANEL ("DISPLAY") CPU: ARM Cortex-A (ARMv7-A), little-endian [verified ISA; inferred part: Renesas RZ/A1H]

- At reset, the code self-relocates to its link address 0x20100000 (`mov r4,pc` compared with the
  literal 0x20100050). It copies to 0x2042D420, then 0x2043FFFF.
- SP = 0x2044C000, and the memory map reaches 0x20980000.
- It uses the uncached mirror 0x60xxxxxx (frame buffers at 0x60500000–0x605BE3C0), GIC 0xE8201000/0xE8202000,
  ports 0xFCFE3000, VDC5 0xFCFF7400, RSPI 0xE800C800 and the SPI-flash window 0x183C0000.
- ARMv7 evidence: about 1,000 `movw`/`movt`/`dmb`/`isb`/`ldrex` instructions and 80 CP15 accesses.
- The 10 MB of on-chip RAM points to **RZ/A1H**.
- Its jobs:
  - the GUI;
  - the SD-card firmware updater (it checks and distributes all 5 files: `dsp1up/2up/3up`, `sdrup`, `sdr1up`,
    `sdrchk1/2`, `rom_writer.dat`);
  - WAV record/playback;
  - **FPGA configuration**: the `sdrspi` task pushes `I:\SDR00.hex` in 4 KB chunks and pokes registers with
    `w 0004,8CC8`-style commands.
- It holds the **span table** 1k…1M at 0x2016C8D8.
- **No FFT twiddle tables** (f32 or f64) were found.

### 2.5 SDR: Xilinx 7-series FPGA bitstream [verified]

The hex-decoded body contains:

- bus-width detection `000000BB 11220044`;
- sync `AA995566`;
- `IDCODE` register write `30018001` with value **0x0362C093 = XC7A50T** (Artix-7 50T);
- FDRI type-2 word count 0x85A5C (547,420 words, matching the XC7A50T frame count).

The leading `7cfe2858` + 0xFF pad is a Yaesu wrapper of unknown meaning. The comparison with the FTX-1
SDR file is left to the FTX-1 analysis (`analysis/ftx1/`).

## 3. Algorithms relevant to porting

### 3.1 DNR (IFDSP 0x1180A7CC, called from the audio chain at 0x1180CEA8) [verified unless noted]

**What is the same as the FT-991A:**

- The level is a halfword at param+0x096 (0x118265DE), latched at 0x11822A8E and clamped to 0..15.
- It is a leaky-LMS adaptive line enhancer with 128 taps (64 iterations × `lddw`), a 48-sample block,
  global μ = 4.0, and clipping of y and e to ±10.
- Weight update: `w = A·(w + μ·β·e_prev·x)`. Output is the prediction `y`.
- Bank A is the leak per sample (table 0x11832538); bank B is the step (table 0x11832580).
- Steady-state β = 0.2·B. For levels ≥ 8 there is a fast-start kick at full B, counted in steps of 48.
- The LMS is **inlined** in the FTDX10; the FT-991A has a separate `lms()` at 0x1180D900.

**What differs:**

1. **Tables.** Levels 1–8 of A form an exact linear ramp of −0.00005 per level (0.99975…0.99940). Levels 1–4
   of B are raised (0.92/0.87/0.82/0.77). Levels 9–16 are unchanged. See `out/dnr_compare.txt`.
   τ at an assumed 12 kHz:

   | level | 1 | 4 | 8 | 12 | 13–15 |
   |---|---|---|---|---|---|
   | τ (ms) | 333 | 208 | 139 | 104 | 93 |

   Compare FT-991A stock levels 1–8 at 17–33 ms.
2. **Input −10 dB, output +10 dB.** Before the delay line (0x118229B8), the 48 input samples are multiplied
   by 0.316228. The cross-faded output is multiplied by 3.16228. Because LMS adaptation scales with signal
   power, this makes the effective step (μβ·P_x) **10× smaller** for the same B. It also moves the ±10 clip to
   ±31.6 in input units. (This assumes equal input levels in both radios, which is [unverified].)
3. **Kick length 15000 samples** (1.25 s at 12 kHz). The FT-991A uses 24000 (2 s).
4. **Fade-in after OFF→ON**: g += 5e-5 per sample (1.67 s). The FT-991A uses 1e-4 (0.83 s).

**Consequence for the third-party FT-991A "custom" DNR patch** (`analysis/dsp/NOTES.md` §4):

- Its A and B values equal the FTDX10 tables, **except level 2 (A and B) and level 6 (A)**, which were missed.
  This is why its curve is non-monotonic. The "newgen backport" claim is therefore **supported for the table
  values**. This corrects the "not supported" conclusion in the DSP notes.
- The transplant took the bigger B values **without** the −10 dB input scaling. On the FT-991A the patched
  levels therefore adapt up to about 10× more aggressively than on the FTDX10. This is a plausible source of the
  stability margin concern already noted there. [inferred]

### 3.2 Noise blanker [not located]

The menu has NB WIDTH 1/3/10 ms and NB REJECTION 10/30/40 dB (MAIN strings). The IFDSP function was not
identified in this pass. NB may also act at IF rate in the FPGA [unverified].

**Update (FTDX101 analysis, `analysis/ftdx101/NOTES.md` §4.2):** MAIN sends the NB settings as ID 0x6A
(`0x1000 | width<<4 | rejection`) and the level as ID 0x6B. ID 0x6A lands on param +0x0E0, which is read by
**0x11809274**, the likely NB entry point [inferred].

### 3.3 Auto-notch (DNF), contour, APF [partly located]

- FT-991A 0x1180DA0C (DNR) also contains a block using param+0x0EC and the constants 111.265/111.286/0.05.
  In the FTDX10 that block is split out into **0x11810014 and 0x11810734**: same constants and the same
  param+0x0EC, plus the shared biquad tables 0x118272B8/0x118272E8/0x11827308/0x11827348. [verified
  correspondence; function identity (notch?) inferred]
- Runtime biquad designers 0x11812A20 (100–1000 Hz) and 0x11812FC0 (700–4000 Hz) use 2π·f/12000, π/4 and dB
  constants (±3/6/9/22). They read param+0x0DA and +0x0D6, the same fields as FT-991A 0x11810B00/0x118113A0.
  These are likely the AF bass/treble (or contour/APF) designers. [inferred]
  **Corrected by the FTDX101 analysis** (`analysis/ftdx101/NOTES.md` §4.2): they are the **AF high-cut
  (0x11812FC0, +0x0D6 = ID 0x65/0x66, 700–4000 Hz) and low-cut (0x11812A20, +0x0DA = ID 0x67/0x68,
  100–1000 Hz)** filters, from the MAIN senders and the menu bytes they read. [verified]
- The IIR cascade sets were retuned. The FTDX10 has 7 selections with section counts 8,8,9,10,11,8,7
  (pointer tables 0x11824858/0x11824878); the FT-991A has a different set at 0x11831A30–0x11831A70.
  There are also new IF-passband edge tables (0x1181B708–0x1181B9F8: 21/23-entry ladders around
  10, 16 and 20 kHz) where the FT-991A has its 0x1182CFE0–0x1182D270 ladders. [verified that they differ;
  meaning inferred]

### 3.4 AGC [not located]

The menu has AGC FAST/MID/SLOW DELAY per mode. The DSP AGC was not identified. The service menu shows
RF-AGC and IF-AGC calibration per band, which suggests part of the AGC is analog or IF-side. [inferred]

### 3.5 FIR/IF filtering

The 291/189/101/91-tap FIR sets are **byte-identical** to the FT-991A. The IF-shift/width functions
(0x11804AA0/0x11805438/0x11805818: 12000, 3000, 1500 Hz, π/4) match FT-991A 0x1180692C at 0.68. [verified]

### 3.6 CW keying shape [verified]

- Both radios read param+0x0C0 and map setting ≤2 → 2.0, 3 → 4.0, 4 → 6.0 (the same rise-time code path).
- The FTDX10 points the envelope at a **73-point sin² ramp** (0x11825E08, 72 steps). The FT-991A uses a
  99-point sin² ramp (0x11831AA0, 96 steps).
- At 12 kHz, 72 samples = 6 ms, the longest option. [inferred]
- The 99-point linear ramp (0x11825F30) is identical in both.

### 3.7 Spectrum scope / 3DSS / waterfall

- **Producer: the FPGA (XC7A50T)** [inferred]. Evidence:
  - the IFDSP has no FFT twiddle tables, while the FT-991A DSP has them up to N=1024 at
    0x1181CF70–0x1181E76F, which produced its scope [verified];
  - the PANEL CPU has none either [verified];
  - service adjustments `SCOPE SDR REF` / `SCOPE IFR REF` exist [verified];
  - the PANEL CPU configures and controls the FPGA directly over SPI [verified].
- **Display:** the PANEL CPU renders the 2D/3DSS view to RZ/A1H VDC5 frame buffers. The span table is
  1k…1M Hz; the menu offers RBW HIGH/MID/LOW, SCOPE CTR FILTER/CARRIER, and 2D/3DSS DISP SENSITIVITY.
- **FFT size and the FPGA→PANEL data link: not determined** [unverified]. Candidates are SPI (RSPI 0xE800C800)
  or the external bus. Tracing the scope-draw routine in the PANEL image is the next step.
- **AF-FFT** (audio spectrum) is probably computed on the AF CPU, which has a 4096-period trig table and an
  FFT library of up to 8192 points. [inferred]

## 4. Portability to the FT-991A

The FT-991A has a superheterodyne receiver, a C674x DSP at 12 kHz (inferred), a 3.5" display, and no FPGA or
direct-sampling path. Anything ported is reimplemented from the description below; no Yaesu code or binary
is copied.

| feature | FTDX10 location | algorithm (FTDX10) | FT-991A equivalent | verdict | effort |
|---|---|---|---|---|---|
| DNR level curve | IFDSP tables 0x11832538/0x11832580 | leak A linear −5e-5/level (L1–8), raised B L1–4 | same structure, older tables | **portable** (parameters only) | low: a table patch on the existing DSP code; design our own monotone curve informed by these values |
| DNR input normalisation | IFDSP 0x1180A7CC | ×0.316 into the LMS, ×3.16 out (fixed −10 dB) | none | **portable** | low–medium: a code hook. This is exactly the Phase 3 NLMS/normalisation goal; a fixed scale is the minimal version |
| DNR kick and fade | IFDSP | kick 15000 samples, fade 5e-5/sample | 24000, 1e-4 (immediates) | **portable** | very low: immediates |
| CW keying envelope | IFDSP 0x1180E0D0 | sin² table, 73 points; 2/4/6 ms | same code; 99-point table | already equivalent | none |
| FIR IF/AF filters | IFDSP .cinit | identical 291/189/101/91-tap sets | identical | nothing to port | none |
| IIR cascades, IF-edge ladders (contour/HPF/width) | IFDSP .cinit | retuned coefficient sets | older sets, same consumers | **partly portable** | medium: need to identify each consumer and its selection index first |
| Biquad designers (bass/treble or contour/APF) | IFDSP 0x11812A20/0x11812FC0 | runtime RBJ-style design at 12 kHz | equivalents at 0x11810B00/0x118113A0 | likely already equivalent | low to diff |
| Auto-notch (DNF) | IFDSP 0x11810014/0x11810734 (inferred) | split out of DNR; same constants | inside 0x1180DA0C | unknown delta | medium: needs a diff pass |
| Noise blanker | not located (DSP or FPGA) | — | FT-991A NB (not located either) | **unknown**; not portable if it is the FPGA IF-rate blanker | — |
| AGC fast/mid/slow | not located | — | FT-991A AGC | unknown | — |
| MAIN↔DSP parameter protocol | param block −0xBAB8 | same field offsets | same | **portable knowledge** for Phase 4: the FTDX10 MAIN menu/CAT code can name FT-991A fields | medium |
| AF-FFT / decoders | AF CPU (RX) | FFT ≤8192, atan2 phase, ADC/DAC | FT-991A has no decoders [verified; corrected 2026-12-04, see `analysis/dsp/cw_decode.md` §1.1]; no AF-FFT view | **partly portable** | high: needs DSP CPU headroom plus MAIN/display work on the small screen |
| 3DSS / waterfall | FPGA + PANEL CPU | direct-sampling FPGA spectrum, 800×480 render | DSP-computed scope (≤1024-point twiddles) on a small display | **not portable** (needs the FPGA, the direct-sampling front end and a large display); only UI ideas (RBW steps, sensitivity) carry over | — |
| Hybrid SDR receive path | FPGA | — | none | **not portable** | — |

### Top 3 candidates

1. **DNR v2 from FTDX10 parameters.** Use a monotone leak ramp (the FTDX10's linear ramp in A), the higher
   low-level B values, and a **fixed −10 dB pre-scale with +10 dB make-up**. Add the shorter kick and the
   slower fade-in.
   - It is the same algorithm on the same DSP family, so CPU cost is unchanged: one multiply per sample in
     and one out.
   - It fixes the known flaw of the third-party patch: missing entries and no pre-scale.
   - It feeds directly into Phase 3, and the NLMS normalisation planned there generalises the fixed −10 dB.
2. **Parameter-block correspondence for Phase 2/4.** The FT-991A and FTDX10 DSPs read identical param offsets.
   Tracing the (better-labelled) FTDX10 MAIN menu and CAT handlers to those offsets gives names and ranges for
   the FT-991A fields cheaply, including the DNR channel that Phase 2 needs.
3. **Filter-table refresh** (IIR cascades and IF-edge ladders) once each table's consumer is identified.
   These are data-only, use the same consumers and cost no CPU. They are third because the meaning of each
   table must be established first.

## 5. Open questions

- What is the meaning of AIS Function-Execute index 5 (args 0x3FFFFFFD)? Probably a ROM PSC or pinmux
  helper; check against TI's AIS docs.
- What are the IFDSP container word 0x21 and the SDR file's `7cfe2858` + 4 KB 0xFF prefix?
- What are the identical 0x2680/0x18DC high-entropy blobs shared with the FT-991A: encrypted, compressed,
  or a noise table? Which code reads them?
- Where are the NB, AGC and auto-notch in the IFDSP? A targeted pass on the chain functions 0x11806BF4,
  0x1180F810, 0x1180D328, 0x118061F0, 0x11811040, 0x11809FB4 and 0x1180ADC0 is needed.
- What is the scope FFT size, and how do scope bins travel from the FPGA to the PANEL CPU? Trace the PANEL
  scope-draw path and the IFDSP EMIFA CS2 FIFO users.
- Is the 12 kHz audio rate verified? Trace the McASP/PLL setup in both DSPs.
- What exactly does the AF CPU do (AF-FFT vs decoders vs encoders)? What talks to it over SCI1/RSPI0?
- Which model is AH068, whose updater code is shared? **Answered: the FTDX101** (`analysis/ftdx101/NOTES.md`,
  [verified strings]). The FTDX101 runs this exact IFDSP image (byte-identical body) on two DSPs.

## Files

Scripts (`scripts/`):

- `sfl2_decode.py`: removes the header and key; writes `out/<name>.body.bin`.
- `sfl2_verify.py`: ID-line CRC check (the acceptance test).
- `ck_search.py`, `ck_search2.py`, `crc_catalog.py`: the brute-force search that failed before the algorithm
  was read from the PANEL code. Kept for the record.
- `srec_to_image.py`: S-records → flat image (MAIN, AFCPU).
- `parse_ifdsp.py`: AIS parser → `out/ifdsp_l2_11800000.bin`.
- `rd.py`: word dump helper.
- `cinit_diff.py`: FTDX10 vs FT-991A .cinit diff.
- `c6x_funcmatch.py`, `c6x_funcsummary.py`: function similarity and constant summaries for tic6x listings.
- `param_xref.py`: parameter-block cross-reference.
- `dnr_compare.py`: DNR tables for FT-991A stock, FT-991A custom and FTDX10.

Disassemblers:

- tic6x objdump as in `analysis/dsp/scripts/README_build_disassembler.txt`;
- a second binutils 2.43.1 build configured with `--target=rx-elf --enable-targets=rx-elf,h8300-elf,tic6x-elf`
  for RX and H8SX;
- Homebrew LLVM `llvm-objdump --triple=armv7a --mcpu=cortex-a9 --adjust-vma=0x20100000` for the PANEL image.
