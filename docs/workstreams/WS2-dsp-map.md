# WS2: FT-991A DSP map

## Goal

Turn the FT-991A DSP (TI C674x, V01.12) from "the DNR is understood" into a **verified
map**: sample rate, cycle budget, free memory, every audio-chain function, and the exact
hook points that WS4, WS6 and WS8 will patch.

## Why

Every DSP change depends on these facts, and patches may rely only on verified ones.

## Inputs

- `analysis/dsp/NOTES.md`, `analysis/dsp/out/` (local L2 images, `text_stock.dis`) and
  the official `AH067_V0112.dat`.
- **Rosetta stone:** the FTDX10 IFDSP shares this code base. Use
  `analysis/ftdx10/NOTES.md` and its scripts (`c6x_funcmatch.py`, `cinit_diff.py`,
  `param_xref.py`). The parameter block maps as FTDX10 address = FT-991A address −
  0xBAB8 (verified for the matched fields).
- Algorithm descriptions from the FTX-1 (`analysis/ftx1/NOTES.md`) help recognise AGC,
  DNF, contour and APF.

## Owns

`analysis/dsp/`, `re/symbols/dsp.toml` (once D1.4 exists; until then a table in NOTES).

## Depends on

Nothing for D2.1–D2.4. D2.5 needs WS1 D1.4.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D2.1 | **Sample rate(s).** Confirm the audio rate (12 kHz is inferred) from the PLL, McASP, EDMA and timer setup and the block sizes. Find any higher-rate stages (IF, scope). | Verified from register writes, cross-checked against the 1/12000 constants. |
| D2.2 | **Memory map and free space.** Stack, heap, `.bss` and runtime buffers. Prove which L2 ranges (and any L3/shared RAM) are genuinely free at run time, beyond merely not being loaded. | Every free region is backed by evidence: zero-init tables, linker leftovers, pointer scan. Size totals stated. |
| D2.3 | **Cycle budget.** Estimate cycles per 48-sample block for the audio chain (static analysis of the hot loops) against the C674x clock to give spare MIPS. | The method and assumptions are written down, with an error bar. |
| D2.4 | **Audio-chain function map.** Using FTDX10 function matching, locate and describe: AGC, noise blanker, auto-notch, manual notch, contour, APF, the IF filter selection, the scope FFT feed, and the purpose of each FIR/IIR table set. | Each function: address, role, inputs and outputs, parameter-block fields; tagged. |
| D2.5 | **Hook specifications for WS4/WS6/WS8.** For DNR (and later AGC/DNF): the exact call site, the C6000 EABI register and stack conventions there, buffers, how the parameter block reaches it (`0x11832096` DNR level, and others), and a safe branch-out/return pattern. | Written spec plus symbols with drift tests (D1.4). The hook disassembly is reproduced in NOTES (a few lines). |

## Approach notes

- Start D2.4 from FTDX10 function matches: identical functions transfer their
  identification directly.
- Record every identified symbol as you go. WS4 needs DNR symbols first.

## Risks and open questions

- The two high-entropy blobs (0x1181A8F0 and 0x11833528, shared with the FTDX10) are
  unexplained. Find out whether they are data the audio chain uses.
- Run-time memory use may be dynamic. Be conservative about "free".

## Status

- **D2.5 (DNR part): spec delivered** (this PR, branch `ws2-dnr-hook`):
  `analysis/dsp/NOTES.md` §8. DNR symbols table, call-site ABI, stage A patch sites
  (tables, 24000→15000 at two sites, fade MVKH) and the −10/+10 dB wrapper hook at the
  single `callp` 0x11809294. Machine-checked by `analysis/dsp/scripts/dnr_hook_check.py`.
  Symbols move to `re/symbols/dsp.toml` with drift tests once WS1 D1.4 exists.
- **D2.2: first pass delivered** (same PR): NOTES §7. 21.3 KB free with no references
  (0x1181EB24–0x11821FFF, 0x11835FC0–0x11837FFF), plus 32 KB at the top of L2 if the boot
  loader leaves L2 cache off. 0x11800000–0x11801FFF is not free (reset vector target).
- In progress: D2.1 (sample rate, clocks, interrupts) and D2.4 (function map).
- Next: D2.3 cycle budget (needs the core clock from D2.1).
- Open for WS6/WS9: whether the DSP boot loader accepts a longer or new `.dat` record is
  unverified; it belongs in the no-op hook bench test.
