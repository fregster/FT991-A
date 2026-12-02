# Yaesu FTX-1 firmware set: static analysis and portability to the FT-991A

Static analysis only. Nothing from the firmware was executed or flashed, and no input file was
modified. Inputs: the official Yaesu FTX-1 download (MAIN V01.13, IFDSP V01.10, DISPLAY V01.10,
SDR V01.06, SPA-1 CTRL V01.14). Every claim is tagged **[verified]** (checked in bytes, by a
reproducible computation or in disassembly), **[inferred]** (strong reasoning, not fully traced) or
**[unverified]**. No Yaesu code is reproduced here: only formats, addresses, constants and
algorithm descriptions. Decoded images and listings are under `out/` (git-ignored).

## 0. Summary

- The new `.SFL` format is the FT-991A 43-byte rolling key applied to a raw payload, with a text
  header and a **salted CRC-32** in the ID line. **All five checksums validate** [verified].
- **The FTX-1 has no TI C6000.** The "IF-DSP" is an **NXP i.MX RT600-family MCU (Cortex-M33 +
  Cadence Tensilica HiFi4 DSP)** [verified: ARMv8-M and HiFi4 decodes; part number inferred]. The
  FT-991A DSP code therefore cannot be compared instruction by instruction; comparison is by
  algorithm and by constant tables (three FT-991A tables do appear verbatim, see §4).
- MAIN = Renesas **RX** (RXv2+), DISPLAY = Renesas **RZ/A1** (Cortex-A9), SDR = **Xilinx Artix-7
  XC7A50T** bitstream, SPA-1 = Renesas **RL78** [see §3 for evidence levels].
- Feature findings and the portability table are in §5–§7.

## 1. The new `.SFL` container  [verified]

Script: `scripts/sfl2_decode.py` (decode + validate + extract). Output: `out/checksum_validation.txt`.

| offset | size | content |
|---|---|---|
| 0x000 | 8 × 64 | text box: `****` line, title (e.g. `IF-DSP FIRMWARE`), `[FILE NAME]`, `[PRODUCT NAME]`, `[FIRM VERSION]`, `[DATE]`, `COPYRIGHT 2026 YAESU MUSEN`, `****` line. Each line is 62 chars + CRLF. |
| 0x200 | 64 | ID line: tag at column 0, decimal **file size** at column 16, **8-hex CRC** at column 32, space padded, CRLF |
| 0x240 | rest | body, shifted by the rolling key |

- **Body transform:** `plain = (enc − KEY[k]) mod 256`, `KEY` = the FT-991A 43-entry key
  (`src/ft991a/sfl.py`), **k = 0 at file offset 0x240** and +1 for every body byte, wrapping at 43.
  CR/LF bytes of the payload are encoded like any other byte (no interleaved plain line breaks).
  Runs of `KEY` in the body are runs of 0x00 in the payload.
- **Tags and payloads:**

  | tag | file | payload after unshifting |
  |---|---|---|
  | `MC` | MAIN | Motorola S-record text (S0 `AH084M  mot`, S3 records, 32-bit addresses) |
  | `PC` | DISPLAY ("panel") | raw ARM binary, linked at 0x60400000 |
  | `ID` | IFDSP | raw binary: NXP FlexSPI boot image (FCFB at 0x400, vector table at 0x1000) |
  | `SR` | SDR | **one line of lowercase hex text**, which decodes to 2,196,108 bytes (Xilinx bitstream) |
  | `CR` | SPA-1 | Motorola S-record text (S0 `ABD73X_Fmot`, S1/S2 records) |

- **Checksum:** `CRC = zlib.crc32(encoded_body ‖ SALT)`, i.e. the standard reflected CRC-32
  (poly 0xEDB88320, init and final XOR 0xFFFFFFFF) over the **still-encoded** body from 0x240 to
  EOF, followed by 4 salt bytes. The header is not covered.
  - Radio files (`MC`, `PC`, `ID`, `SR`): SALT = `8F 93 C6 35`.
  - Accessory files (`CR`): the salt is taken from a 3-entry RAM table indexed by accessory type.
    For the SPA-1 it is `C8 6D 61 86`.
