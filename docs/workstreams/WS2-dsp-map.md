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
| D2.6 | **CW decoder DSP facts** (plan `docs/plans/swr-and-cw-decode.md`) F0.8: the meaning of 0x11832050 (zero-in result) and of the ID 0x42 high byte; space left in the dead stock DNF code after NLMS. Allocate DSP IDs `C`/`Q`/`A` for the decoder. | Notes merged, tagged verified; IDs registered. |

## Approach notes

- Start D2.4 from FTDX10 function matches: identical functions transfer their
  identification directly.
- Record every identified symbol as you go. WS4 needs DNR symbols first.

## Risks and open questions

- The two high-entropy blobs (0x1181A8F0 and 0x11833528, shared with the FTDX10) are
  unexplained. Find out whether they are data the audio chain uses.
- Run-time memory use may be dynamic. Be conservative about "free".

## Status

- **D2.5 (DNR part): spec delivered** (PR #9, branch `ws2-dnr-hook`):
  `analysis/dsp/NOTES.md` §8. DNR symbols table, call-site ABI, stage A patch sites
  (tables, 24000→15000 at two sites, fade MVKH) and the −10/+10 dB wrapper hook at the
  single `callp` 0x11809294. Machine-checked by `analysis/dsp/scripts/dnr_hook_check.py`.
  Symbols move to `re/symbols/dsp.toml` with drift tests once WS1 D1.4 exists.
- **D2.2: first pass delivered** (PR #9): NOTES §7. 21.3 KB free with no references
  (0x1181EB24–0x11821FFF, 0x11835FC0–0x11837FFF), plus 32 KB at the top of L2 if the boot
  loader leaves L2 cache off. 0x11800000–0x11801FFF is not free (reset vector target).
- **D2.1 delivered** (PR from branch `ws2-dsp-map`, stacked on `ws2-dnr-hook`): NOTES §9.
  ÷8 decimation, PLL (CPU 368.64 MHz), McASP/EDMA/interrupt setup verified. 96 kHz
  converter and 12 kHz processing rate are inferred (strong): the external codec is the
  clock master, so no DSP register holds the rate. Closing it needs a bench check
  (sidetone/CTCSS frequency, WS9) or decoding the SPI1 codec setup.
- **Issue #8 answered** (PR from branch `ws2-param-link`): NOTES §12, DSP side of the
  MAIN link. Start-up `memset`s the parameter array and the gate table, then enables 53
  ids. **Ids 0x7A–0x7D are dropped by the stock DSP** (gate 0, still acknowledged with
  0x06, never read) [verified, `scripts/param_link_check.py`]. Query replies (0xF0 → 0x0C
  0x01; others → field(id & 0x7F)), defaults and free ids are recorded. A patched DSP must
  set its own gates after 0x1180EF84.
- **D2.4 delivered** (same PR): NOTES §10. Roles of all nine chain stages (CW zero-in,
  CTCSS, manual notch, DNF, DNR, contour, band-pass, AF high/low-cut), the phasing SSB
  demodulator, the TX path, IF filter designers and every table set. No scope FFT runs on
  the DSP. Noise blanker, AGC and squelch are not located yet.
- **Issues #31, #72, #76, #78 answered** (PR from branch `ws2-ws5-facts`): NOTES §13,
  WS5's model findings, each tagged by how far WS2 re-checked it. **AGC located**:
  0x11807A48 in the INT5 path, with 0x118077A0 as the meter. Contour is Regalia–Mitra, not
  RBJ. 0x11813D40 is `tanf`. The APF candidate is +0x0DE type 0 (a Q 30 resonator). The
  DNR history copy is 127 floats (FTDX10: 128), and the DNR pre-filter is a 12th-order
  elliptic low-pass shared with the DNF. Still open: WS5's FTX-1 corrections (#78 items
  3–4), not re-checked.
- **D2.5:** chain call sites for every stage added (NOTES §8.5); DNR run context is the
  main loop with interrupts enabled.
- **D2.3 delivered** (same PR): NOTES §11. A static count gives ≈575k of 1,474,560
  cycles per block in SSB (39 %, ≈180–225 MIPS spare with a +0–30 % error bar). The worst
  mode (2/7) peaks at ≈60 %. DNR `lms()` (174k, not pipelined) and DNF (135k) dominate.
  A bench check of the GPIO timing pin is needed to verify.
- **Issue #60 answered** (PR from branch `ws2-dnf-ram`): NOTES §7.4. The stock DNF RAM
  0x11822000–0x11825C77 (15,480 B) is touched only by the DNF family
  0x11806B00–0x1180779F; it is **safe to borrow once all three calls are redirected**
  (0x1180928C, and the init calls 0x11804118 from INT5 and 0x11814FE8 at start-up)
  [verified (static), `scripts/dnf_ram_scan.py`]. The INT5 init call repeats at 3 kHz
  while bits 12–15 of id 0x70 are set. The two free regions are now verified (static).
  Residual: a canary bench step is described for WS6/WS9.
- Next: issue #8 (gate table), then #31/#72/#76/#78; locate the NB and AGC (trace the INT5 body 0x11803B98); D2.5 for DNF/AGC; move
  symbols to `re/symbols/dsp.toml` when WS1 D1.4 lands.
- Open for WS6/WS9: whether the DSP boot loader accepts a longer or new `.dat` record is
  unverified; it belongs in the no-op hook bench test.
- **Issue #78, items 3–4 (FTX-1) answered** (PR from branch `ws2-ftx1-notch`):
  `analysis/ftx1/NOTES.md` §5.6. FTX-1 0x221288 is a three-section RBJ **notch**, not the
  APF band-pass. The coefficient values are verified from the listing; the manual-notch
  role is inferred. The FTX-1 APF is not located, and the porting table is corrected. This
  supersedes the "not re-checked" note in PR #104.
