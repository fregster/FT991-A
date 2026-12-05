# Program of work

Goal: add these capabilities to the Yaesu FT-991A as small, auditable patches on the
official firmware (MAIN V02.07, DSP V01.12, TFT V02.00):

1. **DNR v2:** better noise reduction, delivered in two stages:
   - **A:** the complete FTDX10 parameter set on the existing LMS filter;
   - **B:** an FFT Wiener noise reduction modelled on the FTX-1.
2. **DSP upgrades:** auto-notch, AGC, contour and APF, informed by the FTX-1.
3. **Menu and CAT:** user control of the new features, vendor CAT commands, and live
   tuning from a PC.
4. **Extended TX (opt-in):** a default-off menu item that selects the firmware's wider
   transmit-limit tables (`SAFETY.md`).
5. **Scope and audio spectrum:** improvements within the FT-991A's hardware limits, plus
   an audio-spectrum feed over CAT.
6. **Performance:** bit-identical speedups and idle on the DSP, faster control response,
   and pixel-identical TFT drawing improvements (WS10).
7. **DSP features:** new receive features that use the freed DSP headroom: a
   power-normalised LMS DNR, a three-section CW APF, a Wiener + LMS mode and a manual
   notch (WS11).

The work is split into **workstreams (WS1–WS11)**, each run by a director agent. See
[`docs/workstreams/README.md`](workstreams/README.md) for the index, dependency graph and
rules. Phases below are the program view; workstreams are the execution view. A phase is
done when its exit gate is met.

## What we know (from `analysis/`)

| | MAIN | DSP | TFT |
|---|---|---|---|
| CPU | Renesas H8SX R5F61653, big-endian (verified) | TI C674x, C6746/C6748 class, little-endian | Renesas SH-2A, big-endian (SH7262/7264 class inferred) |
| File | `.SFL`: shifted S-records, 43-byte rolling key | `.dat`: size, sum32, entry point, then sections | `.bin`: raw image at 0x0C000000; no whole-image checksum (8-bit sum per flasher frame) |
| Codec | verified both ways; byte-exact golden round trip | verified both ways; byte-exact golden round trip | — |
| Space | flash from 0x3E000 to 0x5FFFF unused (~136 KB; WS3 D3.6, start-up reads end at 0x3D814) | ~21 KB of L2 unreferenced (WS2 D2.2, inferred); the top 32 KB only if the boot loader leaves L2 cache off (unverified) | — |
| Audio rate | — | **12 kHz** (inferred from FTDX10 constants; WS2 D2.1 confirms) | — |
| Provenance | verified (official download) | verified (official download, 2026-12-01) | verified |

**Cross-radio findings:**

- **FTDX10:** its IFDSP is the same C674x code base as the FT-991A DSP. Functions can be
  compared one to one, and the parameter block maps by a fixed offset. Its MAIN is also
  H8SX. Its DNR is our LMS with retuned tables, a −10/+10 dB input/output scaling, a
  15000-sample fast-start and a slower fade-in. The third-party "DNR backport" is those
  tables, copied incompletely and without the scaling.
- **FTDX101:** its IFDSP is **byte-identical** to the FTDX10's, running on two DSPs (MAIN and
  SUB receiver). So Yaesu's flagship DNR, notch, contour, APF, NB and AGC are the FTDX10 code,
  and stage A already targets them. Its extra **AF DSP** (a third C674x) runs RTTY/PSK/CW
  decoding and encoding and the AF-FFT; it has no NR. MAIN uses the FT-991A parameter-ID map.
  Candidates it adds: a 3-band RX AF tone, built-in CW/RTTY/PSK decoders, per-mode AGC delays.
  See `analysis/ftdx101/NOTES.md` §6.
- **FTX-1:** completely different hardware (RX MAIN, NXP RT600 / HiFi4 DSP, Artix-7
  FPGA). It is useful as an *algorithm* source: FFT Wiener NR, an auto-notch whose step
  size is scaled by input level, AGC, contour and APF.
- **Icom IC-7300MK2** (`analysis/icom7300mk2/NOTES.md`): container decoded and validated.
  Its MAIN is an RZ/A1, its FPGA an Efinix Trion T35, and its DSP an **ADI SHARC**
  (ADSP-214xx, VISA code), replacing the original IC-7300's TI C6745. No open SHARC
  disassembler exists, so its NR/NB/notch algorithms are not yet readable, and its control
  set adds nothing the FT-991A lacks. Its DSP shares about 20 KB of constant data with the
  original IC-7300's, so it is a port of that DSP.
- **Icom IC-7300** (`analysis/icom7300/NOTES.md`): plain container decoded; the DSP is a
  TI C6745 (C674x like ours, IC-7100-derived per Icom) and is readable. Its adaptive core is
  two cascaded ~23-tap leaky-LMS stages with a very weak double-precision leak (0.999995),
  fixed/preset step sizes and a **hard ±1 clamp on every weight**. **Porting candidates
  (ideas only, clean-room):** a weight clamp on the DNR and a short fast LMS stage in front
  of it, both evaluated in the WS5 lab (D5.6). NB and AGC were not located.
- **3D spectrum and waterfall** on the newer radios (FTX-1, FTDX10, IC-7300MK2) comes from
  an FPGA working on the directly sampled signal (drawn on an 800-pixel display on the two
  Yaesus). It is **not portable**.
