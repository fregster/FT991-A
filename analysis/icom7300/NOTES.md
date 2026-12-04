# Icom IC-7300 (original) firmware: static analysis and portability to the FT-991A

Static analysis only. Nothing from the firmware was executed or flashed, and no input file was
modified. Input: the official Icom update file `7300_143.dat` (release 1.43, SHA-256
`4d84a2a6…5c81b3d`, 3,954,089 bytes, local copy under `firmware/icom7300/extracted/`). Every
claim is tagged **[verified]** (checked in bytes, by a reproducible computation or in
disassembly), **[inferred]** (strong reasoning, not fully traced) or **[unverified]**. No Icom
code is reproduced here: only formats, addresses, constants and algorithm-level descriptions.
Decoded images and listings are under `out/` (git-ignored).

This file follows the IC-7300MK2 analysis (`../icom7300mk2/NOTES.md`), which recommended the
original IC-7300 because its DSP is a **TI TMS320C6745 (C674x)**, the same ISA as the FT-991A DSP,
so it can be read with the tic6x binutils we already use. Prior public work used as a starting
point (formats and hardware facts only, no code copied): jeskko's IC-7300 notes (container, LZSS,
DSP flash map, CPU↔DSP opcode table, https://github.com/jeskko/ic7300-homebrew). Everything below
was re-derived from the file; facts that come only from those notes are marked as such.

## 0. Summary

- **Container decoded and validated** [verified]: the older plain `3wfU` container (no byte
  obfuscation), Okumura LZSS, and an MD5 of the stored bytes after each companion component. All
  three components pass their MD5 and decode to the exact sizes in the header.
- **DSP Program is a TI AIS boot image** of C674x code, loaded into L2 at 0x11800000 (the same base
  as the FT-991A DSP), entry `_c_int00` 0x118177A0 [verified]. It disassembles cleanly.
- **The IC-7300MK2 DSP is a port of this DSP** [verified]: about 20 KB of the IC-7300's DSP
  constant data (filter coefficient sets, tables) appears verbatim in the MK2's SHARC data image,
  and 745 of the 776 DSP Data (speech) blobs are byte-identical. What the C674x code does here is
  therefore a good model for the MK2 too, wherever the tables are shared.
- **Adaptive filter found** [arithmetic verified, role inferred]: a **two-stage cascade of short
  (~23-tap) leaky-LMS predictors** with a **double-precision leak of 0.999995**, a **hard clamp of
  every weight to ±0.999995**, a fixed step 0.05 on stage 1 and a selectable step 0.16/0.25/0.35
  on stage 2 (§3.2). This is Icom's adaptive NR/auto-notch core, inherited from the IC-7100
  according to the service manual. It contrasts with the FT-991A DNR (one 128-tap leaky LMS with a
  strong leak of about 0.997–0.9998 and no weight clamp).
- **Not located:** the noise blanker, AGC and squelch. Most of the DSP is reached through function
  pointers, so a static call tree from the audio block routine does not reach them (§3.4).
- **Portability verdict** (§5): no new *feature* (the FT-991A already has NR, NB, notch, AGC), but
  two **parameter/structure ideas** for the WS5 DNR work: the weight clamp as a stability guard, and
  a short fast canceller in front of (or instead of) the long LMS. Both are textbook techniques and
  can be reimplemented clean-room.

## 1. The `3wfU` container  [verified]

| offset | content |
|---|---|
| 0x000 | magic `3wfU`, then ASCII `3.112.003.16` (component version digits; split not confirmed) [bytes verified, meaning unverified] |
| 0x010 | 7 × LE32: main stored size 0x252BF0; DSP Program stored 0x17E46 / decoded 0x27F08; DSP Data stored 0xB03AC / decoded 0xAFF08; FPGA stored 0xAA759 / decoded 0xD1D14 |
| 0x1002C | LE32 decoded size of the main application (0x390B18) |
| 0x10030 | main application, LZSS |
| main size + 0x3C | the three components in order: each is LZSS, followed by a 16-byte **MD5 of the stored (compressed) bytes** |
| end | 2-byte footer |

