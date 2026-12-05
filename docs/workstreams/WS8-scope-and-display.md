# WS8: Scope, TFT and audio spectrum

## Goal

Improve what the FT-991A can show within its real hardware limits, and add an
audio-spectrum feed for PC software (the FTX-1 AF-FFT idea).

## Why

The FTX-1 and FTDX10 3D spectrum displays need an FPGA, a direct-sampling front end and
an 800-pixel display, so they are **not portable**.

The TFT/CAT analysis (`analysis/tft/NOTES.md`) found how the FT-991A scope really works.
It is a **swept analyser**: MAIN steps a synthesiser 201 times per sweep and pulses the TFT,
and the TFT (Renesas SH-2A) samples the detector with **its own ADC**. MAIN only sends scope
settings, the DSP is not involved, and the trace never leaves the TFT. So scope work is
MAIN + TFT patching, while an audio spectrum over CAT is a separate DSP + MAIN feature.

## Inputs

- `analysis/tft/NOTES.md`: TFT image format (raw, no header, no whole-image checksum; the
  flasher uses a per-frame 8-bit sum), SH-2A architecture, the scope pipeline end to end,
  waterfall palettes, and seven ranked improvements.
- `analysis/ftx1/NOTES.md`: AF-FFT design (Hann window, 512/1024 points, 200 bins in
  0.5 dB steps).
- WS2 (the DSP scope FFT feed, cycle budget) and WS3 (MAIN↔TFT protocol, CAT).

## Owns

`analysis/tft/` (after merge), `patches/scope-*/`, `patches/tft-*/`, and a host viewer
under `src/ft991a/viewer/` (or a separate package; decide in an ADR).

## Depends on

D8.1: nothing. Scope patches: WS1 (a TFT image model and build support), WS3 (MAIN sweep
and span code). Audio spectrum: WS2 D2.4, WS3 D3.3, WS7 D7.1 (CAT namespace).

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D8.1 | **Selection.** Start from the ranked list in `analysis/tft/NOTES.md`: 5/10/20 kHz spans (one MAIN clamp plus the menu range), full 10-bit ADC with level control, peak-hold or averaging, new palettes, faster sweep. Resolve the open questions each candidate depends on (synthesiser tuning word, MAIN tick, 201→299 px mapping, TFT serial link). Pick at most three. | Maintainer agrees the selection. |
| D8.2 | **Audio-spectrum over CAT.** The DSP computes AF bins (reusing its FFT), MAIN relays them through a vendor command, and a host viewer draws a spectrum and waterfall. | Host tests with simulated data. Bench test. CPU budget respected. |
| D8.3 | **The selected scope and TFT improvements**, built as patch sets. | Per-item gates set in D8.1. |
| D8.4 | **Full 10-bit ADC samples** for the scope and waterfall. Use the existing 10-bit getter (0x0C00250A) instead of the top-8-bit value, and carry the extra resolution through D8.3's reference-level/range window, so a narrow window doesn't band into a few colours. Display-only. Builds on D8.3 item 1. | Host model shows the gain from 10-bit samples at narrow windows (number of distinct colours used, banding). Wide-window output identical to D8.3 alone (golden test). Bench: no extra sweep time or display lag. |
| D8.5 | **TFT facts for the CW decoder** (plan `docs/plans/swr-and-cw-decode.md`) F0.9: font-4 glyph coverage; whether frame bytes 20–29 draw outside C4FM. | Notes merged, tagged verified. |
| D8.6 | **Shared panel for CW text and the SWR sweep plot** (plan `docs/plans/swr-and-cw-decode.md`, W5 and C7): one panel in the lower half of the waterfall area, as a layout state, showing decoded CW text or the latest sweep plot. One MAIN→TFT data path, one layout reservation, one paired release. Design now; **build decision after the sweep (W4) and CW decoder (C6) benches pass**. | Maintainer approves the design and then decides to build; paired MAIN+TFT release; bench. |

## Risks and open questions

- The TFT firmware may have its own update path and checksum. Patching it is a separate
  risk class with a separate rollback, so the bench procedure must cover it.

## Status

