# NLMS `lms()` kernel (`dsp/target/feat_nlms/`, WS11 D11.2)

`feat_nlms.s` is a hand-scheduled C674x replacement for the DNR's `lms()` that runs the
power-normalised leaky LMS of D11.1 with the D11.1b refinement: the `nlms-refined`
variant (`lab/ft991a_lab/nlms.py`, `NLMS_REFINED`), adopted by the maintainer as the D11.2
specification on 2026-12-02. It keeps the stock
signature, so D11.3 can call it from the same `callp` in `dnr_process`. This deliverable
is the **kernel only**: no patch set and no image. Placement of the code and of its scratch
buffer is D11.3's (with WS6, #126).

- **Status:** proved against the `nlms-refined` specification by translation validation,
  with the reciprocal as the one opaque operation, and checked concretely against the
  model (`ps` bit for bit; `y`, `e`, `w` within 2e-5 of each block's peak). It has never
  run on a radio.
- **Speed (cycle model):** 13,809 cycles per 48-sample block, against a gate of 40k. Stock
  `lms()` takes about 180k and WS10 D10.1's rewrite about 26.8k.
- **Size:** 1,312 bytes of code (41 fetch packets) and 1,480 bytes of scratch.

## Interface

| Register | In | Out |
|---|---|---|
| A4 | `xl`, the line (taps + samples floats) | the last clipped `e` (`e_prev` when samples ≤ 0) |
| B4, A6, B6, A8 | `w` (taps), `d` (samples), `e_out`, `y_out` | `w`, `e_out` and `y_out` written |
| B8, A10 | `beta`, `e_prev` | — |
| B10, A12 | taps, samples | read only |
| B14 (DP) | `mu` at DP+404, leak at DP+400, read as stock does (`analysis/perf/NOTES.md` §2) | read only |

- Scratch registers only (A0–A9, A16–A31, B0–B2, B4–B9, B16–B31). A10–A15, B10–B15 and
  B3 are not written; the stack (B15) is never used. Like stock `lms()` and D10.1, the
  kernel reads B14; WS6's C-image rule against naming B14 applies to C code, not here.
- `nlms_scratch` is a link-time symbol (the only absolute address in the code; everything
  else is PC-relative). It must be 8-byte aligned and hold **1,480 bytes**:

  | Offset | Contents |
  |---|---|
  | +0 | `K` = `K[level]` (input): `128·P_ref[level]`, set by the dispatcher before each call |
  | +4 | `ps` (input and output): the smoothed regressor power; it persists across calls and the dispatcher zeroes it on the full (OFF→ON) reset, with the weights |
  | +8 | `m[176]` = `mu·xl` |
  | +712 | the energy lanes of 48 windows (4 floats each), then `(t2, q)` pairs, then `r[48]` |

  Only `K` and `ps` carry meaning between calls.
- Preconditions: taps a multiple of 4 from 4 to 128, samples at most 48. The real call is
  128 × 48 (verified, NOTES §2.1). The tests also run 4×1, 8×3, 12×5, 4×4, 16×9, 128×1,
  and 0 samples.
- Constants in the source (`MVKL`/`MVKH`): `a` = float32(exp(−1/(0.5·12000))) =
  0x3F7FF514, `b` = float32(1 − a) = 0x392EC000, `cinv` = 1/C = 0.25 (C = 4) and `FLOOR` =
  float32(128·10^−7) = 0x3756BF95. A retune of `tau` or `C` changes one constant pair; a
  retune of `P_ref` changes only the dispatcher's `K` table.

## Design

Per block, the kernel does what `NlmsDnr._lms` (with `NlmsDnr.reciprocals`) does, in six
phases. Each phase's cycles run from its first SPLOOP to the next phase's, so they include
the set-up code in between.

| Phase | Work | Loop | Cycles (128×48) |
|---|---|---|---|
| S | set-up; load `K` | — | 7 |
| M | `m[k] = mu·xl[k]`, k = 0..175 | SPLOOP ii=3, 4 values per iteration | 148 |
| E | `b = beta·K`; energy lanes of each window: squares `x·x` on the fly, 4 windows × 4 lanes per pass | SPLOOP ii=4 per 4 windows (12 passes), all four ADDSP units busy every cycle | 1,758 |
| R0 | `p = (l0 + l1) + (l2 + l3)`, `t2 = b·p`, `q = p·cinv` per window | SPLOOP ii=3 | 172 |
| R1 | `t1 = a·ps`, `ps = t1 + t2`, `pe = max(ps, q)`, `r = 1/(pe + FLOOR)`: `RCPSP`, `r1 = r0·(2 − P·r0)`, `r = r1 + r1·(1 − P·r1)`; store `ps` | SPLOOP ii=8, one window per iteration | 437 |
| T | per sample: `g1 = e·s[n]` with `s[n] = (beta·K)·r[n]`; the tap loop; `y`; clips; `e` | SPLOOP ii=6, 4 taps per iteration | 11,287 (235 per sample) |
| | **total** | | **13,809** |

The `s[n]` phases (R0 and R1) take 609 cycles. Before D11.1b they were one loop of 341
cycles (`r = 1/(p + FLOOR)`, ii=6): the refinement costs 268 cycles, 2 % of the block.

**The `ps` chain (R1).** `ps = a·ps + b·p` is serial across the 48 windows: `t1 = a·ps`
(MPYSP, 4 cycles) then `ps = t1 + t2` (ADDSP, 4 cycles), so R1 runs at one window per 8
cycles. Everything else is off that chain: `t2` and `q` come from R0, which runs at one
window per 3 cycles, and `max`, `+ FLOOR` and the reciprocal pipeline behind it. R1 and R0
are separate loops because one loop from the lanes to `r` would be 57 cycles long, above
the SPLOOP limit of 48 (unverified, see below); R1 is 47. `max(ps, q)` is
`pe = ps; if q > ps: pe = q` (`CMPGTSP` and a predicated move), which is Python's `max`
order, NaN included.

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
the next cycle, verified), then one Newton step `r1 = r0·(2 − P·r0)` (the form stock's
fast divide uses) and one step `r = r1 + r1·(1 − P·r1)`. The second form costs one more
operation and 4 cycles of latency, which in R1 lengthens only the loop's prologue; it
brings the result within 1 ulp of IEEE `1/x` (two steps of the first form: 2 ulp). It is
in phase R1, off the per-sample path.

