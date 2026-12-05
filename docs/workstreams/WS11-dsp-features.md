# WS11: DSP features (NLMS DNR, three-section APF, Wiener + LMS, manual notch)

## Goal

Use the DSP headroom that WS10's speedups free to add receive features the FT-991A does
not have. In priority order:

- a power-normalised leaky-LMS DNR that does not diverge on strong signals;
- a sharper three-section CW APF;
- a Wiener + LMS combination mode;
- an FTX-1-style manual notch.

Each feature is first specified by a host model, then built as a kernel that is shown
equal to that model, and only then integrated into the stage-B DSP image.

## Why

DSP cycles were never the binding constraint (`analysis/dsp/NOTES.md` §11.3: about
40–60 % of each block is idle on stock). WS10 D10.1 frees about 153k more cycles per
block wherever the stock LMS runs. The constraints that decide what can ship are memory,
code placement, the stack, the MAIN↔DSP link and MAIN-side menu work. This brief plans
the features within those constraints.

Two weaknesses are known from WS5's lab:

- **The stock DNR diverges on strong input.** No LMS variant, stock included, survives
  full-scale input; stage A's −10 dB scaling buys about 10 dB of headroom and costs about
  10 dB of sensitivity (`lab/reports/d5.2-dnr-lms-evaluation.md` §4, §5) [verified,
  model]. Normalising the step by input power removes the level dependence.
- **The stock APF has shallow skirts.** WS5 found that three sections reject 19 dB more
  at 100 Hz away (`lab/reports/d5.5-apf.md`) [verified, model]. That comparison was made
  against the type-0 resonator, which D11.4 now shows stock MAIN never selects (see the
  first-pass findings below).

The maintainer selected these features on 2026-12-02 from the WS10 headroom study
(saved outside the repo; the facts this brief relies on are reproduced below).

## Inputs

- `analysis/dsp/NOTES.md`: §3, §8 (DNR and the `lms()` call), §7.2 (stack), §10.2 (the
  48-sample chain), §11 (cycle budget), §12 (parameter link), §13.3 (the +0x0DE stage).
- `analysis/ftx1/NOTES.md` §5.3 (DNF energy normalisation, floor 0.001) and §5.6, as
  corrected by #78 (0x221288 is a three-section RBJ notch).
- `analysis/ftdx10/NOTES.md` §3.1 and §4 (−10/+10 dB scaling around the LMS).
- `lab/ft991a_lab/dnr_lms.py`, `dnr_eval.py`, `apf.py`, `dnf.py`; `lab/reports/d5.2-*`,
  `d5.3-*`, `d5.5-apf*`, `d5.5-dnf*`.
- `dsp/target/dnr_v2b/` and `patches/dnr-v2b/` (WS6 stage B); `patches/menu-dsp/`
  (WS7, IDs 0x7A–0x7D).
- WS10's D10.1 method (branch `ws10-d10.1`, PR #115): `tests/c674x_emu.py`, a
  cycle-level C674x interpreter; symbolic translation validation in
  `tests/golden/test_perf_lms.py`; `analysis/perf/NOTES.md`.
- `analysis/main/dsp_link.md`, `analysis/main/menu.md` §7 (free menu slots).

### First-pass findings this brief relies on

From the WS10 headroom study (2026-12-02) unless another source is given. As for WS10,
the rows marked as gates must be verified before any patch relies on them (CLAUDE.md
rule 6).