- **Where it was found:** in the DISPLAY firmware, which performs the SD-card update and forwards
  the other images:
  - 0x60413A18 / 0x60413A7C: the key decode and encode loops (k mod 43, via a reciprocal-multiply).
    The key table is at 0x606C02E0 (start of initialised data).
  - 0x60400A54 / 0x60400A9C: CRC-32 table build (poly 0xEDB88320) and update.
  - 0x60413E40: the file checker. It reads the 9 header lines, then branches on the tag: `CR` goes
    to the accessory CRC at 0x60413B7C, anything else to 0x60413B00. 0x60413B00 runs CRC over the
    rest of the file in 256-byte chunks, then over the 4-byte literal 0x35C6938F (little-endian
    `8F 93 C6 35`), then inverts.
  - 0x60413B7C selects the salt from 0x607C02AC/B0/B4 by the accessory-type byte at 0x607C02BC
    (values 4, 2, 8).
  - The filename prefixes the updater accepts are at 0x6040A3A4..0x6040A43C: `FTX-1_DISPLAY_V`,
    `FTX-1_MAIN_V`, `FTX-1_IFDSP_V`, `FTX-1_SDR_V`, `FTX-1_DISPBOOT_V`, `SPA-1_CTRL_V`,
    `FC-80_CTRL_V`, `FC-90_CTRL_V`.
- **How the SPA-1 salt was confirmed:** CRC-32 is invertible over a 4-byte suffix
  (`scripts/solve_salt.py`). The unique suffix that makes the SPA-1 CRC match is `C8 6D 61 86`, and
  that byte string occurs in the DISPLAY image at file offset 0x2C03C3, inside the compressed
  RW-data initialiser that fills 0x607C02AC at start-up. The chance of a random 4-byte hit in
  2.9 MB is about 0.07%. The salt is therefore treated as verified, although the store
  instruction that writes it was not traced.
- **Acceptance test: PASSED for all five files**, and the size field equals the file size in every
  file.

  | file | tag | ID-line CRC | computed |
  |---|---|---|---|
  | FTX-1_DISPLAY_V0110 | PC | D45D0922 | D45D0922 |
  | FTX-1_IFDSP_V0110 | ID | 23B19E26 | 23B19E26 |
  | FTX-1_MAIN_V0113 | MC | BFE2AB37 | BFE2AB37 |
  | FTX-1_SDR_V0106 | SR | 325CE354 | 325CE354 |
  | SPA-1_CTRL_V0114 | CR | CB57B3EE | CB57B3EE (SPA-1 salt) |

- **FTDX10 note:** the FTDX10 SDR file has the same layout, but its CRC does **not** validate with
  the FTX-1 radio salt, so the FTDX10 uses a different salt. It was not pursued here (out of scope).
- **SDR inner prefix [unverified]:** the decoded SDR binary is 4 bytes (`FA C6 9B 9C`), 4092
  bytes of 0xFF, then the bitstream. The 4 bytes are not a plain CRC-32 or byte/word sum of the
  bitstream. They may be a check value used by the FPGA loader.

## 2. Inner images  [verified unless noted]

| image | load / layout |
|---|---|
| MAIN | S3 records: option-setting memory 0xFE7F5D00–0xFE7F5D73 (all 0xFF = defaults), code flash **0xFFE80000–0xFFFFFFFF (1.5 MiB)**, reset vector 0xFFFFFFFC → 0xFFE80000 |
| DISPLAY | raw image, linked and run at **0x60400000** (it compares its own PC with 0x60400050 and copies itself if needed); 2.9 MB including compressed RW data and graphics |
| IFDSP | NXP RT6xx FlexSPI NOR image at 0x08000000: FCFB at +0x400; at +0x1000, M33 vector table with image length 0x826FC at +0x20 and load address 0x08001000 at +0x34; scatter copy table at 0x08001130 copies 0x21E80 bytes from 0x0806187C to RAM **0x00080000** (the M33 application). Three DSP images are copied by the M33 at 0x08065E18 (NXP SDK DSP-loader pattern): **reset** 0x08001844 → 0x24000000 (0x20644 bytes, mostly zero, with the Xtensa reset vector at 0x24020000), **text/rodata/data** 0x08021E88 → **0x00200000** (0x3A548 bytes), and **data** 0x0805C3D0 → 0x20040000 (0x54A0 bytes, all zero: a shared buffer) |
| SDR | 4-byte prefix + 0xFF pad to 0x1000, then a standard 7-series configuration stream (bus-width pattern, sync word `AA995566` at 0x1030) of exactly **2,192,012 bytes**, the XC7A50T bitstream size |
| SPA-1 | S1/S2 records, 0x00000–0x1008D |