- LZSS: Okumura (4096-byte ring of zeros, cursor 0xFEE, LSB-first flag bits, 1 = literal, match
  `idx = lo | (hi & 0xF0) << 4`, `len = (hi & 15) + 3`). The same decoder as the MK2, without the
  MK2's autokey layer.
- All three MD5s match, and every decode consumes its stored size exactly and produces the header
  size exactly [verified, `scripts/dat7300_decode.py`].

| image | size | SHA-256 (first 16 hex) | notes |
|---|---|---|---|
| main app | 3,738,392 | `3fe2c629e35d76b2` | marker `SX3765 V1.00-003`, `IC-7300 Ver`, libpng 1.6.12 strings; RZ/A1 per the service manual (not disassembled here) |
| DSP Program | 163,592 | `3093818ec5716abb` | TI AIS (§2) |
| DSP Data | 720,648 | `c27f381f0355c731` | 776-entry (offset, length) directory then speech blobs |
| FPGA | 859,412 | `1f007133672d8c3e` | Altera Cyclone IV per the service manual; not analysed |

## 2. DSP Program: AIS image  [verified]

`scripts/ais2img.py` parses the AIS stream: sequential-read enable, one function-execute (index 5,
args `0x0E000204 0x00060239 0x5`, the PLL/clock set-up in TI's ROM table [inferred]), seven
section loads, jump-and-close to 0x118177A0.

| section | size | content |
|---|---|---|
| 0x11800000 | 0x17B20 | `.text` (C674x, compact 16/32-bit mix) |
| 0x1181EE30 | 0x64C8 | constants: biquad/FIR coefficient sets, tables |
| 0x1182F2F8 | 0x281C | constants and initialised data |
| 0x11832158, 0x118322F8, 0x11832390, 0x11832400 | small | initialised data |

Flat image 0x11800000–0x118325A0 (`out/dec/l2_11800000.bin`); listing:
`objdump -b binary -m tic6x -EL --adjust-vma=0x11800000 -D` restricted to `.text`. The CPU↔DSP
opcode handlers listed by jeskko line up with code here (e.g. opcode 0x20 → 0x11808BB0, the
largest float routine; 0x21 → 0x11807EA0; 0x25 → 0x11806004) [addresses verified; opcode
meanings from jeskko].

### 2.1 Shared with the IC-7300MK2  [verified]

`scripts/shared_runs.py` compares the IC-7300 L2 image with the MK2 SHARC data image
(`../icom7300mk2/out/dsp/data_b2000.bin`). With a 32-byte minimum it finds **64 runs, 20,018
bytes** shared verbatim (95 runs, 20,586 bytes at 16 bytes), out of 28,194 non-zero bytes in the
IC-7300's constant sections: the biquad sets at 0x1181EE2C–0x11823CA0, the 0x11823638 step table
(0.01117, 0.01155, … the jeskko "opcode 0x61" table) and others. Both DSPs use IEEE single
precision little-endian for these tables, so the bytes match directly. Conclusion: Icom ported the
IC-7300 DSP algorithms to the SHARC with the same coefficient data [inferred from the shared
data; code identity cannot be checked without a SHARC disassembler].

`scripts/dspdata_cmp.py`: the DSP Data directories both have 776 entries; **745 blobs are
identical, 31 differ** (entries 24–47 and 167–261 in small groups). The MK2 also moved the
`20001000` tag in front of the directory [verified].

## 3. DSP algorithms  [as tagged per item]

Triage tools: `scripts/c6x_callgraph.py` (call edges and a float-op/SPLOOP profile per function,
292 functions), `scripts/c6x_loops.py` (classifies every SPLOOP body as MAC, in-place UPDATE,
COPY or FILL: 13 MAC, 12 UPDATE, 7 COPY, 81 FILL, 42 other) and `scripts/c6x_xref.py`
(mvkl/mvkh constant cross-reference).

### 3.1 Filter engine  [verified structure, roles inferred]

- **0x118007CC: cascaded biquad, one sample per call.** Argument struct: `int16` section count at
  +0, input gain (float) at +4, coefficient pointer at +8, state pointer at +36. Per section it
  multiply-adds five coefficients with two state words. Called in loops (8 or 4 iterations, one
  per sample) from e.g. 0x1180FF60.
- The 12 UPDATE SPLOOPs at 0x11806228–0x11809A08 (9 multiplies / 9 adds per iteration) are block
  biquad/IIR runners inside the coefficient generators 0x11806004 and 0x11808BB0 (jeskko opcodes
  0x25 IF filter and 0x20 filter coefficient generator).
- No FFT twiddle table and no FFT butterfly loop were found in the DSP. The FT-991A DSP has none
  either; the IC-7300's spectrum scope is FPGA-side.

### 3.2 Two-stage leaky LMS (NR / auto-notch core)  [arithmetic verified, role inferred]

Function 0x1180DEC0 (and an almost identical copy at 0x1180EE88 using the same DP slots, likely
the variant for another mode or rate [inferred]) contains, per call:

1. **Stage 1 prediction:** dot product of the weights with the delay line (SPLOOP 0x1180E114,
   result y1 at DP+712). Error `e1 = d − y1` (d at DP+708, e1 kept at DP+700). Stage 2 predicts
   the same way at 0x1180E2C4. A second code path (from 0x1180E3FC, selected by the byte flag
   DP+690) uses the MAC SPLOOPs at 0x1180E466–0x1180E5EA instead.
2. **Stage 1 update** (SPLOOP 0x1180E182, ILC = 22): for each tap
   `w ← clamp(0.999995·w + g1·x, ±0.999995)`, with `g1 = 0.05039·e1`.
   - The leak multiply is done in **double precision** (`mpyspdp` with the constant
     `0x3FEFFFF583A53B8E` = 0.999995, i.e. 1 − 5·10⁻⁶).
   - The clamp constants are `0x3F7FFFAC` (+0.999995) and its negative, compared with
     `cmpgtdp`/`cmpltdp`.
3. **Stage 2:** the same update on a second weight set (SPLOOP 0x1180E320, ILC = 22) driven by
   `e2 = e1 − y2` with `g2 = μ2·e2`. The leak constant's low word differs (`0x2474538F`); its high
   word was not read [unverified].
4. **μ2 presets** (handler 0x11806D80–0x11806E38, reached from the CPU command dispatcher): default
   **0.16** (`0x3E23D70A`), else **0.25** or **0.35**, chosen from a 4-bit field of the command
   word. A saved copy at DP+724 is restored into DP+720 at 0x118054A8, so μ2 can be set to zero
   temporarily (adaptation freeze) [inferred]. The same handler sets DP+732 to 8 or 32 depending
   on mode 2/3 (role unknown).

What the two stages are for is **inferred**: a short predictor with a long time constant
(τ = 1/(1−A) = 200,000 samples) behaves as a line enhancer (its output y keeps the predictable,
tonal part, which suits a notch when e is used and NR when y is used). Which output the radio uses
for "NR" and which for "auto notch" was not traced.

**Comparison with the FT-991A DNR** (`../dsp/NOTES.md`):

| | FT-991A DNR | IC-7300 LMS core |
|---|---|---|
| taps | 128, block of 48 | ~23 per stage, two stages in cascade |
| leak A | 0.997–0.9998 per level (strong) | 0.999995 (very weak), in double precision |
| step | μ·β ≈ 0.6–0.9 (μ = 4, β table) | 0.05 (stage 1), 0.16/0.25/0.35 (stage 2) |
| weight bound | none (leak is the only regulariser) | hard clamp ±0.999995 on every weight |
| normalisation | none (FTDX10 adds a fixed −10 dB) | none seen (no division by input power) |

### 3.3 Other identified pieces  [values verified, roles inferred]

- **0x11810180: 960-step linear gain ramp.** A counter at DP+452 is clamped to 0…959 and scaled
  by 1/960 (`0x3A888889`), then two outputs are multiplied by the clamped ramp: a mute/unmute or
  cross-fade of 960 samples.
- **0x1180C488:** piecewise-linear interpolation over the 13-point table 0x11824938 (input × 20,
  index clamped at 12). Its caller near 0x1180C510 keeps two 16-entry histories (0x11817BF8,
  0x11817C38). A level-to-gain or meter curve [role unverified].
- Tables: 0x11824D2C = 10^(−k/2) (−10 dB steps); 0x11824BAC = a 64-entry geometric decay;
  0x11825250 = `170 200 425 850` (Hz-like values: CW pitch or RTTY shift/mark set [unverified]).

### 3.4 Not found

The **noise blanker**, **AGC** and **squelch** were not located. The audio block routine
0x11812324 dispatches through function pointers, so the static call tree is shallow; the float
profile alone does not separate them from filter set-up code. A follow-up would trace the jeskko
opcode handlers for NB/AGC settings into the DP slots they write and then find the readers, as
was done for μ2 above.

## 4. MAIN side

Not analysed beyond identification: the MK2 analysis already covers the RZ/A1 MAIN (menus, CW
decoder output stage), and the IC-7300 menu set is a subset of the MK2's.

## 5. Portability to the FT-991A

All of this is **clean-room**: we take the structure and the published-algorithm family, choose
our own parameters, and write our own code. No Icom code or tables go into the repo.

| feature | IC-7300 | FT-991A today | verdict |
|---|---|---|---|
| Adaptive NR/notch core | 2 × ~23-tap leaky LMS, weight clamp, double-precision leak | 128-tap leaky LMS (DNR), separate 64-tap DNF | **idea portable**: add a weight clamp to our DNR v2 as a cheap divergence guard; evaluate a short (16–32-tap) fast stage ahead of the long LMS in the WS5 lab |
| Step presets per mode | μ2 0.16/0.25/0.35 chosen by mode | one β table indexed by level | **parameter idea**: per-mode step scaling in the lab; values are not transferable as-is (different tap count and input scaling) |
| Gain ramps | 960-sample linear ramp | 1e-4 per-sample fade in DNR | nothing new |
| NB / AGC | not located | existing | **no information** |
| Filters | biquad cascades, coefficient generator on the DSP | fixed FIR/biquad sets | nothing to port; our own designs are simpler |

Hardware fit: the IC-7300 runs the same C674x class at a similar clock, so its LMS cost (two
~23-tap stages) is far below the FT-991A DNR's 128 taps; adding a clamp costs two compares per
tap, which the FT-991A DSP budget in `../dsp/NOTES.md` can absorb [inferred].

## 6. Open questions

- Which LMS stage output feeds "NR" and which "ANF"; the stage-2 leak's high word.
- Where the NB, AGC and squelch run (DSP vs FPGA) and their parameters.
- The split of the `3.112.003.16` version string.
- The roles of the 13-point curve 0x11824938 and the 0x11825250 set.

## 7. Files

- `scripts/dat7300_decode.py`: container decoder with MD5 and size checks (imports the MK2
  `dat_decode.py` LZSS).
- `scripts/ais2img.py`: TI AIS parser to a flat L2 image.
- `scripts/c6x_xref.py`, `c6x_callgraph.py`, `c6x_loops.py`: listing triage (constants, call
  graph and float profile, SPLOOP classification).
- `scripts/shared_runs.py`: verbatim byte runs shared between two images (IC-7300 vs MK2).
- `scripts/dspdata_cmp.py`: DSP Data directory comparison.
- `out/` (git-ignored): decoded images, the L2 image, the `.text` listing and the triage outputs.

Run all scripts with `python3 -I`.
