# FT-991A DSP firmware V01.12 (AH067_V0112.dat): static analysis notes

This was static analysis only. Nothing was executed or flashed, and no input file was modified.
Every statement below is tagged as **[verified]** (checked directly in bytes or code),
**[inferred]** (strong reasoning from the code, but not fully traced) or **[unverified]**.

## 1. Processor and architecture

**TI TMS320C674x (C64x+ core plus C67x+ floating point), little-endian.** [verified]

- The code uses C64x+ compact fetch packets. Every 32-byte packet ends in a `0xExxxxxxx` header word,
  for example `e4000000` at 0x1180201C. GNU objdump (tic6x) decodes the whole text section with 0 unknown opcodes.
- It uses floating-point opcodes (`addsp`, `mpysp`, `subsp`, `cmpgtsp`, `intsp`, `spdp`, `dpsp`) and C64x+ opcodes
  (`sploopd`, `spkernel`, `callp`, `addkpc`, `stndw`, `lddw`). Together these mean the core is C674x.
- The interrupt service table is at 0x11802000: 16 vectors of 32 bytes each, with the standard pattern
  `stw b0,*--b15 / mvkl / mvkh / b b0 / ldw *b15++,b0`.
- Memory map: everything loads into 0x11802000–0x11834E04. That is the C674x DSP L2 RAM window
  (0x11800000–0x1183FFFF, 256 KB). The highest loaded address needs more than 64 KB of L2, which rules out a C6742-class part.
- Peripheral fingerprint: the const data holds `0x01D02000` (the McASP0 DMA data port on C6748, C6746 and OMAP-L13x)
  inside what looks like EDMA PaRAM templates at 0x1181E970. It also holds 0x60180000–0x60500000 (the EMIFA CS2 region,
  possibly an FPGA or codec interface). **[inferred]** The part is a C6746 or C6748-class device (or the DSP side of an OMAP-L13x).
  The exact part number is not determinable from the image.
- There are no ASCII strings or version IDs in the DSP image.
- The code was built with the TI C6000 compiler: COFF-ABI `.cinit`, `callp`-based register save/restore helpers
  at 0x11817240/0x11817260, and RTS math tables at 0x1181EA44.

## 2. Container format (`.dat`)  [verified]

| off | type | meaning |
|---|---|---|
| 0x00 | u32 LE | total file size (0x0001E444 = 123972) |
| 0x04 | u32 LE | **checksum = 32-bit sum of every byte from offset 0x08 to EOF** |
| 0x08 | u32 LE | entry point (0x11816DE0 = `c_int00`; it sets SP=0x11835E00, DP/B14=0x11835E08) |
| 0x0C | records | `u32 len, u32 load_addr, len bytes` repeated; terminated by `len == 0` (last 4 bytes) |

The "16-bit checksum C7 08" is really the low half of a 32-bit sum. Bytes 4–7 are `C7 08 A6 00` = 0x00A608C7.

Checksum acceptance test (`scripts/parse_dat.py`, output in `out/container_and_checksum.txt`):

- stock: stored 0x00A608C7, computed 0x00A608C7 → **OK**
- custom: stored 0x00A60A73, computed 0x00A60A73 → **OK**

Sections:

| load addr | len | content |
|---|---|---|
| 0x11802000 | 0x200 | interrupt vector table |
| 0x11802200 | 0x150E0 | .text (code) |
| 0x118172E0 | 0x360C | .cinit (COFF-ABI records: len, dest, data, 8-byte aligned); parsed by `scripts/parse_cinit.py` |
| 0x1181A8F0 | 0x2680 | high-entropy data (7.98 bits/byte), not analysed. It starts with the same bytes as 0x11833528 |
| 0x1181CF70 | 0x1AC8 | .const: FFT twiddles, CTCSS table, **DNR tables**, EDMA templates, gain tables |
| 0x1181EA40 | 0x84 | RTS math constants (double 2^(k/8), log/exp coefficients) |
| 0x1181EAC4 | 0x60 | switch/jump tables (code addresses) |
| 0x11833528 | 0x18DC | high-entropy data (7.88 bits/byte), not analysed |

The patch changes only the 0x1181CF70 section and the checksum. The code is byte-identical. [verified]

