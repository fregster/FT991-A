# DNR v2 stage A: specification (WS4 D4.1)

Goal: run the FT-991A's stock leaky-LMS DNR (`analysis/dsp/NOTES.md` §3, §8) with the
**complete** FTDX10 IFDSP V01.20 DNR parameter set, including the fixed −10 dB input and
+10 dB output scaling that the third-party backport left out. Parameter values come from
the FTDX10; the scaling code is our own (CLAUDE.md rule 5).

Static analysis only. Tags follow CLAUDE.md: **[verified]** (checked in bytes, by
`scripts/dnr_v2a_check.py` unless noted), **[inferred]**, **[unverified]**.

## 1. How the rows were checked [verified]

`scripts/dnr_v2a_check.py AH067_V0112.dat FTDX10_IFDSP_V0120.SFL` reads both files as
data. It rebuilds the FT-991A L2 image from the `.dat` records (size and sum32 checked) and
the FTDX10 L2 image straight from the `.SFL` (rolling key from offset 0x240, inner sum32,
TI AIS section loads; `analysis/ftdx10/NOTES.md` §1.3), so it does not depend on earlier
`out/` dumps. It checks every row below and prints `ALL OK` (run 2026-12-01: **ALL OK**).
`scripts/dnr_hook_check.py` (WS2) still reports ALL OK for the stock sites.

For instruction rows the script also computes the FT-991A replacement word and, where the
FTDX10 has the same instruction (same unit and register), checks the two are equal bit for
bit. Disassembly: GNU objdump from binutils 2.43.1, `--target=tic6x-elf`
(`scripts/README_build_disassembler.txt`).

## 2. Every FTDX10 DNR difference [verified]

FT-991A DSP V01.12 versus FTDX10 IFDSP V01.20. Bytes are in file order (little-endian).

| # | what | FT-991A address | stock | FTDX10 value (FTDX10 site) | kind | how applied |
|---|---|---|---|---|---|---|
| 1 | leak A, level 1 | 0x1181E8AC | 0.9971 `f2417f3f` | 0.99975 `9eef7f3f` (0x1183253C) | data | guarded 4-byte patch |
| 2 | leak A, level 2 | 0x1181E8B0 | 0.9971 `f2417f3f` | 0.9997 `57ec7f3f` (0x11832540) | data | guarded 4-byte patch |
| 3 | leak A, level 3 | 0x1181E8B4 | 0.9971 `f2417f3f` | 0.99965 `10e97f3f` (0x11832544) | data | guarded 4-byte patch |
| 4 | leak A, level 4 | 0x1181E8B8 | 0.995 `52b87e3f` | 0.9996 `c9e57f3f` (0x11832548) | data | guarded 4-byte patch |
| 5 | leak A, level 5 | 0x1181E8BC | 0.996 `dbf97e3f` | 0.99955 `82e27f3f` (0x1183254C) | data | guarded 4-byte patch |
| 6 | leak A, level 6 | 0x1181E8C0 | 0.9965 `a01a7f3f` | 0.9995 `3bdf7f3f` (0x11832550) | data | guarded 4-byte patch |
| 7 | leak A, level 7 | 0x1181E8C4 | 0.997 `643b7f3f` | 0.99945 `f5db7f3f` (0x11832554) | data | guarded 4-byte patch |
| 8 | leak A, level 8 | 0x1181E8C8 | 0.9975 `295c7f3f` | 0.9994 `aed87f3f` (0x11832558) | data | guarded 4-byte patch |
| 9 | step B, level 1 | 0x1181E8F4 | 0.82 `85eb513f` | 0.92 `1f856b3f` (0x11832584) | data | guarded 4-byte patch |
| 10 | step B, level 2 | 0x1181E8F8 | 0.74 `a3703d3f` | 0.87 `52b85e3f` (0x11832588) | data | guarded 4-byte patch |
| 11 | step B, level 3 | 0x1181E8FC | 0.66 `c2f5283f` | 0.82 `85eb513f` (0x1183258C) | data | guarded 4-byte patch |
| 12 | step B, level 4 | 0x1181E900 | 0.62 `51b81e3f` | 0.77 `b81e453f` (0x11832590) | data | guarded 4-byte patch |
| 13 | fast-start limit (compare) | 0x1180DBE4 `mvk .S2 24000,b4` | `2ae02e02` | `mvk .S2 15000,b4` `2a4c1d02` (0x1180AA24, same word) | instruction immediate (MVK cst16) | guarded 4-byte patch |
| 14 | fast-start limit (saturate) | 0x1180DC34 `mvk .S2 24000,b0` | `2ae02e00` | `mvk .S2 15000,b0` `2a4c1d00` (0x1180AA68, same word) | instruction immediate (MVK cst16) | guarded 4-byte patch |
| 15 | fade-in step per sample | 0x1180DDB0 `mvkh .S2 0x38D1,b4` | `eb681c02` (1e-4 = 0x38D1B717) | `mvkh 0x3851` → 5e-5 = 0x3851B717 (0x1180AC88/ACA8 and 0x1180ACA0/AD34) | instruction immediate (MVKH) | guarded 4-byte patch → `eb281c02`; the MVKL 0xB717 at 0x1180DD94 is shared and stays |
| 16 | −10 dB input | none in stock | — | ×0.31622776 (0x3EA1E89B) into a scaled copy (0x1180A7F4/A800, 0x1180A828/A82C) | **new code** | wrapper, §4 |
| 17 | +10 dB output | none in stock | — | ×3.1622777 (0x404A62C2) on the cross-faded output (0x1180AC94/ACA4, 0x1180ACB4/ACBC) | **new code** | wrapper, §4 |

