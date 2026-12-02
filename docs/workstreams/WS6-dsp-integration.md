# WS6: DSP integration (our C on the C674x)

## Goal

Run WS5's host-verified C kernels inside the FT-991A DSP: cross-compile them, place them
in verified free memory, hook them into the audio chain, and prove the result is
faithful and within budget. The first deliverable is DNR v2 stage B.

## Why

This is the bridge from "a good algorithm on a PC" to "a better radio". It also creates
the reusable hook framework that later DSP features (DNF, AGC, the audio-spectrum feed)
will use.

## Inputs

- WS2: memory map and free regions (D2.2), cycle budget (D2.3), hook specs (D2.5).
- WS5: kernels and models (D5.4, D5.5).
- WS1: patch format, typed instruction bytes, and `DspFirmware.add_section()` (D1.1–D1.3).

## Owns

`dsp/target/` (linker command files, startup and hook glue, build scripts),
`patches/dnr-v2b/` and later `patches/dsp-*`.

## Depends on

- D6.1: nothing (can start now).
- Everything else: WS1, WS2 and WS5 as listed.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D6.1 | **Toolchain spike.** TI C6000 Code Generation Tools (free download, never committed; record the version and licence terms in an ADR) compile a trivial kernel for C674x little-endian with EABI. Extract the raw section bytes and disassemble them with GNU tic6x objdump. Fallbacks if CGT is unsuitable: LLVM, or hand assembly. | ADR written. A reproducible script in `dsp/target/` produces identical bytes twice. |
| D6.2 | **Placement and linking** into the WS2 free region as a new container section, with a symbol map. | The image validates. The new section does not overlap any WS2-proven region. Golden build. |
| D6.3 | **Hook framework**: a branch-out and return at a WS2-specified call site that preserves the C6000 EABI and the interrupt state. | Hook disassembly matches the spec. A no-op kernel build is byte-checked and bench-tested to sound identical to stock. |
| D6.4 | **DNR v2 stage B**: the WS5 NR kernel wired to the DNR level from the parameter block. | Cycle estimate within the WS2 budget with margin. WS9 bench procedure passed. |

## Approach notes

- Ship the no-op hook (D6.3) to the bench before any real kernel. It isolates integration
  risk.
- Never depend on TI CGT in CI unless its licence allows automated download. Otherwise
  CI verifies committed source and checks the recorded output hashes.

## Risks and open questions

- Cache and EDMA coherence for any new buffers.
- Real-time margin under the worst case (all features on). WS2's budget has to include
  this.

## Status

- **D6.1 done, merged** ([#54](https://github.com/fregster/FT991-A/pull/54)): GCC 16.2.0 `tic6x-elf` chosen over TI CGT
  (ADR 0007, status proposed; TI CGT evaluated on paper only, its licence facts are in
  the ADR for the maintainer). `tools/toolchain/build-gcc-tic6x.sh` builds the compiler
  from pinned sources. `dsp/target/build.sh spike` compiles a C version of the v2a wrapper
  logic at 0x1181EC00. It checks that the bytes are reproducible, that the raw-byte
  disassembly matches the ELF, and that the hash matches the pin. The EABI matches the DNR
  call site.
- Gate wording: the brief named TI CGT as the D6.1 compiler, with LLVM or hand assembly
  as fallbacks. ADR 0007 records why GCC (not listed then) replaces it: no vendor binary
  is run (CLAUDE.md rule 2), and it is reproducible from source.
- **D6.3 built, merged; the bench run is pending** ([#57](https://github.com/fregster/FT991-A/pull/57)). It adds:
  - `patches/dsp-noop-hook/`, a not-for-release set. The DNR call site calls GCC-compiled
    `noop_hook` at 0x1181EC00 (stock DNR, then an empty kernel). The image is pinned
    (`58956bb8…`, 124,288 bytes) in `tests/golden/test_dsp_noop_hook.py`. That test also
    checks, in CI, that the hook bytes match the compiler-output pin.
  - Bench procedure `docs/bench/dsp-noop-hook.md`. D6.3's gate closes when the maintainer
    runs it and commits the log.
- **D6.2 built, in review** ([#92](https://github.com/fregster/FT991-A/pull/92), into `integration`). It adds:
  - `dsp/target/placement/`, which links WS5's Wiener NR and DNF kernels, our runtime
    `dsp/target/rt/` (`expf`, `mem*`, host-tested) and libgcc into L2.
  - The memory map in `dsp/target/README.md`: 10,300 B loaded at 0x1181EC00 and 11,436 B of
    state.
  - `[[reserve]]` in patch sets, so `ft991a build` refuses run-time state that overlaps
    anything.
  - **It does not all fit** in WS2's cleared regions. `wnr_state` (10,204 B, one object)
    fits in neither of them. The layout uses 7,196 B of the stock DNF's RAM, so it needs
    WS2 #60 and the two stock DNF-init calls retargeted. Options 2–4 are in the README.
- **Stage B built, in review; not for release** ([#93](https://github.com/fregster/FT991-A/pull/93), stacked on #92):
  - `patches/dnr-v2b/` with `dsp/target/dnr_v2b/`: Wiener NR for voice; stage-A LMS for
    CW and data; a user override.
  - WS5's DNF replaces the stock DNF, behind the stock ±0.9 clip in every mode.
  - The two stock DNF-init calls are retargeted to our reset, which frees the stock
    DNF's RAM.
  - MAIN→DSP IDs 0x7A–0x7D are agreed with WS7 in #84 (menus 160, 161 and 162; 162
    approved by the maintainer).
  - Cycle estimate: worst block 46 % of the budget on SSB (67 % if Wiener is forced on
    CW).
  - Bench procedure `docs/bench/dnr-v2b.md`: phase 1 (MAIN stock), then phase 2 in two
    sessions (WS7's MAIN alone with stock DSP, then B under it; maintainer decision).
    Nothing goes on a radio until `dsp-noop-hook` passes and WS2 #60 is answered.
  - Memory: the borrowed stock-DNF layout stays primary (gated on #60). WS5 is asked in
    #95 to split `wnr_state` so that a layout without stock RAM exists.
- Blocked: the stock DNF RAM waits on WS2 #60. The Wiener path on the bench waits for
  WS7's MAIN PR (#84) and WS2 #8 (gate table, unread IDs). Every bench step waits for
  `dsp-noop-hook` to pass.
- **Open, in order** (2026-12-02):
  1. Merges: #92, then #93 (both into `integration`).
  2. WS2 answers #60 (stock DNF RAM free once both init calls are retargeted) and #8
     (gate table, unread IDs).
  3. WS5 #95 (branch `ws5-wnr-split`): split `wnr_state`. WS6 then adds a second link
     script with no stock RAM next to the #60-gated one, both built and pinned.
  4. Bench order: `dsp-noop-hook`; then `dnr-v2b` phase 1 (MAIN stock); then phase 2
     session 1 (WS7's MAIN alone, stock DSP) and session 2 (B under it). Nothing goes on
     a radio until `dsp-noop-hook` passes and #60 is answered.
- WS6 is on standby until the #95 PR is up.
