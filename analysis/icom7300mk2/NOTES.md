# Icom IC-7300MK2 firmware: static analysis and portability to the FT-991A

Static analysis only. Nothing from the firmware was executed or flashed, and no input file was
modified. Input: the official Icom update file `7300MK2_102.dat` (release 1.02, SHA-256
`a3c4b3a3…49e020`, local copy under `firmware/icom7300mk2/extracted/`). Every claim is tagged
**[verified]** (checked in bytes, by a reproducible computation or in disassembly), **[inferred]**
(strong reasoning, not fully traced) or **[unverified]**. No Icom code is reproduced here: only
formats, addresses, constants and algorithm-level descriptions. Decoded images and listings are
under `out/` (git-ignored).

This is the first non-Yaesu radio in the comparison set. It was chosen because the original
IC-7300's DSP is a TI C6745, the same C674x family as the FT-991A DSP, so a direct code-level
comparison looked possible. **For the MK2 it is not:** Icom replaced the C6745 with an Analog
Devices SHARC (section 3).

Prior public work used as a starting point (formats and hardware facts only, no code copied):
SQ6EMM's notes on the Icom RZ/A1-family `.dat` codec (IC-705/9700/905,
https://github.com/sq6emm/ic705-ic9700-ic905-bring-your-own-firmware) and jeskko's IC-7300 notes
(container, LZSS, DSP flash map, CPU↔DSP protocol, https://github.com/jeskko/ic7300-homebrew).
Everything below was re-derived from the MK2 file; where a fact comes only from those notes it is
marked as such.

## 0. Summary

- **Container decoded and validated** [verified]: a new `DU3` container with two independently
  obfuscated domains (an autokey byte transform with plaintext feedback over Okumura LZSS). Both
  domains decode with **exact input consumption and exact output sizes** against the header.
  Integrity is three 256-byte fields that look like RSA-2048 signatures [inferred], not the
  plain MD5 of the IC-705/9700.
- **Processors:**
  - MAIN: **Renesas RZ/A1 (Cortex-A9)**, app linked at 0x20005000 [verified].
  - DSP: **Analog Devices SHARC, ADSP-214xx class (VISA code)**, booting from its own SPI flash
    [ISA family verified, part inferred]. The IC-7300's TI C6745 is gone.
  - FPGA: **Efinix Trion T35F400** (bitstream header says so) [verified]. The IC-7300 used an
    Altera Cyclone IV.
- **The DSP cannot be disassembled with any tool we have.** binutils/LLVM/Ghidra have no SHARC
  support, and ADI's own tools are closed vendor binaries (excluded by our rules). The DSP is
  therefore described by its image structure, constant tables and sample-rate constants only.
- **Feature set** (from the MAIN menus) adds nothing the FT-991A lacks: NR level, NB
  level/depth/width, manual notch width, APF level, TBW, RX HPF/LPF, AGC F/M/S, CW and RTTY
  decode, audio scope. The CW decoder's character stage is on the ARM; the tone/timing front end
  is not in that module (section 5).
- **Portability verdict** (section 6): no directly portable algorithm can be *proven* from this
  file. The highest-value follow-up is the **original IC-7300 firmware** (C6745 DSP, plain
  container, same toolchain as our FT-991A work), not deeper MK2 work.
- **Update (IC-7300 analysed, `../icom7300/NOTES.md`):** about 20 KB of the IC-7300 C674x DSP
  constant data appears verbatim in this SHARC data image, and 745 of 776 DSP Data blobs are
  identical [verified]. The MK2 DSP is a port of the IC-7300 DSP algorithms [inferred from the
  shared data], so the IC-7300 C674x code is the readable reference for both.

## 1. The `DU3` container  [verified]

Script: `scripts/dat_decode.py` (decode + size validation).

| offset | size | content |
|---|---|---|
| 0x00 | 32 | `DU3\0` + version text `3.12-0001.00-0003.052.003.02` (literal) |
| 0x20 | 6 × LE32 | `0x636FC8` stored₁, `0xFC0000` decoded₁, `0xC00000` + `0x3C0000` (decoded₁ split, see §2), `0x185E10` stored₂, `0x400000` decoded₂ |
| 0x38 | 0x636FC8 | **domain 1** (main CPU flash image) |
| 0x637000 | 0x100 | integrity field 1 (not decoded) |
| 0x637100 | 0x185E10 | **domain 2** (DSP/FPGA flash image) |
| 0x7BCF10 | 2 × 0x100 | integrity fields 2 and 3 |
| 0x7BD110 | 2 | literal footer |

- **Version string** = the components' compatibility versions concatenated: Main `3.12-000`,
  Front `1.00-000`, DSP Program `3.05`, DSP Data `2.00`, FPGA `3.02`. Each matches a tag inside
  the decoded images (§2).
- **Byte transform** (per domain, `n` = index within the domain):
  `plain[n] = stored[n] XOR ((plain[n−1] + n + 0x1E) & 0xFF)`, with an initial feedback byte
  (IV) per domain: **IV₁ = 0x81, IV₂ = 0x49**. This is the same family as SQ6EMM's RZ/A1 codec
  (feedback on the previous plaintext byte plus a counter); for the MK2 the counter restarts at
  0x1E for each domain.
- **How it was found** (reproducible with the scripts listed in §8):
  1. Entropy is 8.00 bits/byte except two ~7.91 regions (`survey.py`), so the file is not
     strongly encrypted.
  2. Those regions repeat with period **4352 = lcm(17, 256)** bytes (`period.py`, `runs.py`,
     `perdiff.py`): 17-byte units are LZSS for a long run of one byte (a flag byte 0x00 plus
     eight 18-byte back-references), beating against a mod-256 counter.
  3. A brute force over (counter base, IV) on such a run (`autokey_search.py`) yields LZSS
     tokens `00 44 df 56 df …` (length 18, offsets stepping by 0x12). The top bit of the IV is
     ambiguous at that point.
  4. The transform is exactly invertible backwards (`prev = (stored ⊕ plain) − n − 0x1E`), so
     the chain was run back to the domain start (`autokey_back.py`). The correct candidate
     produces ARM vectors (`18 f0 9f e5` = `ldr pc,[pc,#0x18]`) at 0x38 and the build path
     `C:\IC-7300MK2\Decode\…` in domain 1.
  5. Acceptance test: each domain's LZSS stream is consumed **exactly** (0x636FC8 and 0x185E10
     bytes) and produces **exactly** the header's decoded sizes (0xFC0000 and 0x400000). The
     wrong-top-bit IV for domain 2 produces 0x5841E0 bytes, so the choice is unambiguous.