## 3. Processors and architectures

| unit | processor | evidence | level |
|---|---|---|---|
| MAIN | **Renesas RX, RXv2 or later** (probably RX65N/RX651, 1.5 MiB flash) | binutils `rx:v3` decodes the reset code cleanly: `mvtc #…, usp/isp`, `mvtc r14, intb`, **`mvtc r14, extb`** (the EXTB register exists only on RXv2+), `mvtc fpsw`, then `bsr.a` calls. Option-setting memory at 0xFE7F5D00 (MDE/OFS/TMINF/SPCC/TMEF/OSIS/FAW/ROMCODE layout of RX65x/RX66x/RX72x). Single-precision FPU ops only (`fadd`/`fmul`), no RXv3 double ops. A 1.5 MiB flash ending at 0xFFFFFFFF fits RX65N/RX651. | ISA verified; part inferred |
| DISPLAY | **Renesas RZ/A1 (Cortex-A9, ARMv7-A)**, probably RZ/A1H (it uses on-chip RAM up to about 0x606Cxxxx, beyond the RZ/A1M's 5 MB) | ARM-mode code with CP15 control (`mcr p15`), and RZ/A1 peripheral addresses in literal pools: GIC 0xE8201000/0xE8202000, CPG/STB 0xFCFE0000–0xFCFE0444, GPIO 0xFCFE3000/0xFCFE3200, VDC5 ch0/ch1 0xFCFF7xxx/0xFCFF9xxx, RSPI0–4 0xE800C800–0xE800E800, SPI multi-I/O flash at 0x18000000. Code runs in the uncached on-chip-RAM mirror at 0x6040xxxx. | ISA verified; part inferred |
| IFDSP, host core | **ARM Cortex-M33 (ARMv8-M Mainline)** | reset handler 0x080011A8 executes `msr msplim` (ARMv8-M only); string `Cortex-M33`; RT6xx boot-image layout (§2). Peripheral literals: CLKCTL0 0x40001000, SYSCTL0 0x40002000, IOPCTL 0x40004000, CLKCTL1 0x40021000, Flexcomm 0x40106000+, FlexSPI 0x40134000, i.e. the i.MX RT500/600 map. | verified |
| IFDSP, DSP core | **Cadence Tensilica HiFi4 (Xtensa LX), i.e. i.MX RT685-class** | Xtensa reset vector at 0x24020000 (`j`, `wsr.intenable`, `wsr.vecbase` = 0x24020400, I-cache invalidate loop). Disassembled with the Zephyr sdk-ng RT600 core overlay, code blocks decode with about 150 illegal opcodes per 16 KB and many FLIX bundles and `ae_*` HiFi ops. The RT500 (Fusion F1) overlay gives about 1,000 per 16 KB. Runs **Cadence XOS** (thread-state strings `suspend/delay/exited/event/mutex`) with threads `Thread_Ipc`, `Thread_Main`, `Rx_Audio`, `Composite_SPI`, `Rx_Path`, `Tx_Path`, `C4Uart`. | ISA verified; part inferred |
| IFDSP, M33 role | control, IPC and **DVSI AMBE+2** vocoder for C4FM (copyright banner in the M33 image), `Command Task` and `IPC Task` | strings plus call structure | inferred |
| SDR | **Xilinx Artix-7 XC7A50T** FPGA | the configuration stream writes IDCODE register value **0x0362C093** (XC7A50T), and the bitstream length equals the XC7A50T's 2,192,012 bytes. The FTDX10 SDR file is the same device and size, but 53% of its bytes differ, so it is a different design. | verified |
| SPA-1 | **Renesas RL78** | 16-bit vector table (reset → 0x00D8), option bytes at 0x000C0–0x000C3 and a 10-byte on-chip-debug ID at 0x000C4–0x000CD (RL78-specific layout), first instructions `CB F8 20 E5` = `MOVW SP,#0xE520` and `FC xx xx xx` = `CALL !!addr20` | ISA verified by hand decode; not analysed further |

**Answer to "is the IFDSP a C6000 like the FT-991A's?": no** [verified]. It is a Cortex-M33 plus
HiFi4 (32-bit float SIMD) DSP, and the audio algorithms run on the HiFi4 under XOS. The FT-991A
C674x code can only be compared at the algorithm and constant level.

## 4. Lineage: tables shared with the FT-991A DSP  [verified]

`scripts/xref_tables.py` matches 16-byte float windows of the FT-991A L2 image against the
HiFi4 image. Only three blocks match exactly:

| FT-991A | FTX-1 | content |
|---|---|---|
| 0x1181E770 (.const) | 0x00205130 | CTCSS tone table (88.5 default, then 67.0–254.1 Hz) |
| 0x118198CC (.cinit) | 0x00239790 region | raised-cosine ramp `0.5·(1−cos(π·i/96))`, i = 0..96 (fit error 3e-8): the **CW keying envelope** |
| 0x1181A0F0 (.cinit) | 0x002396C0 | small table of tiny values (role unknown) |

**None of the FT-991A DNR bank values** (leak 0.9971/0.995/…, step 0.82/0.74/…) occur in the
FTX-1. The DSP software was rewritten for the new platform, and only a few tables were carried
over.

## 5. FTX-1 DSP features (HiFi4)

Addresses are HiFi4 addresses in the 0x00200000 image. Working listings are in `out/agc/`,
`out/nr/` and `out/scope/`, produced by the `agc_*`, `nr_*` and `scope_*` helpers.

### 5.1 Structure and rates
- **Threads:** `Rx_Path` (0x22F46C) does IF-rate processing. Its per-block routine 0x223C28
  handles 2 receivers × 32 samples. For each receiver it runs AGC 0x221F28, then a mode jump
  table at 0x204EC0, then the demodulators. Modes 0–7 use an NCO at (24000 + 2000·k)·2π/96000 and
  a ×4 FIR decimation. [verified]
- **Rates:** IF processing is at **96 kHz** (2π/96000 = 6.545e-5 is used by the NCO and the TX
  tone generator), with a 24 kHz centre. Audio is at **12 kHz**: every audio filter designer uses
  1/12000. Blocks are 48 samples (4 ms). The rates are inferred; the constants are verified.
- **`Rx_Audio` (0x223DF4) → 0x2222E8 order:** decimate → 0x21E1BC (rotation/arctangent on a
  240-sample buffer; AFC or CW zero-in, inferred) → **manual NOTCH** 0x221288 (was "APF"; corrected in §5.6) → **DNR** 0x220F74 →
  **DNF** 0x21D6D0 → **CONTOUR** 0x21DB0C → 0x21D5F0 → 0x22DF2C (level/ramp) → per-receiver
  output stages. Call order verified; roles as stated below.
- **Settings:** each stage reads a 16-bit setting from a per-receiver parameter block (0x20070000,
  0x2006FF00 + ch·0x2000, global 0x20077F00): bits 0–11 hold the value and **bit 12 the on/off
  flag**. These blocks are written by the M33 from MAIN commands. [verified layout; source inferred]

### 5.2 DNR: decision-directed Wiener / Ephraim–Malah-type spectral NR  [arithmetic verified, classification inferred]
- **Framing:** 0x220F74 (per sample), 0x220EFC (level, setting id 0x40) and 0x221034 (frame).
  Frames are **512 points with a 256 hop (50% overlap)**, windowed (window built at 0x220EBC into
  RAM 0x254BE0; shape not yet read), complex float FFT (0x218290/0x217BE0, twiddles 0x200CD0),
  per-bin gain, inverse FFT (0x218AF0) and overlap-add. At 12 kHz that is 23.4 Hz bins, a 21 ms
  hop and about 43 ms of latency.
- **Noise PSD:** recursive average `N = 0.99·N + 0.01·|X|²` per bin, every frame, with no VAD
  gate seen.
- **Gain:** constants table at 0x203B9C = {1, 1/512, 2π, 0.5, −0.5, 0, 0, −1, 0.02, 0.98}.
  `ξ = 0.98·G²_prev·γ_prev + 0.02·max(γ−1, 0)` (the a-priori SNR, decision-directed, α = 0.98),
  then `G = f(ξ)` via 0x238348 (Wiener-like; the exact form and gain floor are unverified).
  Bins are processed as magnitude and phase, then rebuilt with cos/sin.
- **Level mapping:** `L = min(value, 100)/100` and `G_applied = (1−L) + L·G`. The level is a 0–100%
  wet/dry blend. There is **no level table in the DSP**, so the 15 front-panel steps must be mapped
  to 0..100 elsewhere (MAIN, unverified).
- **Versus the FT-991A:** a completely different technique. The FT-991A runs a 128-tap leaky LMS
  line enhancer with per-level A/B banks (`analysis/dsp/NOTES.md`). The FTX-1 runs an STFT Wiener
  suppressor with one continuous strength.

### 5.3 DNF (auto-notch): 128-tap normalised LMS, prediction-error output  [inferred]
- 0x21D6D0 (setting id 0x41). The input is interpolated ×2 and filtered (96 samples per block),
  then a 128-tap predictor runs. The output is the **error** `e = d − y`, which removes steady
  tones.
- The step size is normalised by input energy (0x2373E0, floor 0.001), and the update is
  `w = c·w + μ·e·x`. The leak `c` was not read [unverified].
- Extras: a 6-section biquad pre-filter selected from the bank at 0x2388C0 (224 bytes per setting),
  a 1 s on/off crossfade (step 1/12000), and a ±1e-6 re-seed after retune.
- **Versus the FT-991A:** same family as the FT-991A's LMS. The differences are the NLMS
  normalisation, the band-limiting pre-filter and the crossfade.

### 5.4 NB: not in the DSP  [verified for the functions examined; location inferred]
- No impulse detector or gate was found in the HiFi4 chain. Two candidates turned out to be a
  meter (0x220C80) and VOX/level detection (0x227B6C).
- A blanker has to act before decimation, so it is most likely in the **FPGA**, which cannot be
  analysed here.

### 5.5 AGC  [arithmetic verified, parameter meaning inferred]
- Parameter update 0x221DF8 and per-sample loop 0x221F28, at **IF rate (96 kHz)**. Per-receiver
  parameters:

  | offset | default | meaning |
  |---|---|---|
  | +0x1C4 | 1 | enable |
  | +0x1C6 | 231 | threshold, (255−x)·0.5 dB − 12 dB |
  | +0x1CC | 3000 | delay in ms, clamped to 20..4000 |
  | +0x1CE | 255 | max gain in 0.5 dB steps |
  | +0x1D0 | — | signed dB offset |

- **Detector:** RMS over a 32-sample sliding window (0.33 ms), then square root.
- **Attack:** effectively instant; the gain target is reference/level whenever the level rises.
- **Decay:** linear in dB, 40 dB per "delay" time, gain held in dB and converted with
  10^(dB/20).
- **Modes:** FAST/MID/SLOW/AUTO appear to be just different delays sent by MAIN. No separate
  "fast response" path or hang counter was found [unverified].
- **S-meter:** −40·log10(gain) in 0.5 dB steps.
- **Versus the FT-991A:** the FT-991A AGC has not been located yet (Phase 2), so a direct
  comparison is open.

### 5.6 CONTOUR, APF, notch, audio filters
- **CONTOUR** 0x21DB0C: an RBJ bilinear peaking biquad at 12 kHz.
  - Frequency is 12 bits (≤ 5999 Hz) with bit 12 as the enable.
  - Level is clamped to −40..+20 dB and converted with 10^(L/20).
  - Width is 1..10, scaled through the table {0.5, 1, 2, …} at 0x203A78.
  - Design verified; identification inferred from Yaesu's published ranges.
- **Manual NOTCH** 0x221288 (**correction, issue #78**: earlier notes called this the APF, a
  band-pass). It is a cascade of **3 identical RBJ notch sections**. Re-read by WS2 from the
  listing (`out/nr/text_resync.dis`):
  - **Setting:** parameter 0x52 (0x20070000 block, 2·(ch·0x1000 + 0x52)). The 12-bit
    frequency is clamped to 1..5999 Hz: 5999 = 0x176F, and 0 becomes 1. The type is bits
    12–19: 1 → K = 0.05 (0x3D4CCCCD), 2 → K = 1.4705 (0x3FBC3850), any other value → off
    (the input is copied through). [verified]
  - **Design:** w0 = f·2π·(1/12000), α = K·`tanf`(3·0.0571429·w0) (0x3D6A0EA1, `const.s 3`),
    g = 1/(1+α) (divide 0x238348). The width is therefore proportional to frequency.
    [verified constants and order]
  - **Storage:** each section stores exactly the five values g, −2g·cos w0, g, −2g·cos w0
    and 2g − 1 (stride 20, `ae_s32.l.ip` at 0x22137F–0x2213B1). That is
    b = (1, −2cos w0, 1)/(1+α), a1 = −2cos w0/(1+α), a2 = (1−α)/(1+α): an **RBJ notch**.
    No α·g term is stored anywhere, so it cannot be the band-pass described before.
    [verified values; the order {b0, b1, b2, a1, a2} is WS5's reading of the cascade
    init/process 0x2368FC/0x2369C0, and the notch identification does not depend on it]
  - **Output:** the cascade output (0x2369C0, 48 samples). There is no subtraction from the
    input. [verified call]
  - **Role:** manual NOTCH with narrow and wide widths. [inferred]
  - **Helpers:** 0x219DA0 is a sin/cos kernel used here as `cosf`: 2/π reduction (0.63661975 at
    0x200794), a Cody–Waite π/2 split (0x200650), and both sine and cosine polynomials (0x200850,
    0x200860). 0x21A470 is `tanf`: the same reduction (0x200690), a polynomial at 0x200890, and
    `recip0.s` for odd quadrants. [literals verified; identities inferred, strong]
- **APF:** not located (issue #78) [unverified]. WS5's candidate designers, which use 1/12000
  with `tanf` or a related helper, are 0x21D408, 0x221640, 0x2219D0, 0x223324, 0x225180 and
  0x2254A0. 0x227110 (NCO-based, frequency up to 47999) is no longer the notch candidate.
- **Audio filter banks** at 0x2388C0–0x23978C: 7 banks of 6 biquad sections. They look elliptic,
  with a ~2.8–3.4 kHz low-pass at 12 kHz, preceded by DC-blocking high-pass sections at about
  12–110 Hz [coefficients verified as valid biquads; role inferred].

### 5.7 CW keying envelope  [verified]
- The state machine at 0x22E458 steps through the 96-point raised-cosine ramp (§4) at 0x239790.
  Rise and fall are symmetric, with gain held at 1.0 in steady state, and it is called once per
  sample from 0x22E62C.
- If it runs at the 96 kHz TX rate (the TX tone generator 0x22E2B4 uses 2π/96000), the rise time
  is **1 ms** [inferred]. At 12 kHz it would be 8 ms.
- The FT-991A uses the same shape, so there is nothing new to port except possibly the rise time.

### 5.8 Spectrum, 3DSS and waterfall
- **RF scope, 3DSS and waterfall: not computed by any CPU** [verified: the only FFT callers on the
  HiFi4 are the DNR and the AF scope; DISPLAY, MAIN and M33 have no FFT twiddle tables, and
  DISPLAY has only 44 VFP instructions and no log constants].
  - By elimination the RF spectrum comes from the **XC7A50T FPGA** [inferred]. MAIN's service menu
    item `041 [RX] SCOPE SDR REF` (scope reference calibration) supports this.
  - RF FFT size, RBW and averaging: unknown (inside the bitstream).
- **Span list:** {1, 2, 5, 10, 20, 50, 100, 200, 500, 1000} kHz as u32 Hz, in MAIN (0xFFE969D8)
  and DISPLAY (0x604D974C). MAIN computes centre and edge frequencies (0xFFEED523..).
- **AF-FFT (audio scope): on the HiFi4** [verified].
  - Set-up 0x22CA80, producer 0x22CB38: **Hann window, 512 or 1024 points** (4 or 8 × 128-sample
    blocks), radix-4 float FFT, magnitude.
  - **200 bins** from a programmable start bin, **20·log10**, clamped to ±125 dB, mapped to bytes as
    `250 − round(2·(dB+125))`, i.e. **0.5 dB per step**, 8-bit.
  - A ring of 200-byte lines per receiver.
  - The audio oscilloscope (0x22D0AC/0x22D2AC) produces 200 min/max byte pairs.
- **Data path:** the HiFi4 assembles a frame in shared SRAM (AF line RX0 at +0, RX1 at +200,
  scope at +400) and sends it in **800-byte DMA transfers over Flexcomm14 HS-SPI** (0x40126000,
  probably 1.5 Mbit/s) [verified]. This is likely the `Composite_SPI` thread [inferred]. The far end
  is probably the DISPLAY's RSPI (the channel was not identified) [inferred].
- **DISPLAY:** the panel is **800 px wide, RGB565** [verified: colour-bar test at 0x6042A600, scope
  scale routine 0x6043D298 with 1600-byte rows]. The 3DSS perspective and colour-LUT code was not
  located [unverified]. Lines arrive already in dB-scaled bytes, so the rendering is integer
  offset and scale work.

## 6. Portability to the FT-991A

The FT-991A is a superhet with a C674x DSP (float, roughly 45 KB of L2 apparently free, cycle
budget still unmeasured; Phase 2) and an H8SX main CPU driving a small display. Everything ported
is a **clean-room reimplementation** from the published algorithm families named here. The
constants listed are ordinary textbook values (α = 0.98, 0.99 smoothing and so on), not Yaesu
coefficient tables. No FTX-1 code or coefficient tables go into the repo.

| feature | where in the FTX-1 | algorithm summary | FT-991A equivalent | verdict | effort (rough) |
|---|---|---|---|---|---|
| DNR | HiFi4 0x220F74/0x221034 | STFT 512/256 Hann-type window, recursive noise PSD (0.99), decision-directed a-priori SNR (α = 0.98), Wiener-type gain, 0–100% wet/dry level | 128-tap leaky LMS ALE, A/B banks | **portable** (about 1 Mcycle/s per receiver at 12 kHz, about 16 KB RAM; real FFT halves the cost) | 1–2 weeks incl. tuning and level curve |
| DNF | HiFi4 0x21D6D0 | 128-tap NLMS predictor, error output, energy-normalised μ with floor, band-limit pre-filter, 1 s crossfade | 128-tap LMS (DNR) plus the existing notch | **portable** (about 2–3 Mcycles/s); mostly upgrade ideas | 2–4 days |
| NB | FPGA (inferred) | not visible | existing FT-991A NB (DSP/IF) | **not portable** (FPGA, wideband) | — |
| AGC | HiFi4 0x221DF8/0x221F28 at 96 kHz | 32-sample RMS detector, instant attack, linear-in-dB decay (40 dB per delay, 20–4000 ms) | FT-991A AGC (not yet located) | **partly portable**: the decay law and parameters carry over, but on the FT-991A it would run at the DSP's IF/AF rate and must coexist with the analogue IF AGC | 1–2 days plus locating the hook |
| CONTOUR | HiFi4 0x21DB0C | RBJ peaking biquad, −40..+20 dB, width 1..10 | FT-991A CONTOUR (biquad sets, inferred) | **portable** | 0.5–1 day |
| APF | not located (#78) | — | FT-991A APF (+0x0DE type 0, `analysis/dsp/NOTES.md`) | unknown | — |
| Manual NOTCH | HiFi4 0x221288 | 3× RBJ notch, width ∝ f, narrow/wide (K = 0.05 / 1.4705) | FT-991A manual notch 0x1180CA8C and the IF notch | **portable** | 0.5–1 day |
| CW keying shape | HiFi4 0x22E458, ramp 0x239790 | 96-point raised cosine (≈1 ms at 96 kHz) | **the same table** | already present; only the rise time could be tuned | trivial |
| Audio LPF banks | HiFi4 0x2388C0.. | 6-section elliptic plus DC-block HPF | FT-991A FIR/IIR sets | **portable as fresh designs** | about 1 day |
| AF-FFT / audio scope | HiFi4 0x22CA80/0x22CB38 | Hann 512/1024 FFT, 200 bins, 0.5 dB/byte lines | none known | **partly portable**: the DSP side is cheap (about 30–60k cycles per frame), but getting the line to a screen needs a new DSP→MAIN message and an H8SX renderer, or CAT to a PC (easier) | 3–5 days to PC; weeks on-radio |
| RF scope / 3DSS / waterfall | FPGA FFT + RZ/A1 800-px renderer | direct-sampling wideband FFT, dB byte lines, 3D projection | FT-991A's own scope | **not portable**: needs the direct-sampling front end, FPGA FFT and the large display. Only conventions (span list, 0.5 dB byte lines) carry over, e.g. to a PC-side 3D view fed over CAT | — |

### Top 3 porting candidates
1. **DNR v2 as an STFT Wiener / decision-directed suppressor.** This is the single biggest audible
   difference between the radios. It fits the C674x comfortably, and it solves the FT-991A DNR
   issues documented in `analysis/dsp/NOTES.md`: no power normalisation, a stability margin that
   depends on input level, and a non-monotonic hand-tuned table. It does so with one continuous,
   monotonic level (0–100% blend, or a mapped over-subtraction and gain floor). It plugs directly
   into Phase 3. Keep the old LMS available as a fallback mode.
2. **NLMS auto-notch upgrade.** Normalise the step size by input energy (with a floor), add a
   crossfade on enable and a band-limit pre-filter. Low risk, small cycle cost, and it also feeds
   the "NLMS" risk item in PROGRAM.md.
3. **AF-FFT lines over CAT.** A Hann-windowed 512-point FFT of the audio, quantised to 200 × 8-bit
   bins at 0.5 dB per step, streamed through a vendor CAT command for a PC-side waterfall or 3D
   view. It reuses the FT-991A's existing 512-point FFT capability and gives a "3DSS-like"
   experience without touching the H8SX display code. On-radio rendering can come later.
   Runner-up: AGC decay law and parameterisation (once the FT-991A AGC is found).

### Phase 4 (CAT/menu) observations
- **CAT table:** the FTX-1 MAIN holds a packed 2-character CAT mnemonic table at **0xFFE80288**
  (120 entries) [verified]. The documented set (AB…ZI) is followed by
  `DP SP EO FD KT PE ZZ VE JP A0 A1 A2 RL EX SW`, which are likely non-public or service commands
  [unverified]. FT-991A vendor-extension mnemonics should avoid these.
- **DSP settings format:** the halfword "12-bit value + bit-12 enable" convention is a clean model
  for new FT-991A DSP parameters.

## 7. Open questions
- **DNR:** the window shape at 0x254BE0, the exact gain function and floor at 0x238348, and the
  front-panel level → 0..100 mapping in MAIN.
- **DNF:** the leak factor (0x203A60/0x203A64).
- **APF:** not located (§5.6; the manual NOTCH is 0x221288). The NB location is inferred to
  be the FPGA.
- **AGC:** the "faster response" or hang behaviour is unconfirmed, and the MAIN-side
  FAST/MID/SLOW delay values are unread.
- **Rates:** 96/24/12 kHz is inferred from constants and needs a clock-tree or data-flow check,
  together with the CW rise time (1 ms vs 8 ms).
- **SDR prefix:** the meaning of `FA C6 9B 9C`, and who loads the FPGA (M33 or MAIN).
- **Spectrum path:** the FPGA → DISPLAY spectrum path and the 3DSS rendering code (possibly the
  Thumb region from 0x604B0000 in DISPLAY), plus RF FFT size and RBW.
- **SPA-1:** the store that fills the accessory salt table (for FC-80/FC-90 salts); the SPA-1
  code was not analysed.
- **Exact silicon:** RX65N vs RX651, RZ/A1H vs RZ/A1M, RT685 vs other RT6xx.

## Files
- `scripts/sfl2_decode.py`: decoder and validator (the acceptance test).
- `scripts/solve_salt.py`: CRC salt solver.
- `scripts/README_tools.txt`: how the disassemblers were built.
- Exploratory helpers: `xt_funcs.py`, `float_runs.py`, `dump_f32.py`, `find_twiddles.py`,
  `xref_tables.py`, `pcrel_refs.py`, `mkelf.py`, `csum_search.c`, and the `agc_*` and `nr_*`
  helpers (the shell helpers need `BINUTILS_BUILD_ROOT` set).
- `out/` (git-ignored): `plain/` decoded payloads and images, `dsp/` HiFi4 images and listings,
  `dis/` ARM/Thumb/RX listings, `agc/`, `nr/`, `scope/` analysis excerpts,
  `checksum_validation.txt`.
