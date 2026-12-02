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
| D4.2 | **Patch set `patches/dnr-v2a`** (tables, constants, scaling), built with `ft991a build`. | Builds reproducibly. Diffs against stock only at declared addresses. The WS5 model shows no divergence at full-scale input for every level. Golden test. |
| D4.3 | **Bench procedure** `docs/bench/dnr-v2a.md` (WS9 format): stock vs third-party vs v2a, with DNR off and levels 1–15, plus rollback. | The human runs it and the results log is committed. |

## Approach notes

- Do not release a table-only variant: the FTDX10 tables assume the input scaling.
- Levels 9–15 have the same values in both radios. Confirm this and say so explicitly.

## Risks and open questions

- If the scaling needs new code rather than a constant change, coordinate the hook
  pattern with WS6 so it is reused rather than invented twice.

## Status

- **D4.1 done:** merged in #26. `analysis/dsp/dnr_v2a.md` is checked by
  `analysis/dsp/scripts/dnr_v2a_check.py` against both images (ALL OK). It lists 17
  differences: 12 table words, 3 instruction immediates, and the −10/+10 dB scaling. The
  scaling is a wrapper at 0x1181EB40 reached from the call site 0x11809294. Levels 9–15
  are confirmed identical in both radios.
- **D4.2 partial, not for release:** merged in #28.
  - `patches/dnr-v2a/dnr-v2a-params.toml` holds spec rows 1–15 as 15 guarded entries. It
    builds reproducibly and differs from stock only at the declared words.
  - `wrapper.s` is the −10/+10 dB scaling, our own code.
  - **Blocked:** the wrapper cannot be built until `ft991a build` supports new DSP
    sections ([#24](https://github.com/fregster/FT991-A/issues/24), WS4→WS1).
  - **Pending:** the WS5 full-scale divergence model, and a golden test (asked for in #24).
- **D4.3 procedure done:** merged in #29.
  - `docs/bench/dnr-v2a.md` compares stock, third-party and v2a (plus a diagnostic
    params-only image) with DNR off and at levels 1–15. It covers full-scale stability,
    timing, stop conditions, generator protection and rollback with FW-DSP.exe.
  - It adds an interim `docs/bench/TEMPLATE.md` for WS9 to replace.
  - The gate (a human run and a committed log) waits for the complete v2a image (#24).
    Stock, third-party and params-only can be run earlier.
- Next: once #24 lands, add the wrapper and call-site retarget to the patch set, drop the
  not-for-release name and pin a golden test.