**Hardware facts relied on.** As in D10.1 (`patches/perf-lms/README.md`): MPYSP, ADDSP
and SUBSP have 3 delay slots; loads 4; `RCPSP`, `CMPxxSP`, moves and `SET` 0; ILC is
not written in the 3 cycles before an unconditional SPLOOP (its write has 4 cycles of
latency; verified, SPRUFE8B §7.9.7). The TI assembler's diagnostic against an `MVC` to ILC
in parallel with or in the 3 execute packets before SPLOOP is an assembler rule, not a
hardware one; the emulator checks the cycle rule. FADCR = FMCR = 0 (round to nearest).
New here: ADDSP/SUBSP on `.S` units (C67x+; binutils accepts them for `-march=c674x`),
`LDNDW`/`STNDW` on either `.D` unit, one register per side per cycle over the cross path,
at most four reads of one register per cycle. **Unverified:** the SPLOOP limit on dynamic
length (the longest loop here, R1, has 47 cycles; the source keeps every loop at 48 or
below in case the limit is 48), and cycle costs from memory bank conflicts, which the
model does not include.

## Verification (`tests/golden/test_feat_nlms.py`)

The test assembles `feat_nlms.s` with the pinned binutils, disassembles it, and runs the
listing in WS10's C674x interpreter (`tests/c674x_emu.py`) at stock's real buffer
addresses.

| Gate | Check | Result |
|---|---|---|
| 1. Translation validation | Symbolic inputs (`xl`, `w`, `d`, `mu`, `leak`, `beta`, `e_prev`, `K`, `ps`). The kernel's graphs for every word of `w`, `y`, `e`, the stored `ps` and the return value are identical (hash-consed) to `reference()`, built from the `nlms-refined` specification with the reciprocal as an opaque node `recip(pe + FLOOR)`. No other output is written; callee-saved registers are kept. | passes for 128×48 and the edge counts above |
| | The only operations in the output graphs are the inputs, MPYSP, ADDSP, SUBSP, CMPGTSP, CMPLTSP, ite and `recip`. | passes |
| 2a. Concrete, exact | IEEE arithmetic with the C674x denormal flush: the kernel equals `reference()` bit for bit when `recip` is the same RCPSP + Newton sequence. | passes |
| 2b. Reference = model | `reference()` with IEEE `1/x` equals `NlmsDnr(NLMS_REFINED)._lms` bit for bit on random data, `ps` included. | passes |
| 2c. Kernel vs model | Ten blocks (quiet, typical, loud, zeros, impulse, ±10 full scale, clip hits, a 55 dB jump with `ps` low, a decay with `ps` high, denormal input): `ps` bit for bit; `y`, `e`, `w` within 2e-5 of the block's peak value. | passes |
| 2d. Across blocks | Six consecutive blocks (quiet, loud, quiet), the kernel and the model each carrying its own `w`, `e_prev` and `ps`: `ps` equal bit for bit after every block; outputs within the same tolerance. | passes |
| 3. Cycles | 13,809 per block (table above); the test bounds it at 14,000. | passes |
| 4. Size | 1,312 bytes of code, pinned in `feat_nlms.pin`; scratch 1,480 bytes. | passes |

How the proof treats the reciprocal and the clip selection (`NlmsPool`):