- TFT/CAT analysis merged (`analysis/tft`, `analysis/cat`).
- **D8.1 delivered for review** (PR `ws8-display-options`): `analysis/tft/display_options.md`.
  - Display: 320 × 240 RGB565, double-buffered in on-chip RAM; the waterfall is limited by its
    29-colour palettes and fixed full-range mapping, not by the colour depth.
  - Resolved: 201 → 299 px (odd steps drawn twice), TFT link (SCIF channel 2, fixed-length
    frames, 3 reserved bytes in frame 0x21), MAIN tick (1 ms, inferred). Corrected: the scope
    sample is not smoothed; palettes are 29 colours; the waterfall is 29 rows.
  - MAIN data: no meter value crosses the serial link (the bar meter is analogue); no
    temperature, fan or time-on-air data exists in MAIN.
  - Update path: MAIN-driven (F + BAND + MODE), receiver in a separate TFT loader; recovery
    with TFW is expected to work unless a patch writes the NOR flash. WS9 bench checklist in §6.4.
  - **Selection approved by the maintainer (2026-12-02):** (1) 64-step waterfall palettes with a
    reference-level/range window, (2) 5/10/20 kHz spans, (3) peak-hold/averaged spectrum.
- **D8.4 added by the maintainer (2026-12-02):** full 10-bit ADC samples, after D8.3 item 1.
- **D8.3 item 1 (5/10/20 kHz spans): merged** in #38. `patches/scope-spans/` has 2 guarded
  entries, locked h8300-sx assembler output and a golden pin. Evidence is in
  `analysis/tft/display_options.md` §11, and the bench procedure is `docs/bench/scope-spans.md`
  (span labels are blank at the new spans). Next: bench run by the maintainer.
- **D8.3 item 2 (TFT image support): merged** in #41.
  - `ft991a build` takes `target = "display"` (`src/ft991a/display_fw.py`).
  - It refuses writes to the reset vectors and the dead NOR-flash driver, and pointers,
    literals or branches into the driver or the flash window (`display_options.md` §12).
  - `assemble.py` gains `sh2a` (binutils 2.43.1).
