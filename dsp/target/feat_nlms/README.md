# NLMS `lms()` kernel (`dsp/target/feat_nlms/`, WS11 D11.2)

`feat_nlms.s` is a hand-scheduled C674x replacement for the DNR's `lms()` that runs the
D11.1 power-normalised leaky LMS ("stage A+", `lab/ft991a_lab/nlms.py`) in the variant the
maintainer chose on 2026-12-02, **`nlms-refined`** (D11.1b, `nlms.NLMS_REFINED`; #196,
`docs/status/WS11-decisions.md`): smoothed regressor power `ps`, `pe = max(ps, p/C)`, and
a per-level `K` table. It keeps the stock
signature, so D11.3 can call it from the same `callp` in `dnr_process`. This deliverable
is the **kernel only**: no patch set and no image. Placement of the code and of its scratch
buffer is D11.3's: `patches/dnr-v2b/dnr-v2b-nlms.toml` places it at 0x11806B20 with the scratch at
the start of `wnr` (`patches/dnr-v2b/README.md`, "NLMS").

- **Status:** proved against `nlms-refined` by translation validation, with the
  reciprocal as the one opaque operation, and checked concretely against the model within
  5e-6 of each block's peak (bit-exact with the kernel's reciprocal). It has never run on
  a radio.
- **Speed (cycle model):** 13,954 cycles per 48-sample block, against a gate of 40k. Stock
  `lms()` takes about 180k and WS10 D10.1's rewrite about 26.8k. The refined energy pass
  costs 412 cycles more than the `nlms-ftdx10` kernel (#184, 13,542). D11.1b estimated
  about 100 for `ps` merged into one ii=8 reciprocal loop; here it is a loop of its own
  (R1), which is simpler but about 300 cycles dearer. Merging is left to WS10's pass.
- **Size:** 1,376 bytes: 1,312 of code (41 fetch packets) and the 64-byte `K` table after
  it. Scratch 1,472 bytes, plus one float, `nlms_power`, that persists.

## Interface

| Register | In | Out |
|---|---|---|
| A4 | `xl`, the line (taps + samples floats) | the last clipped `e` (`e_prev` when samples ≤ 0) |
| B4, A6, B6, A8 | `w` (taps), `d` (samples), `e_out`, `y_out` | `w`, `e_out` and `y_out` written |
| B8, A10 | `beta`, `e_prev` | — |
| A11 | the address of the latched DNR level (u16). `dnr_process` sets A11 = 0x1182F5C4 and latches the level there before the call (verified: `analysis/perf/NOTES.md` §3.1 step 1, `patches/perf-lms/README.md`) | read only |
| B10, A12 | taps, samples | read only |
| B14 (DP) | `mu` at DP+404, leak at DP+400, read as stock does (`analysis/perf/NOTES.md` §2) | read only |

- Scratch registers only (A0–A9, A16–A31, B0–B2, B4–B9, B16–B31). A10–A15, B10–B15 and
  B3 are not written; the stack (B15) is never used. Like stock `lms()` and D10.1, the
  kernel reads B14; WS6's C-image rule against naming B14 applies to C code, not here.
- `nlms_scratch` and `nlms_power` are link-time symbols. With the kernel's own table
  `nlms_ktable`, they are the only absolute addresses in the code (`MVKL`/`MVKH`);
  branches are PC-relative. `nlms_scratch` must be 8-byte aligned and hold **1,472
  bytes**: `m[176]` at +0, then the energy lanes of 48 windows (4 floats each) at +704;
  `pe[48]`, then the reciprocals `r[48]`, overwrite the start of the lanes area. Nothing in
  it survives between calls.
- `nlms_power` is one float, `ps`, read at the start of the call and written at the end
  (not written when samples ≤ 0). It must survive between calls, and the caller zeroes it
  wherever it zeroes the weights (the model's full reset, `NlmsDnr.reset`). The level is
  the u16 at `*A11`, capped at 15 as `process_block` does.
- Preconditions: taps a multiple of 4 from 4 to 128, samples at most 48. The real call is
  128 × 48 (verified, NOTES §2.1). The tests also run 4×1, 8×3, 12×5, 4×4, 16×9, 128×1,
  and 0 samples.
- Constants: `K[level]` = float32(128·10^(P_ref[level]/10)) (`NLMS_REFINED.scale(level)`,
  16 words in `nlms_ktable`); `a`, `b` = `NLMS_REFINED.smoothing()` (0x3f7ff514,
  0x392ec000); `1/C` = 0.25 (`cap_inverse()`); `FLOOR` = float32(128·10^−7). The test
  checks every one against the lab module.

## Design

Per block, the kernel does what `NlmsDnr._lms` and `reciprocals` do, in six phases:

| Phase | Work | Loop | Cycles (128×48) |
|---|---|---|---|
| S | set-up; `K = ktable[min(level, 15)]`; `b = beta·K` | — | 15 |
| M | `m[k] = mu·xl[k]`, k = 0..175 | SPLOOP ii=3, 4 values per iteration | 148 |
| E | energy lanes of each window: squares `x·x` on the fly, 4 windows × 4 lanes per pass | SPLOOP ii=4 per 4 windows (12 passes), all four ADDSP units busy every cycle | 1,760 |
| R1 | lane combine `p`; `ps = a·ps + b·p`; `pe = max(ps, p/C)` | SPLOOP ii=8, one window per iteration (the `ps` recurrence binds: MPYSP + ADDSP = 8 cycles) | 413 |
| R2 | `r[n] = 1/(pe[n] + FLOOR)`: `RCPSP`, two Newton steps `r·(2 − P·r)` | SPLOOP ii=6, one window per iteration | 331 |
| T | per sample: `g1 = e·s[n]`; the tap loop; `y`; clips; `e` | SPLOOP ii=6, 4 taps per iteration (unchanged from #184) | 11,287 (235 per sample) |
| | **total** | | **13,954** |

**Energy pass (R1).** The order of operations is the lab's: `t1 = a·ps`, `t2 = b·p`,
`ps = t1 + t2` (`NlmsDnr._lms` keeps `t1` and `t2` as separate float32 products), then
`pe = max(ps, q)` with `q = (1/C)·p`, done as `CMPGTSP q, ps` and a predicated move, which
is `max` as Python evaluates it (on a tie, or with a NaN, it keeps `ps`). `p/C` is a
multiply by 0.25, exact in binary, as in the model.

**Tap loop (T).** Each tap needs three multiplies (`g1·m`, `leak·t`, `w'·x`), so two
`.M` units bound it at 1.5 cycles per tap. The loop does 4 taps per 6 cycles: taps 4k
and 4k+1 on the A side (`.D1`, `.M1`, `.L1`), 4k+2 and 4k+3 on the B side, with
`LDNDW`/`STNDW` pairs (the line is read at odd sample offsets, so loads are non-aligned).
Every `.M` slot is used. Each tap's product goes to its own lane (`i mod 4`), so no
accumulator chain binds: one lane add per lane per 6 cycles. The loop's dynamic length
is 25 cycles; 32 iterations take 192 + 19 cycles.

**Per-sample tail (43 cycles beyond the 192 of `.M` work).** After the loop: combine the
lanes (two ADDSP levels), clip `y`, `e = d − y`, clip `e`, then `g1 = e·s[n+1]` on both
sides, then the next SPLOOP. The clips keep stock's sequence exactly (`CMPGTSP` and a
predicated move, then `CMPLTSP` on the result and a predicated move). To shorten the
chain, `d − y`, `d − 10` and `d + 10` are computed while `y` is still being clipped, and
the clip predicates select among them. The proof checks that this is the same value
(see below). Everything else in the tail (`s[n+1] = b·r[n+1]`, `d` loads, pointer
resets, lane resets, `ILC`) runs in parallel with that chain.

**Reciprocal.** `RCPSP` (one cycle; the stock fast divide 0x11816EC0 uses its result in
the next cycle, verified) then two Newton steps `r = r·(2 − P·r)`, the form stock's fast
divide uses. It is in phase R, off the per-sample path.

**Hardware facts relied on.** As in D10.1 (`patches/perf-lms/README.md`): MPYSP, ADDSP
and SUBSP have 3 delay slots; loads 4; `RCPSP`, `CMPxxSP`, moves and `SET` 0; ILC is
written at least 4 cycles and 3 execute packets before an unconditional SPLOOP;
FADCR = FMCR = 0 (round to nearest). New here: ADDSP/SUBSP on `.S` units (C67x+;
binutils accepts them for `-march=c674x`), `LDNDW`/`STNDW` on either `.D` unit, at most
one cross-path read per side per cycle, at most four reads of one register per cycle.
**Unverified:** the SPLOOP limit on dynamic length (the longest loop here, R2, has 36
cycles; the source keeps every loop at 48 or below in case the limit is 48), and cycle
costs from memory bank conflicts, which the model does not include.

## Verification (`tests/golden/test_feat_nlms.py`)

The test assembles `feat_nlms.s` with the pinned binutils, disassembles it, and runs the
listing in WS10's C674x interpreter (`tests/c674x_emu.py`) at stock's real buffer
addresses.

| Gate | Check | Result |
|---|---|---|
| 1. Translation validation | Symbolic inputs (`xl`, `w`, `d`, `mu`, `leak`, `beta`, `e_prev`, `ps`). The kernel's graphs for every word of `w`, `y`, `e`, `nlms_power` and the return value are identical (hash-consed) to `reference()`, built from `nlms-refined` with the reciprocal as an opaque node `recip(pe + FLOOR)`. No other output is written; callee-saved registers are kept. | passes for 128×48 and the edge counts above |
| 1b. K per level | The same proof at every latched level 0–15 and at 16, 999 and 0xFFFF (capped to 15); the table words equal `NLMS_REFINED.scale(level)`. | passes |
| | The only operations in the output graphs are the inputs, MPYSP, ADDSP, SUBSP, CMPGTSP, CMPLTSP, ite and `recip`. | passes |
| 2a. Concrete, exact | IEEE arithmetic with the C674x denormal flush: the kernel equals `reference()` bit for bit when `recip` is the same RCPSP + Newton sequence, on random data and on every case of 2c. | passes |
| 2b. Reference = model | `reference()` with IEEE `1/x` equals `NlmsDnr._lms` (`NLMS_REFINED`) bit for bit on random data, `ps` included. | passes |
| 2c. Kernel vs model | Nine blocks (quiet, typical, loud, zeros, impulse, ±10 full scale, clip hits, denormal input, level jump), each with its own `ps` and level: every output within 5e-6 of the block's peak value; `ps` bit-exact (no reciprocal in it). | passes |
| 3. Cycles | 13,954 per block (table above); the test bounds it at 14,000. | passes |
| 4. Size | 1,376 bytes (code and K table), pinned in `feat_nlms.pin`; scratch 1,472 bytes. | passes |

How the proof treats the reciprocal and the clip selection (`NlmsPool`):

- `RCPSP(P)` is a level-0 reciprocal of `P`. `mpysp(r, subsp(2.0, mpysp(P, r)))` on a
  level-k reciprocal is level k+1, and level 2 is the node `recip(P)`, the same node the
  reference builds. Any other use of the seed, or another Newton form, leaves an
  `rcpsp` node in the graph and fails the check above.
- `ite(c, f(.., a, ..), f(.., b, ..))` is folded to `f(.., ite(c, a, b), ..)`, which is
  sound for any deterministic `f`. The kernel's `e` is therefore
  `subsp(d, ite(c2, −10, ite(c1, 10, y)))`, exactly the reference's `d − clip(y)`.

### Reciprocal tolerance

`RCPSP`'s exact table is not published; SPRUFE8B gives its mantissa as correct to 8
bits. The concrete model truncates IEEE `1/x` to 8 mantissa bits. Over 10.4 million
values of `P + FLOOR` (every mantissa of [1, 2) and 2 million log-uniform values from
`FLOOR` to 1e6), two Newton steps give `r` within **2 ulp** of IEEE `1/x` (58 % exact,
99.1 % within 1 ulp). Seeds at the ±2^−8 extremes give the same 2-ulp bound.

Effect on the outputs (`y`, `e`, `w`), kernel vs `NlmsDnr._lms`, measured with the
emulator (study scripts are not committed; the cases are in the test):

| Case | max abs. difference / block peak |
|---|---|
| random, levels 1e-4 to 3 | 0.7e-7 – 2.6e-7 |
| zeros, impulse, ±10 square, `beta` = 0, input 1e-20 | 0 (bit-identical) |
| clip hits (`d` up to ±50, `e_prev` = 10) | 2.4e-7 |
| seeds at ±2^−8 | ≤ 2.4e-7 |
| denormal input | 2.6e-40 absolute: the C674x flushes denormals; the model does not |
| 300 random blocks (levels 1e-4 to 3, all 15 leaks, `beta` 0 to 2) | `y` 2.6e-7, `e` 2.0e-7, `w` 3.2e-7 |
| 300 consecutive blocks, each side adapting its own weights (tone + noise, rms `y` 0.21) | max 6.0e-8 absolute; rms difference 7.6e-8 of rms `y` |

The table above was measured on the `nlms-ftdx10` kernel (#184). With `nlms-refined` the
same cases measure below 3e-7 again; the new "level jump" case (`ps` = 1e-4 lagging an
input of rms 1, level 10) measures **2.1e-6**: there the cap `pe = p/C` sets a step up to
`C` = 4 times larger, and 31 samples of large steps amplify the reciprocal's ulp
difference. The kernel is bit-exact against `reference()` on that case too, so the
reciprocal is the whole difference. The stated tolerance is therefore 5e-6 of the block's
peak (it was 1e-6). The reciprocal error is a relative change of the step size below
2.4e-7, far inside the variation of `beta` between levels.

**A note for D11.1.** `nlms.lane_sum` uses `np.cumsum`, whose first element is the first
term itself, not `+0.0 + term`. The written specification (`_reference_block` in
`lab/tests/test_lab_nlms.py`) and this kernel start each lane from +0.0, as the brief
says. The two differ only in the sign of a zero (`+0.0 + −0.0 = +0.0`): when every
product of a lane is −0.0, `y` is −0.0 in the model and +0.0 here, and `e` can differ
in its zero's sign. `np.array_equal` treats them as equal, so the D11.1 test does not see
it. Values are otherwise unaffected.

## What WS10 could take into the emulator

`tests/c674x_emu.py` is unchanged; these live in `test_feat_nlms.py` (`NlmsMachine`):

1. **A bug:** `Insn.side` returns the unit's digit (`"1"`/`"2"`), so `cross_check` takes
   `other = "a"` for every unit and never checks the freshness of B registers read by
   `.L1X`/`.S1X`/`.M1X`/`.D1X`. D10.1's own test (an `.M1X` read of `b19`) does not
   exercise it, and its rewrite has no A-side cross reads in the loop. The fix is one
   line (`other = "b" if insn.side == "1" else "a"`).
2. Instructions: `LDDW`, `LDNDW`, `STDW`, `STNDW` (pairs; `[n]` scaled by 8, `(n)` in
   bytes; alignment checked), `RCPSP` (opaque seed node or a seed model), `SHRU`, `SHL`,
   `ADDK`.
3. Rules: one cross-path read per side per cycle; at most four reads of one register per
   cycle; `MVC` to ILC outside the three execute packets before SPLOOP (D10.1's README
   lists it as verified, the emulator checked only the 4 cycles).
4. Pool: the reciprocal collapse and the ite folding above.

## Build

```sh
dsp/target/feat_nlms/build.sh                      # test placement; checks the pin
dsp/target/feat_nlms/build.sh 0x11818000 0x1182A000 0x1182A600  # any other placement (not pinned)
```

Output goes to `build/dsp-target/feat_nlms/` (git-ignored). The pin is SHA-256
`fe61918e7308190de565ba1c4812d883e766c023d697e9c50c598d60abca655c`, 1,376 bytes,
code at 0x11840000, `nlms_scratch` at 0x11841000 and `nlms_power` at 0x11841800 (test
addresses only). The `nlms-ftdx10` kernel of #184 was `e9612623…2288`, 1,152 bytes.