- `RCPSP(P)` is a level-0 reciprocal of `P`. `mpysp(r0, subsp(2.0, mpysp(P, r0)))` on it
  is `newton1(P)`, and `addsp(r1, mpysp(r1, subsp(1.0, mpysp(P, r1))))` on that is the node
  `recip(P)`, the same node the reference builds. Any other use of the seed, or another
  order of the steps, leaves an `rcpsp` or `newton1` node in the graph and fails the check
  above.
- `ite(c, f(.., a, ..), f(.., b, ..))` is folded to `f(.., ite(c, a, b), ..)`, which is
  sound for any deterministic `f`. The kernel's `e` is therefore
  `subsp(d, ite(c2, −10, ite(c1, 10, y)))`, exactly the reference's `d − clip(y)`. The
  `max` in R1 needs no folding: it is `ite(cmpgtsp(q, ps), q, ps)` on both sides.

### Reciprocal tolerance

`RCPSP`'s exact table is not published; SPRUFE8B gives its mantissa as correct to 8
bits. The concrete model truncates IEEE `1/x` to 8 mantissa bits. Over 10.4 million
values of `P` (every mantissa of [1, 2) and 2 million log-uniform values from `FLOOR` to
1e6), `RCPSP`, one step `r0·(2 − P·r0)` and one step `r1 + r1·(1 − P·r1)` give `r`
within **1 ulp** of IEEE `1/x` (83 % exact). Seeds at the ±2^−8 extremes give the same
bound. Two steps of the first form, as in this kernel's first version, give 2 ulp (58 % exact).

Effect on the outputs, kernel vs `NlmsDnr(NLMS_REFINED)._lms`, measured with the emulator
(study scripts are not committed; the named cases are in the test):

| Case | max abs. difference / block peak |
|---|---|
| quiet, typical, clip hits | 0.4e-7 – 2.4e-7 |
| zeros, impulse, ±10 square, decay (`ps` high) | 0 (bit-identical) |
| loud (`beta` 1.5) | 1.3e-6 |
| 55 dB jump with `ps` low (the cap acts: the step is `C` = 4 times the plain NLMS step) | 8.0e-6 |
| denormal input | below 1e-37 absolute: the C674x flushes denormals; the model does not |
| 300 random blocks (levels 1e-4 to 3, `ps` 1e-6 to 1,300, all 15 leaks and `K` levels, `beta` 0 to 2) | `y` 7.4e-6, `e` 7.4e-6, `w` 1.4e-6 |
| 300 consecutive blocks, each side carrying its own state, with a 30 dB step up and back | rms difference 4.7e-6 of rms `y`; `ps` equal after every block |

`ps` never differs: its chain has no reciprocal in it. In `y`, `e` and `w` the 1-ulp step
difference is amplified by the adaptation when the step is near its bound (large `beta·K`
or the cap acting), which is why the tolerance is 2e-5 of the block's peak, about 2.5×
the largest measured value, and not the 1e-6 of the first version. That the reciprocal is
the only difference is shown bit for bit by gates 1 and 2a.

**Signed zeros (closed).** This README's first version noted that `nlms.lane_sum` started
its lanes from the first term rather than from +0.0. D11.1b's `lane_sum` starts each lane
from +0.0, as this kernel does; the item is closed.

## What WS10 could take into the emulator

Integration's `tests/c674x_emu.py` now has the `Insn.side` fix (this README's first
version reported the bug), the one-register-per-side cross-path rule, the ILC cycle rule,
`LDDW`, `STDW`, `ADDK`, `SHL`, `SHRU` and a concrete `RCPSP`, so `NlmsMachine` no longer
carries them. What it still adds (WS10 is upstreaming these in #152; once they land,
`NlmsMachine` and `_sources` can be deleted):

1. Instructions: `LDNDW` and `STNDW` (pairs at any word address), and `RCPSP` on symbolic
   operands (an opaque seed node) or with a seed model (the shared machine's concrete
   `RCPSP` is the correctly rounded reciprocal).
2. Rule: at most four reads of one register per cycle.
3. Pool (`NlmsPool`, kernel-specific): the reciprocal collapse and the ite folding above.

## Build

```sh
dsp/target/feat_nlms/build.sh                      # test placement; checks the pin
dsp/target/feat_nlms/build.sh 0x11818000 0x1182A000  # any other placement (not pinned)
```

Output goes to `build/dsp-target/feat_nlms/` (git-ignored). The pin, in `feat_nlms.pin`,
is SHA-256 `bf3ce50af221dac64ecdafd17fb29f0458a5389fd52f3fc96900d2e2018a0307`, 1,312
bytes, code at 0x11840000 and `nlms_scratch` at 0x11841000 (test addresses only). It is not
named `feat_nlms.sha256` because `tools/toolchain/check_sections.py` reads
`<image>/<image>.sha256` files as `dsp/target/build.sh` images, which this kernel becomes
only when D11.3 links it.