- **Integrity fields:** no MD5, SHA-1 or SHA-256 of either domain (stored or with header)
  appears in the file, and the MAIN app contains an mbedTLS-style RSA/SHA-256 stack (strings
  `RSASSA-PSS`, `sha256WithRSAEncryption`, `RSA key validation`). The 256-byte fields are
  therefore very likely **RSA-2048 signatures**, as on the IC-905 [inferred; the verify routine
  was not traced]. If so, a modified MK2 image cannot be re-sealed. This is irrelevant to our
  goals, since we never patch or flash Icom radios.

## 2. Decoded images  [verified unless noted]

Derived image hashes (SHA-256): `main.bin` 0c773449…2eb6e, `dom2.bin` 2e1d726a…77043,
`app.bin` 4aaf4af8…919f9.

**Domain 1 → `main.bin`, 0xFC0000 bytes, the main CPU's QSPI flash image**:

| offset | content |
|---|---|
| 0x000000 | ARM bootstrap; vectors point to 0x180000xx (RZ/A1 SPI multi-I/O XIP window) |
| 0x010000 | LE32 stored 0x15E380, LE32 decoded 0x24EC2C, then an inner LZSS stream (0x010008–0x16E388) → **`app.bin`** (decodes to exactly 0x24EC2C bytes) |
| 0x16E388 | chained blob: LE32 stored 0x55690, LE32 decoded 0x1CF884, LZSS → a **graphics pack** of bitmaps (exact consumption and size), ending at 0x1C3A20; then 0xFF |
| 0x400000 | a 64 KiB slot with 0x3274 bytes used: unidentified data. Not RL78 front-panel code: the would-be reset target is 0xFF-filled |
| 0x410000–0xBFFFFF | 0xFF (erased); decoded₁ split field 0x28 = 0xC00000 marks the end of this code/graphics area |
| 0xC00000 | TrueType font (`OS/2`, `cmap`, `GSUB` tables), then further resources |
| 0xF80000 | resource data (not identified) |
| 0xFBFFF0 | generation marker `SX4530 V1.00-000` (same idea as the IC-7300's `SX3765` slot marker) |

- **`app.bin`** (2,419,756 bytes): ARMv7-A, little-endian, **load address 0x20005000** (reset
  vector → 0x20005050 = file offset 0x50, an `mrc p15` start-up sequence). It begins with the
  tag `SX4530 V3.12-000`. **SX4530** is Icom's internal code for the MK2: the FPGA project is
  also called `sx4530`.
- The app embeds several `SX4530 Vx.xx-yyy` strings (V0.00-002, V0.20-000, V1.20-000). These are
  compatibility checks for the companion processors [inferred; on the IC-7300 the equivalent
  `SX3765` strings were front-panel MCU checks].

**Domain 2 → `dom2.bin`, 0x400000 bytes, the DSP's own SPI flash image**. It uses the same map
as the IC-7300 DSP flash in jeskko's notes, which confirms the reading:

| range | component | tag | evidence |
|---|---|---|---|
| 0x000000–0x022FCB (+ 0xFF pad) | **DSP Program**, SHARC boot stream (§3) | `30501010` at 0x3FF00 | tag position mirrors the IC-7300 (`31101070` at the end of its DSP Program) |
| 0x040000–0x0FFFxx | **DSP Data**: `20001000` tag, then a **776-entry** (offset, length) directory (first entry 0x1840 = 776 × 8), then ~1.5–2.5 KB blobs dominated by 4-bit patterns | `20001000` | the same tag and directory size as the IC-7300's DSP Data: **745 of 776 blobs are byte-identical**, 31 differ (`../icom7300/scripts/dspdata_cmp.py`) [verified]; voice-synthesiser (SPEECH) audio [inferred] |
| 0x100000– | **FPGA**: tag `30201010`, then a text header and a bitstream | `30201010` | header text below |

FPGA header (plain text) [verified]: `SX-4530 FPGA / Ver 1.01 / Eng 3.02`, then an Efinix
bitstream header: `Version: 2024.2.294` (Efinity), `Generated: Fri Oct 31 13:38:55 2025`,
`Project: …\sx4530`, **`Family: Trion`, `Device: T35F400`**, `Width: 1`, `Mode: passive`. The
Trion T35 is a small, low-cost FPGA (~31k logic elements). The radio's DDC, decimation and RF
spectrum live here [inferred from the IC-7300 architecture; the bitstream was not analysed].

## 3. The DSP: Analog Devices SHARC  [ISA family verified, part inferred]

Scripts: `sharc_ldr.py` (boot-stream walker), `sharc_dataimg.py`, `sharc_imm.py`.

- **No TI AIS image.** The IC-7300's DSP Program starts with AIS magic `0x41504954`. The MK2's
  starts with `0xA5` and has no AIS magic anywhere [verified].
- **Bit-reversed bytes.** Every byte of the boot stream is stored bit-reversed, the convention
  ADI loaders use for flashes read MSB-first [byte transform verified; the reason is inferred].
- **48-bit kernel.** After bit reversal, the first 0x600 bytes are **256 × 48-bit words**. They
  fall into a few SHARC opcode classes: 0x00 (NOP/compute, 109 of 256), 0x06 (jump/call forms,
  for example the kernel's first instruction `0x06BE…`), and **0x0F (`Ureg = imm32`)** used to
  clear a run of registers, which is classic start-up code [opcode-class structure verified].
  The 256-word kernel followed by tagged blocks is the classic SHARC SPI-boot scheme. The `0xA5`
  first byte is, as far as I recall, the 8-bit-packing marker of ADSP-2126x/2136x/214xx SPI boot
  [unverified: the ADI application note could not be fetched].
- **Block stream** from 0x600 [verified by exact header chaining to a final block at 0x22FC0]:
  each block is (LE32 tag, count, address) plus payload.

  | tag | meaning | payload unit | totals |
  |---|---|---|---|
  | 0x1, 0x2 | zero-fill | none | |
  | 0x3 | **VISA code**, 16-bit parcels at short-word addresses | 2 bytes (padded to 4) | 0xD251 parcels at 0x124354–0x131627 (≈107 KB) |
  | 0x4 | 32-bit data | 4 bytes | 0x1E34 words at 0xB2000–0xB98A2 (≈31 KB) |
  | 0x5 | 48-bit code | 6 bytes (padded to 12) | 12 words at 0x8C100 / 0x90763 |
  | 0x0 | final | | |

- **Part:** code stored as 16-bit parcels means the **VISA** (variable-length 16/32/48-bit)
  instruction set, which ADI introduced with the 4th-generation **ADSP-214xx** SHARCs
  (2146x/2147x/2148x). The newer ADSP-SC5xx/2156x use a different (0xAD-signed) boot format.
  So: an ADSP-214xx-class part, exact model unknown [inferred]. The ADSP-2147x/2148x have on-chip
  ROM maths/FFT libraries and FIR/IIR/FFT hardware accelerators, which matters for §4.
- **VISA parcel order:** in code, an instruction's 16-bit parcels are stored high parcel first
  (a float immediate appears with its halves swapped) [verified on many constants].
- **CPU↔DSP link:** the app references SCIF5 (0xE8009800) and SSIF0, the same peripherals the
  IC-7300 uses for its 32-bit command-word link and its audio stream [peripheral references
  verified; protocol not traced for the MK2].

**Comparison with the FT-991A:** the FT-991A DSP is a TI C674x (C6746/C6748 class). The MK2
DSP has a different ISA, compiler and run-time library, so there is no function-level
comparison and no table carry-over to look for. The FT-991A comparison has to be at algorithm
level, as with the FTX-1, and here even that is limited by the missing disassembler.

## 4. DSP constants and tables  [values verified, roles inferred]

The initialised data (≈31 KB) and the 2,771 `Ureg = imm32` immediates in code were inventoried
(`out/dsp/imm_all.txt`, `imm_float.txt`; scan by pattern, not by disassembly, so isolated hits may
be false).

- **Sample rates:** code immediates 48000.0 together with 1/48000 (at 0x125EA9, 0x12E12F,
  0x12F389), **12000.0** (0x12E09D, 0x12E41A) and **8000.0** (0x126961, 0x1296AC). This is
  consistent with a 48 kHz audio/codec rate plus decimated 12 kHz and 8 kHz processing paths
  [constants verified; which paths use them inferred]. The FT-991A audio rate is 12 kHz (WS2).
- **Maths library:** `atan` constants (2−√3, √3−1, √3, π/2), the `sinf` polynomial
  (1/3!, 1/5!, 1/7!, 1/9!), `log`/`exp` constants (log2 e, ln 2), from the C run-time library.
- **Filters:** many 2nd-order-section coefficient sets (rows of the form `b2, a2, a1, 1, 2` and
  biquad banks with poles near the unit circle), e.g. at data words 0x1B64.., 0x6B50..,
  0x9A24.., 0x1B1E4... These are the RX HPF/LPF, TBW, APF and similar banks [inferred from shape].
- **No FFT twiddle or window tables** (Hann, Hamming, sine, sqrt-Hann at N = 64…4096) in the
  initialised data [verified by search]. FFT work, if any, uses runtime-generated or on-chip ROM
  twiddles, or the FFT accelerator [inferred].
- **Smoothing constants:** 0.995 (×2) and 0.02 (×6) as code immediates, and 0.98/0.02/0.99/0.01
  in data or swapped-parcel form. The pair 0.98/0.02 is the decision-directed smoothing used by
  the FTX-1's spectral NR, but on its own it proves nothing here [unverified].
- **Other tables** worth a look once code is readable: a 32-entry quadratic ramp at data word
  0x18320 (0, 0.0087, 0.035, …), a small table `…, 6, 8.5, 15, 25, 40, 65` at 0x6E30 (possibly
  NB width or AGC presets), and 16-entry tables that could be NR level maps.

## 5. MAIN-side features (ARM)  [verified strings and code; roles inferred]

- **Version screen:** Main CPU, Front CPU, DSP Program, DSP Data, FPGA ("DSP(P)", "DSP(D)",
  "Updating DSP/FPGA firmware").
- **Receive DSP controls in the menus:** `NR LEV`; `NB LEV`, `NB DEP`, `NB WID`; `NOTCH` with
  `MN-Q` (WIDE/MID/NAR); `APF` with `APF LV`; `PBT1/PBT2`; `SSB TBW` (WIDE/MID/NAR); per-mode
  `RX HPF/LPF`; `SSB RX Bass/Treble`; AGC F/M/S/OFF; SQL.
- **Decoders and scopes:** `CW DECODE` (new on the MK2 per public comparisons), `RTTY DECODE`
  with log, `AUDIO SCOPE`, `CW FFT`/`RTTY FFT` scopes with averaging, `FFT Scope Waterfall`.
- **CW decoder:** the Morse lookup (binary-tree order `ETIANMSURWDKGO…`, 16 × 16 table at app
  0x201E53F8, with an alternate table and a short prosign list) is used by 0x2001608C and
  0x20016124. These drain a 16-entry ring of element codes and map them to characters. The module
  (≈0x20015B00–0x20016900) has **no floating-point code**, so tone detection and element timing
  happen upstream, most likely in the DSP, with codes delivered over the link [inferred].
- **FFT on the ARM:** the app holds a small float table of sin(2π/N) for N = 64, 128, 256, 512
  at 0x201E3EB8..., i.e. an FFT library on the main CPU, likely for the audio/CW/RTTY scopes
  [table verified; use inferred].
- **Other:** libpng 1.6.12, a TrueType renderer, an RZ/A1 SD driver (`RENESAS RZ/A1 SD Driver
  Ver4.01`), Renesas USB stack (USB-C, dual COM per public notes), DHCP (built-in LAN).

**Against the FT-991A:** the FT-991A already has NB level/width/rejection (menus 023–025), DNR
(15 levels), DNF, IF notch width, APF width, contour level/width, AGC delays per speed, and
CW/RTTY/PSK decoding (operating and CAT manuals). The MK2 control set adds no new *kind* of
control.

## 6. Portability to the FT-991A

Everything ported is a **clean-room reimplementation** from published algorithm families. No
Icom code or tables go into the repo, and none were extracted in a usable form anyway.

| feature | where on the MK2 | what we know | FT-991A equivalent | verdict |
|---|---|---|---|---|
| NR | SHARC DSP | NR level control; 12 kHz path; DD-type constants present but unattributed | DNR (LMS); stage B Wiener in WS5 | see the IC-7300 two-stage leaky LMS (`../icom7300/NOTES.md` §3.2), which this DSP most likely ports |
| NB (level/depth/width) | FPGA or DSP (not located) | three-parameter blanker | NB level/width/rejection already exist | **nothing to port** |
| Manual notch / APF / TBW / HPF-LPF | DSP biquad banks | coefficient sets present, roles unassigned | IF notch, APF, contour, filters exist | **nothing to port**; fresh designs are easier |
| AGC | DSP + external RF AGC (IC-7300 design) | F/M/S presets | AGC delays per speed | **not portable** as an architecture (direct sampling) |
| CW decoder | ARM output stage; front end not located | integer timing/state machine, Morse tree table | FT-991A has a decoder | **nothing to port** |
| Audio/CW/RTTY FFT scopes | ARM FFT (≤512 points) | small FFT on the main CPU | none on the FT-991A screen | **idea only**; already planned (PROGRAM item 5, AF-FFT over CAT) |
| RF scope, waterfall, HDMI | Trion FPGA + RZ/A1 | direct-sampling hardware | swept scope | **not portable** |

**Recommendation:**

1. **Done:** see `../icom7300/NOTES.md`. **Get the original IC-7300 firmware** (public download from Icom). It uses the older plain
   container (`3wfU…` header, Okumura LZSS, no byte obfuscation, per jeskko), and its DSP Program
   is a **TI AIS image of C674x code**: the same ISA as the FT-991A DSP, readable with our
   existing tic6x binutils. Icom's service manual says that DSP's NR/NB/notch/AGC/squelch are
   "based totally on that of the IC-7100". That is a Yaesu-independent, C674x-native algorithm
   source, directly comparable function by function. It is a much better use of effort than the
   MK2 DSP.
2. **MK2 DSP only if needed later:** decoding it needs a SHARC VISA disassembler, written from
   ADI's public *SHARC Processor Programming Reference* (a WS1-style tooling task, several days).
   Do this only if the IC-7300 C674x code turns out to be less informative than hoped, or to
   check whether Icom changed the NR between the generations.

## 7. Open questions

- Exact SHARC part (ADSP-2147x vs 2148x) and the meaning of the `0xA5` first byte.
- The RSA verify routine and key (only relevant if the signature inference matters).
- The CW decoder's front end (DSP vs FPGA) and the CPU↔DSP word protocol on the MK2.
- Roles of the DSP data tables in §4, and where the NR runs (DSP, or FPGA-assisted).
- The resource regions at 0xC00000+ and 0xF80000 and the 0x400000 data block in the main flash
  image; where the front-panel MCU firmware ("Front CPU 1.00") lives, if it is in this file at
  all.

## 8. Files

- `scripts/dat_decode.py`: container decoder and acceptance test (exact consumption and sizes).
- `scripts/autokey.py`, `autokey_search.py`, `autokey_back.py`, `start_search.py`: the autokey
  model, the brute-force on LZSS padding runs, backwards chaining and the vector search.
- `scripts/survey.py`, `period.py`, `runs.py`, `perdiff.py`: entropy and periodicity survey.
- `scripts/sharc_ldr.py`: SHARC boot-stream walker (bit reversal, kernel, tagged blocks).
- `scripts/sharc_dataimg.py`: assembles the 32-bit data blocks into one image at 0xB2000.
- `scripts/sharc_imm.py`: `Ureg = imm32` inventory of the VISA code.
- `out/` (git-ignored): `dec/` decoded domains, the app and its ARM listing; `dsp/` boot blocks,
  the data image and immediate inventories.

Run all scripts with `python3 -I`. ARM listing: wrap `app.bin` with `../ftx1/scripts/mkelf.py`
at 0x20005000 and disassemble with `llvm-objdump --triple=armv7a --mcpu=cortex-a9`.
