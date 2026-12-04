# WS5: DSP algorithm lab

## Goal

Build, measure and harden the signal-processing algorithms **on the host** before
anything touches the radio:
- reference models in Python;
- a metrics harness;
- portable C99 kernels, unit-tested against the models.

The first target is the FTX-1-style FFT Wiener noise reduction (DNR v2 stage B). After
that come the auto-notch, AGC, contour and APF upgrades.

## Why

There is no C674x emulator in the loop, so correctness has to be established on the host.
WS6 then only has to prove that integration is faithful.

## Inputs

- `analysis/ftx1/NOTES.md`: FFT Wiener / MMSE-type NR (512-point frames, 50 % overlap,
  noise PSD smoothing 0.99, a-priori SNR smoothing 0.98, level = wet/dry blend); DNF
  (128-tap predictor with its step size scaled by input level, band-limiting pre-filter,
  1 s fade-in); AGC (32-sample RMS, instant attack, linear-in-dB decay); contour (peaking
  biquad); APF (three cascaded bandpass sections).
- `analysis/dsp/NOTES.md` and `analysis/ftdx10/NOTES.md`: the stock and FTDX10 leaky
  LMS DNR.
- `analysis/icom7300mk2/NOTES.md`: Icom IC-7300MK2. Its DSP is an ADI SHARC that cannot
  be disassembled yet; it is a port of the original IC-7300 DSP.
- `analysis/icom7300/NOTES.md`: Icom IC-7300 (C674x). Two-stage ~23-tap leaky LMS with a
  ±0.999995 weight clamp, leak 0.999995 and step presets 0.05 / 0.16–0.35. Lab inputs: test a
  weight clamp on the DNR model and a short fast stage ahead of the 128-tap LMS.
- The audio rate is very likely 12 kHz (WS2 D2.1 confirms it).

## Owns

`lab/` (Python reference models in `lab/ft991a_lab/`, signal generation, metrics, reports
and their tests), `dsp/kernels/` (C99 sources, headers and host tests). It also owns the
`lab` dependency group in `pyproject.toml` (numpy; dev-only, via a shared-file PR). The
models moved from `src/ft991a/models/` to `lab/` by ADR 0004.

## Depends on

Nothing.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D5.1 | **Metrics harness and test signals.** Synthetic, licence-clean test signals: voice-like SSB, CW, AM carrier, white, pink and impulsive noise, fading. Metrics: SNR gain, segmental SNR, log-spectral distance, convergence time, residual-tone ("watery") indicator, and a stability check at full-scale input. | Tests on the metrics themselves, with known answers. |
| D5.2 | **Stock and FTDX10 LMS DNR models** (float32, matched to the disassembly), plus an evaluation of stock vs third-party vs FTDX10 parameters. | Reproduces documented behaviour. Report in `lab/reports/`. **Feeds the WS4 gate.** |
| D5.3 | **Wiener NR reference model**, tuned for 12 kHz, with a monotonic mapping from DNR 1–15 to strength and a CPU and memory estimate. | Beats the FTDX10 LMS on the metrics without artefact regressions. No divergence by construction. |
| D5.4 | **C99 NR kernel**: fixed sizes, no heap, float32; FFT from a small portable implementation (or one shaped for TI DSPLIB later). | Host tests match the model within stated tolerances. `-Wall -Wextra -Werror`, clang-tidy, cppcheck, ASan/UBSan, 100 % line coverage. Cycle estimate for the C674x. |
| D5.5 | **DNF, AGC, contour and APF models and kernels**, in value order. | Same gates as D5.3/D5.4, each. |
| D5.6 | **CW decoder lab** (plan `docs/plans/swr-and-cw-decode.md`) C1: test signals (noise, QSB, 15–40 WPM, hand-sent jitter, off-pitch, QRM), host model, metrics (CER against SNR, false characters per minute, acquisition). | Gates frozen before tuning and met on held-out sets; maintainer decides to build. |
| D5.7 | **CW decoder C kernel** (plan `docs/plans/swr-and-cw-decode.md`) C2, under ADR 0007. | Host identity with D5.6; ≤ 6k cycles per block; ≤ 3 KB code (WS10 reviews). |

## Approach notes

- Models are the specification. Keep them small and readable, with the papers they
  follow cited in docstrings.
- Add the C gates to pre-commit and CI through a shared-file PR (clang-format,
  clang-tidy, cppcheck, ctest).

## Risks and open questions

- The FTX-1 gain-function details (window, floor) are not fully recovered. Treat them as
  design choices we own, not something we must match.

## Status

- Lab infrastructure (ADR 0004: models in `lab/`, numpy `lab` group, `pytest-lab` hook):
  PR "chore(lab)", ws5-lab-infra. Must merge before D5.1.