Notes on the rows:

- Rows 1–12 are the **only** table differences: the script compares all 17 entries of both
  banks. The third-party backport has rows 1, 3–5, 7–9, 11, 12 and misses rows 2, 6 and 10
  (level 2 in both banks, level 6 in bank A; NOTES §4).
- Rows 13–14: both FT-991A sites must change; the FTDX10 also has two. With 15000 the kick
  for levels ≥ 8 lasts 1.25 s at 12 kHz instead of 2.0 s [inferred, as the rate is].
- Row 15: one MVKH covers both cross-fade loops (NOTES §8.3). The fade-in becomes 1.67 s
  instead of 0.83 s at 12 kHz [inferred rate].
- Rows 16–17: the FT-991A builds 3.1622777 once, at 0x11804A60/0x11804A68 into DP+76, which
  only the INT5 path reads (0x11804308). It is not in the DNR and there is no 0.31622776
  anywhere in `.text`, so there is no stock gain constant to reuse; the scaling needs code.

## 3. What is the same in both radios [verified]

- **Levels 9–15 are bit-identical in both banks of both radios** (A 0.99935…0.9991,
  B 0.16…0.04), and so are index 0 (A 0.9998, B 0.5) and the unreachable index 16. Stage A
  does not touch them.
- Steady-state step scale 0.2f (FT-991A 0x1180DC2C/30, FTDX10 0x1180AA4C/50).
- OFF→ON fade start value 1e-4 (FT-991A 0x1180DD18/54, FTDX10 0x1180A574/80). **Do not
  change it**; only the per-sample step (row 15) differs.
- Default leak 0.999 before the first block (FT-991A 0x1180D8C0/CC, FTDX10 0x1180A6AC/B0).
- LMS μ = 4.0 (FT-991A DP+404 = 0x11835F9C, FTDX10 DP+400 = 0x11832898, both from `.cinit`).
- The six pre-filter biquads: coefficient records FT-991A 0x11833158 (72 B) / 0x118331A0
  (48 B) equal FTDX10 0x11827A30 / 0x11827A78.
- Clip bound ±10 on y and e, level clamp to 0..15, 128 taps, 48-sample blocks.

The FTDX10 inlines the LMS and adds compiler aliasing checks (two copies of each scaling
loop); that is code structure, not a parameter difference. [verified by reading the
listing; no other DNR constant differs]

## 4. The −10/+10 dB scaling design

### 4.1 What the FTDX10 does [verified]