File offset ↔ address mapping inside that section: `addr = off - 0x15304 + 0x1181CF70`,
so 0x016C40 ↔ 0x1181E8AC. The author's mapping is correct. The section load base is 0x1181CF70; there is no single global base.
The author's "big-endian floats" description is wrong: the floats are little-endian in the file, and the author printed them as 32-bit word values.

## 3. DNR code

Disassembly excerpt: `out/dis_dnr_init_lms_main_1180d740.txt`. Full text: `out/text_stock.dis`.

- **0x1180DA06 `dnr_process()`** is called **unconditionally** once per audio block from the chain at 0x11809294
  (`out/dis_audio_chain_callsite_11809250.txt`).
  - It reads the DNR level as a halfword at 0x11832096 (set by the host or main CPU). It latches the level into
    state at 0x1182F5C4 and **clamps it to 0..15** (`cmplt a0,16` / `[!a0] mvk 15,a10`). [verified]
  - It decimates or filters 48-sample blocks via 0x11811AA8 and updates a circular delay line.
  - Table lookup [verified]:
    - `A = *(0x1181E8A8 + 4*level)`, stored to the global at DP+400 (0x11835F98).
    - `B = *(0x1181E8F0 + 4*level)`.
    - If `level >= 8` and the on-counter is below 24000: `beta = B` and the counter += 48.
    - Otherwise: `beta = 0.2f * B` (constant 0x3E4CCCCD) and the counter = 24000.
    - So levels 8–15 get a 5× faster adaptation "kick" for the first 24000 samples (counted in steps of 48).
      [inferred] The counter resets when DNR goes from OFF to ON.
  - It calls **0x1180D900 `lms()`** with taps = 128, block = 48, beta, the weights at 0x1182F7D8, and the
    previous error from 0x1182F5BC.
  - If the level is 0, the output stage is skipped (bypass). The LMS still runs. [verified branch; meaning inferred]
  - On an OFF→ON transition the weights are zeroed. The output is then cross-faded from dry to processed:
    `out = g*y + (1-g)*x`, with `g += 1e-4` per sample and g capped at 1.0. [verified arithmetic]
- **0x1180D900 `lms()`** is a **leaky LMS adaptive filter used as an adaptive line enhancer** (ALE). [verified arithmetic]

  ```
  for each sample n (48):
     y = 0
     for i in 0..127:
        w[i] = A * ( w[i] + mu * beta * e_prev * x[n+i] )   ; mu = *(DP+404) = 4.0 (.cinit @0x11835F9C)
        y   += w[i] * x[n+i]
     y = clip(y, ±10);  e = clip(d[n] - y, ±10);  e_prev = e
  ```

  The step size is not normalised by input power; there is no NLMS division. The DNR output is `y`, the prediction:
  this is the classic ALE noise reducer. Periodic or voiced components pass, while broadband noise is not predictable and is reduced.
  It is not spectral subtraction or a Wiener filter. The 512-point FFT twiddle tables in .const belong to other functions.
- `0x1180D760/0x1180D800` initialise the state. They zero the weights, and the DP+400 leak defaults to 0x3F7FBE77 (0.999).

**Meaning of the banks** [verified from the arithmetic]:

- **Bank A = weight leakage factor**, per sample. The time constant is τ = 1/(1−A) samples.
- **Bank B = adaptation step size** (×0.2, ×μ=4).

Indexing: index = level, 0 = OFF. Level n uses 0x1181E8A8+4n and 0x1181E8F0+4n. The author's mapping
(level 1 → E8AC/E8F4) is therefore right. Index 16 (E8E8 = 0.9991, E930 = 0.02) is in the table but unreachable.
[unverified] It was not confirmed in the MAIN CPU firmware that the radio sends 1..15 for front-panel DNR 1..15.
The OFF=0 bypass makes it very likely.
The sample rate is **[unverified]**, so the 24000-sample "kick" (0.5 s at 48 kHz, 2 s at 12 kHz) and the τ values in ms are unknown.
Update (2026-12-01): the FTDX10 IFDSP shares this code base, and both images contain 1/12000 and 12000/2π
constants and 48-sample blocks. That makes **12 kHz** the likely audio processing rate **[inferred]**. Confirming it
from the clock and McASP setup is workstream WS1's first task.

## 4. Patch assessment

See `out/dnr_tables.txt`. The patch changes levels 1, 3, 4, 5, 7 and 8 in bank A, and levels 1, 3 and 4 in bank B.

