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
| D6.5 | **CW decoder DSP patch** (plan `docs/plans/swr-and-cw-decode.md`) C3: wrapper at the CW zero-in call 0x11809258, enable/bandwidth DSP ID, text ring, query/acknowledge; placement decided against v2b/NLMS. | Decoder off bit-identical; golden image pinned; translation validation; WS10 measures cycles. |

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
- **D6.2 built, merged** ([#92](https://github.com/fregster/FT991-A/pull/92)). It adds:
  - `dsp/target/placement/`, which links WS5's Wiener NR and DNF kernels, our runtime
    `dsp/target/rt/` (`expf`, `mem*`, host-tested) and libgcc into L2.
  - The memory map in `dsp/target/README.md` (at merge: one 10,204-B Wiener state that
    fitted only by borrowing the stock DNF's RAM; superseded by stage B's two layouts).
  - `[[reserve]]` in patch sets, so `ft991a build` refuses run-time state that overlaps
    anything.
- **Stage B built, in review; not for release** ([#93](https://github.com/fregster/FT991-A/pull/93), into `integration`, stacked on WS5's #105):
  - `dsp/target/dnr_v2b/dnr_v2b.c`: Wiener NR for voice; stage-A LMS for CW and data; a
    user override; WS5's DNF in place of the stock DNF, behind the stock ±0.9 clip in
    every mode.
  - Five stock calls retargeted, decoded in place: the DNR and DNF call sites; all three
    calls into the stock DNF (WS2 #60, NOTES §7.4), with the **INT5 one reduced to a
    flag** that the DNF acts on at its next block (never a reset in interrupt context;
    `build.sh` checks the entry is a stack-free leaf); and the parameter initialiser at
    0x11814FC0, wrapped so the **gates of IDs 0x7A–0x7D open right after start-up**
    (WS2 #8, NOTES §12 in #103).
  - **Two layouts, both built and pinned** with WS5's split state (#95, PR #105):
    `dnr-v2b-noborrow` (WS2's two cleared regions only; 888 B spare in A, 792 B in B;
    **recommended for the bench**) and `dnr-v2b` (Wiener core in the stock DNF's RAM;
    safe to borrow per #60). Plus `dnr-v2b-canary` (bench only): the no-borrow image with
    WS2's canary over the stock DNF's RAM, run in phase 2 session 2.
  - MAIN→DSP IDs 0x7A–0x7D are agreed with WS7 in #84 (menus 160, 161 and 162; 162
    approved by the maintainer).
  - Cycle estimate: worst block 46 % of the budget on SSB (67 % if Wiener is forced on
    CW), measured before #95 and not re-measured (inferred: a few thousand cycles more).
  - Bench procedure `docs/bench/dnr-v2b.md` (version 3).
- **Open, in order** (2026-12-02):
  1. Merge WS5's #105, then #93 (both into `integration`). WS2's #103 (NOTES §12) is cited
     by the stage-B docs.
  2. Bench order: `dsp-noop-hook`; then `dnr-v2b` phase 1 (MAIN stock, image B =
     no-borrow); then phase 2 session 1 (WS7's MAIN alone, stock DSP) and session 2 (B
     under it, then the canary image). Nothing goes on a radio until `dsp-noop-hook`
     passes.
  3. The Wiener path on the bench waits for WS7's MAIN PR (#84).
- WS6 is on standby.