It multiplies the 48 input samples by 0.31622776 into a scratch copy (0x118229B8), runs the
whole DNR on the copy (pre-filter, delay line, LMS, and the dry term of the cross-fade), and
writes `3.1622777 · (g·y + (1−g)·x_s)` back to the original buffer. Effects: the adaptation
term μβ·e·x shrinks by 10× for the same B, and the ±10 clip moves to ±31.6 in input units.

### 4.2 Our wrapper

Retarget the only call to the DNR, `callp 0x1180DA0C` at 0x11809294 (`93f10810`), to a
wrapper at **0x1181EB40**: new word `13182b10` (`callp .S2 0x1181eb40,b3`). The parallel
`addaw` at 0x11809298 that sets A4 = &buf is untouched. [verified: word computed by the
NOTES §8.4 formula and decoded by objdump in a scratch build]

Behaviour (source: the `asm` value in `patches/dnr-v2a/dnr-v2a.toml`):

1. Save B3 and A10 in one 8-byte frame (SP stays 8-byte aligned); A10 = buf.
2. Read the DNR level halfword at 0x11832096 (the value `dnr_process` itself reads).
3. **Level 0 (off):** call `dnr_process` unchanged. DNR off is therefore bit-exact with
   stock. (Always scaling would return `x·0.31622776·3.1622777`, which differs from `x` by
   one ulp in about 15 % of samples: harmless, but not bit-exact.)
4. **Levels 1–15:** `buf *= 0.31622776f`; `dnr_process(buf)`; `buf *= 3.1622777f`.
5. Restore A10 and B3, return.