- **Raising A from about 0.995–0.9975 to 0.9994–0.99975** cuts the leakage by 8–12×. The leak time constant goes from
  200–400 samples to 1667–4000 samples.
  - Leakage acts like a regulariser, λ ≈ (1−A)/(A·μβ), that shrinks the weights toward zero. Less leakage means the
    filter converges closer to the full Wiener/ALE solution.
  - Audible effect: the processed output gets louder and "fuller", and passes more weak periodic content (voice harmonics, CW).
  - The cost is longer memory. Weights keep old spectral structure for longer, so expect more tonal "ringing/watery"
    artifacts and slower recovery after QSB or a change of station.
  - In practice it makes levels 1–8 behave like stock levels 9–15, which already use A ≈ 0.9991–0.99935.
- **Raising B** (level 1: 0.82→0.92, level 3: 0.66→0.82, level 4: 0.62→0.77; up to +24%) makes adaptation faster and more aggressive.
  Faster tracking also means more misadjustment noise, so the output is "busier" or "swirly".
- **Stability risk:**
  - Plain LMS with 128 taps is stable only when μβ·128·P_x < 2. The patch raises μβ at level 1 from 0.656 to 0.736.
  - Without power normalisation, the margin depends on the input level, which is unknown from static analysis.
  - Raising A toward 1 removes most of the damping that protects against weight drift with non-persistent or narrowband input.
  - Mitigations: outputs are clipped to ±10, and levels < 8 never get the 5× kick. Divergence would sound like loud
    distortion or tones. The author's own test advice covers this.
  - Risk is **moderate rather than catastrophic**. It is [unverified] without bench testing.
- **Inconsistent result:** levels 2 and 6 were left at stock (A=0.9971/0.9965). The patched curve is therefore
  non-monotonic, with τ = 4000, 345, 2857, 2500, 2222, 286, 1818 for levels 1..7. Levels 2 and 6 will sound noticeably different from their neighbours.
- **CORRECTION (2026-12-01): it *is* a backport, but an incomplete one.** **[verified]**
  - This replaces the earlier conclusion that it was "a hand retune, not a backport". That conclusion was reached
    before any newer Yaesu DSP image was available.
  - The patched values are the FTDX10 IFDSP V01.20 DNR tables (see `analysis/ftdx10/NOTES.md`), copied with three
    entries missed: level 2 in both banks and level 6 in bank A.
  - It also leaves out the FTDX10 code changes that go with those tables:
    - a fixed −10 dB scaling of the DNR input, restored by +10 dB on output. This makes adaptation about 10×
      gentler, which is what keeps the larger step sizes stable;
    - a 15000-sample fast-start instead of 24000;
    - half the fade-in rate.
  - The FTDX10 A values do form a linear ramp of −0.00005 per level, which is why they looked like an extrapolation.
  - The code is unchanged, so no new algorithm was backported. The FTX-1 uses a different, FFT-based NR
    (`analysis/ftx1/NOTES.md`).
- The checksum was updated correctly, and the container is otherwise valid.

## 5. Other tunable candidates (not modified; purposes [inferred] unless noted)

| where | what |
|---|---|
| code 0x1180DC2C (`0x3E4CCCCD` = 0.2) | steady-state step scale for all DNR levels (an immediate in code) |
| code 0x1180DBE4 (24000), 0x1180DC10 (48) | length of the DNR fast-adapt kick |
| code 0x1180DC80 (128) | LMS tap count (the buffer sizes must match, so do not touch) |
| .cinit → 0x11835F9C = 4.0 | LMS μ (global step), [verified] used only by `lms()` |
| code 0x1180D8C0 (0.999) | default leak before the first DNR block |
| code 0x1180DD18 (1e-4) | DNR fade-in rate |
| const 0x1181E8E8 / 0x1181E930 | unused index-16 entries |
| const 0x1181E840 | 52 u16 values 29..108, ascending (bin or band indices: contour/notch/scope?) |
| const 0x1181E9B8 | gain table 11,10,9.5,9,8.5,8,7,6,5,3,1 dB (linear) |
| const 0x1181E770 | CTCSS tone table (88.5 default, then 67.0–254.1 Hz), not a tuning target |
| const 0x1181CF70–0x1181E76F | FFT twiddle tables (up to N=512); do not touch |
| .cinit 0x1182B110 / 0x1182B5A0 (291 taps) and 0x1182BA30 / 0x1182BD28 (189), 0x1182C020 / 0x1182C1B8 (101), 0x1182C350 (91) | FIR coefficient sets. Each pair is one with sum≈0 and one with sum≈1.0 (bandpass/highpass plus lowpass), likely IF/AF filters or decimators |
| .cinit 0x11831600–0x11831A10 with pointer tables 0x11831A30/0x11831A50 and section counts 0x11831A70 | biquad cascades (b0 b1 b2 a1 a2 patterns, e.g. 0.9836 −1.9672 0.9836) for 7 filter selections (likely audio HPF/LPF or contour) |
| .cinit 0x1182D6A0… with pointers 0x1182DA10/0x1182DA20 | more IIR sections (4 selections) |
| .cinit 0x1182CFE0–0x1182D2C8 | 17/21-entry tables of about 15600–35200 and ±500 (frequency offset/width tables per setting?) |
| .cinit 0x118327D0 | 81-entry dB table 10^(k/20), −40..+40 dB (AGC/level mapping?) |
| .cinit 0x11831AA0 / 0x11831C30 | 99-point 0→1 ramps (raised-cosine and linear): CW keying envelope or fade shapes |

