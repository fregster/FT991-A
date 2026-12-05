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
accept one byte per 4 ms block (D10.0 refuted this last point; D10.3 is closed). The selected items address those three findings, plus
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

The first pass drew these from recorded notes and reasoning. D10.0 re-read them from the
binaries; results and evidence are in `analysis/perf/NOTES.md` (§ numbers below).

| finding | D10.0 result | tag | gate for |
|---|---|---|---|
| `lms()` 0x1180D900 costs about 28 cycles/tap, ~177.5k cycles per block, and runs with DNR off | **confirmed**: 28 cycles/tap, ~34/sample, 173.7k for `lms()` alone, every block (§2, §3.1) | verified | D10.1 |
| the 28 cycles/tap come from protected-load packets | **refuted**: the tap loop has no protected packet; the cost is 17 NOP cycles in a serial schedule. Only the per-sample clip packet is protected (§2.2) | verified | D10.1 |
| op order per tap `w = A·(w + g1·(mu·x)); y += w·x`, one sequential accumulator | **confirmed**, plus `g1 = beta·e_prev`, y starts at +0.0, clip y then `e = d − y`, clip e (§2.1–§2.3) | verified | D10.1 |
| with that order, ADDSP latency bounds a rewrite at ~4 cycles/tap (~28k per block, ~150k saved) | **confirmed as an estimate**: ~548 cycles/sample, ~26.5–27k per block, ~147k saved (§2.5) | inferred | D10.1 |
| the DSP main loop busy-waits for the block flag (no `idle`) | **confirmed, corrected**: no IDLE opcode in the image; the main loop itself polls `0x1180EB20; 0x11804A84` back to back, and 0x11804A84 returns at once while the flag is clear (§4) | verified | D10.2 |
| the command handler 0x1180EB20 takes ≤ 1 byte per call | **confirmed** (§5.3) | verified | D10.3 |
| the main loop makes one pass per 4 ms block, so a 3-byte write takes 8–12 ms to acknowledge | **refuted**: thousands of passes per block; UART receive is interrupt-driven (16-byte FIFO + 32-byte ring); bytes wait at most for the chain run, ~1–2 ms (§4.3, §5) | verified (structure); inferred (times) | D10.3 |
| on DNR OFF→ON the stock code runs one LMS block with the weights evolved while off, then resets; the fade weights that block's output by ≤ 0.0047 | **confirmed** from the code; exact order and the state a skip must keep are in §3 | verified | D10.4 |
| the waterfall scroll is 28 memmoves of 598 B inside IRQ1 at each sweep start | **confirmed**; all 28 calls take the 32-bit shift-merge path (word copy), ~30–45k cycles per sweep (§6.1) | verified (path); inferred (cycles) | D10.6 |
| full-frame (153,600 B) DMA copies are frequent | **refuted**: the full-frame routine 0x0C003204 is never referenced; every live caller copies rectangles row by row (§6.3) | verified (references) | D10.7 |
| the painters' inner loops are slow per-pixel colour-key loops | **confirmed**: ~38 instructions per pixel, unoptimised (§6.2) | verified (instructions); inferred (cycles) | D10.8 |

## Owns