- **FT-991A scope:** a swept analyser. MAIN steps a synthesiser 201 times per sweep, and
  the TFT samples the detector with its own ADC. Cheap wins: 5/10/20 kHz spans (already in
  MAIN's tables, clamped out by the menu), full ADC resolution, new palettes.
- **CAT:** 113 codes in firmware (91 documented, 7 undocumented with real handlers, 15
  stubs). Several undocumented ones are service commands (identity, EEPROM, calibration,
  region); they are deny-listed, and their details are deliberately not published. Free
  space for vendor commands: the Y\*, W\* and H\* prefixes are entirely unused.

## Phases

### Phase 0: Foundations ✅

Codecs, models, CLI and guard; quality and security gates (ADRs 0001–0003); protected
`main`; golden tests.

### Phase 1: Patch definitions and reproducible builds (WS1)

Patch-set format with expected-bytes guards, `ft991a build` and manifest, typed values,
DSP sections, symbol database with drift tests, newer-format `.SFL` codec, toolchain
scripts.

**Exit gate:** the WS1 D1.1 gate. Every refusal case is tested, builds are reproducible,
and the third-party DNR image is rebuilt from a patch set.

### Phase 2: Maps (WS2 DSP, WS3 MAIN; the TFT/CAT analysis)

**Exit gate:**
- sample rate, free memory and cycle budget verified;
- DNR hook spec verified;
- MAIN→DSP DNR path traced end to end;
- CAT dispatcher and menu structure mapped;
- free code space verified.

### Phase 3: DSP features (WS4 stage A, WS5 lab, WS6 integration)

- **3a: DNR v2 stage A** (WS4). The first user-visible release candidate. The complete
  patch set is merged (`patches/dnr-v2a/`); release waits on the maintainer's bench run.
- **3b: DNR v2 stage B.** Wiener NR from WS5's lab, integrated by WS6. The no-op hook is
  bench-tested first. **Default (maintainer, 2026-12-02):** Wiener for voice modes, LMS
  (stage A) for CW and data, with a menu override.
- **3c: auto-notch, AGC, contour and APF upgrades**, through the same pipeline.

**Exit gate (per feature):**
- the host model shows headroom at least equal to stock at every level on every test signal
  (maintainer, 2026-12-02: stock itself diverges at full scale, so the gate is relative to
  stock), and no artefact regressions;
- the cycle budget is met with margin;
- the bench procedure is passed against stock and logged.

- **3d: performance** (WS10, maintainer selection 2026-12-02): an `lms()` rewrite with
  the stock float operation order (~150k of 1.47M cycles per block), `IDLE` in the DSP
  block wait, draining the DSP command UART each pass, skipping `lms()` while DNR is off
  (the one near-identical item, shipped as its own patch set), a MAIN pass-time
  measurement, and three pixel-identical TFT changes (waterfall ring buffer, dirty-row
  copies, faster painters). Starts with a second pass on the binaries (D10.0).
  **Gate:** identical items are proven bit-identical by translation validation and
  differential emulation, then a bench shadow run; the near-identical item's difference
  is bounded and documented.
- **3e: DSP features** (WS11, maintainer selection 2026-12-02): an NLMS DNR ("stage A+")
  and a three-section CW APF first; a Wiener + LMS "BOTH" mode once WS10's Wiener
  optimisation (D10.9) lands; then an FTX-1-style manual notch. Each is a host model,
  then a kernel proved against the model, then a change to the stage-B image. **Gate:**
  the per-feature gate above.

### Phase 4: Menu, CAT and extended TX (WS7), scope and display (WS8)

**Exit gate:**
- the CAT conformance suite passes on the radio, including the stock regression set;
- menu values persist across a power cycle;
- extended TX is identical to stock when off;
- the selected scope items pass their bench procedures.

### Phase 5: Validation and release (WS9; runs alongside from the start)

**Exit gate:**
- the bench checklist is signed off on at least one FT-991A;
- rollback is tested;
- releases ship tools and patch sets only, with signed tags and provenance.

## Critical path and parallelism

```
now ──► WS1 D1.1 ─────────────┐
now ──► WS2 D2.1–D2.5 ────────┼──► WS4 (DNR v2 A) ──► WS9 bench ──► release 1
now ──► WS5 D5.1–D5.2 ────────┘
now ──► WS5 D5.3–D5.4 ──► WS6 (needs WS1, WS2) ──► DNR v2 B ──► release 2
now ──► WS3 ──► WS7 (CAT/menu/ext TX) ──► release 3
TFT/CAT analysis ──► WS8
firmware access ──► WS10 D10.0 ──► D10.1–D10.4 (with WS6 hook) ──► WS9 bench
now ──► WS11 D11.1/D11.4 (lab, analysis) ──► stage-B image (WS6) ──► WS9 bench
now ──► WS9 D9.1–D9.2 (harness ready before the first patch)
```

WS1, WS2, WS3, WS5 and WS9 can all start immediately and in parallel. WS4 D4.1, WS6 D6.1
and WS7 D7.1 can start now as specs and spikes.

## Cross-cutting

- **Scope:**
  - extended TX only as the opt-in item (`SAFETY.md`);
  - no always-on unlock;
  - no redistribution of Yaesu or third-party firmware (ADR 0001);
  - ported features are reimplemented, never transplanted.
- **Evidence rule:** patches depend only on facts tagged **verified**, machine-checked by
  symbol drift tests where possible.

**Risks:**

| Risk | Mitigation |
|---|---|
| Bricking during a flash | The official updaters can restore stock. Flash one CPU at a time. WS9 procedures have stop conditions. |
| No DSP headroom for Wiener NR | WS2 measures it first. Stage A needs no extra CPU. The FTX-1 estimate is about 1 Mcycle/s at 12 kHz. |
| No emulator for the C674x or H8SX | Host models and C kernels (WS5), a no-op hook bench test (WS6), byte-level golden tests. |
| Parallel workstreams conflict | Path ownership, shared-file PRs, cross-workstream issues (`docs/workstreams/README.md`). |
| Yaesu releases new stock firmware | Patches pin their base hash. Drift tests show what moved. Re-port. |
