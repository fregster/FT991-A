# WS8: Scope, TFT and audio spectrum

## Goal

Improve what the FT-991A can show within its real hardware limits, and add an
audio-spectrum feed for PC software (the FTX-1 AF-FFT idea).

## Why

The FTX-1 and FTDX10 3D spectrum displays need an FPGA, a direct-sampling front end and
an 800-pixel display, so they are **not portable**. What *is* achievable depends on the
FT-991A TFT firmware and the MAIN↔TFT and DSP→scope data paths, which the TFT/CAT
analysis maps.

## Inputs

- `analysis/tft/NOTES.md` (once merged): TFT format and architecture, the scope pipeline,
  and ranked improvement candidates.
- `analysis/ftx1/NOTES.md`: AF-FFT design (Hann window, 512/1024 points, 200 bins in
  0.5 dB steps).
- WS2 (the DSP scope FFT feed, cycle budget) and WS3 (MAIN↔TFT protocol, CAT).

## Owns

`analysis/tft/` (after merge), `patches/scope-*/`, `patches/tft-*/`, and a host viewer
under `src/ft991a/viewer/` (or a separate package; decide in an ADR).

## Depends on

The TFT/CAT analysis merged; WS2 D2.4; WS3 D3.1 and D3.3; WS7 D7.1 (CAT namespace).

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D8.1 | **Feasibility and selection.** Rank the scope improvements by user value, effort and limiting factor (link bandwidth, TFT CPU, DSP budget), and pick at most three. | Maintainer agrees the selection. |
| D8.2 | **Audio-spectrum over CAT.** The DSP computes AF bins (reusing its FFT), MAIN relays them through a vendor command, and a host viewer draws a spectrum and waterfall. | Host tests with simulated data. Bench test. CPU budget respected. |
| D8.3 | **The selected scope and TFT improvements**, built as patch sets. | Per-item gates set in D8.1. |

## Risks and open questions

- The TFT firmware may have its own update path and checksum. Patching it is a separate
  risk class with a separate rollback, so the bench procedure must cover it.

## Status

- Waiting on the TFT/CAT analysis. Next: D8.1.