- **D5.1 done** (PR, ws5-metrics-signals): `lab/ft991a_lab/signals.py` (voice-like SSB,
  CW, AM carrier, white, pink and impulsive noise, Rayleigh fading; all seeded and
  synthetic) and `lab/ft991a_lab/metrics.py` (aligned SNR and SNR gain, segmental SNR,
  log-spectral distance, convergence time, kurtosis-ratio residual-tone indicator,
  full-scale stability check), each with known-answer tests.
- **D5.2 done** (PR, ws5-dnr-models): `lab/ft991a_lab/dnr_lms.py` (float32 stock,
  third-party, FTDX10-tables-unscaled, stage A and FTDX10-native models matched to the
  disassembly), `lab/ft991a_lab/dnr_eval.py`, and `lab/reports/d5.2-dnr-lms-evaluation.md`
  with generated tables in `d5.2-dnr-lms-results.md`. Verdict: without the -10 dB input
  scaling the FTDX10 tables diverge at full scale, as stock does, with no more headroom
  where the tables differ; the wrapper adds about 10 dB. No LMS variant, stock included,
  survives full-scale input, so the WS4 gate needs a maintainer decision (relative gate
  proposed). DNR facts for WS2: issue #31.
- **D5.3 done** (PR, ws5-wiener): `lab/ft991a_lab/wiener.py` (512/256 STFT Wiener NR,
  SPP noise tracker, decision-directed SNR, level 1-15 mapped to a -3..-15 dB floor;
  no divergence by construction; about 1.1 Mcycles/s and 18 KB estimated),
  `lab/ft991a_lab/wiener_eval.py` and `lab/reports/d5.3-wiener-nr.md`. It beats stage A
  on speech in white, pink and fading noise with far less residual-tone noise and is
  level-independent. It is behind on impulsive noise, attenuates steady carriers with
  the noise, and has a higher log-spectral distance (a listening check is needed).
