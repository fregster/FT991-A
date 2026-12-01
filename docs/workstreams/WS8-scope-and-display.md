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

## Risks and open questions

- The TFT firmware may have its own update path and checksum. Patching it is a separate
  risk class with a separate rollback, so the bench procedure must cover it.

## Status

- TFT/CAT analysis merged (`analysis/tft`, `analysis/cat`). Next: D8.1.
