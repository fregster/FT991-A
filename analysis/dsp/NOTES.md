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
  **Vendor documentation:** Yaesu's FT-991A product page states that the DSP is a TI **TMS320C6746**
  (3000 MIPS / 2250 MFLOPS, the 375 MHz speed grade). The firmware itself cannot tell C6745/6746/6747/6748
  apart, and its PLL set-up and constants give 368.64 MHz [inferred]. See `RECLAIM.md` §3.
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
**Update (WS2 D2.1):** see §9. The ÷8 decimation is verified; 96 kHz (converter) and 12 kHz
(processing) stay [inferred] (strong) because the codec, not the DSP, generates the audio clocks.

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
these, but **they were not identified** in this pass. **Update (WS2 D2.4):** see §10 for the roles of
every chain function (0x1180E560 CW zero-in, 0x11810510 CTCSS, 0x1180CA8C notch, 0x118072C0 DNF,
0x11811E8C contour, 0x1180692C band-pass, 0x118115C8/0x11810D38 high/low-cut). NB and AGC are still open.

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
| **0x1181EB24–0x11821FFF** | **13,532 B** | **gap: not loaded, no references** | free: verified (static), see §7.4 |
| 0x11822000–0x11833527 | 70 KB | run-time data: `.far`/`.bss` arrays (lowest referenced address 0x11822000; its first 15,480 B, 0x11822000–0x11825C77, belong to the stock DNF alone, §7.4), EDMA buffers (0x11825CA0, 0x118260A0), `.cinit` destinations 0x1182B110–0x11833xxx, DNR state 0x1182F578–0x118301D8, parameter window from 0x11832000 | verified (references) |
| 0x11833528–0x11834E03 | 6,364 B | high-entropy blob 2. No references, and it lies inside the stack's growth range (§7.2), so its contents are overwritten at run time | verified (no refs); inferred (overwritten) |
| 0x11834E04–0x11835DFF | 4 KB | stack (SP = 0x11835E00 after `and -8`, grows down) | verified (c_int00) |
| 0x11835E08–0x11835FBF | 440 B | near `.bss` via DP: B14 = 0x11835E08, highest DP offset 436 (halfword), last `.cinit` destination 0x11835FBC (2 bytes) | verified |
| **0x11835FC0–0x11837FFF** | **8,256 B** | **not loaded, no references; RAM in every possible L2 cache mode** | free: verified (static), see §7.4 |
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
| free, verified (static, §7.4; RAM in all cache modes) | 0x1181EB24–0x11821FFF, 0x11835FC0–0x11837FFF | **21,788 B (21.3 KB)** |
| reusable only once the stock DNF is fully replaced (§7.4) | 0x11822000–0x11825C77 | +15,480 B |
| plus, if the boot loader leaves L2 cache off | 0x11838000–0x1183FFFF | 54,556 B (53.3 KB) |
| not counted (purpose unknown) | blob 1 | +9,856 B |

The earlier "about 45 KB free" estimate (PROGRAM.md) counted the whole top of L2; the
stack and `.bss` occupy part of it, and the top 32 KB depends on the cache mode.

**Placement advice for patch code (WS4/WS6):** prefer 0x1181EB24 upward. It starts exactly
where the last `.const`-area record (switch tables, 0x1181EAC4, length 0x60) ends, so a
patch can **grow that record's length** instead of adding a new record to the `.dat`. Whether
the boot loader accepts new or longer records is [unverified] and is part of the WS6 no-op
hook bench test. Use 0x11835FC0–0x11837FFF for larger state buffers.

### 7.4 Who touches the free regions and the stock DNF RAM (issue #60)

"Verified (static)" in this section means: every check below was run over the whole
loaded image and found nothing, and the remaining gaps are named. It does not cover the
resident boot loader at 0x11800000 (not in the image), which runs only before `c_int00`.

**The two free regions.** `scripts/gap_scan.py … 1181EB24 11822000` and
`… 11835FC0 11838000` report nothing for either region: no data
value at any byte offset, no `.cinit` destination, no MVKL/MVKH pair, no branch target.
For the top region, which lies above DP, the DP reach was checked separately: the
largest real B14 offset is 436 (halfword, 0x11835FBC); the only larger offsets in the
listing (26008–109960 at 0x118171B0–0x11817204) are a constant table inside `.text`
decoded as instructions next to undefined opcodes. `addaw b14,n` (address-of) uses n ≤ 106
words. **Both regions: free, verified (static).**

**The stock DNF RAM, 0x11822000–0x11825C77 (15,480 B).** Layout [verified from the
init 0x11807240 and the formed addresses]:

| range | size | content |
|---|---|---|
| 0x11822000–0x11822E1B | 3,612 B | canceller struct 1 (0x11822006: latched DNF on/off, +0x098) |
| 0x11822E1C–0x11823C37 | 3,612 B | canceller struct 2 (0x11823C30 = 1.0 at init) |
| 0x11823C38–0x11823C77 | 64 B | DNF state (zeroed by the init) |
| 0x11823C78–0x11825C77 | 8,192 B | ring of 2,048 floats, index DP+340 masked to 11 bits (`extu b0,21,21` at 0x118076E0) |

The next object, at 0x11825C78, is a 40-byte block cleared by 0x11804800 and used by
INT5 and the command handler with positive offsets only; the EDMA TX buffers start at
0x11825CA0. Nothing lies below 0x11822000 except the gap.

`scripts/dnf_ram_scan.py` checks, over the whole image [all verified, exit status 0]:

1. No data value (any byte offset, every record including both blobs, global or local
   alias) lies in the range, and no `.cinit` record writes it.
2. All 37 MVKL/MVKH pairs that form an address in the range are inside the DNF family
   0x11806B00–0x1180779F (uncalled clear helper 0x11806B00, reset 0x11806B74, on/off latch
   0x11806CCC, canceller 0x11806F20, init 0x11807240, DNF 0x118072C0).
3. B14-relative accesses cannot reach it (unsigned offsets, DP = 0x11835E08).
4. Code outside the family enters it only by three direct calls: the chain
   (0x1180928C → 0x118072C0), the INT5 path (0x11804118 → 0x11807240) and start-up
   (0x11814FE8 → 0x11807240). The meter 0x118077A0 starts after the family.
5. No data word and no MVKL/MVKH pair outside the family holds a family code address, so
   no indirect call can reach it. The only data words pointing into it are the family's
   own switch table 0x1181EB14–0x1181EB23, whose address is formed only at 0x118072E0.
6. The DP variables the family owns (DP+328..343: a float, two state halfwords,
   the state-machine word at DP+336 and the ring index at DP+340) are used only inside it.
   None holds a pointer; the family stores pointers into its RAM only into its own structs
   and its stack frames [store survey: inferred].
7. EDMA: the two PaRAM templates move 256 B between McASP0 and 0x118260A0 (RX) or
   0x11825CA0 (TX). PaRAM is written by the EDMA setup 0x1180F868–0x1180F9B4 (through
   0x11804D48/0x11804E64, the only callers) with the buffers 0x118260A0/0x118262A0 and
   0x11825CA0/0x11825DA0, and by INT5 at 0x11803C6C with 0x11825CA0/0x11825DA0 [verified].
   The other uses of the CC base (built as `7 << 22` at 0x1180FA18, 0x11812BE6,
   0x11812C18) pass channel numbers to 0x11805100/0x11805260 [inferred: enable/trigger,
   no addresses]. No IDMA (0x0182xxxx) address is formed. The family passes its RAM only
   to `memset` 0x11816660 and the biquad 0x11811AA8, as arguments.