This gives the FTDX10's signal at every internal point, because the FT-991A uses the
buffer as both the DNR input and the dry cross-fade term (NOTES §8.4). [inferred
equivalence; each step's arithmetic verified in both listings]

If MAIN changed the level between the wrapper's read and `dnr_process`'s read, one 4 ms
block would run scaled at level 0 (output within 1 ulp of the input) or unscaled at the
first level > 0 (where the fade-in gain is still about 1e-4). Neither is audible. The
parameter window is written by the main-loop command handler before each block (NOTES
§8.2), so this should not happen at all. [inferred]

### 4.3 Machine code [verified with GNU binutils 2.43.1, tic6x-elf]

Assembled with `tic6x-elf-as -march=c674x -mlittle-endian` and linked with
`tic6x-elf-ld -EL -Ttext=0x1181EB40 --defsym=dnr_process=0x1180DA0C` (binutils 2.43.1).
Every word below was decoded by `tic6x-elf-objdump` both from the linked object and from
a scratch-built image at its load address. This is our code, not Yaesu's.

```
1181eb40: 01bc54f6  stw .D2T2 b3,*b15--(8)
1181eb44: 053c22f4  stw .D2T1 a10,*+b15(4)
1181eb48: 02904b2a  mvk .S2 8342,b5              ; mvkl 0x2096
1181eb4c: 0288c1ea  mvkh .S2 0x11830000,b5      ; b5 = 0x11832096
1181eb50: 01140284  ldhu .D2T1 *+b5(0),a2       ; DNR level
1181eb54: 05100fd8  or .L1 0,a4,a10             ; mv a4,a10
1181eb58: 00004000  nop 3
1181eb5c: b0001210  [!a2] b .S1 0x1181ebd0      ; off
1181eb60: 02744daa  mvk .S2 -5989,b4            ; mvkl 0xE89B
1181eb64: 021f50ea  mvkh .S2 0x3EA10000,b4      ; 0.31622776f
1181eb68: 00801828  mvk .S1 48,a1
1181eb6c: 00002000  nop 2
1181eb70: 01900264  ldw .D1T1 *+a4(0),a3        ; in_loop
1181eb74: 0087e058  add .L1 -1,a1,a1
1181eb78: 00004000  nop 3
1181eb7c: 01907e01  mpysp .M1X a3,b4,a3
1181eb80: 8ffffe10  || [a1] b .S1 0x1181eb70
1181eb84: 00004000  nop 3
1181eb88: 01903674  stw .D1T1 a3,*a4++(4)
1181eb8c: 00000000  nop 1
1181eb90: 02280fd8  or .L1 0,a10,a4
1181eb94: 1fddd192  callp .S2 0x1180da0c,b3     ; dnr_process
1181eb98: 02280fd8  or .L1 0,a10,a4
1181eb9c: 0231612a  mvk .S2 25282,b4            ; mvkl 0x62C2
1181eba0: 0220256a  mvkh .S2 0x404A0000,b4      ; 3.1622777f
1181eba4: 00801828  mvk .S1 48,a1
1181eba8: 01900264  ldw .D1T1 *+a4(0),a3        ; out_loop
1181ebac: 0087e058  add .L1 -1,a1,a1
1181ebb0: 00004000  nop 3
1181ebb4: 01907e01  mpysp .M1X a3,b4,a3
1181ebb8: 80000110  || [a1] b .S1 0x1181eba8
1181ebbc: 00004000  nop 3
1181ebc0: 01903674  stw .D1T1 a3,*a4++(4)
1181ebc4: 00000000  nop 1
1181ebc8: 00000310  b .S1 0x1181ebd8           ; done
1181ebcc: 00008000  nop 5
1181ebd0: 02280fd8  or .L1 0,a10,a4             ; off:
1181ebd4: 1fddc992  callp .S2 0x1180da0c,b3
1181ebd8: 053c22e4  ldw .D2T1 *+b15(4),a10      ; done:
1181ebdc: 01bc52e6  ldw .D2T2 *++b15(8),b3
1181ebe0: 00006000  nop 4
1181ebe4: 000c0362  b .S2 b3
1181ebe8: 00008000  nop 5
```

Hand checks: LDW/LDHU results are used 5 cycles after issue (4 delay slots), MPYSP results
4 cycles after (3 delay slots), branches have 5 delay slots, and the loop counter makes 48
iterations (A1 = 48, decrement before the conditional branch). The code uses no SPLOOP and
no compact instructions, so it needs no fetch-packet header; no word in the last slot of a
fetch packet has the `1110` header pattern. Registers written: A1–A4, B3–B5, A10 (saved)
and B15 (restored). [verified listing; timing hand-checked, not simulated]

Cost: 11 cycles per sample per loop, about 1.1k cycles per 48-sample block with overhead,
0.08 % of the 1,474,560-cycle budget (NOTES §11). Stack: 8 extra bytes on the DNR path.
[counted]

### 4.4 Placement and container change

The wrapper is 0xAC bytes of code at 0x1181EB40 (a fetch-packet boundary), which the
assembler pads with `nop` words to 0xC0 bytes (whole fetch packets; `patches/README.md`).
The record that loads at 0x1181EAC4 (length 0x60) ends at 0x1181EB24. The patch set grows
it twice, in address order: 28 zero bytes from 0x1181EB24, then the 0xC0 wrapper bytes. The
record ends at 0x1181EC00 (length 0x13C), and no record is added. The `.dat` grows from
123,972 to 124,192 bytes (limit 256 KiB). [verified: `ft991a build` with
`patches/dnr-v2a/dnr-v2a.toml`, pinned in `tests/golden/test_dnr_v2a.py`]

- Run-time freedom of 0x1181EB24–0x1181EBFF: see §4.5.
- That the boot loader accepts a longer record is **[unverified]**: it is the WS6 no-op hook
  bench test, and the bench procedure (`docs/bench/dnr-v2a.md` step 5.1) checks it first.

### 4.5 Static evidence for the wrapper range [verified: no static reference]

`scripts/gap_scan.py AH067_V0112.dat <tic6x-elf-objdump>` (binutils 2.43.1) searches the
stock image exhaustively for anything that refers to, computes or transfers control into
the unloaded gap 0x1181EB24–0x11821FFF. It covers both the global address and the local
alias 0x008xxxxx. Result (run 2026-12-02): **NOTHING REACHES 0x1181EB24-0x11821FFF**.

| check | scope | result | tag |
|---|---|---|---|
| 32-bit values at **every byte offset** of every record | 123,868 values: `.const`, `.cinit` payloads, EDMA PaRAM templates (0x1181E970), switch tables, RTS constants, both blobs | none in data records. 11 byte windows inside `.text` read as gap-alias values; they are instruction encodings, decoded by the next two rows, and none falls in the patched range | verified |
| `.cinit` destinations (what `c_int00` auto-init writes) | 152 records | 0x1182B110–0x11835FBD; none touch the gap | verified |
| addresses formed in code (MVK/MVKL low half paired with the next MVKH/MVKLH to the same register) | 1,229 pairs; no MVKH without a low half | none in the gap; the lowest formed address above it is 0x11822000 | verified |
| direct branch and call targets (`b`, `bnop`, `callp`, `bdec`, `bpos`, `addkpc`) | 1,631 | none in the gap; the highest is 0x118172C4 | verified |
| DP-relative access | B14 = 0x11835E08, unsigned scaled offsets only | cannot reach anything below DP | verified |
| indirect branches (`b reg`) | targets come from the switch tables (covered by row 1) or B3 return addresses | none in the gap | verified (tables); inferred (no other computed target) |
| indexed reads from bases just below the gap | the formed bases nearest the gap are the switch tables 0x1181EAC4, 0x1181EAEC, 0x1181EB00, 0x1181EB14 and the RTS table 0x1181EAA0 | bounds checks `cmpltu 9` (0x1180382C), `cmpltu 4` (0x1180AD20, 0x1180ADD8) and `cmpltu 3` (0x118072E8) keep the switch reads at or below 0x1181EB23. The 0x1181EAA0 read uses index B8 = 0 (0x1181525C) | verified (switches); inferred (0x1181EAA0) |

**What the static evidence cannot reach:** the resident boot loader at 0x11800000–0x11801FFF
is not in the `.dat`, so the scan cannot show whether it uses the gap as a scratch buffer,
or whether it accepts a longer record. Nor can it exclude a computed address built by
arithmetic that this scan does not model. The run-time claim "0x1181EB24–0x1181EBFF is free"
therefore stays **[inferred]** (strongly). Bench step 5.1 promotes it: boot the complete
image, then check that DNR off is identical to stock and the levels behave. The release
patch set may rely on it only after that step passes and is logged.

## 5. Release gate for the patch set (D4.2)

**The maintainer chose a gate relative to stock** (2026-12-02). It replaces "no divergence
at full-scale input". Stage A must have **at least stock's headroom at every level 1–15 on
every test signal**, both in the WS5 model and on the bench. WS5 found that the stock
FT-991A DNR also diverges at full scale, so no leaky LMS on this code path can meet an
absolute gate (`lab/reports/d5.2-dnr-lms-evaluation.md`, PR #34).

| item | state |
|---|---|
| rows 1–17 build reproducibly and differ from stock only at the declared bytes | **done**: `patches/dnr-v2a/dnr-v2a.toml`, pinned in `tests/golden/test_dnr_v2a.py` |
| headroom ≥ stock at every level and signal, **model** | **passes** in WS5's model: worst-signal headroom −19.5 to −9.1 dBFS RMS against stock's −31.0 to −22.8, a margin of 9.8 to 12.0 dB (`lab/reports/d5.2-dnr-lms-evaluation.md` §4, §6) |
| headroom ≥ stock at every level and signal, **bench** | pending: `docs/bench/dnr-v2a.md` §5.3 ("no worse than stock at the same level and signal") |
| wrapper range free at run time (§4.5) | static evidence verified; run-time **[inferred]** until bench step 5.1 passes |
| boot loader accepts the grown record | **[unverified]**; bench step 5.1 |
| real DNR input level (where the model's dBFS axis sits on the radio) | **[unverified]**; WS5 §6 recommends bounding it; the bench compares all images at the same signal |
| bench procedure (D4.3) run and logged | pending |

Until the bench items pass, the patch sets keep `not-for-release` in their names.

**No table-only release.** The FTDX10 tables assume the 10× gentler adaptation that the
input scaling gives. WS5's model confirms it: without the wrapper the FTDX10 tables have no
more headroom than stock, and 0.6–1.1 dB less at levels 1–8. `dnr-v2a-params.toml` exists
only as the bench's diagnostic image P.

**Known stock quirk, not changed here:** the FT-991A shifts a 127-float history where the
FTDX10 shifts 128. WS5 shows that this does not affect stability. Fixing it would change
one word; it belongs in a separate, reviewable change.