The audio chain at 0x11809250 calls, in order: 0x1180E560, 0x11810510 (mode 6), 0x1180CA8C (mode 5/6),
0x118072C0, **0x1180DA0C (DNR)**, 0x11811E8C, 0x1180692C, 0x118115C8. NB, DNF (auto-notch) and AGC are presumably among
these, but **they were not identified** in this pass.

## 6. FW-DSP.exe (untrusted, inspected statically only)

- PE32 i386, Borland Delphi (TimeDateStamp 1992-06-19 is the usual Delphi placeholder), **unsigned**,
  with no overlay. SHA-256 07ca8d4d…6a95.
- VERSIONINFO: "YAESU MUSEN CO., LTD.", "FW-DSP for FT-991/A", 2.1.0.3 / 2.01, ©2016.
  The UI strings match a Yaesu-style updater (AH057 = FT-991, AH067 = FT-991A file masks; [POWER]+[F]+[MENU]+[BAND] instructions).
- Imports cover serial I/O (SetCommState, WaitCommEvent, …), GUI, the registry and INI files.
  There are **no network imports and no network strings** (no http, ws2_32 or wininet), and no shell/exec strings.
  LoadLibraryA/GetProcAddress exist, as is normal for Delphi VCL.
- File handling (0x489300, disassembly in `out/fwdsp_exe_file_load_checksum_send_489300.txt`):
  1. It reads the file raw into a zero-filled 256 KB buffer and rejects files over 256 KB.
  2. It computes a 32-bit byte sum of the whole buffer, **header included**, which is a different value from the in-file checksum.
     It only formats this as "CHECKSUM %8.8x (PC)" for display or logging.
  3. It then sends the file **unchanged** in 1024-byte blocks over the COM port and waits for an acknowledge byte per block.
- **The PC tool does not validate the in-file header checksum.** If anything checks bytes 4–7, it is the radio's bootloader. [unverified]
- Nothing malicious was found in this static pass. Provenance still cannot be proven, because the binary is unsigned.
  Prefer the copy from Yaesu's website and compare hashes.

## 7. Memory map and free space (WS2 D2.2)

Method: every MVKL/MVKH address pair in `.text` (1,196 pairs), every B14 (DP) offset, every
`.cinit` destination, and every aligned 32-bit word of the loaded image (`.cinit` payloads,
`.const`, EDMA templates, switch tables) were scanned for addresses in L2 (global
0x118xxxxx and local alias 0x008xxxxx). "No references" below means none of these
found an address in the range. Scratch scanners are not committed; the method is
reproducible from `out/text_stock.dis` and `out/stock/l2_flat_11800000.bin`.

### 7.1 Layout of L2 (0x11800000–0x1183FFFF, 256 KB)

