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

- Not started. Next: D6.1.