When the init 0x11807240 runs [verified call sites; condition meaning unverified]:

- **Start-up, once:** 0x11814FE8 in `main`'s list of initialisers, before GIE is set
  (0x11815034) and before the main loop.
- **INT5, repeatedly:** 0x11804118 is in the INT5 path, after `callp 0x1180E0D0`
  (0x118040B0) returns non-zero: the 32-sample block buffer is zeroed, then the AGC init
  0x11807884 and the DNF init run. 0x1180E0D0 returns 0 when the halfword 0x11832AFA is 0,
  and 0x11832AFA holds bits 12–15 of parameter id 0x70 (+0x0EC), latched whenever that
  field changes (0x1180E100–0x1180E128). So while bits 12–15 of id 0x70 are non-zero the
  DNF is re-initialised **on every INT5 block (3 kHz), in interrupt context**. What id
  0x70 means is unknown (MAIN sender 0x697A, analysis/main/dsp_link.md §4).
- **Not** on mode or band changes: the mode-change routine 0x11814D80 and every other
  caller were checked (item 4). The DNF's own reset 0x11806B74 is called only from inside
  the DNF (0x118074D4); the on/off latch 0x11806CCC clears the structs itself when +0x098
  changes.

**Verdict: SAFE TO BORROW once all three calls are redirected** [verified (static)]. A
patch that reuses the range must retarget 0x1180928C, 0x11804118 and 0x11814FE8 (or
neutralise the last two), and then nothing in the stock image reads or writes
0x11822000–0x11825C77. Notes for the replacement reset:

- It runs from INT5 at 3 kHz while id 0x70 bits 12–15 are set, so it pre-empts the main
  loop, possibly in the middle of our own DNF or Wiener block. It should only set a flag
  that our main-loop code acts on, and must not touch state the main loop is using.
- Stock DNF semantics to keep: full reset at start-up and on every such INT5 block; the
  structs are also cleared on an on/off change of +0x098.

Residual risk [unverified]: an address built some other way than MVKL/MVKH or a data
pointer (for example a far index from a `.const` base, the nearest of which is 13.5 KB
below) was not modelled; none was seen in the store survey. A bench step would settle it:
retarget the two init calls to a stub that fills the range with a canary pattern, and let
the no-op DNR hook check the canary every block and toggle the GPIO timing pin
(0x01E26018 bit 17) or mute on a mismatch; run all modes, TX/RX and band changes.

### 7.5 Reclaimable space survey, first pass

The full survey is in `RECLAIM.md`, with the tool `scripts/reach.py` (reachability from
`c_int00`, the vectors, switch tables and `.cinit` code pointers). Summary:

- **`.cinit` after boot** (0x118172E0–0x1181A8EB, 13,836 B): run-time RAM once `_auto_init`
  has run. The only reference is the base formed in `c_int00` at 0x11816E14 [verified (static)].
- **Blob 1** (0x1181A8F0–0x1181CF6F, 9,856 B): its own loaded record, which nothing in the
  image reaches [verified (static)]. Its purpose is unknown.
- **Dead stock `.text`**: 11,960 B in 114 spans, 9,760 B of them in whole fetch packets.
  Almost all are whole functions with no caller: unused EDMA3/McASP/UART driver entry
  points, copies of application functions, and RTS pieces (roles [inferred]).
  **Second pass (`RECLAIM.md` §9, `scripts/dead_verify.py`):** unreachability is
  [verified (static)] for the 41 spans of 40 B or more, which hold 9,696 B in whole
  packets. The largest run is 0x11805620–0x11805C5F (1,600 B). All 76 register branches
  are classified, and no code address is computed.
- Under every dnr-v2b set, the DNF family code becomes dead, and nothing else does. The
  DNF RAM (15,480 B) is unused by the NLMS image. Moving `wnr_buf` there frees 1,152 B of
  region A at once.
- **Shared RAM** (128 KB at 0x80000000, C6746 per Yaesu): never referenced or powered by
  the application [verified (static)]. Usability is [unverified]; there is a bench procedure
  in `RECLAIM.md` §7.2.

Correction to §10.3: 0x1180DF48 (the +0x0EC transmit function) has **no static caller**.
No branch, call, code constant or data word reaches 0x1180DE78–0x1180E08B [inferred,
`reach.py`]. 0x1180E0D0 is live.

## 8. DNR symbols and hook specification (WS2 D2.5, DNR part)

This is the symbol table WS4 needs before WS1's `re/symbols/dsp.toml` (D1.4) exists. Every
"verified" row is also machine-checked by `scripts/dnr_hook_check.py` against
`AH067_V0112.dat` (25 instruction words, both tables; result: ALL OK). Corrections to §3/§5:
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
  parameter window 0x11832000+ is updated by the command handler 0x1180EB20, which the
  main loop calls before every audio block (§10.1) [verified call; inferred role]. The
  MAIN↔DSP transport is probably UART0 at 38,400 baud (§9.4) [inferred]; WS3 traces the
  MAIN side.
- Output: `buf[n] = g·y[n] + (1−g)·buf[n]` written back through A4 (`stw b0,*b4++` with
  B4 = A13 = A4). With level 0 the output stage is skipped and `buf` is unchanged.
- **Run context: main loop, interrupts enabled.** c_int00 → main loop 0x11814EE0, which
  repeats `callp 0x1180EB20; callp 0x11804A84` (0x11815040/0x11815044); 0x11804A84 calls
  the chain 0x11808C20 once per 48-sample block [verified]. GIE is set before the loop
  [verified: `set b0,0,0,b0; mvc b0,csr` at 0x11815034], so the INT4–INT8 handlers (§9.3) can pre-empt the DNR. The
  wrapper touches only its own buffer and the stack, so pre-emption is harmless.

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

### 8.5 Other chain hook points (for WS6 and later DSP features)

Every stage of the 48-sample chain (§10.2) is called the same way: one `callp` from
0x11808C20 with the buffer pointer(s) set by `addaw` in the same execute packet. Each
can be wrapped or replaced with the §8.4 displacement patch. Words are checked by
`scripts/dnr_hook_check.py`. [verified]

| call site | word | target | arguments |
|---|---|---|---|
| 0x11809258 | 0x100A6413 | 0x1180E560 CW zero-in (only if +0x06E is 2 or 7) | A4 = SP+0xC08 |
| 0x1180926C | 0x100E5613 | 0x11810510 CTCSS decode (mode 6) | A4 = SP+0xC08 |
| 0x11809284 | 0x10070193 | 0x1180CA8C manual notch (modes 5/6) | A4 = SP+0xC08 |
| 0x1180928C | 0x1FFC0813 | 0x118072C0 DNF | A4 = SP+0xC08 |
| 0x11809294 | 0x1008F193 | 0x1180DA0C DNR | A4 = SP+0xC08 |
| 0x1180929C | 0x10118193 | 0x11811E8C contour | A4 = SP+0xC08 |
| 0x118092A4 | 0x1FFAD193 | 0x1180692C band-pass (+0x0DE) | A4 = SP+0xC08 |
| 0x118092AC | 0x10106513 | 0x118115C8 AF high-cut | A4 = SP+0xC08 in, B4 = SP+0xE48 out |
| 0x118092B8 | 0x100F5313 | 0x11810D38 AF low-cut | A4 = SP+0xE48 in, B4 = SP+0xC08 out |

