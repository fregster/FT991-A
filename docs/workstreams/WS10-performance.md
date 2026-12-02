# WS10: Performance (bit-identical speedups, idle and responsiveness)

## Goal

Cut DSP load and idle power, and make the radio respond faster to control changes,
**without changing what the radio computes**. Every deliverable is in one of three
classes, and its class is fixed here:

- **identical:** for the same input samples and parameter values, the output bits are the
  same as stock;
- **timing-only:** the stock arithmetic runs unchanged, but a setting takes effect sooner
  or a pixel is drawn at a different moment;
- **near-identical:** the output differs from stock in a bounded, documented way. Only D10.4
  is in this class, and the maintainer chose it knowingly (2026-12-02).

## Why

The first-pass analysis (maintainer's project files, 2026-12-02; summary below) found
that the stock DNR `lms()` runs about 28 cycles per tap, on every block, even with DNR
off. An identical rewrite frees about 10 percentage points of DSP load. Cycle savings
only reduce power if the processor then idles, and the DSP's parameter link appears to
accept one byte per 4 ms block. The selected items address those three findings, plus
measurement and TFT work.

## Inputs

- `analysis/dsp/NOTES.md` §8 (call-site retarget pattern), §9–§11 (clock, interrupts,
  cycle budget: 1,474,560 cycles per 48-sample block), §12 (parameter link).
- `lab/ft991a_lab/dnr_lms.py`: float32 model of `lms()` with the firmware's operation order.
- `analysis/main/code_placement.md` §5 (super-loop and test hook), `analysis/main/dsp_link.md`.
- `analysis/tft/NOTES.md` §3.3 and `analysis/tft/display_options.md` §1, §5 (painters,
  waterfall scroll, DMA copy helper).
- `dsp/target/` and `tools/toolchain/` (WS6/WS1 build path for DSP code).

### First-pass findings this brief relies on

All of these come from recorded notes or reasoning, not from new disassembly. D10.0
must confirm the ones marked as gates before any patch relies on them (CLAUDE.md rule 6).

| finding | tag | gate for |
|---|---|---|
| `lms()` 0x1180D900 costs about 28 cycles/tap, ~177.5k cycles per block, and runs with DNR off | verified (D2.3 count) | D10.1 |
| op order per tap `w = A·(w + g1·(mu·x)); y += w·x`, one sequential accumulator | verified via the D5.2 model; re-read in D10.0 | D10.1 |
| with that order, ADDSP latency bounds a rewrite at ~4 cycles/tap (~28k per block, ~150k saved) | inferred | D10.1 |
| the DSP main loop busy-waits for the block flag (no `idle`) | unverified | D10.2 |
| the command handler 0x1180EB20 takes ≤ 1 byte per call | verified (§12.2) | D10.3 |
| the main loop makes one pass per 4 ms block, so a 3-byte write takes 8–12 ms to acknowledge | inferred | D10.3 |
| on DNR OFF→ON the stock code runs one LMS block with the weights evolved while off, then resets; the fade weights that block's output by ≤ 0.0047 | verified (model) | D10.4 |
| the waterfall scroll is 28 memmoves of 598 B inside IRQ1 at each sweep start | verified | D10.6 |

## Owns

`docs/workstreams/WS10-performance.md`, `analysis/perf/`, `dsp/target/perf_*/`,
`patches/perf-*/`, and the bit-identity checker under `src/ft991a/equiv/` with its tests
(agree the module path with WS1 in the PR).

## Depends on

- **Firmware access in the analysis environment** (official files fetched and checked
  against `known_files.py`, or a session on the maintainer's machine). D10.0 cannot start
  without it.
- WS1 patch format and assembler support (done); WS6 DSP build path and the no-op hook
  bench result (for D10.1–D10.4 bench steps).
- WS8 for D10.5–D10.7: its scope hooks already redirect the renderer 0x0C0159E0 and call
  the painters. Agree the hook layout with WS8 before patching the same code.
- WS9 for bench procedures and logs.

## Deliverables

| ID | Deliverable | Class | Gate |
|---|---|---|---|
| D10.0 | **Second pass on the binaries.** Re-read `lms()` in full (op order, protected-load packets, clip sequence); 0x11804A84 (does it spin, one pass per block?); search `.text` for `idle`; UART0 driver 0x1180F3F4 and INT6 (is receive buffered?); TFT memmove 0x0C01DEFC, the painters' inner loops and how often full-frame copies run. Findings go into `analysis/perf/NOTES.md`, tagged. | — | Every "gate for" row above is verified or explicitly refuted. Items refuted remove or change the deliverable that depends on them (update this brief). |
| D10.1 | **`lms()` rewrite**, same float operation order, SPLOOP, ~4 cycles/tap; reached by retargeting the `callp` inside `dnr_process` (0x1180DC90). | identical | Bit-identity shown by (a) translation validation and (b) differential emulation (Approach notes). Cycle count of the new loop recorded. Bench: shadow run with zero mismatches over all modes, TX/RX and band changes; GPIO-pin timing shows the saving. |
| D10.2 | **`IDLE` in the DSP block wait**, race-free with respect to INT5 and INT6. | identical (output) | Audio identical in the shadow run. Bench: block timing unchanged, no lost UART bytes, supply current before/after logged (same mode, band, DNR on and off). |
| D10.3 | **Drain the DSP command UART each pass:** call the stock handler 0x1180EB20 again while the driver has bytes, up to a bound (e.g. 8 per pass). | timing-only | Host test of the wrapper logic. Bench: parameter acknowledge time measured before/after on the MAIN↔DSP line; unsolicited messages and MAIN's 15-tick timeout unaffected; no change in audio for a fixed setting. |
| D10.4 | **Skip `lms()` while DNR is off.** Keep the pre-filter, delay line and history copy running so the first ON block sees the same input history. | **near-identical** | The difference from stock is confined to the first block after OFF→ON and bounded by the fade (≤ 0.0047 × LMS output, about −47 dB, for 4 ms); shown on the host model across the stage-A and stock tables. Ship as a separate patch set so it can be left out. Saving is ~174k cycles/block on stock code, ~27k after D10.1. |
| D10.5 | **MAIN super-loop pass time (M1):** bench procedure using the WS3 test hook (`code_placement.md` §5) to toggle a spare pin each pass, plus a passive logic-analyser capture of MAIN→TFT and MAIN→DSP traffic during a knob turn. Nothing is sent to the radio over CAT. | measurement | Procedure in `docs/bench/`, run by the maintainer, log committed. Results decide whether any further MAIN or TFT work is worth doing. |
| D10.6 | **TFT waterfall scroll as a ring buffer (T2):** replace the 28 × 598 B memmove in IRQ1 with a row index and a two-part blit. | identical (pixels) | Host test: rendered frames equal stock for the same sample stream (model of the stock painter, translation-validated against its disassembly). Bench: visual check per WS8's waterfall procedure; IRQ1 duration measured if a pin is available. |
| D10.7 | **TFT dirty-row DMA copies (T4):** copy only changed rows to the hidden buffer instead of the full 153,600 B frame, using the existing row mode of helper 0x0C00262E. | identical (pixels) | Only if D10.0 shows full-frame copies are frequent; otherwise close as not needed. Host test: same final buffer contents for recorded draw sequences. Bench: no tearing or stale rows across screens, menus and scope layouts. |
| D10.8 | **Faster TFT painter loops (T6):** replace the per-pixel colour-key loops in the three column painters (0x0C015A12, 0x0C015C54, 0x0C015E98) with word-wide or precomputed-mask copies. | identical (pixels) | Translation validation or exhaustive host comparison over all 256 sample values × colour tables × x positions (the input space is small enough to enumerate). Bench per WS8. |

## Approach notes

- **Bit-identity proof, strongest first.**
  1. *Translation validation:* lift the inner loop of the stock routine and of ours from
     disassembly into float-operation expression graphs (operation, operands, order) and
     check the graphs are identical. Same instructions plus same graph means identical
     output for all inputs, including denormals, ±inf and NaN. A small symbolic executor
     over the C674x (and, for D10.6/D10.8, SH-2A) subset the routines use; it reads stock
     files locally and commits nothing derived from them.
  2. *Differential emulation:* run both routines on an emulator for the same subset on
     random and adversarial blocks (values at the ±10 clip, denormals, ±inf, NaN, long
     adaptation runs) and compare outputs and state bit for bit. The numpy models alone are
     not enough: numpy does not flush denormals as the C67x does.
  3. *On-target shadow run:* a test build runs stock and new code on copies of each block,
     compares bitwise, and pulses GPIO 0x01E26018 bit 17 or mutes on a mismatch.
- **D10.1 rules:** no reassociation and no partial sums; the same MPYSP/ADDSP/SUBSP and
  clip instructions as stock. The ~1.5 cycles/tap figure in `analysis/dsp/NOTES.md` §11.4
  needs several accumulators and is **not** acceptable here. Expect hand-written assembly;
  GCC is unlikely to schedule this loop at 4 cycles/tap.
- **D10.2 and D10.1 together** are what reduce heat. D10.1 alone only adds headroom if
  the stock loop busy-waits. Expect a drop of tens of mA in supply current, not a cooler
  radio; the processors are a small share of receive dissipation.
- **Latency:** none of these change audio latency, which is set by the 4 ms block
  buffering and filter group delay. D10.3 changes control latency only.
- Stage B (Wiener for voice) replaces the LMS by default in voice modes, but the LMS stays
  the CW/data default and stock `lms()` runs whenever the stock DNR path is in use, so
  D10.1 and D10.4 stay worthwhile.

## Risks and open questions

- D10.0 may refute the busy-wait or one-pass-per-block findings; D10.2 or D10.3 then
  shrink or close.
- The stack already overruns its nominal 4 KB on the DNR path (`analysis/dsp/NOTES.md`
  §7.2): new DSP code must keep frames minimal.
- D10.4 changes output; it must never be merged into an identical-class patch set.
- TFT changes overlap WS8's renderer hooks; coordinate before patching.
- Nothing here has been bench-tested.

## Status

- 2026-12-02: brief created from the first-pass analysis; maintainer selected D1, D2, D3,
  D4, M1, T2, T4 and T6 from it (here D10.1–D10.8). Next: D10.0, blocked on firmware access
  in the analysis environment.