| range | size | content | tag |
|---|---|---|---|
| 0x11800000–0x11801FFF | 8 KB | **not in the .dat.** The image's reset vector (0x11802000) branches to 0x11800020, so something resident (a boot loader or its vector table) lives here. **Not free.** | verified (branch target); inferred (role) |
| 0x11802000–0x118021FF | 512 B | interrupt vector table (ISTP is written at 0x11815C70) | verified |
| 0x11802200–0x118172DF | 86 KB | `.text` | verified |
| 0x118172E0–0x1181A8EB | 13.8 KB | `.cinit` (consumed by `_auto_init` at boot, but rewriting it changes boot) | verified |
| 0x1181A8F0–0x1181CF6F | 9,856 B | high-entropy blob 1 (shared with the FTDX10). **No code or data references in either image.** | verified (no refs); purpose unknown |
| 0x1181CF70–0x1181EB23 | 7.1 KB | `.const`, RTS constants, switch tables | verified |
| **0x1181EB24–0x11821FFF** | **13,532 B** | **gap: not loaded, no references** | inferred free |
| 0x11822000–0x11833527 | 70 KB | run-time data: `.far`/`.bss` arrays (lowest referenced address 0x11822000), EDMA buffers (0x11825CA0, 0x118260A0), `.cinit` destinations 0x1182B110–0x11833xxx, DNR state 0x1182F578–0x118301D8, parameter window from 0x11832000 | verified (references) |
| 0x11833528–0x11834E03 | 6,364 B | high-entropy blob 2. No references, and it lies inside the stack's growth range (§7.2), so its contents are overwritten at run time | verified (no refs); inferred (overwritten) |
| 0x11834E04–0x11835DFF | 4 KB | stack (SP = 0x11835E00 after `and -8`, grows down) | verified (c_int00) |
| 0x11835E08–0x11835FBF | 440 B | near `.bss` via DP: B14 = 0x11835E08, highest DP offset 436 (halfword), last `.cinit` destination 0x11835FBC (2 bytes) | verified |
| **0x11835FC0–0x11837FFF** | **8,256 B** | **not loaded, no references; RAM in every possible L2 cache mode** | inferred free |
| 0x11838000–0x1183FFFF | 32 KB | not loaded, no references. RAM only if L2 cache is off. The application never writes L2CFG (no 0x0184xxxx references), but the boot loader is not in the image, so its L2 mode is unknown | unverified |

Why the cache caveat stops at 32 KB: C674x L2 cache is taken from the top of L2 in
steps of 32/64/128/256 KB. Any mode above 32 KB would overlay the application's own data
at 0x11830000–0x11835FBF, so the only possible cache modes are 0 and 32 KB. [inferred]

### 7.2 Stack and heap

- Stack: SP starts at 0x11835E00 (c_int00 0x11816DE0: `mvk/mvkh 0x11835E04,b15; and -8`).
  The DNR path alone needs at least 64 (0x11804A84 register save) + 3,872 + 64 (audio chain
  0x11808C20: `addk -3872,b15` plus the save helper) + 392 + 64 (DNR) = **4,456 bytes**, more
  than the 4,092 bytes between SP and the end of blob 2. The stack therefore reaches at
  least 364 bytes into blob 2's load range. [verified: frame sizes; inferred: the path is
  taken] Whether interrupts nest on the same stack was not checked. [unverified]
  **Do not place anything in 0x11833528–0x11835E07.**
- Heap: no `malloc`/`.sysmem` base was found (no reference to any address that is not
  accounted for above). [inferred: no heap]
- Other RAM: no references to L1P/L1D SRAM (0x11E00000/0x11F00000), shared RAM
  (0x80000000 appears only as a float sign mask) or DDR (0xC0000000; no DDR controller
  setup). The 128 KB shared RAM of a C6746/C6748 would be a large free region if the part
  has it and it is powered; [unverified], needs the part number and a bench test.

### 7.3 Free-space totals

| confidence | regions | total |
|---|---|---|
| inferred free (no references, RAM in all cache modes) | 0x1181EB24–0x11821FFF, 0x11835FC0–0x11837FFF | **21,788 B (21.3 KB)** |
| plus, if the boot loader leaves L2 cache off | 0x11838000–0x1183FFFF | 54,556 B (53.3 KB) |
| not counted (purpose unknown) | blob 1 | +9,856 B |

The earlier "about 45 KB free" estimate (PROGRAM.md) counted the whole top of L2; the
stack and `.bss` occupy part of it, and the top 32 KB depends on the cache mode.

**Placement advice for patch code (WS4/WS6):** prefer 0x1181EB24 upward. It starts exactly
where the last `.const`-area record (switch tables, 0x1181EAC4, length 0x60) ends, so a
patch can **grow that record's length** instead of adding a new record to the `.dat`. Whether
the boot loader accepts new or longer records is [unverified] and is part of the WS6 no-op
hook bench test. Use 0x11835FC0–0x11837FFF for larger state buffers.