| finding | tag | gate for |
|---|---|---|
| About 2 KB of L2 is left in stage B's no-borrow layout (952 B in region A, 792 B in B), and about 17 KB once the borrow-layout canary passes | verified static; canary unverified | D11.3, D11.6, D11.9 |
| v2a, `dsp-noop-hook` and v2b all grow `.dat` record 0x1181EAC4; a new record is unverified. So new DSP code goes into the stage-B image and its dispatcher | verified (record); new record unverified | D11.3, D11.6, D11.7, D11.8 |
| The DNR path needs ≥ 4,456 B of stack against a nominal 4,092 B; real slack is about 5–6 KB | inferred | every patch deliverable |
| Free parameter IDs: 0x73–0x79, 0x7E, 0x7F (0x7A–0x7D belong to v2b) | verified (`analysis/dsp/NOTES.md` §12.5) | D11.3, D11.6, D11.8 |
| Free menu slots: 157 and 163–169 | verified (`analysis/main/menu.md` §7) | D11.6, D11.8 |
| `lms()` is called by one `callp` at 0x1180DC90 inside `dnr_process`, with arguments in A4…A12 | verified (`analysis/perf/NOTES.md` §2) | D11.2, D11.3 |
| A hand-scheduled NLMS tap loop can stay at about 4 cycles/tap if the power and reciprocals are hoisted out of the `e → g1` chain: about 28–35k cycles per block | inferred | D11.2 |
| **Stock MAIN sends `+0x0DE` (ID 0x69) only in CW/CW-R with APF on, as type 1/2/3 = menu 111 NARROW/MEDIUM/WIDE and f = CW pitch + APF offset (50–1300 Hz, 10 Hz steps). Otherwise it sends 0. Type 0 with f ≠ 0 (the Q 30 resonator) is never sent.** | verified (D11.4, `analysis/features/apf_routing.md`) | D11.5 |
| The stock APF itself is therefore the heterodyne band-pass of types 1–3 (three oscillators, one FIR per type, +5/+4/+3 dB); its responses are not decoded | arithmetic verified (`analysis/dsp/NOTES.md` §10.2 row 7); responses unverified | D11.5 |
| The audio-rate manual notch 0x1180CA8C runs only in DSP modes 5/6 (AM/FM). MAIN zeroes its field `+0x082` (ID 0x3B) in FM, DATA-FM and C4FM, which conflicts with that reading. The SSB notch is in the INT5/IF path | DSP role inferred; MAIN gate verified (D11.4 §2 item 5); the conflict is open | D11.8 |
| Wiener NORMAL-512 frame block: about 250k cycles by GCC listing count (the README's figure was 371k). WS10 D10.9 dropped frame spreading (b, it adds 4–8 ms of latency) and goes straight to the FFT rewrite: (c) about −50k, (d) about 40k worst block | inferred (WS10 static study) | D11.7 |

## Owns

- `docs/workstreams/WS11-dsp-features.md`;
- `analysis/features/` (WS11 analysis notes);
- in `lab/`, by agreement with WS5 (which owns `lab/`): new files only, named
  `lab/ft991a_lab/nlms*.py`, `lab/ft991a_lab/both*.py`, `lab/ft991a_lab/apf3*.py`,
  `lab/ft991a_lab/notch*.py`, their tests `lab/tests/test_lab_nlms*.py` and so on, and
  reports `lab/reports/d11.*`. WS11 never edits WS5's existing models; it imports them;
- `dsp/kernels/nlms*`, `dsp/kernels/apf3*`, `dsp/kernels/notch*` (new files; WS5 owns the
  directory's build and gates);
- `dsp/target/feat_*/` and `patches/feat-*/`, for anything that does not have to live in
  WS6's stage-B sources;
- golden tests `tests/golden/test_feat_*.py`.

WS11 does not edit `dsp/target/dnr_v2b/` (WS6), the Wiener kernel files (WS5; WS10 D10.9
is changing them), menus or CAT (WS7), or `docs/bench/` (WS9). It asks for those changes
through issues.

## Depends on

- **WS5 (lab):** agreement on the `lab/` file names above. Its models and metrics are
  reused unchanged. For D11.5, decoding the stock type 1–3 FIRs is shared work with WS2.
- **WS6 (stage-B image):** every patch deliverable lands in the stage-B image and its
  dispatcher, which WS6 owns. WS11 supplies kernels, host tests and a proposed dispatcher
  change; WS6 integrates and pins the image. The borrow-layout canary bench run gates
  D11.9.
- **WS7 (menu and CAT):** new values of ID 0x7B (menu 162 DNR ALGORITHM), any new ID from
  0x73–0x79/0x7E/0x7F, and any new menu slot from 157/163–169.
- **WS8 (D8.2):** WS8 owns the audio spectrum over CAT. WS11 offers only DSP-side help
  for it, if WS8 asks (D11.10).
- **WS9 (bench):** procedures in `docs/bench/`, run by the maintainer.
- **WS10:**
  - the D10.1 method (emulator and translation validation), reused for D11.2;
  - D10.1 retargets the same `callp` at 0x1180DC90 that D11.3 needs;
  - **D10.9, the Wiener optimisation**, gates D11.7 (BOTH);
  - D10.5 (MAIN pass time) gates D11.10.
- **WS2/WS3:** corrections from D11.4 go to them as issues (`analysis/dsp/NOTES.md`
  §10.2 rows 3 and 7, and `analysis/main/dsp_link.md` rows 0x3B, 0x41 and 0x69).

## Deliverables

Classes:

- **analysis:** notes only;
- **lab:** host model and report, with no firmware change;
- **kernel:** C or assembly with host or emulator proof, and no image;
- **patch:** changes a DSP image and needs a bench run.

Every patch deliverable is default-off or a new menu value. With the feature off, the
image behaves exactly as stage B does.

| ID | Deliverable | Class | Gate |
|---|---|---|---|
| **Phase 1, minimum** | | | |
| D11.1 | **NLMS DNR host model ("stage A+").** A power-normalised leaky LMS on the stock DNR structure: pre-filter, delay ring, 128 taps, one-sample-delayed update, ±10 clip and fade, all unchanged. The step is normalised by the regressor energy, with a floor (FTX-1 DNF). The leak and step tables are retuned so the model behaves like the stock DNR at the stock's operating level (the FTDX10 −10 dB pre-scale sets the reference for the FTDX10 tables). The float32 operation order is specified so that D11.2 can be proved against it. Compared with stock and stage A on D5.2's full-scale failure. | lab | 100 % branch coverage (ADR 0004). No divergence at peak full scale on all four D5.2 stress signals at all 15 levels. Headroom ≥ stage A at every level. Quality, relative to stage A (maintainer, 2026-12-02): at every level and every input level from −50 dBFS to full scale, SNR gain ≥ stage A − 1 dB and kurtosis ratio ≤ stage A + 10 %, except for the steady-tone scenarios at levels 1–3, where the weaker tone enhancement is accepted. Report in `lab/reports/d11.1-*`. Chosen variant: `nlms-ftdx10`, refined by D11.1b into **`nlms-refined`, which is the D11.2 specification** (maintainer, 2026-12-02). **Gate outcome accepted:** 32 of the held-out cells remain failing (from 63), mostly low-level steady carriers and kurtosis-only cells on loud tones (#174, `lab/reports/d11.1b-nlms-refine.md`). The step bound is not relaxed. |
| D11.1b | **NLMS refinement** (maintainer, 2026-12-02): only the energy pass changes. It uses a smoothed regressor power with a safety cap (`pe = max(ps, p/C)`) and a per-level K table. The D11.2 tap loop is unchanged. | lab | The D11.1 gate and the parameter search ranges are committed before any run. Tuned on a separate tuning signal set; the gate is reported on the held-out D5.2 set. Must keep: full-scale stability on all four stress signals at all 15 levels, headroom ≥ +7.3 dBFS RMS, and level independence. Failures are reported before and after, per region, with the cycle cost of the new energy pass. Stage A stays on the menu regardless. |
| D11.1c | **NLMS burst recovery** (maintainer, 2026-12-05). After a loud burst, `nlms-refined` suppressed its output for 2.7–3.2 s, because the smoothed power `ps` was left 22–24 dB too high (cause confirmed; `lab/reports/d11.1c-nlms-burst-recovery.md`, #272). Variant **`nlms-refined-ceil`** adds one step to the energy pass, `ps = min(ps, 8·p)`; tau, C, K[level], the tables and the tap loop are unchanged. Recovery goes to 0–0.32 s on voice, 0–0.20 s on CW and 0–0.24 s on data. **The frozen gate failed 3 of 6 items; the maintainer adopted the variant anyway (2026-12-05).** The failures were one cell at 0.20 s against stage A's 0.00 s; a peak-gain item measured against a baseline that was still suppressing its output; and 2 new held-out FAIL cells (voice in impulsive noise, −1.3 and −1.5 dB) against 4 cells fixed, 30 FAIL in all against 32. **`nlms-refined-ceil` is now the D11.2 specification.** | lab | Done (#272). The gate outcome is recorded unchanged in the report; the adoption is a maintainer override, not a pass. |
| D11.2 | **NLMS C674x kernel**: a replacement `lms()` with the stock signature plus a per-block energy pass. Hand-scheduled SPLOOP for the tap loop. | kernel | Translation validation with WS10's emulator: the kernel's float-operation graph equals the D11.1 specification graph, with the reciprocal as an opaque node. Concrete differential emulation against the D11.1 model within a stated tolerance (the RCPSP seed is hardware-defined). **Performance (maintainer, 2026-12-02):** cycles per block measured in the emulator, per phase and in total, and reported against the estimate. It must be ≤ 40k per block, and the aim is well below the earlier 28–35k estimate. The rules: minimum iteration interval (the tap loop is .M-bound at 3 MPYSP per tap, so 1.5 cycles/tap is the floor); the normalisation and reciprocals hoisted out of the per-sample path; no redundant loads or stores. The director's resource estimate is about 12–15k. Code and state fit the no-borrow budget. No stack use beyond the stock `lms()` frame. |
| D11.2b | **Kernel update for `nlms-refined-ceil`**: the energy-pass ceiling (report §7 gives the float32 operation order) in `feat_nlms`, with the D11.2 proof extended by the `min` node; then rebuild and re-pin the D11.3 image `dnr-v2b-nlms`. | kernel → patch | Same proof method as D11.2: graph equality with the D11.1c specification and differential emulation. Tap loop unchanged. Cycles reported against D11.2's 11,764 (estimate about +10 to +58 per block). Code stays in the stock DNF's dead code. Re-pins and their consumers (round-C bench file, release products) are updated in the same PR. A CW and voice burst-recovery step is added to the round-C procedure. |
| D11.3 | **NLMS integration** into the stage-B image: ID 0x7B value 3 (NLMS), and AUTO uses NLMS on CW/data (maintainer). Kernel `nlms-refined` (#196, #205). Placed by WS6; the menu value is added by WS7 (#192). Built in #223 (`patches/dnr-v2b/dnr-v2b-nlms.toml`); name and pins in its README. | patch | WS6 golden image pinned. With NLMS off, the image is byte-identical to stage B. WS9 bench procedure written, including a strong-signal test against stage A; the maintainer runs it. Layout proposed in #126: a dispatching `lms` entry at the `callp` 0x1180DC90. |
| D11.4 | **APF mode-routing static check** (answers #77): who sends `+0x0DE`, in which modes, with which types. | analysis | Each answer tagged. Everything D11.5 relies on is verified. Corrections filed for WS2 and WS3. |
| D11.5 | **Three-section CW APF: CLOSED for selectivity** (maintainer, 2026-12-02). (a) is done (#137). The stock APF (types 1–3: a heterodyne filter with 291/189/101-tap FIRs) is 20–33 dB better on skirts than a cascade matched in width, so no three-section APF is built and the stock APF stays. A "low-latency APF" option is **parked** unless QSK users report the stock delay (about 44 ms on NARROW) as a problem. | lab | (a) met: stock decoded and modelled, comparison reported. Nothing else will be built. |
| D11.11 | **APF re-centring (conditional on the bench).** If the WS9 bench check (#143) confirms the predicted peak at pitch + 16 Hz and the −8 Hz output shift, correct the two oscillator constants of stage 0x1180692C (2984 → 3000 at 0x118069D0, 1492 → 1500 at 0x11806A24, or whatever the decode shows to be right) so the passband centres on the pitch. **Coordinate with WS10 D10.10**, which will rewrite this stage's FIR loops (identical output). WS11 does not edit that stage's code itself. | patch | Starts only after the bench log confirms the offset. Host model (`apf3_stock.py`) shows the peak on f and an unshifted output. Patch bytes are guarded by expected bytes, all from verified facts. Bench: peak position and tone repeated. |
| **Phase 1, conditional** | | | |
| D11.6 | **Wiener + LMS "BOTH" lab model. CLOSED: not worth building** (maintainer, 2026-12-02; #175). No detector setting passed the frozen robustness gate; the Wiener's −15 dB gain floor is the limit. No redesign is funded. Topologies compared (#138). Only **tonal-bin protection** with `nlms-ftdx10` at frame 512 goes on (maintainer, 2026-12-02); series and parallel are dropped. Next: robustness scenarios (a carrier appearing or disappearing mid-stream, several carriers, steady vowels, drift) and a sweep of the detector parameters. | lab | Beats both parents on a combination of SNR gain, kurtosis ratio and carrier retention. **The gate thresholds, including the robustness criteria, are committed before the run and not changed after it.** If it fails, it is reported as not worth building. Uses WS5's Wiener model unchanged. |
| D11.7 | **CLOSED** (maintainer, 2026-12-02), because D11.6 is not worth building. **BOTH integration** (tonal-bin protection only): a new ID 0x7B value in the stage-B dispatcher. It needs about 4.1 KB, so it waits for the borrow layout (canary). | patch | **Starts only if D11.6 passes its frozen gate, and after WS10 D10.9 (a) settles the target-versus-host Wiener output, and after WS10 reports the optimised cost.** Offered on SSB/voice first. **Not offered on CW until D10.9 (c) or (d) has landed and the CW worst block with BOTH is ≤ 75 % of the budget including the error bar.** Same image and bench gates as D11.3. |
| **Phase 2** | | | |
| D11.8 | **FTX-1-style manual notch** (three RBJ notch sections, K = 0.05 narrow or 1.4705 wide; FTX-1 0x221288 as corrected in #78). Scope, stated honestly: the stock audio-rate notch 0x1180CA8C runs only in some modes, and the SSB notch is in the INT5/IF path. Step 1 is a static check of where each notch runs. Step 2 is a lab model. Step 3, only where the audio-rate notch runs, is a kernel and patch. An IF-path (SSB) notch is **deferred** (maintainer, 2026-12-02). | analysis → lab → kernel → patch | Step 1: the notch routing is verified (resolves the conflict in the first-pass findings). Then the same gates as D11.5. The SSB (IF-path) version is deferred; it is not part of D11.8. |
| **Stretch** | | | |
| D11.9 | **Second DNF canceller / multi-tone DNF**, built on WS5's DNF kernel. | lab → patch | Lab: three tones cancelled faster than stock's two-bank structure (d5.5-dnf), with no fighting between the cancellers. Patch: only after the borrow-layout canary bench run passes (+1,232 B of state). |
| D11.10 | **Audio spectrum over CAT: DSP side only, if WS8 asks** (for example reusing the Wiener path's bins). | kernel | WS8 owns D8.2 and its protocol. Waits on WS10 D10.5 (MAIN pass time and link rate). No duplicate of WS8 work. |
| D11.12 | **Weight clamp in the NLMS kernel: CLOSED, not built** (maintainer, 2026-12-05; #271, `lab/reports/d11.12-nlms-clamp.md`). On `nlms-refined` the clamp never engages (natural weights ≤ 0.39, or ≤ 0.49 at full scale; bit-identical results, recovery unchanged), and in the kernel it would cost about +14 % cycles (ii 6 → 7). A weaker-leak option (LEAK OFF/ON/AUTO) is not built: on voice it is not competitive with the Wiener NR that AUTO already uses (33 of 60 cells against a required 45), and it costs CW 2.0–4.6 dB. That run found the slow burst recovery, which led to D11.1c. | lab | Done; nothing further. |
| D11.13 | **NLMS borrow layout (only when needed).** Move the NLMS image's `wnr_buffers` (1,152 B) into the stock DNF's RAM, raising region A's spare space from 24 B to 1,176 B (WS2 survey, `analysis/dsp/RECLAIM.md`). Built only when a deliverable needs more region-A code. The C6746 shared RAM (128 KB, unverified) is kept for large future buffers. | patch | Starts only after the canary bench session passes (`docs/bench/dnr-v2b.md` session 2 step 9). The image is pinned. With the flag off, nothing changes. The new reserve does not overlap the stock DNF state that WS2 found to be live. |

## Approach notes

- **Models are the specification.** For D11.1 the model fixes the float32 operation
  order. The per-sample regressor energy is summed in a stated lane order (several partial
  sums, combined in a fixed tree) rather than as a sliding sum, because a float32 sliding
  sum can cancel to near zero after an impulse leaves the window and then give a
  dangerously large step. The reciprocal is `1/(P + floor)`; on the target it is RCPSP
  with Newton steps, which the proof treats as one opaque operation.
- **Retuning, not inventing.** With the step normalised, the stock leak threshold
  `λ = (1−A)/(A·µ·β)` becomes relative to the input power. If the normalised step is set to
  `β_n = β · (128 · P_ref)`, the model equals the stock DNR at input power `P_ref` and keeps
  that behaviour at every other level. Stock tables use the stock's operating point;
  FTDX10 tables use a point 10 dB lower, which is the FTDX10's −10 dB pre-scale. D11.1
  measures the stock operating point instead of assuming it (D5.2 assumed about
  −30 dBFS, unverified).
- **Proof method (D11.2), adapted from WS10 D10.1.** D10.1 proves *our code = stock*.
  WS11 kernels are new behaviour, so the reference graph is built from the D11.1
  specification, and the graph identity proves *our code = our model*. Concrete
  differential emulation with C67x denormal handling covers what graph identity leaves
  open (the reciprocal seed).
- **Call-site conflict (D11.3 with D10.1).** Both retarget the `callp` at 0x1180DC90. The
  stage-B image needs one `lms` entry that chooses between the D10.1 kernel (stock and
  stage A) and the NLMS kernel. Agree this with WS6 and WS10 before building D11.3.
- **APF (D11.5).** Stock MAIN already drives the stage with f and NARROW/MEDIUM/WIDE in
  CW/CW-R only (D11.4), so a DSP-only wrapper keyed on types 1–3 needs no MAIN change.
  Before choosing widths, the stock NARROW/MEDIUM/WIDE responses must be decoded: WS5's
  D5.5 comparison used the type-0 resonator, which stock never selects. Whether the new
  APF replaces stock outright or sits behind a menu switch (slot plus ID, WS7) is a
  maintainer decision.
- **Cycle accounting.** Every patch PR states the worst block per mode with the feature on,
  using the same model as `analysis/dsp/NOTES.md` §11. The CW worst block is where the
  zero-in FFT, a Wiener frame and new features coincide.

## Risks and open questions

- **APF baseline.** WS5's "+19 dB" was measured against the resonator, not against the
  real stock APF. Types 1–3 heterodyne the signal and filter it with FIRs that may be
  long: `analysis/dsp/NOTES.md` lists 291/189/101/91-tap FIRs built by
  0x11805F04/0x118061A4 for this stage (inferred). A long linear-phase FIR can already
  have steeper skirts than three biquads. The case for D11.5 may then shrink to a lower
  cycle cost or a different ringing, or disappear. D11.5 (a) settles this before any
  kernel is written, and the maintainer decides whether to continue.
- **NLMS behaviour.** It changes the DNR's character on weak signals (with a floor, the
  step goes to its maximum on near-silence). The floor and the tables are design choices
  that WS11 owns; they need a listening check.
- **Memory.** About 2 KB without borrowing fits D11.3 and D11.5, but probably not D11.7 as
  well. Anything more needs the canary.
- **Stack.** The margin is unknown; measure the high-water mark (WS9) before stacking
  features.
- **Clock.** The cycle budget assumes 368.64 MHz (inferred); the bench GPIO pulse checks it.
- **D11.7** depends entirely on WS10 D10.9. If the Wiener cost does not come down, BOTH
  stays SSB-only or is dropped.
- **TX.** What the +0x0DE stage does during CW transmit is unverified (D11.4 F16).
- Nothing here has been bench-tested.

## Status

- 2026-12-02: brief created. The maintainer chose the scope: phase 1 is NLMS (2) and the
  three-section APF (4); BOTH (1) is conditional on WS10's Wiener optimisation; phase 2
  is the manual notch (6); the stretch items are the second DNF (5) and the audio spectrum
  (3). These are D11.1–D11.10 above.
- **D11.4 done, in review** ([#123](https://github.com/fregster/FT991-A/pull/123),
  `analysis/features/apf_routing.md`): stock MAIN never selects the type-0 resonator. The
  stock APF is types 1–3 (NARROW/MEDIUM/WIDE, CW/CW-R only), which changes D11.5's baseline.
  Corrections filed for WS2 (#127); #77 answered.
- **D11.1 built, in review** ([#130](https://github.com/fregster/FT991-A/pull/130)):
  `lab/ft991a_lab/nlms.py`.
  - Stable at peak full scale on every D5.2 stress signal at all 15 levels.
  - Level-independent within 1 dB from −50 dBFS to full scale.
  - Far fewer residual tones than stock.
  - It loses tone enhancement at levels 1–3 at −30 dBFS.
  - The quality gate as written above is not met. A revised gate, the variant choice
    (`nlms-ftdx10` recommended) and the low-level trade-off are maintainer decisions
    (report §5).
- Cross-workstream asks:
  - #125 (WS5: lab file names; who models the stock APF types 1–3);
  - #126 (WS6/WS10: the shared `lms()` call site);
  - #127 (WS2).
- **Maintainer decisions (2026-12-02):**
  - NLMS variant: `nlms-ftdx10`.
  - The weaker tone enhancement at levels 1–3 is accepted.
  - The D11.1 quality gate is now relative to stage A (row above).
  - D11.5 (a) runs first; building and its form come back to the maintainer.
  - The SSB notch is deferred.
  - D11.2 has a performance gate.
- **D11.1 spec, fixed for the kernel** (#130):
  - y is summed in four lanes;
  - mu·x and beta·K·r are hoisted per block;
  - the kernel scales the stock beta, so the tables are shared with stage A.
- **In progress:** D11.2 (`ws11-nlms-kernel`), D11.5 (a) (`ws11-apf-stock`) and D11.6
  (`ws11-both-model`).
- **D11.3 (2026-12-04):** the NLMS DNR in stage B is merged (#223,
  `patches/dnr-v2b/dnr-v2b-nlms.toml`).
  - The kernel is `nlms-refined` (maintainer, #196). That replaces the 2026-12-02 choice
    of `nlms-ftdx10` above.
  - ID 0x7B: 0 AUTO (Wiener on voice, NLMS on CW/data), 1 WIENER, 2 LMS, 3 NLMS. Any
    other value acts as AUTO.
  - Step 3 (naming and pins) changes no bytes. The README's NLMS section gains a "Name and
    pins" table: kernel `feat_nlms.pin`, placement, stock `expected_sha256`, K table,
    C image and DSP images, each with the test that checks it. A new test checks that
    `dnr-v2a-params` gives the FTDX10 tables the kernel was specified on, at all 17 levels.
  - The set stays `not-for-release` until bench round C (#193). The WS7 menu value is
    #192.