For stage B (FFT Wiener NR), the natural insertion point is the DNR call site: the new
stage can run instead of, or after, `dnr_process` inside the same wrapper. The cycle
budget is in §11.

## 9. Sample rates, clocks and interrupts (WS2 D2.1)

### 9.1 Result

| quantity | value | tag |
|---|---|---|
| decimation from converter rate to processing rate | **÷8** (384 → 48 samples per block) | verified |
| processing (audio chain) rate | **12 kHz**; block 48 samples = 4 ms | inferred, strong (four independent lines, §9.2) |
| converter (McASP/codec) rate | **96 kHz** | inferred, strong |
| who sets the converter rate | the **external codec**: bit clock and frame sync are McASP inputs | verified (register values) |
| CPU clock | **368.64 MHz** = 18.432 MHz × 20 | PLLM verified; OSCIN inferred |
| SYSCLK2 | 184.32 MHz (hard-coded constant 184,320,000) | verified (constant) |

**What the gate can and cannot reach.** The brief asked for the rate from register writes.
The DSP does not generate the audio clocks, so no DSP register holds the rate (ACLKX/AFSX
are inputs). What the registers do prove is the frame format, the ÷8 structure and the
master clock the DSP sends to the codec. 96 kHz then follows from constants in the code.
The only remaining static route is the codec's own setup, which is probably over SPI1
(INT7) and was not decoded. A bench check is easy: measure the CW sidetone or CTCSS
encoder frequency, which the code derives from 2π/12000 (§10). That makes it a WS9
procedure.

### 9.2 Evidence for 96 kHz → 12 kHz

1. **Structure [verified].** The EDMA RX block is 64 words = 32 frames of 2 slots. The INT5
   handler 0x11803B98 counts 12 blocks (`cmpgt 12` at 0x11804468), giving 384 samples per
   main-loop block. 0x11808C20 low-passes them with 4 biquads (coefficients 0x118333C0/
   0x11833390) and keeps every 8th sample. Transmit audio goes through the same filter
   with a stride of 8 floats:
   ```
   1180b9d4: sploopd 2
   1180b9d8: ldw .D1T1 *a5++(32),a0     ; stride 8 floats
   ```
   The computed biquad response is flat to about 0.05·fs and at least 72 dB down from
   fs/16, the anti-alias edge for ÷8.
2. **1/96000 [verified constant].** 0x372EC33E (1/96000) is built by 10 MVKH/MVKL pairs,
   used as phase increments 2π·f/96000 by the interrupt-path IF code (for example the IF
   designers of the 0x118037EC family [inferred]). One instance:
   ```
   11816314: mvk -32768,b4 / mvkh 0x46BB0000,b4  ; 24000.0
   1181631c: mvk -15554,a3 / mvkh 0x372E0000,a3  ; 1/96000
   ```
3. **fs/4 local oscillator [verified values].** The tables 0x118332D0/0x118332E0 hold
   {0, 19.2, 0, −19.2} and {19.2, 0, −19.2, 0}, a quadrature LO at fs/4. 0x11815664
   multiplies a 384-sample block by them and then runs 4 biquads (n = 384). That fits an
   IF at 24 kHz sampled at 96 kHz. [inferred meaning]
4. **12 kHz constants after ÷8.** 1/12000, 12000 and 12000/2π are used on the 48-sample
   chain. The CW zero-in decimates by 3 and runs a 512-point FFT with 7.8125 Hz per bin
   (0x1180EA08), and 4000/512 = 7.8125 only if the chain runs at 12 kHz. The transmit
   BPF passbands (§10.4) also make sense only at 12 kHz. [verified constants; inferred rate]
5. **Master clock.** AHCLKX = AUXCLK ÷1 = OSCIN = 18.432 MHz = 192 × 96 kHz. This is a
   standard codec ratio, but it would also be 384 × 48 kHz, so it supports the rate without
   proving it. [inferred]

The FTDX10 IFDSP has the same PLL settings but uses 1/36000, not 1/96000. Its converter
path differs, so **do not carry the 96 kHz finding over to it**.

### 9.3 Register setup (the application programs everything itself)

C6748 register offsets and event numbers are from TI documentation (SPRUH79/SPRUFM1), not
re-derived here. The values written are verified in the code.

| block | setting | where |
|---|---|---|
| PLLC0 | CLKMODE=1 (square-wave input), PLLM=39 (×40), PREDIV ÷1, POSTDIV ÷2, PLLDIV1/2/4 = ÷1/÷2/÷4 | 0x11813FB8 (called at 0x11814F08 with B4 = 39) |
| McASP0 | 2-slot TDM, 32-bit slots carrying 24-bit data (mask 0x00FFFFFF), AXR0 = RX, AXR1 = TX | 0x1180FA80–0x1180FB58 |
| McASP0 | ACLKXCTL = 0x80 (**CLKXM=0, external bit clock**), AFSXCTL/AFSRCTL = 0x111 (**external frame sync**), AHCLKXCTL = 0x8000 (HCLKXM=1, ÷1 → AUXCLK out) | 0x1180FAB0–0x1180FB02 |
| EDMA3 | ch0 RX: 0x01D02000 → ping/pong 0x118260A0/0x118262A0, ACNT=4, BCNT=64; ch1 TX: 0x11825CA0/0x11825DA0 → 0x01D02000 | templates 0x1181E978/0x1181E998 |
| UART0 | divisor 300, 8N1 → 184.32 MHz/(16·300) = **38,400 baud** | 0x1180F234 |
| eHRPWM1 | module clock 184.32 MHz, time-base 18.432 MHz, period 255 (72.3 kHz PWM) | 0x11814C10 |
| Timer64P2 | 64-bit, period 2^25 (about 5.5 Hz housekeeping tick) | 0x11812D68 |
| EMIFA CS2 | 16-bit asynchronous; **NOR flash** (AMD-style 0x555/0x2AA command writes at 0x1180AAC0) | 0x11814F78 |

Interrupts (vector table 0x11802000) [verified targets; event mapping from TI docs]:

| vector | handler | event |
|---|---|---|
| INT4 | 0x11812AE0 | Timer64P2 |
| INT5 | 0x11803B98 | EDMA CC0 completion: **the audio block interrupt (3 kHz)** |
| INT6 | 0x1180F454 | UART0 (MAIN link, inferred) |
| INT7 | 0x11812E20 | SPI1 (codec setup?, unverified) |
| INT8 | 0x1180F6C0 | McASP0 error |

**Correction to §1:** the EMIFA CS2 window is a NOR flash, not an FPGA or codec FIFO. The
table of 0x60180000–0x60500000 at 0x1181E938 lists flash sector addresses, and the
"EDMA templates" start at 0x1181E970. [verified] The DSP writes received audio to that
flash through 0x1180AE6C (a recorder?) [unverified].