`docs/workstreams/WS10-performance.md`, `analysis/perf/`, `dsp/target/perf_*/`,
`patches/perf-*/`, and the bit-identity checker: the C674x interpreter
`tests/c674x_emu.py` and the golden tests that use it (D10.1 put it under `tests/` as test
support, following `tests/h8sx_emu.py`, rather than in `src/ft991a/equiv/`; it runs
objdump listings, which only tests may produce).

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
| D10.0 | **Second pass on the binaries.** Re-read `lms()` in full (op order, protected-load packets, clip sequence); 0x11804A84 (does it spin, one pass per block?); search `.text` for `idle`; UART0 driver 0x1180F3F4 and INT6 (is receive buffered?); TFT memmove 0x0C01DEFC, the painters' inner loops and how often full-frame copies run. Findings go into `analysis/perf/NOTES.md`, tagged. | — | Every "gate for" row above is verified or explicitly refuted. Items refuted remove or change the deliverable that depends on them (update this brief). **Done 2026-12-02** (`analysis/perf/NOTES.md`): D10.3 and D10.7 closed, D10.1, D10.2, D10.4 and D10.6 refined. |
| D10.1 | **`lms()` rewrite**, same float operation order, SPLOOP, ~4 cycles/tap (estimate ~26.5–27k cycles per block, ~147k saved). **Built 2026-12-02 in place** at 0x1180D900–0x1180D9FF (`patches/perf-lms/`), so the call site, the DP+400 store and the e_prev load stay stock, no L2 gap space is used, and D10.4 can still retarget the callp at 0x1180DC90 to a wrapper that calls 0x1180D900. Model: 179,870 → 26,795 cycles per block. Must reproduce the exact per-sample sequence of `analysis/perf/NOTES.md` §2.3 and write w, y and e. | identical | Bit-identity shown by (a) translation validation and (b) differential emulation (Approach notes). Cycle count of the new loop recorded. Bench: shadow run with zero mismatches over all modes, TX/RX and band changes; GPIO-pin timing shows the saving. |
| D10.2 | **`IDLE` in the DSP main loop.** The stock "wait" is the main loop polling `0x1180EB20; 0x11804A84` (NOTES §4). Wrap the `callp 0x11804A84` at 0x11815044 (or the loop's back edge): after the stock call, `IDLE` only if the block flag (u16 0x11825C9C) is 0 **and** the UART receive count (u16 0x1183336E) is 0. A lost wake-up costs at most one INT5 period (333 µs); whether IDLE with GIE = 0 returns on an enabled interrupt must be checked in TI's CPU guide before choosing the race-free form. **Built 2026-12-02** as `patches/perf-idle/`. It hooks the receive task's flag-0 exit at 0x11804A98, not the main-loop call. The code is in two dead alignment pads in `.text`, with no new or grown record. It IDLEs when the receive count is 0, GIE is 1 and IER.INT5 is 1. SPRUFE8B: IDLE with GIE = 0 never ends, so the INT5-period bound stands (NOTES §4.4). | identical (output) | Audio identical in the shadow run. Bench: block timing unchanged, no lost UART bytes, supply current before/after logged (same mode, band, DNR on and off). |
| D10.3 | ~~**Drain the DSP command UART each pass**~~ **Closed by D10.0 (2026-12-02): not needed.** The premise (one main-loop pass per 4 ms block) is refuted: the loop polls the handler thousands of times per block, and receive is interrupt-driven into a 16-byte FIFO and a 32-byte ring. Bytes wait at most for the chain run (~1–2 ms); a drain wrapper would save microseconds. The "do not idle while bytes wait" condition moves into D10.2; the remaining control-latency lever is D10.1, which shortens the chain. | — | — |
| D10.4 | **Skip `lms()` while DNR is off.** Retarget only the `callp 0x1180D900` at 0x1180DC90 to a wrapper that skips when `*(u16*)0x1182F5C4 == 0` (the value the stock bypass tests) and then **returns A4 = A10** (the caller stores A4 as e_prev). Everything else in `dnr_process` stays stock, which keeps the state listed in `analysis/perf/NOTES.md` §3.3 (pre-filter, delay ring and index, d, x history, latch, `prev`, kick counter, beta, DP+400). | **near-identical** | The difference from stock is confined to the 48 samples of the first block after OFF→ON and bounded by the fade: `|Δout[k]| ≤ (k·1e-4)·|Δy[k]| ≤ (k·1e-4)·20`, k = 0..47 (≤ 0.0047 × LMS output, about −47 dB, for 4 ms; NOTES §3.3); shown on the host model across the stage-A and stock tables. Ship as a separate patch set so it can be left out. Saving is ~174k cycles/block on stock code, ~27k after D10.1. **Built 2026-12-02 in place** as `patches/perf-lms/perf-lms-dnroff.toml`, which is D10.1 plus the skip and is built instead of `perf-lms.toml`, not as a wrapper. The gap can only be used by growing the record that `dnr-v2a` already grows, and a new `.dat` record is unverified (NOTES §3.4). |
| D10.5 | **MAIN super-loop pass time (M1):** bench procedure using the WS3 test hook (`code_placement.md` §5) to toggle a spare pin each pass, plus a passive logic-analyser capture of MAIN→TFT and MAIN→DSP traffic during a knob turn. Nothing is sent to the radio over CAT. | measurement | Procedure in `docs/bench/`, run by the maintainer, log committed. Results decide whether any further MAIN or TFT work is worth doing. |
| D10.6 | **TFT waterfall scroll as a ring buffer (T2):** replace the 28 × 598 B memmove in IRQ1 with a row index and a two-part blit. D10.0: the memmove already copies 32-bit words; the saving is ~30–45k cycles and one ~0.2–0.3 ms stretch of IRQ1 per sweep (inferred). The code that draws buffer 0x0C3146B8 to the screen is not yet located and must change too (unverified); locate it first. **Located 2026-12-04 (NOTES §6.5):** the one blitter call at 0x0C015972 (cell 0x0C37D2A8, descriptor 0x0C37D274); scroll measured at about 33.2k instructions a sweep. **Stopped, not built:** `scope-layout-s2` owns both the scroll (hook on 0x0C016004) and the blit (hook on 0x0C015AB0), with per-state heights and split buffers, so a separate ring set would build cleanly with tft-final and draw every waterfall state wrong. Options (A) stock-layout-only set, (B) in WS8's engine, (C) drop; recommendation (C). | identical (pixels) | Host test: rendered frames equal stock for the same sample stream (model of the stock painter, translation-validated against its disassembly). Bench: visual check per WS8's waterfall procedure; IRQ1 duration measured if a pin is available. |
| D10.7 | ~~**TFT dirty-row DMA copies (T4)**~~ **Closed by D10.0 (2026-12-02): not needed.** The only full-frame copy routine (0x0C003204) is never referenced; every live caller of helper 0x0C00262E already copies a rectangle row by row (NOTES §6.3). | — | — |
| D10.8 | **Faster TFT painter loops (T6):** the spectrum painters 0x0C015A12 and 0x0C015C54 spend ~38 instructions per pixel (two `mulr`, level and x reloaded from RAM, literal loads, the 0xF81F key test). Replace the column loops with stride copies held in registers or precomputed key-mapped columns; keep the painters' updates of x (0x0C31CE6C) and the level variable. The waterfall painter 0x0C015E98 writes 1–2 pixels per point and gains little. **Built 2026-12-04** as `patches/perf-tft-paint/` (NOTES §6.4): 8 instructions a pixel; reached only without `scope-layout-s2`, whose own painter replaces the stock ones in tft-final. | identical (pixels) | Translation validation or exhaustive host comparison over all 256 sample values × colour tables × x positions (the input space is small enough to enumerate). Bench per WS8. |
| D10.9 | **Wiener stage B cost (prerequisite for WS11's "BOTH" DNR mode).** Static study in NOTES §9: the frame block is about 250k cycles, FFTs 142k, per-bin 88k. GCC cannot pipeline float loops on c6x. Order: (a) **settle the target output**: the c6x build divides by RCPSP plus Newton, so it is not bit-identical to the host build `test_wnr.c` checks. **Done 2026-12-02 (NOTES §9.4):** RCPSP is not specified bit for bit (SPRUFE8B: 8-bit mantissa); a host model of the DSP's division under seven in-spec seed models, two of them adversarial, meets the rule below with ±2 ulp to spare, with no assumption about RCPSP beyond its data sheet since **(a2)** made every power-of-two result exact in the code (presence at a click, start-up averages, `irfft` scale; host bit-identical, new pins, −64 B code); an optional bench self-check (D10.5) would confirm the data sheet. (b) **spread a frame over 2–3 blocks**: **refuted as identical (NOTES §9.5)**: the 240-sample queue is the minimum for in-block processing, so spreading over 2 or 3 blocks adds 4 or 8 ms of latency (the spread mode #95 dropped); **refuted as identical; dropped by maintainer decision 2026-12-02 (latency)**, not built. (c) C-level FFT restructure as an interim: **done 2026-12-02 (NOTES §9.7)**, bit-identical, worst block 249.7k → 213.0k cycles (NORMAL) and 119.7k → 103.6k (FAST) measured in the C674x interpreter, +128 B code; (d) hand-scheduled SPLOOP FFT: **done 2026-12-03 (NOTES §9.7)**, bit-identical, one butterfly kernel (ii = 4) proved by translation validation, worst block 213.0k → 153.6k (NORMAL) and 103.6k → 78.6k (FAST) in the interpreter, +288 B code; (e) window, copy and overlap-add loops: **done 2026-12-03 (NOTES §9.7)**, bit-identical, two SPLOOP kernels (windowed multiply-add and word copy, ii = 2) proved by translation validation, worst block 153.6k → 137.6k (NORMAL) and 78.6k → 70.0k (FAST), blocks without a frame 1,636 → 303 cycles, +40 B code, then −48 B for the run-time `memcpy` it left without a caller; (e2) the FFT's remaining loops (bit reversal, real-transform split and merge, 1/N scale): **done 2026-12-04 (NOTES §9.7)**, bit-identical, three SPLOOP kernels proved by translation validation, worst block 137.6k → 110.1k (NORMAL) and 70.0k → 56.5k (FAST), −176 B code; then (f) the per-bin loops. Target about 40k worst block. Edits `dsp/target/dnr_v2b` (WS6): coordinate with WS6, each step as its own PR. **Accuracy rule** (set by the WS10 director under the maintainer's delegation): output need not be bit-identical, but against the lab model on D5.4's 8 agreement signals, levels 1, 8, 15, every mode, max error ≤ 1e-4 of peak and RMS error ≤ −90 dB; the D5.3 metrics move by at most measurement noise (SNR gain and segmental SNR ±0.02 dB, LSD ±0.04 dB, kurtosis ratio ±0.02; NOTES §9.4); every non-identical change is on the bench listening list (NOTES §9.6); a bit-identical version is used where it costs the same. | rule above (all); identical preferred | (a): `lab/tests/test_lab_wnr_target.py` in the pre-commit lab session. (c–f): host bit identity; cycles and an output digest pinned by `tests/golden/test_wnr_cycles.py` (the image run in `tests/c674x_emu.py`); D10.1-style translation validation after extending `tests/c674x_emu.py` (LDDW/STDW, BITR, shifts); otherwise the rule above. Bench: TSCL or GPIO timing of `wnr_process` (a D10.5 variant), and the RCPSP self-check of NOTES §9.4. |
| D10.10 | **Stock CW APF FIR loops, hand-scheduled (SPLOOP).** DSP stage 0x1180692C, types 1–3 (the heterodyne APF): the 291-, 189- and 101-tap high- and low-pass FIRs and the shared 91-tap low-pass, about 72–160k cycles per block in CW with APF on (WS11 D11.5a, `analysis/features/apf_stock.md`; inferred from the listing). Rewrite the FIR loops as SPLOOPs with stock's float operations in stock's order. Added 2026-12-02 at the maintainer's direction; sequenced after D10.9 (c)–(f). **Light pass 2026-12-04 (NOTES §10): stopped, no patch.** The stock loops are already two `sploopd 4` loops with one ADDSP accumulator, the identical floor. Measured: 4N + 79 cycles per call; FIRs 140.6k / 101.4k / 67.6k per block (NARROW/MEDIUM/WIDE), of which 11.4k is overhead. Open for the maintainer: an in-place overhead trim (~7.8k per block), or a cross-sample three-chain kernel (~75k / 55k / 39k per block; several days; needs `sinf` shown to be pure). | identical | Bit-identical to stock, proved by the D10.1 method: translation validation of stock and the rewrite against one reference in `tests/c674x_emu.py`, plus differential emulation on random data; cycles measured in the interpreter. |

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
  CMPGTSP/CMPLTSP clip instructions as stock, with the same src1/src2 placement; one
  accumulator that starts at +0.0 (so `0.0 + p0` is kept); clip y before `e = d − y`;
  write w, y and e and return the clipped e. `mu·x` may be computed ahead of the e
  dependency, because mu (DP+404) is written only by `.cinit` (NOTES §2.1, §2.5). The ~1.5 cycles/tap figure in `analysis/dsp/NOTES.md` §11.4
  needs several accumulators and is **not** acceptable here. Expect hand-written assembly;
  GCC is unlikely to schedule this loop at 4 cycles/tap.
- **D10.2 and D10.1 together** are what reduce heat. The stock loop does busy-poll
  (D10.0), so D10.1 alone only adds headroom. Expect a drop of tens of mA in supply current, not a cooler
  radio; the processors are a small share of receive dissipation.
- **Latency:** none of these change audio latency, which is set by the 4 ms block
  buffering and filter group delay. Control latency on the DSP side is capped by the
  chain's run time (~1–2 ms), which D10.1 shortens.
- **D10.5 inputs from D10.0** (NOTES §7): MAIN stage 0x300A4 calls 0x30A2C every pass,
  which busy-waits on the A/D for 6 conversions, or up to 38 when 0xFF2007 bit 1 is set;
  the synthesiser write 0x2A2B0 bit-bangs 12 bytes with a delay loop per bit and is called
  from the sweep code (0x2C18C, 0x2C23A). Both are likely visible in the measured pass time.
- Stage B (Wiener for voice) replaces the LMS by default in voice modes, but the LMS stays
  the CW/data default and stock `lms()` runs whenever the stock DNR path is in use, so
  D10.1 and D10.4 stay worthwhile.

## Risks and open questions

- The INT6 receive ring (32 bytes) has no full check; more than 32 unread bytes would
  overwrite. Not reachable today (≤ ~8 bytes arrive during a chain run), but D10.2 must
  not add a path that leaves bytes unread for longer.
- `docs/PROGRAM.md` phase 3d still lists the UART drain and the dirty-row copies. It is a
  shared file and needs a small separate PR to match this brief.
- The stack already overruns its nominal 4 KB on the DNR path (`analysis/dsp/NOTES.md`
  §7.2): new DSP code must keep frames minimal.
- D10.4 changes output; it must never be merged into an identical-class patch set.
- TFT changes overlap WS8's renderer hooks; coordinate before patching.
- Nothing here has been bench-tested.

## Status

- 2026-12-02: brief created from the first-pass analysis; maintainer selected D1, D2, D3,
  D4, M1, T2, T4 and T6 from it (here D10.1–D10.8). Next: D10.0, blocked on firmware access
  in the analysis environment.
- 2026-12-02: **D10.0 done** on the maintainer's machine, against SHA-256-pinned files
  (`analysis/perf/NOTES.md`, PR on branch `ws10-d10.0`).
  - Confirmed: `lms()` cost, op order and single accumulator; the ~4 cycles/tap floor
    (estimate); no IDLE; ≤ 1 byte per handler call; the OFF→ON order; the 28 × 598 B scroll.
  - Refuted: protected loads as the cause of 28 cycles/tap; one main-loop pass per block;
    frequent full-frame copies.
  - **D10.3 and D10.7 closed.** D10.1, D10.2, D10.4, D10.6 and D10.8 refined above.
  - Next, awaiting the maintainer's go-ahead: D10.1 with the translation validator; D10.2
    (check TI's IDLE semantics first); D10.5 procedure; D10.6 after locating the waterfall
    blit.
- 2026-12-02: **D10.1 built, awaiting the bench** (`patches/perf-lms/`, PR on branch
  `ws10-d10.1`). It is a hand-scheduled SPLOOP `lms()` in place, at ii = 4, run entirely
  on the A side.
  - Translation validation: `tests/c674x_emu.py` executes the objdump listings
    symbolically, and `tests/golden/test_perf_lms.py` shows that stock and rewrite both
    equal the reference model of NOTES §2. That covers the return value and all of
    w, y and e, at 128×48 and eight edge trip counts.
  - Bit-identical on random data. Cycle model: 179,870 → 26,795 per block (NOTES §2.6).
  - SPLOOP, PROT and float-latency rules are taken from TI SPRUFE8B and listed in the
    patch README.
  - The validator found one scheduling bug in the first draft, a store left outside the
    branch delay slots.
  - Not done: the on-target shadow run (approach step 3) and the bench, both D10.5.
  - Next: D10.5 procedure; D10.2 (IDLE wrapper); D10.4.
- 2026-12-03: **D10.9 (d) done, awaiting review** (branch `ws10-d10.9d`). One hand-scheduled
  SPLOOP butterfly kernel, `wnr_bfly` (ii = 4, 4n + 31 cycles a run), driven per stage by
  runs over groups or over twiddles. Bit-identical (host, 20,000 transforms; output digests
  unchanged). The image's kernel is proved equal to its C definition by translation
  validation in `tests/golden/test_wnr_cycles.py`. Worst block 213,028 → 153,584 cycles
  (NORMAL) and 103,646 → 78,570 (FAST); from the (a2) baseline, −38.5 % and −34.4 %. Code
  +288 B; region A keeps 600 B spare (canary image 56 B). Next: (e), then (f), towards the
  40k target; the real-transform pre- and post-processing loops are the largest FFT-side
  cost left.
- 2026-12-03: **D10.9 (e) done, awaiting review** (branch `ws10-d10.9e`). Two hand-scheduled
  SPLOOP kernels in `wnr.c`: `wnr_wmac` (dst = src · window + add, ii = 2) for the analysis
  and synthesis windows, the overlap-add and the output block, and `wnr_copy` (two words
  every 2 cycles) in place of the byte-wise `memcpy`. Bit-identical (host tests; output
  digests unchanged); both kernels proved equal to their C definitions by translation
  validation. Worst block 153,584 → 137,638 cycles (NORMAL) and 78,570 → 70,048 (FAST); from
  the (a2) baseline −44.9 % and −41.5 %; blocks without a frame 1,636 → 303. Code +40 B,
  then −48 B for the run-time `memcpy`, which (e) left without a caller (removed so that
  WS11's NLMS image, #223, still fits); region A keeps 592 B spare (canary image 48 B,
  NLMS image 16 B). Next: (f), the per-bin loops and `expf`
  (about 89k of the 137.6k).
- 2026-12-04: **D10.9 (e2) done, awaiting review** (branch `ws10-d10.9fft`):
  the FFT's remaining loops. A per-function profile showed the bit reversal (about 8.9k
  per transform), not the real-transform loops (about 4.2k each), as the largest part.
  Three hand-scheduled SPLOOPs in `wnr_fft.c`: `wnr_bitrev` (BITR, ii = 2), and
  `wnr_rpost` / `wnr_ipre`, the split and merge steps of the real transform (ii = 4,
  schedules found by a constraint search over the interpreter's rules); the inverse's
  1/N scale now runs in (e)'s `wnr_wmac`. Bit-identical (host tests incl. 20,000
  transforms; output digests unchanged); every kernel proved by translation validation.
  Folding the scale into a neighbouring multiply is not bit-identical (denormal flush;
  NOTES §9.7) and was not done. Worst block 137,638 → 110,072 cycles (NORMAL) and
  70,048 → 56,488 (FAST); from the (a2) baseline −55.9 % and −52.8 %. Code −176 B in every
  image: region A keeps 768 B spare (canary image 224 B, NLMS image 192 B); stack chain
  304 → 312 B (inferred). Next: (f), the per-bin loops and `expf` (about 89k of the 110k).
- 2026-12-04: **D10.9 (f) done, awaiting review** (branch `ws10-d10.9f`): the per-bin
  loops and `expf`. One hand-scheduled software-pipelined loop, `wnr_bins` in `wnr.c`
  (ii = 46), does the noise tracker, the gain and an inlined copy of the runtime `expf`
  with the same float operations in the same order, so it is bit-identical (host tests incl.
  20,000 transforms; output digests unchanged) and needs no accuracy-rule decision. Proved
  by translation validation over 25 shapes, also with every in-flight result landed early
  as an interrupt would: the main loop runs with interrupts on, so the kernel is
  single-assignment code. A first ii = 36 schedule was 2.5k cycles faster but not
  interrupt-safe, and was dropped. Worst block 110,072 → 33,327 cycles (NORMAL) and
  56,488 → 18,143 (FAST); from the (a2) baseline −86.7 % and −84.8 %. Code −280 B in every
  image (`expf` no longer linked): region A keeps 1,048 B spare (canary image 504 B,
  NLMS image 472 B); stack chain 312 → 288 B (inferred). What is left in the NORMAL worst
  block: `wnr_bins` 12.2k, the butterflies and their driver 13.5k, the rest 7.6k.
- 2026-12-04: **D10.8 done, awaiting review** (branch `ws10-d10.8`, `patches/perf-tft-paint/`):
  the SPECTRUM and WATER FALL column loops step their pointers in registers and write the
  two columns of an odd point in one pass, 8 instructions a pixel (9 a pixel pair) against
  about 38. Identical pixels, by differential emulation in `tests/sh2a_emu.py` (pre-commit
  test, plus the full product of every sprite × level × x × parity in
  `analysis/perf/scripts/d108_exhaustive.py`). Per call 2,275 → 543 (SPECTRUM, even point),
  4,378 → 603 (odd), 1,165 → 318 and 2,203 → 348 (WATER FALL); about 1.01M → 0.18M
  instructions per 201-point sweep (NOTES §6.4). Composes with every tft-final set, but
  `scope-layout-s2` already replaces both stock painters with WS8's own, so the saving
  applies only to images without S2 (tft-bundle class); not added to a product
  (coordinator question). WS8's general column (states 2–5) costs about 34 instructions a
  pixel; NOTES §6.4 lists two changes for WS8. Next: D10.6.
- 2026-12-04: **D10.10 light pass: stopped before writing code** (NOTES §10, branch
  `ws10-d10.10`). The stock APF FIR inner loops (run routine 0x11814970) are already
  `sploopd 4` loops with one ADDSP accumulator. That is the floor for an identical rewrite,
  so a loop-level rewrite has nothing to gain.
  - Measured in the interpreter on concrete data, bit-checked against a plain float sum:
    4N + 79 cycles per call. FIRs per block: 140,592 (NARROW), 101,424 (MEDIUM), 67,632
    (WIDE), of which 11,376 is call overhead. The remainder is a hand-counted stub.
  - Options left: (1) an in-place overhead trim, about 7.8k per block; (2) a
    cross-sample kernel running A(n + 1), B(n) and C(n − 1) as three chains, about
    75k / 55k / 39k per block. (2) takes several days, rewrites the per-sample routine,
    and needs `sinf` shown to be pure. Neither has been started; it is the maintainer's
    choice. **Maintainer decision 2026-12-05: neither.** D10.10 is closed with no patch.
  - Four interpreter gaps found running stock (SPLOOPD, protected loads in an SPLOOP
    body, post-loop code inside the epilog, and cross-path reads of load results that
    SPRUFE8B 7.15.2 says do not stall). They are modelled only in the lab script
    `analysis/perf/scripts/apf_fir_cost.py`.
- 2026-12-04: **D10.6 stopped at the analysis** (branch `ws10-d10.6`). The consumer of buffer 0x0C3146B8 is located: in stock, one
  blitter call in 0x0C01584C draws it through cell 0x0C37D2A8 and descriptor 0x0C37D274,
  and the line painter writes it through a row variable (0x0C37D2C8) that is always 0, so
  a stock-only ring would be small. The scroll costs about 33.2k instructions a sweep
  (measured in the interpreter). But `scope-layout-s2` hooks both the scroll and the blit,
  with per-state heights and a buffer split across A + B and C. A ring set would not
  overlap any byte, yet it would draw every tft-final waterfall state wrong. Options (A)
  a stock-layout-only set that refuses S2, (B) a head per state in WS8's scroll and blit
  hooks, (C) drop for now (NOTES §6.5). **Maintainer decision 2026-12-05: (B), handed to WS8 as #262**, together with the D10.8 finding that WS8's general column costs about 34 instructions a pixel.