## 8. DNR symbols and hook specification (WS2 D2.5, DNR part)

This is the symbol table WS4 needs before WS1's `re/symbols/dsp.toml` (D1.4) exists. Every
"verified" row is also machine-checked by `scripts/dnr_hook_check.py` against
`AH067_V0112.dat` (17 instruction words, both tables; result: ALL OK). Corrections to §3/§5:
the DNR entry point is **0x1180DA0C** (0x1180DA06 is inside the `lms()` epilogue), and the
per-sample fade step is at 0x1180DD94/0x1180DDB0, not 0x1180DD18.

### 8.1 Symbols

| symbol | address | kind | notes | tag |
|---|---|---|---|---|
| `audio_chain` | 0x11808C20 | function | receive audio block chain; frame 3,872 B; called from 0x11804B68 | verified |
| `dnr_callsite` | 0x11809294 | `callp .S2 0x1180DA0C,b3` (0x1008F193) | the only call to `dnr_process`; standard (non-compact) fetch packet 0x11809280 | verified |
| `dnr_process` | 0x1180DA0C–0x1180DE77 | function | `void dnr_process(float *buf)`; buf = 48 float32 samples, processed in place | verified |
| `lms` | 0x1180D900 | function | 128-tap leaky LMS, called once per block from 0x1180DC90 | verified |
| `save_regs` / `restore_regs_ret` | 0x11817260 / 0x11817240 | RTS helpers | push/pop A10–A15, B10–B14, B3 (64 B); `callp …,a3` to save, `callp` to restore and return | verified |
| `biquad_block` | 0x11811AA8 | function | one biquad section over n samples (A4 in, B4 coeffs, B8 = n); DNR calls it 6× on its input | inferred (role) |
| `param_dnr_level` | 0x11832096 | s16 | DNR level from MAIN, 0 = off; clamped to 0..15 | verified |
| `dnr_level_latched` | 0x1182F5C4 | u16 | last level seen | verified |
| `dnr_kick_counter` | 0x1182F5C8 | u32 | fast-start sample counter (read at 0x1180DBEC, compared with 24000, stored at 0x1180DC54) | verified |
| `dnr_leak_cur` | DP+400 = 0x11835F98 | float | current A (leak) for `lms()` | verified |
| `lms_mu` | DP+404 = 0x11835F9C | float | 4.0, from `.cinit` | verified |
| `dnr_weights` | 0x1182F7D8 | float[128] | LMS weights | verified |
| `dnr_tab_leak` (A) | 0x1181E8A8 | float[17] | index = level | verified |
| `dnr_tab_step` (B) | 0x1181E8F0 | float[17] | index = level | verified |

### 8.2 Calling convention at the call site [verified unless noted]

```
11809294: 1008f193   callp .S2 0x1180da0c,b3        ; B3 <- return address
11809298: 120302fc   || addaw .D1X b15,770,a4       ; A4 = SP+0xC08 = &buf[0]
1180929c: 10118193   callp .S2 0x11811e8c,b3        ; next stage, same buffer
```

- TI C6000 COFF ABI: argument 1 in **A4**, return address in **B3**, SP = **B15** (8-byte
  aligned), DP = **B14**. Callee-saved: **A10–A15, B10–B14**. Scratch: A0–A9, B0–B9,
  A16–A31, B16–B31, ILC/RILC.
- `dnr_process` returns nothing; the caller recomputes A4 for the next stage in the same
  packet, so it relies on no register surviving the call.
- `dnr_process` reads the level itself from 0x11832096; no other argument is passed. The
  parameter window 0x11832000+ is written by the MAIN-CPU link handler (the transport is
  [unverified] here; see D2.1 and WS3).
- Output: `buf[n] = g·y[n] + (1−g)·buf[n]` written back through A4 (`stw b0,*b4++` with
  B4 = A13 = A4). With level 0 the output stage is skipped and `buf` is unchanged.
- Run context (ISR or main loop) is [unverified] until the D2.1 interrupt map is done; the
  callers are 0x11808C20 ← 0x11804A84 ← 0x11815044.

### 8.3 Stage A patch sites (FTDX10 parameter set)