- **D5.4 done** (PR, ws5-wiener-c; gates in the separate shared-file PR #45):
  `dsp/kernels/` C99 Wiener NR (no heap, float32, own radix-2 FFT, generated
  bit-exact tables). Build options are 512 or 256 frames, with 1 to 5 work steps per
  48-sample block. It matches the model to 3.6e-7 of peak (512) and 4.5e-5 (256),
  against tolerances of 1e-4 of peak and -90 dB RMS. The default build (512, fully
  spread) is estimated at 36k cycles worst-case per block (2.5 %), with 12.2 KB state,
  4.2 KB tables and 57 ms latency. Unspread is 41 ms; 256 frames give 20 to 24 ms for
  1 to 1.5 dB less gain. Report: `lab/reports/d5.4-wiener-c-kernel.md`.
- **D5.4 modes done** (PR, ws5-wiener-modes, on ws5-wiener-c): the maintainer asked for
  the latency/CPU trade-off as a menu option, so the kernel now has three run-time modes
  in one build: `512` (41.3 ms, 5.6 % worst block), `512_SPREAD` (57.3 ms, 2.5 %) and
  `256` (20.0 ms, 2.8 %), set with `wnr_set_mode()`. A change fades the current block
  out, restarts the kernel in the new mode and fades in after its latency (a cross-fade
  would need two states, which do not fit). Every mode matches the model within the
  D5.4 tolerances, and mode changes are tested mid-stream against a click bound. State
  is 10,204 B and tables 2,216 B for all modes (shared buffers and tables; the power and
  gain arrays are gone). Code is estimated at 7.3 to 9.0 KB, so the build fits WS2's free
  L2 (13,312 + 8,256 B) but tightly; a C6000 compiler build should confirm it.
- **D5.5 DNF model and comparison done** (PR #59, ws5-dnf): `lab/ft991a_lab/dnf.py` (stock
  FT-991A DNF modelled from the disassembly: two 128-tap leaky LMS cancellers at 24 kHz
  that take turns, unnormalised step, ±0.9 clip on the chain even when off; and an
  FTX-1-style normalised LMS), `dnf_eval.py`, `lab/reports/d5.5-dnf.md`. Verdict: worth
  upgrading. The FTX-1-style DNF at 12 kHz notches -53 dB from -50 dBFS up (stock: none
  below -45 dBFS), cancels far less voice (8.4 against 1.3 dB voice SNR), adds no delay
  (stock 10.8 ms) and costs about 18k cycles per block against the stock's 135k, which
  the stock spends even when off. The maintainer approved the kernel (2026-12-02),
  with a run-time speed setting for a menu item.
- **D5.5 DNF kernel done** (PR, ws5-dnf-c): `dsp/kernels/` C99 DNF (12 kHz, 64 taps,
  delay 128, normalised leaky LMS, 1 s fade from dry; run-time speed slow / normal / fast
  = mu 1e-4 / 3e-4 / 1e-3 for a menu item, default normal). It matches the model to
  2.4e-7 of peak (-133 dB RMS) at every speed, including on/off and speed changes
  mid-stream. State is 1,232 B with no tables. Code is 1,504 B with GCC 16.2 tic6x
  (ADR 0007), with no data sections and no library calls. It costs about 40k cycles per
  block when on, from the GCC listing (stock: 135k always). Report:
  `lab/reports/d5.5-dnf-c-kernel.md`.
- **Wiener NR default mode: `512`** (41.3 ms; maintainer decision, 2026-12-02). It is
  `WNR_MODE_DEFAULT` in the kernel and will be the menu default. The GCC tic6x build
  measures 5,248 B of Wiener code (estimate 7.3 to 9.0 KB), so it fits WS2's region B
  alone.
- **D5.5 AGC compared** (PR, ws5-agc): `lab/ft991a_lab/agc.py` and `agc_eval.py`,
  `lab/reports/d5.5-agc.md`. 0x11807A48 is confirmed as the receive AGC (96 kHz INT5
  path, 32-sample blocks: instant attack, 20 ms hang, release exponential in dB towards
  Gmax), and 0x118077A0 is only the level meter. The FTX-1 law (linear-in-dB release, no
  hang) is not better at the same recovery time. Verdict: keep the stock AGC, with no
  kernel. A release change would be a MAIN-side P3 retune (WS3). A quirk (attacks above
  60 dB are undone) is unreachable at default settings.
- **D5.5 contour compared** (PR, ws5-contour; the DNF and AGC entries come with
  #59, #65 and #71): `lab/ft991a_lab/contour.py` and `contour_eval.py`,
  `lab/reports/d5.5-contour.md`. The stock 0x11811E8C/0x11811C00 is a single
  Regalia–Mitra peaking section (K = 10^(dB/20), −40..+40 dB, width 0 → 0.5, tan(x) ≈ x),
  not RBJ. Its bandwidth widens with level (×1.6 from ±10 to ±20 dB), whereas the
  FTX-1's RBJ form keeps it constant. Gain accuracy, cost and change behaviour are
  equal. Verdict: keep the stock, with no kernel. A width remap in MAIN would be the
  lever.
- **Wiener menu decision** (maintainer, 2026-12-02): the menu item is `DNR RESPONSE:
  NORMAL / FAST`. NORMAL is the 512-point unspread mode (41 ms) and the default; FAST is
  the 256-point mode (20 ms). The internal 57 ms spread mode was later dropped
  entirely (maintainer decision, #95). WS7 implements the menu item.
- **D5.5 APF done** (PR, ws5-apf): `lab/ft991a_lab/apf.py` (the stock type-0 band-pass
  of stage 0x1180692C modelled from the disassembly: one bilinear peaking section with a
  pole Q of 30, scaled to unity, then +6 dB; and a WS5 three-section RBJ band-pass),
  `apf_eval.py`, `lab/reports/d5.5-apf.md`. Verdict: keep the stock and build no kernel
  yet. Three sections at the stock's width reject 100 Hz away by 19 dB more, but there
  is no FTX-1 APF to port: FTX-1 0x221288 is a three-section notch, not the APF that
  NOTES records. The stock's role needs WS3. A width menu (f/30 or 50 Hz) is the option
  if wanted later.
- **Wiener NR state split (#95)** (PR, ws5-wnr-split): the state is now two caller-placed
  objects, so Wiener NR and the DNF fit WS2's two cleared regions without the stock DNF's
  RAM: `wnr_state` (core, 6,224 B with GCC 16.2 tic6x; budget 7,020 B next to `dnf_state`
  in region B) and `wnr_buffers` (output ring, 1,152 B; budget 2,040 B in region A),
  linked only by a pointer set in `wnr_init(&st, &buf, mode)`. Before: one 10,204-B
  object. The internal 57 ms `512_SPREAD` mode is dropped (maintainer decision; the menu
  offers only NORMAL = 512 and FAST = 256, now `WNR_MODE_512` = 0 and `WNR_MODE_256` = 1),
  which shrinks the ring from 480 to 288 floats; and the FFT work area now holds the new
  input and the overlap between frames, which removes 512 floats of frame and overlap
  buffers. Output is bit-identical to the pre-#95 kernel in both modes (frozen copy in
  `dsp/kernels/tests/wnr_ref.c`, C and lab tests). Compile-time budget checks are in
  `src/wnr.c`. A local trial link of WS6's `dnr_v2b` image with this kernel and no stock
  RAM fits with 888 B spare in A and 796 B in B (`lab/reports/d5.4-wiener-c-kernel.md`
  §6a). WS6 owns the link script.
- Next: the optional A/B listening set.