- **D8.3 item 3 (TFT waterfall and trace): ready for review** (PR `ws8-tft-waterfall`).
  - `patches/tft-waterfall/` has 64-step palettes from our ramps (`ramps.json`), a
    reference-level/range window (fixed; settings block at 0x0C001800), and an averaged or
    peak-hold spectrum trace.
  - Hand-written SH-2A, locked binutils 2.43.1 output, read back with objdump.
  - Evidence `display_options.md` §13; host model `tools/display/waterfall.py`; bench
    procedure `docs/bench/tft-waterfall.md` (needs the maintainer's written go-ahead). Next:
    bench run by the maintainer.
- D8.4 (10-bit samples) and the TFT side of item 4 are in review as PRs #61 and #62.
- **D8.3 item 4, MAIN side: ready for review** (PR `ws8-scope-frame-main`).
  - `patches/scope-frame/`: `jsr` at 0x2F936 to a 32-byte routine at 0x3E200. It fills frame
    0x21/'p' bytes 0x62–0x64 from 0xFFB469–0xFFB46B (EEPROM 0x27E–0x280, default 0).
  - Evidence: `analysis/tft/frame_settings_main.md`. Bench procedure: `docs/bench/scope-frame.md`.
  - The walks from 0xFFB3A6 are verified to be read-only. Their bound is verified for every
    menu block stock writes itself, but not for an imported (cloned) block.
- Next: menu items 155–157 (ref, range, trace) on WS7's shared menu-extension patch set (item
  154 is WS7's extended TX). Open questions for WS3 are listed in `display_options.md` §10.
- **D8.4 (full 10-bit samples): ready for review** (PR `ws8-tft-10bit`), in
  `patches/tft-waterfall/`.
  - A sampler wrapper replaces the scope ISR's 8-bit getter. It keeps the 10-bit value and
    returns the identical 8-bit one.
  - The waterfall window now uses `clamp(((w − 4·ref) · (16 + k)) >> 8, 0, 63)`, which allows
    windows down to 16 counts. The k encoding changed: 128 counts is now k = 16.
  - The full range (k = 0) is identical to D8.3 for every ref (model test).
  - Evidence: `display_options.md` §14. Bench: sweep count and lag in `docs/bench/tft-waterfall.md` v2.
- **D8.3 item 4, TFT side: ready for review** (PR `ws8-scope-frame-tft`, stacked on D8.4).
  - At each sweep start the TFT copies frame 0x21 bytes 0x62–0x64 (ref, k, trace mode) into its
    settings block; 0 means stock behaviour. Settings byte 3 locks build-time values for the
    bench overlays.
  - Trace-mode encoding changed: 0 raw, 1 averaged, 2 peak-hold.
  - Evidence: `display_options.md` §15.
- **D8.3 item 4, MAIN side: blocked on WS7 PR #46** (MAIN `[[section]]`). Planned: replace
  `inc.l #1,er2; inc.l #2,er2` at 0x2F936 with `jsr` to a routine at 0x3E200 that writes
  0xFFB469–0xFFB46B into frame bytes 0x62–0x64 (covers frames 0x21 and 'p'). The RAM bytes
  were checked: no reference; persisted with the menu block; default 0.
- Menu items 155–157 (ref, range, trace) follow WS7's shared menu-extension patch set (item 154
  is WS7's extended TX). Open questions for WS3 are listed in `display_options.md` §10.
- Next: D8.3 item 4, MAIN control of the window through the reserved frame-0x21 bytes
  0x62–0x64 (display and frame side first; menu items 155–157 after WS7's shared
  menu-extension patch set; item 154 is WS7's extended TX). Open questions for WS3 are
  listed in `display_options.md` §10.
- **Scope layouts, S3 prerequisite (MAIN TX flag): ready for review** (PR
  `ws8-tx-status-bit`). `patches/tx-status-bit/` copies 0xFF200B bit 7 into bit 1 of frame
  byte 2 (common-block byte 1), which stock MAIN never sets and the stock TFT never reads
  (census in `analysis/tft/tx_status_bit.md`). Code at 0x3E220 (18 bytes). Bench:
  `docs/bench/tx-status-bit.md` (dummy load only) checks that frame 0x20 keeps flowing in TX.
- **Scope layouts (maintainer decision 2026-12-02):** a tap on the scope cycles four
  layouts: stock, compact, full screen, and full screen compact. In transmit, the full-screen
  states fall back to the stock or compact layout. Menu item 158 sets the power-on state
  (frame 0x21 byte 0x52 bits 1–2). The design is in `analysis/tft/scope_layouts.md`; the
  compact layout credits M0OAI's FT991A-Waterfall-Envy (MIT).
  - **S1: ready for review** (PR `ws8-scope-layout-s1`), `patches/scope-layout/`. A
    hit-area entry over the scope plus a hit-path filter catch the tap inside the TFT and
    cycle a state byte. There is no visible change and nothing new goes to MAIN.
    - The transmit-state source is not verified: frame 0x21 stops during transmit and
      the common block has no transmit bit (§4).
    - Bench procedure: `docs/bench/scope-layout.md`.
  - S2: a data-driven layout engine with states 1–2. It needs WS1's derived-image
    tooling. S3: states 3–4 and the transmit fallback.
  - **One image, two looks (maintainer preference):** Classic (the stock layout and the
    four tap states) and an FTDX10-style New layout. Menu item 159 picks the look
    (frame 0x21 byte 0x52 bit 3). The space budget (`scope_layouts.md` §7.4) fits both
    in the freed frame block with about 29 % margin.
- **Scope layouts, New-layout data (N1): ready for review** (PR `ws8-status-block`).
  `analysis/tft/status_block.md` maps the 81-byte common block (frame 0x20 bytes 1–81) to
  MAIN RAM and to what the TFT draws: TUNER, ATT, IPO/AMP, VOX, HI-SWR, SPLIT, RIT/XIT, tone,
  modes and frequencies have fixed bits; NB, DNR, DNF, NAR/WIDTH, CONTOUR, APF and AGC reach
  the TFT only through the SWAP-key bytes (56–71); LOCK and TX are absent in stock. Also
  checks the New-layout research geometry against stock coordinates.

## Backlog

- **Smaller frequency digits (parked by the maintainer, 2026-12-02).** Findings:
  - The digits are bitmaps: 32×31 for 0–9 (image IDs 19 and 26–34), a 10-px-wide decimal
    point (35), and 22×21 small digits. They are drawn by 0x0C0136AC at literal positions
    (y = 18; x = 45, 79, 113, 146, 157, 191, 225), with w and h passed as literals at every
    call site [verified].
  - There is no scaling and no smaller glyph set in the same style. The 19×21 sub-VFO
    digits are a different style. Smaller digits therefore need our own glyph artwork,
    with all the call-site literals moved.
  - On their own they free no rows: the left label column runs down to y = 57 and has only
    about 10 spare rows [verified; M0OAI reached the same result]. Compacting that column
    gains about 4–5 rows.
  - Revisit with the FTDX10-style layout record (`scope_layouts.md` §7.1, `digits_style`).
- **MAIN: send AGC, NB and DNR to the TFT (backlog, maintainer 2026-12-02).** The New-layout
  tiles show known states first (ATT, IPO/AMP, TUNER, SPLIT or VOX; `scope_layouts.md` §7.5).
  AGC, NB and DNR have no fixed bits in the common block (`status_block.md` §2.5): they reach
  the TFT only as SWAP-key values. A later MAIN patch should add them, for example in spare
  bits or a spare byte of the block, with the same census as `tx_status_bit.md` to show the
  stock TFT ignores the bits. Sources: NB 0xFF206C bit 1, DNR 0xFF2070 bit 4 [verified]; AGC
  per-mode bits 6–4 [inferred]. Not started.
- **MAIN "tile-keys" (needed for tap-to-toggle tiles; design in `scope_layouts.md` §7.5).**
  Stock MAIN has no touch code for TUNER or SPLIT, and reaches ATT/IPO/VOX only through
  user-assigned soft keys or stale F-menu codes (one of which is MOX). The patch points spare
  touch keys 53–57 at existing handlers, with every long/held slot left as `rts` so a hold can
  never tune (`tile_codes.md` §9). Without it the tiles are display-only. Built:
  `patches/tile-keys/` (PR open); its bench run (`docs/bench/tile-keys.md`) waits for a TFT
  that sends codes 5–9.
- **MAIN: PO serially in transmit (needed for the New layout's split needles, §7.8).** Only
  one meter value reaches the TFT (the D/A); PO is not in any frame. Not started.
- **MAIN: send the effective TX MAX POWER (optional, §7.9).** Stock's RF-P bar is fixed at
  100 W full scale. The New layout scales its zones to the band ceiling (100 or 50 W), taken
  from data already in the frame. Scaling to menus 137–140 instead would need MAIN to send
  that byte. Not started, and only if the maintainer wants it.

## Allocations (WS8 sub-registry)

The WS7 registry (`analysis/main/menu.md` §7.3, on the open WS7 branches) gives WS8 the MAIN
free-flash block 0x3E200–0x3EFFF and reserves menu items 155–157. That table is being edited
on four open WS7 PRs, so WS8 does not edit it. It keeps its own sub-allocations here, and WS7
can link to this section.

MAIN code (free flash, block 0x3E200–0x3EFFF):

| range | owner | status |
|---|---|---|
| 0x3E200–0x3E21F | `scope-frame` (#69): writes frame 0x21 bytes 0x62–0x64. Its `[[region]]` declares the whole 0x3E200–0x3E2FF for its evidence, but its section uses 32 bytes | PR open |
| 0x3E220–0x3E23F | `tx-status-bit` (#85): frame byte 2 bit 1 (section uses 0x3E220–0x3E231) | PR open |
| 0x3E240–0x3E27F | `tile-keys` (§7.5): gate stubs for the ATT, IPO and VOX tiles (section uses 0x3E240–0x3E273) | PR open |
| 0x3E280–0x3E2FF | reserved: PO-in-TX (§7.8 N3), TX MAX POWER byte (§7.9) | backlog, not built |
| 0x3E300–0x3EFFF | free | — |

Frame bits and bytes used or claimed by WS8:

| field | owner | status |
|---|---|---|
| frame 0x20 byte 2 bit 1 = TX | `tx-status-bit` (#85) | PR open |
| frame 0x21 bytes 0x62–0x64 = waterfall ref, range, trace | `scope-frame` (#69) / TFT (#62) | PR open |
| frame 0x21 byte 0x52 bits 1–2 (SCOPE LAYOUT), bit 3 (DISPLAY STYLE) | WS7 `menu-display` (#86) for WS8 | PR open |
| frame 0x21 byte 0x52 bit 0 | proposed for the extended-TX indicator (WS7 #53/#74) | not WS8 |
| frame 0x20 byte 2 bit 0 | stock dead path: never set, never reuse (`scope_layouts.md` §7.11) | do not allocate |
| touch codes 5–9 on the main screen (MAIN keys 53–57): 5 ATT, 6 IPO, 7 TUNER, 8 SPLIT, 9 VOX | `tile-keys` (§7.5) | PR open |
| PO byte in TX (candidate: common-block bytes 80–81) | §7.8 N3 | proposed, census not done |

Menu items: 155–157 (waterfall settings) are reserved by WS7 for WS8; 158–159 are WS7 #86 for
WS8.