### 9.4 Consequences

- At 12 kHz the DNR fast-start (24000 samples) lasts 2.0 s, the fade-in (1e-4/sample)
  0.83 s and the FTDX10 values 1.25 s and 1.67 s. Leak τ = 1/(1−A) samples, so stock
  levels 1–8 are 17–33 ms. [inferred, as the rate is]
- The cycle budget is 368.64 MHz × 4 ms = **1,474,560 cycles per 48-sample block**.

## 10. Audio-chain function map (WS2 D2.4)

Built with FTDX10 function matching (similarity in brackets), parameter-field
cross-references and constants. "Param +0xNNN" is an offset into the window at 0x11832000.
Arguments follow the C6000 ABI (A4, B4, A6, B6, A8, B8; return A4).

### 10.1 Call structure [verified]

- `c_int00` 0x11816DE0 → main loop 0x11814EE0: initialisers, set GIE, then for ever
  `callp 0x1180EB20` (command and parameter handler) and `callp 0x11804A84` (receive task).
- 0x11804A84 (FTDX10 0x118036F4, 0.64) waits for the 12-block flag, toggles GPIO
  0x01E26018 bit 17 (a timing pin a bench probe could use; [inferred]), calls 0x11814D80
  (mode-change resets) and then **0x11808C20**: A4 = mute flag, B4 = input A 0x118270A0,
  A6 = output pointer (DP+72).
- 0x11808C20 (FTDX10 0x1180C904, 0.45) is the receive front end and chain:
  1. A (384 samples) and B (0x118276A0, made by 0x11815664 from the fs/4 LO): 4 biquads,
     ÷8, then 2 biquads (0x11831DC0/0x11831DD8).
  2. Modes {0,1,2,3,4,7,8,9}: B through a Hilbert FIR (0x118148B0), gain-matched with
     g = 0.6·g + 0.4·sqrt(P_A/P_B), then A + g·H(B) (modes 1,2,8,9) or A − g·H(B).
     That is a **phasing SSB/CW demodulator** [arithmetic verified; meaning inferred].
     Modes 5 and 6 bypass it.
  3. The 48-sample chain, all in place on SP+0xC08 (the table below).
  4. Optional transmit-monitor mix (+0x0B8, ring 0x1182A8A0, ×2.12); 0x1180AE6C (the
     flash writer above); then ×8 zero-stuffing through 4 biquads back to 384 samples
     for the codec. A muted block is zero-filled.

### 10.2 The 48-sample chain

| # | address | FTDX10 | role | param fields | tag |
|---|---|---|---|---|---|
| 1 | 0x1180E560 (modes 2/7) | 0x11806BF4 (0.18) | **CW auto zero-in**: 6 biquads, ÷3, 512-point FFT, peak bin × 7.8125 Hz, result in 10 Hz units (±99) to 0x11832050 | +0x090 CW pitch (low 12 bits × 10 Hz) | verified arithmetic, role inferred |
| 2 | 0x11810510 (mode 6) | none | **CTCSS decoder** plus FM audio filter: 4 biquads, ÷5, 1024-point FFT (2.34 Hz/bin), bins 29–108 (0x1181E836) | +0x094, +0x052 | inferred, strong |
| 3 | 0x1180CA8C (modes 5/6) | 0x1180D328 (0.82) | **manual notch** at audio rate: w0 = 2π·10f/12000, 6 sections, 360-sample cross-fade between coefficient sets | +0x082 bits 0–11 = f/10 Hz (0 = off), bit 12 = width | verified arithmetic, role inferred |
| 4 | 0x118072C0 | 0x118061F0 (0.50) | **DNF (auto-notch)**: ±0.9 clip and µ×0.1 on overload, ×2 interpolation, 64-tap LMS line canceller, µ 0.003→0.03 after 20000 samples, two banks | +0x098 on/off (latched at 0x11822006; a change zeroes the weights) | inferred |
| 5 | 0x1180DA0C | 0x1180A7CC | **DNR** (§3, §8) | +0x096 | verified |
| 6 | 0x11811E8C | none | **contour**: Regalia–Mitra peaking section (§13.3; not RBJ), w0 = 2π·10f/12000, gain from the dB table 0x118327D0[dB+40] | +0x0A0 f/10 Hz, +0x0A2 dB (−40..+40), +0x0A4 width | inferred, strong |
| 7 | 0x1180692C | 0x11805818 (0.68) | type 0: **Q 30 resonator, the APF candidate** (designer 0x11806570, §13.3); types 1–3: **heterodyne audio band-pass**, 3 oscillators, FIR per type, +5/+4/+3 dB | +0x0DE bits 12–15 type 0–3, bits 0–11 f/10 Hz | arithmetic verified; APF role inferred |
| 8 | 0x118115C8 → 0x118113A0 | 0x11813384 → 0x11812FC0 | **AF high-cut** (bilinear) | +0x0D6 × 50 Hz, clamped 700–4000 | inferred, strong |
| 9 | 0x11810D38 → 0x11810B00 | 0x11812DE8 → 0x11812A20 | **AF low-cut**, b0 = 2fs/(2fs+ωa) | +0x0DA × 50 Hz, clamped 100–1000 | clamp verified, role inferred |