| what | site | stock | FTDX10 value | patch | tag |
|---|---|---|---|---|---|
| leak table A, levels 1–8 | 0x1181E8AC–0x1181E8C8 | 0.9971…0.9975 | 0.99975…0.99940 (−5e-5/level) | data | verified |
| step table B, levels 1–4 | 0x1181E8F4–0x1181E900 | 0.82/0.74/0.66/0.62 | 0.92/0.87/0.82/0.77 | data | verified |
| fast-start limit | 0x1180DBE4 `mvk 24000,b4` (0x022EE02A) **and** 0x1180DC34 `mvk 24000,b0` (0x002EE02A) | 24000 | 15000 (FTDX10 also has two sites, 0x1180AA24/0x1180AA68) | 16-bit immediate, both sites | verified |
| fade-in step per sample | 0x1180DDB0 `mvkh 0x38D1,b4` (0x021C68EB) | 1e-4 (0x38D1B717) | 5e-5 (0x3851B717) | change MVKH to 0x3851 only; MVKL 0xB717 (0x1180DD94) stays | verified |
| OFF→ON reset value | 0x1180DD18/0x1180DD54 (a5) | 1e-4 | 1e-4 (FTDX10 0x1180A574/0x1180A580 kept it) | **do not change** | verified (value); inferred (role) |
| steady-state step scale | 0x1180DC2C/0x1180DC30 | 0.2 | 0.2 | none | verified |
| −10 dB in / +10 dB out | none in stock | — | ×0.31622776 (0x3EA1E89B) into a scaled copy; ×3.1622777 (0x404A62C2) on the cross-faded output (FTDX10 0x1180A800, 0x1180ACA4) | **code hook**, §8.4 | verified (FTDX10 behaviour) |

The fade step is shared by both cross-fade loops: the second loop (0x1180DE0C) is reached
by a branch at 0x1180DD8C whose delay slots execute the MVKL/MVKH at 0x1180DD94/0x1180DDB0,
so one MVKH patch covers both. [verified by reading the delay slots]

### 8.4 Hook for the −10 dB / +10 dB scaling

**Retarget the single `callp` at 0x11809294 to a wrapper** placed in free L2 (§7.3). Only
the 21-bit displacement changes: `word = 0x10000013 | (((W − 0x11809280) >> 2) & 0x1FFFFF) << 7`
(check: W = 0x1180DA0C gives the stock 0x1008F193). The parallel `addaw` at 0x11809298 is
untouched. CALLP reaches ±4 MB, so any L2 address works.

Wrapper behaviour (our own code, written by WS4/WS6):

1. Save B3 and one callee-saved register (e.g. A10) on the stack; keep SP 8-byte aligned.
2. `A10 = A4`; multiply the 48 floats at A4 by 0.31622776f in place.
3. `callp 0x1180DA0C` with A4 = A10.
4. Multiply the 48 floats at A10 by 3.1622777f in place.
5. Restore A10 and B3, `b b3`.

Equivalence with the FTDX10 [inferred]: the FTDX10 scales a copy and processes the copy
(pre-filter, delay line, LMS, cross-fade dry term), then writes `(g·y + (1−g)·x_s)·3.162`
to the original buffer. Scaling the buffer in place before the stock function gives the
same signal at every internal point, because the FT-991A uses the buffer as both the
pre-filter input and the dry cross-fade term. Differences: with level 0 the FT-991A buffer
comes back multiplied by 0.31622776·3.1622777 ≈ 1 (float error about 1e-7, negligible);
the wrapper may instead skip both multiplies when `*(s16*)0x11832096 == 0`.

Cost: two 48-sample multiply loops, about 120 cycles per block with SPLOOP (the budget is D2.3).
Stack: 8 extra bytes on a path that already overruns the nominal 4 KB stack
(§7.2), so the wrapper must not add a large frame.

## Files

- `scripts/dnr_hook_check.py`: checks the DNR symbols and stage A patch sites (§8) in
  `AH067_V0112.dat`; seed for WS1's drift tests.
- `scripts/parse_dat.py`: parses the container, verifies the checksum, and dumps sections plus a flat L2 image.
- `scripts/parse_cinit.py`, `scripts/classify_cinit.py`: decode the .cinit records.
- `scripts/dump_words.py`: word/float dump of the flat image.
- `scripts/dnr_tables.py`: DNR tables, stock vs custom, with derived τ and μβ.
- `scripts/README_build_disassembler.txt`: how the tic6x objdump was built and used.
- `out/`: section dumps (`stock/`, `custom/`), full disassembly, excerpts, and table dumps.
