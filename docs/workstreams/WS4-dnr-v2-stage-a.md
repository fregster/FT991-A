# WS4: DNR v2 stage A (FTDX10 parameters)

## Goal

Ship the first improvement users can hear: the FT-991A's existing LMS noise reduction
running with the **complete FTDX10 parameter set**. This is what the third-party
"backport" attempted but got incomplete.

## Why

It is low risk (proven in a shipping Yaesu radio on the same DSP code base), costs no
extra CPU, and fixes the third-party patch's three missing entries and missing input
scaling. Without that scaling the larger step sizes risk instability.

## Inputs

- `analysis/ftdx10/NOTES.md` (DNR section): the FTDX10 tables for levels 1–8, the fixed
  −10 dB input and +10 dB output scaling, the 15000-sample fast-start (vs 24000), and the
  fade-in at 5e-5 per sample (vs 1e-4).
- `analysis/dsp/NOTES.md` (DNR algorithm, table addresses 0x1181E8A8 and 0x1181E8F0,
  constants in code).
- The third-party patch: `YaesuFT991ACUSTOM/FT991A_DSP_V0112_DNR_NEWGEN_BACKPORT/`
  (reference only).

## Owns

`patches/dnr-v2a/`, `docs/bench/dnr-v2a.md`, and the DNR sections of
`analysis/dsp/NOTES.md` (coordinate with WS2).

## Depends on

- D4.1: nothing (can start now).
- D4.2: WS1 D1.1 and D1.2, and WS2 D2.5 (DNR hook spec), because the scaling is a code
  change.
- The D4.2 gate also needs WS5 D5.2 (stability evidence).

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D4.1 | **Specification.** For every FTDX10 difference: the FT-991A address, the stock value, the FTDX10 value, whether it is data or an instruction immediate, and how to apply it. Includes the −10/+10 dB scaling design (reuse existing gain constants if WS2 finds them; otherwise a minimal hook). | Every row traced to verified evidence in both images. |
| D4.2 | **Patch set `patches/dnr-v2a`** (tables, constants, scaling), built with `ft991a build`. | Builds reproducibly. Diffs against stock only at declared addresses. **Relative to stock** (maintainer decision 2026-12-02, replacing "no divergence at full-scale input"): at least stock's headroom at every level 1–15 on every test signal, in the WS5 model and on the bench. Golden test. |
| D4.3 | **Bench procedure** `docs/bench/dnr-v2a.md` (WS9 format): stock vs third-party vs v2a, with DNR off and levels 1–15, plus rollback. | The human runs it and the results log is committed. |

## Approach notes

- Do not release a table-only variant: the FTDX10 tables assume the input scaling.
- Levels 9–15 have the same values in both radios. Confirm this and say so explicitly.
- Maintainer decision (2026-12-02): once stage B (Wiener NR) exists, the radio uses Wiener
  for voice modes and LMS for CW and data by default, with a user override. No stage A
  action; it shapes how stage B is wired in.

## Risks and open questions

- If the scaling needs new code rather than a constant change, coordinate the hook
  pattern with WS6 so it is reused rather than invented twice.

## Status

- **D4.1 done:** merged in #26. `analysis/dsp/dnr_v2a.md` is checked by
  `analysis/dsp/scripts/dnr_v2a_check.py` against both images (ALL OK). It lists 17
  differences: 12 table words, 3 instruction immediates, and the −10/+10 dB scaling. The
  scaling is a wrapper at 0x1181EB40 reached from the call site 0x11809294. Levels 9–15
  are confirmed identical in both radios.
- **D4.2 complete, not for release** (branch `ws4-dnr-v2a-wrapper`):
  - `patches/dnr-v2a/dnr-v2a.toml` holds spec rows 1–17: the 15 parameter entries, the
    call-site retarget at 0x11809294 and the wrapper. Record 0x1181EAC4 grows into the gap
    at 0x1181EB24, and the wrapper is a locked `asm` value at 0x1181EB40 (GNU binutils
    2.43.1). It builds reproducibly to `f7bbffbf…4e47072` (124,192 bytes), pinned in
    `tests/golden/test_dnr_v2a.py`. The former `wrapper.s` is now the `asm` value in the TOML.
  - Model half of the gate: **passes** (WS5 PR #34, 9.8–12.0 dB more headroom than stock).
  - The `not-for-release` names stay until (1) bench step 5.1 promotes the wrapper range
    from inferred to verified free (static scan: nothing reaches it, spec §4.5) and (2) the
    bench half of the relative gate passes.
  - Possible separate fix: the 127-float history copy (WS5: not a stability issue).
- **D4.3 procedure done:** merged in #29.
  - `docs/bench/dnr-v2a.md` compares stock, third-party and v2a (plus a diagnostic
    params-only image) with DNR off and at levels 1–15. It covers full-scale stability,
    timing, stop conditions, generator protection and rollback with FW-DSP.exe.
  - It adds an interim `docs/bench/TEMPLATE.md` for WS9 to replace.
  - The gate is a human run and a committed log. V's hash is now in the procedure.
- Next: the maintainer runs `docs/bench/dnr-v2a.md` (S, T, P, V) and commits the log; then
  drop `not-for-release` from `dnr-v2a.toml` in a release PR.