Correction to §5 and to the FTDX10 notes §3.3: the "+0x0EC block with 111.265/111.286"
is **not** inside the DNR and is not an auto-notch. It is a separate transmit-side
function, 0x1180DF48 (just after the DNR's epilogue at 0x1180DE70), used with
0x1180E0D0 (FTDX10 0x11810734, 0.49). The FTDX10 "bass/treble designers" are the AF
low-cut and high-cut filters. [inferred]

Stage 1 in detail (WS2 D2.6, `cw_dsp_facts.md` §1–§2) [verified]: field 0x22 (0x11832050)
is the peak tone minus the pitch, in 10 Hz units (s16, −99…+99, clamped at ±990 Hz,
updated every 128 ms), forced to 0 when a count from the spectrum pass exceeds 10 ("no
distinct peak" [inferred]); the zero-in reads only
bits 0–11 of +0x090, so the 0x80 high byte MAIN always sends has no effect.

### 10.3 Other functions

| address | FTDX10 | role | param | tag |
|---|---|---|---|---|
| 0x11803B98 | — | INT5 handler: 24-bit ↔ float (2^±23), 96 kHz IF filtering and the transmit path | — | target verified, role inferred |
| 0x118037EC → 0x118024D0, 0x118028A0, 0x118032D8, 0x11802718, 0x11802698, 0x11802C68 | 0x11801FB4 (0.61) | **IF filter setup at 96 kHz** (1/96000): width/shift edges from the 16 kHz ladders | +0x06E mode, +0x070, +0x072, +0x07A, +0x07C, +0x08E | inferred |
| 0x1180AFC0, 0x1180B28C, 0x1180B694 | — | manual notch in the interrupt path (1/48000, 3200 Hz) | +0x082, +0x06E | inferred |
| 0x1180B8B0, 0x118132CC, 0x11813164 | 0x11810014 (0.30) | **transmit audio** (32-sample blocks): BPF cascade chosen by +0x0B6 (0–6, default 3), monitor copy to 0x1182A8A0 | +0x0AE, +0x0B6 | inferred |
| 0x1180E0D0, 0x1180DF48 | 0x11810734 (0.49) | transmit processing: gain from signed dB via exp10, two coefficient sets | +0x0EC | unverified role |
| 0x11815EF4 | 0x11817DB4 (0.54) | **CTCSS encoder**, tone table 0x1181E770, 2π/12000 | +0x0BA | inferred |
| 0x11807A48, 0x118077A0 | 0x11808A68 (0.47) | **receive AGC** (0x11807A48, INT5 path) and **level meter** (0x118077A0), §13.2 | +0x084…+0x08C | AGC located (WS5, spot-checked) |
| 0x1180AE6C → 0x1180A804, 0x1180ADC0 | 0x118086B0 (0.67) | received audio × 1/32768 to the NOR flash | +0x09A | unverified |

Helpers: 0x11811AA8 biquad section, direct form II transposed, `(x A4, b[3] B4, a[2] A6,
state B6, y A8, n B8)` [verified]; 0x118160E0 complex FFT `(data, twiddles, N)` and
0x118169A0 bit reversal [inferred]; 0x118170A0 exp10 (double) [verified]; 0x11816EC0
fast divide (rcpsp plus two Newton steps) [verified]; 0x11810660 IEEE divide; 0x11813D40
`tanf` (not `sinf`; §13.3, verified); 0x118136C0 cosf; 0x11814A20 sqrtf; 0x118148B0 ring-buffer FIR; 0x11816660 memset
[inferred unless noted].

### 10.4 Table sets

| table | user and meaning | tag |
|---|---|---|
| FFT twiddles 0x1181CF70 (N=1024) and 0x1181DF70 (N=512), filling 0x1181CF70–0x1181E76F | the **only** two FFT callers are CTCSS decode (1024) and CW zero-in (512). **There is no scope FFT in the DSP**, which fits the swept scope run by MAIN and the TFT. This corrects the FTDX10 notes §3.7 ("produced its scope"). | verified (callers) |
| biquad cascades 0x11831600–0x11831A10 (pointers 0x11831A30/0x11831A50, counts 8,8,9,9,11,4,4) | **transmit only**; −3 dB passbands at 12 kHz: 50–3130, 50–3020, 120–2920, 120–2810, 360–2710, 50–4000, 50–4000 Hz, i.e. the SSB TX BPF menu choices | response verified, role inferred |
| ladders 0x1182CFE0–0x1182D2C8 | IF passband edges around 16 kHz: 0x1182D140 = 16000 + w/2 for 17 CW widths (50–3000 Hz); 0x1182D0E8 = 16000 + w/2 and 0x1182D090 = 32000 + w for 21 SSB widths (200–3200 Hz); 0x1182D218/0x1182D270 are ±500 edge offsets | arithmetic verified, use inferred |
| IIR 0x1182D320–0x1182D640 | mirrored pairs for the IF filters 0x118024D0/0x118028A0 (LSB/USB?) | inferred |
| IIR 0x1182D6A0 sets (pointers 0x1182DA10/0x1182DA20) | four choices selected by +0x07A in 0x11802C68 | role unknown |
| FIR 291/189/101/91 taps | built by 0x11805F04/0x118061A4 and run by 0x118062D4 for the +0x0DE band-pass | inferred |
| dB table 0x118327D0 (10^(k/20), −40..+40) | contour gain (0x11811C00) and 0x11810F60; **not** AGC | verified (users) |
| blobs 0x1181A8F0, 0x11833528 | no MVKL/MVKH address and no 32-bit pointer anywhere refers to either | verified (both methods); indirect use not excluded |

### 10.5 Not located

- **Noise blanker:** no 1/3/10 ms width or 10/30/40 dB constants on the chain. It is most
  likely in the 96 kHz INT5 body, which was not traced.
- **AGC:** located: 0x11807A48 in the INT5 path (§13.2).
- **Squelch:** not located.
- **Mode numbering of +0x06E:** only 2/7 = CW pair and 6 = FM are supported (inferred);
  5 = AM is a guess.

## 11. Cycle budget (WS2 D2.3)

**Budget per block:** 368.64 MHz × 4 ms = **1,474,560 cycles** for 48 samples at 12 kHz.
This rests on the inferred clock and rate (§9).

### 11.1 Method

The listing was timed statically with a scratch estimator (not committed):

- **Execute packets.** Each costs 1 cycle; `nop n` costs n, `bnop x,n` costs 1+n and
  `callp` costs 6. In packets whose header sets the "loads protected" bit, each load costs
  4 more cycles. objdump prints these packets with a `|| nop 5` suffix.
- **Branch loops.** The body runs from the branch target through the 5 delay slots. The
  trip count is traced from the counter's constant.
- **SPLOOP loops.** Cost is ii·(trip−1) + L, where L is the length of one iteration. For
  SPLOOPD, trip = ILC + ceil(4/ii). This rule was checked on two loops with known trip
  counts: the biquad (n outputs) and the 384-float clear at 0x11804B30.
- **Function cost.** Every packet is counted once, so skipped forward branches are
  over-counted. Callees are added recursively, and mode-dependent paths were chosen by
  hand.

**Error bar: +0 to +30 % on the load.** Not modelled:

- L1D misses to L2 (the working set is about 20–40 KB against a 32 KB L1D);
- L1P misses;
- entry and exit of about 40 interrupts per block;
- `sploopw` loops, counted once.

### 11.2 Per-block estimate, SSB-class modes (+0x06E = 0/1)

| item | cycles/block | tag |
|---|---|---|
| INT5 × 12 (about 17k each: 0x11803A80 3.8k, copy 0.8k, 0x1180B8B0 path 12k) | ~204k (170–215k) | counted; which INT5 branch carries RX is [unverified] |
| front end 0x11815664 (fs/4 mix, 4 biquads n=384) | 17k | verified |
| receive task 0x11804A84, own code | 1k (max 5.5k) | counted |
| chain filtering (8 biquads n=384, 2 n=48, ÷8, ×8) | 26.5k | verified |
| **DNF 0x118072C0** (6 biquads n=96, 2 × adaptive filter 0x11806F20 at 96 samples × 64 iterations × 2 taps) | **135k** | verified |
| **DNR 0x1180DA0C**: `lms()` 48 × (35 + 28 × 128) = 173,712, plus about 3.8k | **177.5k** | verified (28 cycles/tap counted twice independently) |
| contour, band-pass, high-cut, low-cut, 12 × 0x1180AE6C, chain glue | ~15k | counted, loose |
| INT4/6/7/8 | < 1k | inferred |
| **total** | **≈575k = 39 %** | |

### 11.3 Other modes and spare capacity

| mode (+0x06E) | load | spare (incl. error bar) |
|---|---|---|
| 0/1 (SSB-class) | 575k, 39 % (39–51 %) | **≈180–225 MIPS** |
| 5 (AM?) | about the same as SSB | — |
| 6 (FM): front end 0x11810270 (atan2 discriminator) ≈143k, plus CTCSS and notch | ≈716k, 49 % | ≈140–190 MIPS |
| 2/7 (CW?), worst case: the ISR path 0x11815A74 costs ≈34k per interrupt, plus CW zero-in | ≈768k average, **≈883k (60 %)** in the block that runs the FFT | **≈80–150 MIPS** (lower bound on load: `sploopw` counted once) |

The CW zero-in FFT (N=512, 0x118160E0, about 31 cycles per butterfly) costs about 115k
cycles once every 32 blocks (128 ms) [counted]. Each butterfly group runs under `dint`,
which affects interrupt latency.

### 11.4 Consequences for WS4/WS5/WS6

- **Stage A** (tables, immediates, a 48-sample ×2 wrapper of about 120 cycles) costs
  under 0.01 % of the budget.
- **Stage B** (the FTX-1 Wiener NR estimate is about 1 Mcycle/s, i.e. about 4k cycles
  per block) fits easily, even in the worst mode.
- **Cheap headroom.** `lms()` is not software-pipelined, at 28 cycles per tap.
  - A pipelined rewrite needs 3 MPYSP per tap on two .M units, so about 1.5 cycles per
    tap. That is ≈10.6k cycles per block instead of 173.7k, freeing about 41 MIPS.
    [inferred]
  - The DNF filter 0x11806F20 (4 cycles per tap) could free about 60k cycles per block
    more.

These numbers are static. WS9 should confirm them on the bench, for example by timing
the GPIO 0x01E26018 bit 17 pulse that 0x11804A84 toggles each block (§10.1).

## 12. MAIN parameter link, DSP side (issue #8)

The MAIN side is `analysis/main/dsp_link.md` (WS3). This section is the DSP side: the
receive state machine, the gate table, query replies and start-up defaults.
`scripts/param_link_check.py` regenerates the gate set and the defaults from the image
and checks the facts below that §12.5 relies on (result: ALL OK).

### 12.1 Layout [verified]

| address | size | content |
|---|---|---|
| 0x11832008 | 4 B | receiver state byte, then id, lo, hi |
| 0x1183200C + 2·id | 128 × s16 | **parameter array**, id 0x00–0x7F (`field(id)`; NOTES "+0xNNN" = 0xC + 2·id) |
| 0x1183210C + 2·id | 128 × s16 | **gate table**: a write to id is stored only if gate[id] ≠ 0 |
| 0x1183220C | s16 | link-up flag |
| 0x1183220E–0x11832221 | | flags for unsolicited messages (§12.4) |

### 12.2 Receive state machine 0x1180EB20 [verified]

Called once per main-loop pass (0x11815040). It takes at most one byte from the UART0
driver (0x1180F3F4; nothing to do if it returns ≤ 0) and then:

- **State 0** stores the byte as the id. Until the link-up flag is set, every byte other
  than 0xF0 is dropped here. The flag is set by an 0xF0 byte, or by the Timer64P2 handler
  INT4 when its DP+300 countdown reaches zero (0x11812CC8–0x11812CE0).
- **Id with bit 7 clear (write):** state 1 stores lo, state 2 stores hi, then
  `if (gate[id & 0x7F]) field(id & 0x7F) = (hi << 8) | lo` (0x1180EB98–0x1180EBD4) and
  **0x06 is sent whether or not the value was stored** (0x1180EBE0). State returns to 0.
  The store index is masked to 7 bits, so a write can never reach the gate table.
- **Id with bit 7 set (query):** handled at once, no further bytes.
  - 0xA1 first calls 0x118080A8, which recomputes field 0x21 from a level through
    `log10f` (0x11815380) and also depends on 0x1180E08C, the id 0x70 flag of §7.4
    [verified calls; meaning unverified]. 0xA5 first calls 0x11809F80, which recomputes
    field 0x25.
  - 0xF0 replies **0x0C, 0x01** (0x1180EC90/0x1180EC98) [verified]: the version 1.12 of
    this image [inferred]. MAIN stores this pair in 0xFFB1F0/1 for CAT `VE`.
  - Every other query, including 0xA1, 0xA2 and 0xA5, replies **lo, hi of
    field(id & 0x7F)** (0x1180EC68–0x1180EC98). So 0xA2 returns field 0x22 = 0x11832050,
    the CW zero-in result (§10.2).
- No send site in the handler passes 0x15 [verified: 16 send sites in the handler, plus
  the uncalled buffer sender 0x1180F3C0]. Where the 0x15 that makes MAIN restart (WS3)
  comes from is open; the boot loader is one candidate [unverified].

### 12.3 Start-up: what clears and enables the gate table [verified]

`main` calls the initialiser **0x1180EF84** once (0x11814FC0, before GIE and the main
loop). It:

1. `memset(0x11832008, 0, 538)`: clears the state, all 128 parameters, the whole gate
   table, the link-up flag and the message flags;
2. writes the defaults below;
3. sets gate[id] = 1 for exactly these 53 ids:
   **0x10, 0x21, 0x22, 0x25, 0x31–0x38, 0x3B–0x3E, 0x40–0x47, 0x4A–0x4C, 0x51, 0x52,
   0x55–0x69, 0x70–0x72.**

Nothing else writes the gate table. The only addresses formed inside it are the
handler's base 0x1183210C (a load) and 0x1183212C in 0x1180EEB4–0x1180EF83, a copy of the
same gate-setting code with no direct caller, no code pointer and no data pointer to it;
it writes the same 53 ids. No other code forms an address in 0x1183210C–0x1183220B.
Indexed writes from other bases into the table were not modelled [inferred: none].

Defaults written before MAIN's first message (s16 values; names from §10 where known):

| id | field | default | | id | field | default |
|---|---|---|---|---|---|---|
| 0x21 | +0x04E | 255 | | 0x41 | +0x08E | −150 |
| 0x31 | +0x06E (mode) | 1 | | 0x42 | +0x090 (CW pitch) | 0x8050 |
| 0x32 | +0x070 | 20 | | 0x51 | +0x0AE | 1 |
| 0x33 | +0x072 | 12 | | 0x52 | +0x0B0 | 50 |
| 0x34 | +0x074 | 9 | | 0x55 | +0x0B6 (TX BPF) | 3 |
| 0x37 | +0x07A | 3 | | 0x65 | +0x0D6 (high-cut, ×50 Hz) | 60 (3000 Hz) |
| 0x3C | +0x084 (AGC on) | 1 | | 0x67 | +0x0DA (low-cut, ×50 Hz) | 2 (100 Hz) |
| 0x3D | +0x086 (AGC P1) | 254 | | 0x72 | +0x0F0 | 0x1005 |
| 0x3E | +0x088 (AGC P2) | 120 | | 0x40 | +0x08C (AGC P3) | 3000 |

Every other field starts at 0, including DNR (0x45), DNF (0x46), contour (0x4A–0x4C)
and the band-pass (0x69).

### 12.4 Unsolicited messages [verified bytes; meaning unverified]

When no byte is waiting, 0x1180ECC4–0x1180EEAC checks flags in 0x1183220E–0x11832221.
For each non-zero flag it sends two bytes to MAIN, 0xC7 and then 0x10, 0x20, 0x30 or 0x40
plus ((flag − 1) & 15), and clears the flag. The
flags are set by the NOR-flash code 0x1180A804–0x1180AE6C (§9.3), so these are probably
recorder status reports.

### 12.5 Consequences

- **The stock DSP ignores ids 0x7A–0x7D** [verified]. Their gate entries are cleared at
  start-up and never set, so writes are dropped (and still acknowledged with 0x06). No
  code forms an address in 0x11832100–0x11832107, and the only indexed parameter readers
  (the query path and 0x118110B0, which reads ids 0x5C–0x64 in threes) do not reach them.
  A query 0xFA–0xFD to a stock DSP returns 0x00 0x00.
- **Ids MAIN sends that the stock DSP drops:** 0x39, 0x3A, 0x3F and 0x49 (gate 0) [verified
  DSP side; MAIN list from WS3].
- **Free ids** for new controls (gate 0, not sent by MAIN, no address formed in code):
  0x01–0x0F, 0x11–0x20, 0x24, 0x26–0x30, 0x48, 0x4D–0x50, 0x53, 0x54, 0x6A–0x6F and
  0x73–0x7F [verified for direct addresses]. Ids inside the dense ranges could still be
  read through a base plus offset (several functions form the base 0x1183206E, id 0x31)
  [not modelled]. 0x73–0x7F is the safest block: the highest base
  formed, 0x118320EE (id 0x71), is read at offset 0 only [inferred]. Id 0x23 (+0x052) is
  read at 0x1180FF74 but never stored, so it always reads 0.
- **A patched DSP must set its gates itself**, after 0x1180EF84 has run, because that
  routine clears the table. The DNR hook runs only once the first audio block arrives, so
  writes MAIN sends before then would be dropped [inferred]. Retargeting the `callp
  0x1180EF84` at 0x11814FC0 to a wrapper that calls it and then sets gate[0x7A..0x7D] avoids
  that window. Writing gates from a patch also makes 0xFA–0xFD read back the stored values,
  which MAIN can use to detect a patched DSP.

### 12.6 Parameter ID registry (allocated IDs)

New MAIN→DSP IDs are allocated here, from the free block of §12.5. A patched DSP opens the
gates of its write IDs itself (§12.5).

| ID | owner | use | status |
|---|---|---|---|
| 0x73 | CW decoder (plan C3/C4) | `C` control write; query 0xF3 reads it back | allocated by WS2 D2.6 (`cw_dsp_facts.md` §4) |
| 0x74 | CW decoder | `Q` text out: query 0xF4, lo = ASCII, hi = sequence; **gate stays closed** | allocated by WS2 D2.6 |
| 0x75 | CW decoder | `A` acknowledge write | allocated by WS2 D2.6 |
| 0x76, 0x77 | — | free | |
| 0x78, 0x79 | — | free; suggested for WS7 `YP` (issue #195), not allocated | |
| 0x7A–0x7D | DNR v2b (#84) | mode class, algorithm, response, DNF speed (`patches/dnr-v2b/README.md`) | agreed, in use |
| 0x7E, 0x7F | — | free | |

`scripts/param_link_check.py` checks that 0x73–0x75 and 0x7A–0x7D are neither gated nor
addressed by the stock image [verified].

## 13. Facts from WS5's models (issues #31, #72, #76, #78)

WS5 found these facts while modelling the stock stages (lab reports `d5.5-*.md` and the
models in `lab/ft991a_lab/`). WS2 re-checked each one. Tags: **verified (WS2)** means WS2
re-derived it from the bytes or the listing. **WS5, spot-checked** means WS2 checked the
constants, addresses and call structure, while the remaining arithmetic is WS5's reading.
**WS5 only** means WS2 did not re-check it.

### 13.1 DNR details (#31)

| # | fact | tag |
|---|---|---|
| 1 | **Pre-filter = 12th-order elliptic low-pass.** Six `biquad_block` calls (0x1180DA84…0x1180DB3C); b at 0x11833158 (6×3), a at 0x118331A0 (6×2), both `.cinit`; state 0x1182F578. Computed at 12 kHz with `1 + a1 z⁻¹ + a2 z⁻²`: −0.3 to −0.5 dB up to 2.8 kHz, −45.6 dB at 2.9 kHz, −103 dB at 3.0 kHz, below −100 dB beyond. **The DNF (0x118075A0/0x118075B8) uses the same coefficient tables.** | verified (WS2) |
| 2a | Desired sample d[n] = f[n−31]: ring of 32 floats at 0x1182F5D8, u16 index 0x1182F5C0 compared with 32; the store and the read are in consecutive packets, with the index advanced in between (0x1180DB84–0x1180DBA4) | verified (WS2) |
| 2b | Regressor history `xl`: 176 floats at 0x1182FDD8, weights at 0x1182F7D8; for sample n the window is xl[n..n+127] with the new block at xl[128..175], so f[n−31] sits at tap 97. Without leakage the optimum is the identity at tap 97: a regularised identity predictor, not a classic decorrelation-delay ALE. Output delay ≈ 35 samples (2.9 ms). | addresses verified (WS2); tap index and its consequences WS5, inferred |
| 3 | One-sample delayed gradient: g1 = β·e_prev multiplies the current window | WS5 only |
| 4 | **History shift copies 127 floats, not 128**: 0x1180DCAC `mvk 127,a0; add -4,a0; mvc a0,ilc; sploopd 1` → 123 + 4 = 127 iterations (rule §11.1). xl[127] is never rewritten after boot. The FTDX10 copies 128 (0x1180AC18 `mvk 128; add -2; sploopd 2` → 126 + 2 = 128). A one-immediate fix (127 → 128 at 0x1180DCAC) is a WS4 decision and is not a verified patch. | verified (WS2) |
| 5 | The OFF→ON reset runs after that block's LMS and zeroes w, e_prev 0x1182F5BC, counter 0x1182F5C8, g 0x1182F5D0 and the pre-filter state; ring and xl are not cleared; 1e-4 is stored to 0x1182F5B8 | WS5 only |
| 6 | Boot state 0x1180D800: buffers zeroed, leak 0.999 (0x3F7FBE77) at DP+400, latched level 999, previous level 0, so the first non-zero level counts as OFF→ON | 999 and 0.999 verified (WS2); the rest WS5 |
| 7 | FTDX10 pre-filter (0x11827A30/0x11827A78) byte-identical to the FT-991A's | WS5 only |
| 8 | FTDX10 dry term is the −10 dB copy, so the §8.4 in-place wrapper is exactly equivalent if it skips both multiplies at level 0 | WS5 only |
| 9 | FTDX10 reset: at 0x1180AC4C, if level = 0 and w[0] ≠ 0, `callp 0x1180A4C8`, which zeroes the whole state | branch verified (WS2); what 0x1180A4C8 clears WS5 only |
| 10 | FTDX10 history copy is 128 floats | verified (WS2), item 4 |

Correction to §3: the `lms()` pseudo-code (`x[n+i]`) and "classic ALE" describe the
structure; items 2a/2b refine what the filter actually predicts.

### 13.2 AGC located (#72)

| fact | tag |
|---|---|
| **0x11807A48 is the receive AGC**; it multiplies the 32-sample buffer in place (`sploopd` at 0x11808060). It runs in the INT5 path (`callp` at 0x118040EC), after the meter 0x118077A0 (0x118040CC), 0x1180B28C, 0x11808860 and 0x118037EC, so on 32-sample blocks at the converter rate [rate inferred] | call order verified (WS2); in-place gain WS5, spot-checked |
| 0x118077A0 is only the level meter (32-sample RMS, scaled by DP+88, stored at DP+108; clamped 16-bit levels at DP+104, DP+102, 0x118330FC, 0x11833100) | WS5, spot-checked (call site); role inferred |
| Parameters at 0x11832084 up (ids 0x3C–0x40), latched copies from 0x118330D0 (both formed at 0x11807A54/0x11807A58). +0x084 on/off (off: gain held at Gmax); +0x086 P1, +0x088 P2: `Gmax_dB = 0.09456265·clamp(E,0,1023) + 0.5(P1−255) + 0.5(255−P2) − 40` (slope 0x3DC1AA10 at 0x11807D00; E = DP+320); +0x08C P3 release; +0x08A is not read | addresses and constants verified (WS2); formula WS5, spot-checked |
| Target `0.0035355339/level` (0x3B67B46A at 0x11807E08), capped at Gmax; instant attack; hang of 60 blocks; release `Gmax_dB − span·expf(−3.14x)` (0xC048F5C3 at 0x11807F8C, `expf` 0x11815240 at 0x11807F98) | constants and calls verified (WS2); control flow WS5 |
| Defaults at start-up: on, P1 = 254, P2 = 120, P3 = 3000 (§12.3) | verified (WS2) |
| When 0x1180E0D0 returns non-zero (id 0x70 bits 12–15, §7.4), INT5 zeroes the buffer and runs the AGC init 0x11807884 and the DNF init | verified (WS2) |
| Helpers: 0x1181508C `exp10f`, 0x11815240 `expf`, 0x11815380 `log10f`, 0x11815360 `log2f` | WS5 only |
| Quirk: an attack to a target above 60 dB skips the hang; unreachable unless Gmax > 60 dB | WS5 only |

This replaces the "AGC or meter candidate" row in §10.3 and the AGC entry in §10.5.

### 13.3 Contour and the +0x0DE stage (#76, #78)

| fact | tag |
|---|---|
| **Contour (0x11811E8C, designer 0x11811C00) is a Regalia–Mitra peaking section, not RBJ.** K = 0x118327D0[clamp(dB+40, 0, 80)] used as an amplitude; w0 = 6.2831855·f·8.333333e-5 (constants at 0x11811C4C/0x11811C74); q = w0/(2W) for a boost or w0/(2WK) for a cut (two divides 0x11816EC0); r = (1−q)/(1+q); c = `cosf(w0)` (0x118136C0); b0 = (K−1)(1−r)/2 + 1, b1 = a1 = −c(1+r), b2 = (1−K)(1−r)/2 + r, a2 = r. One section, n = 48. It is redesigned only when a setting changes (no cross-fade); its state is zeroed only when it switches on. | constants and calls verified (WS2); coefficient algebra WS5; name of the form inferred |
| Contour fields: 0x118320A0 f/10 Hz (low 12 bits; 0 = off), 0x118320A2 dB, 0x118320A4 width (0 → 0.5, no clamp); state 0x118333E0–0x11833424 | WS5, spot-checked (0x118320A2 and 0x118333E2 formed) |
| **0x11813D40 is `tanf`, not `sinf`**: reduction by 2/π (0x3F22F983 at 0x11813D50), a rational polynomial, and a tail call to the IEEE divide 0x11810660 with the operand order chosen by the quadrant parity (`and 1` at 0x11813E6C) | verified (WS2) |
| **APF candidate: type 0 of +0x0DE** (designer 0x11806570, also duplicated at 0x11806788 with no direct caller). t = `tanf`(πf/12000); a0 = 1 + t/30 + t²; b0 = (1 + 33.333t + t²)/a0; b1 = a1 = 2(t²−1)/a0; a2 = (1 − t/30 + t²)/a0; b × 0.001 (0x3A83126F); then the biquad 0x11811AA8 and ×1.9952623 (0x3FFF64C1, +6 dB). A +60 dB, Q 30 resonator with unity gain at f and a −60 dB floor. | constants verified (WS2); algebra verified (WS2) from 0x11806604–0x118066A0 |
| b2 as read: `(1 − (t² + 33.333t))/a0` (0x11806668 `addsp`, 0x11806674 `subsp .L1X b11,a3,a3`) instead of the textbook `1 − 33.333t + t²`. Opcode 0x15 prints the cross-path operand first at both 0x1180664C and 0x11806674; reading it as dst = first − second gives the needed t² − 1 at 0x1180664C, so the same reading applies here. The effect is at most +0.2 dB at the centre (WS5). | instructions verified (WS2); operand order inferred |
| Types 1–3: heterodyne band-pass (phase increments 2π(3000−f)/12000 and 2π(1500−f)/12000, three accumulators, FIR through 0x11814970 not decoded); output +5/+4/+3 dB | WS5 only |
| 0x1180692C does not read +0x06E, so MAIN chooses which modes use it | WS5 only |

Corrections: §10.2 row 6 (contour is Regalia–Mitra, not RBJ), row 7 (the APF candidate
is type 0, the Q 30 resonator) and §10.3 helpers (0x11813D40 is `tanf`).

The FTX-1 corrections in #78 (0x221288 is a three-section RBJ notch, not the APF; the
FTX-1 APF is not located) concern `analysis/ftx1/NOTES.md` and are WS5's reading of the
Xtensa listing; WS2 has not re-checked them yet.

## Files

- `scripts/dnr_hook_check.py`: checks the DNR symbols, stage A patch sites and chain call
  sites (§8) in `AH067_V0112.dat`; seed for WS1's drift tests.
- `scripts/reach.py`: code reachability and unreached spans, optionally under a patch
  set's redirections, plus the `.cinit` destination check (§7.5, `RECLAIM.md`).
- `scripts/gap_scan.py`: whole-image scan for anything that reaches an L2 range (§7.4;
  optional `LO HI` arguments in hex).
- `scripts/dnf_ram_scan.py`: the stock DNF RAM checks of §7.4 (issue #60).
- `scripts/parse_dat.py`: parses the container, verifies the checksum, and dumps sections plus a flat L2 image.
- `scripts/parse_cinit.py`, `scripts/classify_cinit.py`: decode the .cinit records.
- `scripts/dump_words.py`: word/float dump of the flat image.
- `scripts/param_link_check.py`: gate table, defaults and link facts of §12 (issue #8).
- `scripts/cw_zeroin_check.py`: the CW zero-in and ID 0x42 facts of `cw_dsp_facts.md` (WS2 D2.6).
- `cw_dsp_facts.md`: WS2 D2.6 (plan F0.8): field 0x22 (0x11832050), the 0x80 high byte of
  ID 0x42, space left after NLMS, and the CW decoder's IDs.
- `scripts/dnr_tables.py`: DNR tables, stock vs custom, with derived τ and μβ.
- `scripts/README_build_disassembler.txt`: how the tic6x objdump was built and used.
- `out/`: section dumps (`stock/`, `custom/`), full disassembly, excerpts, and table dumps.
