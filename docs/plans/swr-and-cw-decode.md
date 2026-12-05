# Plan: SWR PROTECT, SWR sweep and CW decoder

- Status: approved (2026-12-04, maintainer)
- Date: 2026-12-04
- Decisions: ADR 0012 (vendor commands that transmit) and ADR 0013 (SWR PROTECT), both
  accepted 2026-12-04 (PRs #229, #230).
- Evidence: `analysis/main/swr_scan.md`, `analysis/main/swr_protect.md` (WS3 PR) and
  `analysis/dsp/cw_decode.md` (WS5 PR).

Three features, one plan, because they share prerequisites: the same MAIN static facts,
the same RAM audit, one bench session for the SWR scale, and the WS7 registries (flash
rows, menu items, CAT codes, settings bits). The deliverables are in the workstream briefs
(mapping below), and directors run them under `docs/workstreams/README.md`.

| plan ids | brief deliverable |
|---|---|
| F0.1–F0.7 | WS3 D3.7 |
| F0.8, DSP IDs | WS2 D2.6 |
| F0.9 | WS8 D8.5 |
| P1 | WS7 D7.6 |
| P2, P3 | WS7 D7.7 |
| P4, B0, W4, C6 | WS9 D9.6 (bench round D) |
| P5 | WS9 D9.7 |
| W1 | WS9 D9.5 |
| W2 | WS7 D7.8 |
| W3 | WS7 D7.9 |
| W5, C7 | WS8 D8.6 (shared panel) |
| C1, C2 | WS5 D5.6, D5.7 |
| C3 | WS6 D6.5 |
| C4 | WS7 D7.10 |
| C5 | WS7 D7.11 |

## Order of work, and why

1. **SWR PROTECT first.** It protects the radio, needs only MAIN, and is small (about
   1 KB). Every other transmit feature, the sweep included, relies on its curve.
2. **SWR sweep, tier A (PC only) in parallel.** It needs no firmware and no ADR, and is
   useful at once. It also produces the bench data (SWR scale, settling time) that the
   other two SWR stages need.
3. **CW decoder lab in parallel.** It needs no hardware or ADR, and the lab gates decide
   whether the firmware work is worth doing.
4. **Then the on-radio sweep (tier B), then the CW firmware.** Both depend on the shared
   static facts and on WS6/WS7 capacity.
5. **Display extras last** (the sweep plot on the TFT, a longer CW text line). They
   couple MAIN and TFT releases.

```mermaid
graph LR
  F0[F0 shared static facts] --> P2[P2 PROTECT MAIN patch]
  F0 --> W3[W3 sweep in MAIN]
  F0 --> C3[C3 DSP decoder patch]
  B0[B0 bench: SWR scale] --> P4[P4 PROTECT bench]
  P1[P1 curve and host model] --> P2 --> P4
  W1[W1 sweep host tool] --> B0
  ADR12[ADR 0012 accepted] --> W3
  ADR13[ADR 0013 accepted] --> P2
  P2 --> W3 --> W4[W4 sweep bench]
  C1[C1 CW lab] --> C2[C2 C kernel] --> C3 --> C4[C4 MAIN text path] --> C5[C5 header ticker] --> C6[C6 CW bench]
  W3 -.later.-> W5[W5 sweep plot in the shared panel]
  C5 -.later.-> C7[C7 CW text in the shared panel]
```

## F0: shared static facts (WS3, WS2; can start now)

| id | fact | needed by | owner |
|---|---|---|---|
| F0.1 | Indexed or computed accesses to 0xFFB445; what factory reset and memory clone write there (makes default-ON storage safe or not) | PROTECT | WS3 |
| F0.2 | Meaning of each PTT-source bit; the TX sequencer's key-up timing | PROTECT, sweep | WS3 |
| F0.3 | Identity and channel roles of the external DAC (0xFF2429/0xFF242B): drive or ALC reference | PROTECT, sweep | WS3 |
| F0.4 | Main-loop stage-hook chaining convention, so several patch sets can add stages | all three | WS3 |
| F0.5 | **One RAM audit** of the 0xFF3800+ region (computed-pointer accesses), sized for all three: PROTECT 4 B (already found at 0xFF2D9C), sweep about 250 B, CW text ring 64 B | sweep, CW | WS3 |
| F0.6 | `FT3` + `FB` while keyed: does the carrier move, and is the band-edge recheck honoured? Filter and relay switching points and timing | sweep | WS3 (static), then bench B0 |
| F0.7 | MAIN reply ISR (0x69EC) routing for a new DSP query type; the 0x56A2 hook design | CW | WS3 |
| F0.8 | DSP: meaning of 0x11832050 (zero-in result) and of the ID 0x42 high byte; space left in the dead stock DNF code (0x11806B00) after NLMS | CW | WS2 |
| F0.9 | TFT: font-4 glyph coverage (punctuation); where and when the 12-character header field draws (frame bytes 44–55; bytes 20–29 are the C4FM station field) | CW | WS8 |

**Gate:** notes merged, with every fact a patch relies on tagged **verified**.

## Allocations (requested from the WS7 registries)

| resource | SWR PROTECT | SWR sweep | CW decoder |
|---|---|---|---|
| MAIN flash row | 0x40900–0x40FFF | 0x41000–0x417FF (≤ 2 KB) | 0x41900–0x41CFF |
| MAIN RAM | 0xFFB700–0xFFB70F (16 B, D7.7) | 0xFFB500–0xFFB6FF (512 B, ADR 0015) | 0xFFB710–0xFFB75F (64 B ring and state) |
| settings bits | 0xFFB445 bit 0, inverted (1 = OFF), subject to F0.1 | none (RAM-only, ADR 0012) | 0xFFB46D bits 5–7 (ON, BW ×4) |
| menu items | 163 SWR PROTECT (D7.7) | none | CW DECODE, CW DEC BW (164/165) |
| CAT codes (proposed; WS7 registers) | `YS` read-only status | `YW` sweep (marked **transmits**) | `YC` read decoded text |
| DSP | none | none | IDs `C`/`Q`/`A` (WS2 allocates); placement per WS6 |
| shared | main-loop stage slots: `main-loop-ext` table at flash row 0x41800 (D3.7 F0.4 design; WS7 registers) | | |

The flash rows follow the allocations on the current worktrees, which go up to 0x408FF.
**WS7 D7.7 moved them:** SWR PROTECT needs 1,166 bytes, more than 0x40900–0x40BFF holds, so
its row is 0x40900–0x40FFF; the sweep keeps its 2 KB at 0x41000–0x417FF; `main-loop-ext`
takes 0x41800–0x418FF; the CW decoder keeps its 1 KB at 0x41900–0x41CFF. All of it is in
the free flash 0x3E000–0x5FFFF (`analysis/main/code_placement.md` §1). Menu item 163 went
to SWR PROTECT, so the CW items are 164 and 165. RAM: the sweep's 512 B (ADR 0015) take
0xFFB500–0xFFB6FF whole, so SWR PROTECT moved from the F0.5 proposal 0xFFB650 to 0xFFB700
and the CW ring to 0xFFB710. The sweep caps its power with SWR PROTECT's `swr_curve`
(entry 0x40900, independent of menu 163). The registry is `analysis/main/menu.md` §7.3.

**RAM (WS3 D3.7):** 0xFF3800–0xFF8FF3 is **not** free; it is the CAT port-1 clone and
service buffer [verified]. The proposed project RAM area is **0xFFB500–0xFFB7FF** (no
reference found [inferred]), and all three features allocate from it. SWR PROTECT moves
off 0xFF2D9C, which a corrupt menu-cursor value from EEPROM could overwrite.

**F0.1 settled [verified]:** stock firmware writes bits 0–6 of 0xFFB445 only by copying the
whole byte, and both resets write 0. The inverted bit 0 (1 = OFF) is safe, so no
reset-defaults patch is needed.

**F0.6 (code) [verified]:** `FB` while keyed does not retune the carrier. 0x35BFC cuts RF
about one main-loop pass later and does not restore the frequency, so the stock "hold TX
and retune" sweep is **not** available. W3 must retune itself under the ADR 0012
controls. `FT3` is accepted in TX, and LPF relays can switch while keyed (bench B-F0.6).

**Wave 1 results for the CW decoder (WS2 D2.6, WS8 D8.5):**

- The header ticker uses frame bytes **44–55**. The TFT draws them on every page with the
  header, in every state, whenever byte 44 is non-zero, so no TFT patch is needed
  [verified].
- Font 4 has all the planned CW punctuation except `;`, and a byte with no glyph draws
  blank [verified].
- The zero-in result 0x11832050 is the tone offset in 10 Hz units (±99), refreshed every
  128 ms. A 0 can mean "on pitch" or "no tone" [verified, with the second meaning
  inferred].
- **DSP placement is open:** the decoder's code (about 3 KB) fits in no current free
  region. NLMS leaves 1,472 B of dead DNF code; the borrow layout leaves 7,016 B (region B)
  and 9,256 B (DNF RAM). Code needs a longer loaded record (unverified) or WS11 D11.13.
  **WS6 decides, in C3.**

## SWR PROTECT (ADR 0013)

| id | deliverable | WS | gate |
|---|---|---|---|
| P1 | **Curve and host model.** A production function in `src/ft991a/` that generates the 101-byte table from the ADR parameters (12 W budget, tail anchors). A host model of the dynamics: smoothing, hold on invalid, release at key-up, trip | WS7 | 100 % branch and mutation gates. Property tests: monotone, continuous at 4:1, within 5–100 W. Model tests on SSB, CW, FM and AM envelopes, the ATU tune window, an open feeder and a slowly rising SWR |
| P2 | **MAIN patch set** `patches/swr-protect/`: the stage hook, the cap at 0x31542, the unkey at 0x355C6, the inhibit at 0x35AE4 (not 0x28324; corrected by WS3 D3.7, `analysis/main/f0_facts.md`), the HI-SWR bit, the menu item and the `YS` read | WS7 (WS3 reviews) | Golden: OFF identical to stock. H8SX interpreter tests drive the stage with modelled FWD/REF and check the cap, trip and release against P1. Needs F0.1–F0.4 and ADR 0013 accepted |
| P3 | **`SAFETY.md` section** and user-guide text | WS7, WS9 | maintainer approval, in the same PR as P2 |
| P4 | **Bench `swr-protect`** (dummy load and resistive loads only), after B0 | WS9 | PASS log: cap values at 2:1, 3:1 and 6:1 within tolerance; trip on a 9:1 or open load; no trip on SSB voice into 1:1; ATU tune unaffected; reaction time recorded |
| P5 | **Release:** straight into `main-final` (maintainer, 2026-12-04: no separate product first) | WS9 | P4 PASS; ADR 0008 checks |

## SWR sweep (ADR 0012)

| id | deliverable | WS | gate |
|---|---|---|---|
| W1 | **Tier A host tool** in the WS9 CAT client (`ft991a cat swr-scan`). Stock commands only: TX0 → FA → TX1 → settle → RM5/RM6 → TX0 per point; 21 points by default; interlocks on the PC side (power read back, invalid-point marking, abort on any anomaly, TX0 on every exit path); CSV and a plot | WS9 | CAT simulator tests for every abort path; mutation gate. No ADR needed |
| B0 | **Bench `swr-scale`**, the first SWR bench session. Known resistive loads (50, 100, 150, 300 Ω) at 5 W AM on three or four bands: RM6 against true SWR, FWD validity at 5 W, settling after TX1, and F0.6's `FT3` + `FB` while keyed | WS9 (maintainer runs) | PASS log. Settles the detector law that PROTECT and the sweep both depend on |
| W2 | **`YW` command design:** the prepare/start token, point and result paging, the dead man, stop and abort forms; registry entry marked **transmits** | WS7 | registry PR; conformance cases written; ADR 0012 accepted |
| W3 | **MAIN sweep state machine** `patches/swr-sweep/`: holds one TX request, steps the frequency (via the F0.6 path or the stock retune), forces the meter to SWR, applies the ADR 0012 controls and the PROTECT cap, and restores after receive is confirmed | WS7 (WS3 reviews) | Golden: no `YW` gives stock. Interpreter tests for each of the twelve controls. Needs P2 |
| W4 | **Bench `swr-sweep`** (dummy load): every stop condition, the dead man (pull the cable), restore, power cycle mid-sweep, band-edge refusal | WS9 | PASS log |
| W5 | **Sweep plot in the shared panel** (see "Shared panel" below): the sweep results drawn as SWR against frequency. Until then, W3 shows its result MAIN-only: the meter is forced to SWR, and the VFO is parked on the minimum | WS8 | build decision after W4 and C6 pass; paired MAIN+TFT release |

## CW decoder

| id | deliverable | WS | gate |
|---|---|---|---|
| C1 | **Lab:** test signals (noise, QSB, 15–40 WPM, hand-sent jitter, off-pitch ±100 Hz, QRM), a host model (decimate to about 1 kHz, a narrow filter at the CW pitch, an envelope and adaptive threshold, two-cluster timing, a Morse tree generated from ITU-R M.1677-1), metrics (character error rate against SNR, false characters per minute on noise, acquisition time). **Gates frozen before tuning** | WS5 | gates met on held-out sets; maintainer decides to build |
| C2 | **C kernel** under ADR 0007, with host identity against C1 and emulator cycles and size | WS5, WS10 reviews | ≤ 6k cycles per block, ≤ 3 KB code, identity proven |
| C3 | **DSP patch:** the wrapper at the CW zero-in call 0x11809258, enable and bandwidth via a new DSP ID, the text ring and query/acknowledge. Decoder off is bit-identical. Placement decided by WS6 (borrow layout region B for state, dead DNF code or DNF RAM for code) | WS6 (WS10 measures) | golden image pinned; translation validation |
| C4 | **MAIN text path:** query/reply hooks (F0.7), poller, ring, the `YC` read and menu items 164/165. DSP IDs 0x73 `C`, 0x74 `Q` and 0x75 `A` (WS2 D2.6). A reply's first byte stays in 0x20–0x7E or is 0, never 0x15 (MAIN restarts on it, D3.7), so no raw WPM value goes there | WS7 | interpreter tests: off is stock; poll and ack against a model DSP; a 0x15 first byte is never possible |
| C5 | **Header ticker:** decoded text in the 12-character header field in VFO mode (MAIN only, no TFT patch) | WS7, WS8 reviews | interpreter test of the frame bytes; TFT draw path unchanged |
| C6 | **Bench `cw-decode`:** the seven procedures in `analysis/dsp/cw_decode.md` §6 (decoder-off image, known-WPM signals, link stress, TX/RX edges, mixed install orders, memory and C4FM, a 30-minute soak) | WS9 | PASS log |
| C7 | **CW text in the shared panel** (see "Shared panel" below): several lines of decoded text, beyond the 12-character header ticker | WS8 | build decision after W4 and C6 pass; paired MAIN+TFT release |

## Shared panel (WS8 D8.6; working design, maintainer 2026-12-04)

- **What:** a panel in the lower half of the waterfall area, as a layout state in the
  scope-layout engine. It has two contents: decoded CW text (C7) or the latest SWR sweep
  plot (W5).
- **Why one panel:** both need the same three things the stock display lacks: a way to
  send data from MAIN to the TFT (no meter values or text cross the link today, and the
  frame that carries display settings stops during transmit); a reserved screen area; and
  a paired MAIN+TFT release.
- **Content selection:** CW text while CW decode is on in CW mode; the sweep plot after a
  sweep, until it is dismissed. Exact rules are part of the D8.6 design.
- **Not before:** W4 and C6 pass, so screen space only goes to features proven on the
  bench. The build decision is the maintainer's.

## Waves

| wave | runs in parallel | waits for |
|---|---|---|
| 1 (now) | F0 (WS3, WS2, WS8); P1; W1; C1 | nothing |
| 2 | P2, P3; B0 (bench); W2; C2 | ADR 0013 and ADR 0012 accepted; F0.1–F0.4 |
| 3 | P4, P5; W3; C3, C4 | B0; P2; F0.5–F0.8; C2 gate |
| 4 | W4; C5, C6 | W3; C3, C4 |
| 5 (later) | the shared panel: W5, C7 | W4 and C6 pass; maintainer's build decision |

## Bench

These features go into a **new bench round D**, after round C, so the current release
plan does not move. `docs/bench/PLAN.md` gains round D when P4 is ready. The order is:
B0 `swr-scale` (no firmware change; stock radio plus the W1 tool), then `swr-protect`,
then `swr-sweep`, then `cw-decode`. All transmit tests use a dummy load or rated
non-inductive resistive loads; no antenna.

**Equipment for the maintainer:** a 50 Ω dummy load; non-inductive resistors (or
attenuator-backed loads) giving 2:1, 3:1 and 6:1 at 100, 150 and 300 Ω, rated for at
least 10 W; ideally a reference SWR meter or antenna analyser; a CW source (a second
radio's keyer into a dummy load with a sniffer, or a signal generator) for C6.

## Decisions (maintainer, 2026-12-04)

1. ADR 0012 and ADR 0013 accepted; the dead-man interval is 500 ms.
2. Plan approved; deliverables folded into the briefs.
3. SWR PROTECT goes straight into `main-final` after its bench.
4. **The shared panel (working design for WS8 D8.6):** one panel in the lower half of
   the waterfall area, offered as a layout state, that shows either decoded CW text (C7)
   or the SWR sweep plot (W5). It is built once: one MAIN→TFT data path, one layout
   reservation, one paired MAIN+TFT release. Dropping half of the waterfall height is
   acceptable. The **build decision waits** until the on-radio sweep (W4) and the CW
   decoder (C6) pass their bench procedures.
5. Until then, the MAIN-only outputs stand: the CW header ticker (C5), and for the sweep
   a meter forced to SWR plus a VFO parked on the minimum (W3).
6. CW lab gate values: WS5 proposes in D5.6, and the maintainer sets them before tuning.

## Risks

- **Detector law.** Every SWR number is provisional until B0. If the law differs, the
  curve table is regenerated; the code does not change.
- **Default-ON storage.** If F0.1 cannot prove the bit is 0 on every radio, P2 patches
  the reset-defaults table instead (more bytes, same behaviour).
- **Stage-hook contention.** Three features add main-loop work. F0.4 defines one
  chaining convention before any of them lands.
- **DSP space** for the decoder competes with v2b and NLMS. WS6 decides placement in
  wave 3; a decoder-only image allows an early bench if needed.
- **Tier A wear and hang risk.** The PC tool cycles the T/R relay twice per point, and a
  PC crash leaves TX1 held until TOT. W1 keeps points few, sends TX0 on every exit path,
  and the docs tell users to enable TOT.
- **Coupled releases.** The shared panel needs MAIN and TFT released together (a new
  frame type hangs a stock TFT), so it comes last and is built once for both features.
