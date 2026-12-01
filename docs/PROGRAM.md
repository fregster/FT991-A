# Program of work

Goal: add these capabilities to the Yaesu FT-991A as small, auditable patches on the
official firmware (MAIN V02.07, DSP V01.12):

1. **DNR v2:** a stable, level-normalised noise reduction with a deliberate 1–15 curve.
2. **Menu:** user-facing settings for the new DSP features.
3. **CAT:** computer-control commands to read and set those parameters, including live
   tuning without reflashing.
4. **Extended TX (opt-in):** a menu item, off by default, that selects the firmware's
   wider transmit-limit tables (see `SAFETY.md`).

Each phase has an exit gate. A phase is done when its gate is met, not when the code is
written.

## Baseline facts (from `analysis/`)

| | MAIN | DSP |
|---|---|---|
| CPU | Renesas H8SX R5F61653, big-endian | TI TMS320C674x (C6746/C6748 class, inferred), little-endian |
| File | `.SFL`: shifted Motorola S-records, 43-byte rolling key | `.dat`: size, sum32, entry point, then sections |
| Checksum | 32-bit byte sum, 0x00000–0x5FFFF | 32-bit byte sum, offset 8 to EOF |
| Space | ~138 KB of flash free after 0x3D808 (verified to be 0xFF) | ~45 KB of L2 apparently free (headroom unverified) |
| Status | codec verified both ways, golden byte-exact | codec verified both ways, golden byte-exact |
| Stock provenance | verified (official Yaesu download) | **unverified**: so far only seen inside a third-party package; match against a Yaesu download (blocks Phase 3 builds) |

## Phase 0: Foundations ✅

- Repository, licence, safety and scope documents, ADRs 0001 and 0002.
- `ft991a` package: `.SFL` codec, S-records, `MainFirmware` and `DspFirmware` models
  (immutable, verified, patchable within existing layout), SHA-256 pins, CLI
  (`identify`, `verify`, `extract`).
- Gates: ruff ALL, mypy strict, 100 % branch coverage, Hypothesis, pre-commit, gitleaks,
  firmware guard, CI on three operating systems.
- Hardening (ADR 0003):
  - mutation-score gate, pytest-randomly and pytest-timeout, Hypothesis CI profile;
  - Semgrep byte-order and side-effect rules, import-linter layers;
  - SHA-pinned least-privilege workflows checked by zizmor and actionlint;
  - CodeQL, Scorecard, dependency review, pip-audit;
  - golden tests in CI via a private firmware repository;
  - protected `main` ruleset.
- **Exit gate:** all checks green. The golden tests reproduce both stock files
  byte-for-byte, and rebuild both third-party images from stock exactly through the
  patch API.

## Phase 1: Patch definitions and reproducible builds

- A declarative patch format (`patches/<feature>/*.toml`) holding:
  - the base file's SHA-256;
  - a list of `{address, expected, replacement, reason}` entries;
  - optional typed helpers (`f32_le`, `u32_be`, `h8sx_asm`, `c674x_obj`).
- `ft991a build --base <stock> --patch <set>...` writes the image and a **build manifest**
  (JSON: base hash, patch hashes, output hash, tool version).
- Guard rails:
  - refuse any base that is not pinned stock with **verified provenance**;
  - refuse if any `expected` bytes differ;
  - refuse overlapping patches;
  - refuse writes outside known-free regions unless the patch is marked
    `overwrites = "<symbol>"`.
- Builds are reproducible: building twice gives identical output hashes (tested).
- `ft991a diff <a> <b>`: a semantic diff (address, old and new bytes, and the floats or
  instructions they encode).
- **Exit gate:** the stock DNR tables round-trip through a no-op patch set. Every
  failure mode of the guard rails is covered by a test.

## Phase 2: Reverse-engineering infrastructure and maps

- **Toolchain scripts** (committed; the outputs are not):
  - build GNU binutils `tic6x` and `h8300` (H8SX);
  - run Ghidra headless imports for both processors from the extracted images.
- **Annotation database** (`re/symbols/{main,dsp}.toml`): our own names, types and
  comments by address. **Drift tests** check that each annotated function's byte
  signature still matches stock, so every annotation stays tied to the real firmware.
- **Maps to produce**, each tagged verified or inferred:
  - DSP: audio chain call graph, DNR, NB, auto-notch, AGC, filter tables, the **audio
    sample rate**, and the **CPU budget per audio block** (cycle estimate of the chain).
  - MAIN: the menu table structure (`EX` numbering, ranges, storage), the CAT parser and
    dispatch table, the **MAIN↔DSP command channel** (how the DNR level reaches DSP
    0x11832096), the EEPROM settings layout, the region/config byte at 0xFF2005 and the
    transmit-limit table selection logic (needed for the extended-TX menu item).
- **Exit gate:** documented sample rate and spare CPU budget. The channel from a menu
  value to the DSP parameter is traced end to end and verified at three points.

## Phase 3: DNR v2 (DSP)

- **Reference model** (`src/ft991a/models/dnr.py`, NumPy in a dev-only group): a
  float32 reimplementation of the stock leaky LMS, checked against the disassembly line
  by line.
- **Metrics harness:** synthetic SSB voice and CW in white, pink and impulsive noise.
  Measures SNR gain, speech distortion, convergence time, residual "watery" artefacts and
  stability under worst-case input level.
- **Algorithm:**
  - normalised LMS (step size divided by the running input power, with a floor);
  - leakage and step tables designed so levels 1–15 rise monotonically, evenly spaced
    by the metrics, not by hand;
  - retain the fast-start behaviour, but make it level-aware.
- **Implementation:** portable C99 for the DSP routine.
  - It is compiled for the host and unit-tested against the reference model (tolerance
    to the bit level), with `-Wall -Wextra -Werror`, clang-tidy and cppcheck.
  - It is cross-compiled with TI C6000 Code Generation Tools (free download, not
    committed), linked at a free L2 address, and the stock DNR call site is hooked by
    one patched branch.
  - **ADR:** C plus a hook versus hand-written assembly.
- **Verification without hardware:**
  - every patch must keep the DSP container valid;
  - the hooked call site must disassemble as intended;
  - the code-size and cycle budget must fit the Phase 2 numbers.
- **Exit gate:**
  - the model shows level-independent behaviour and no divergence at full-scale input
    for any level;
  - the bench checklist (Phase 5) passes on a real radio for DNR off and levels 1–15,
    compared with stock.

## Phase 4: Menu and CAT (MAIN)

- **CAT first** (easier to test, no UI risk):
  - vendor-extension commands to read and set DNR v2 parameters (mode, level and, for
    tuning, the raw coefficients) and to report the firmware build ID;
  - follows the existing CAT grammar (`XX P1...;`), with no collisions with documented
    commands.
- **Menu:**
  - either reuse existing storage (for example, DNR levels map to v2 profiles) or add
    `EX` items with validated ranges, defaults and EEPROM persistence;
  - preserve the stock behaviour when the value is the default.
- **Implementation:**
  - H8SX code in C (GCC `h8300-elf -msx`) or assembly, in the ~138 KB free flash, called
    from patched dispatch-table entries;
  - parsers and range-checking logic written as portable C and unit-tested on the host.
- **Extended TX menu item:**
  - off by default and stored in EEPROM;
  - patches the stock table-selection check at 0x284F0/0x28502 to read "region allows
    wide limits **or** menu flag set", rather than removing the check as the third-party
    mod does;
  - a confirmation step to enable it, a display indicator while it is on, and CAT read
    access;
  - tests: with the flag off, the limits are byte-for-byte stock behaviour (golden); with
    it on, the selected limits match the documented table.
- **Host-side CAT test suite:** a Python driver plus a scripted conformance test that
  runs against the radio over USB. It checks every new command, every boundary value and
  every documented stock command still behaves the same (regression).
- **Exit gate:** the CAT conformance suite passes on the radio, including the stock
  regression set. Menu values persist across a power cycle. With extended TX off, the
  transmit limits are verified identical to stock on the bench.

## Phase 5: Hardware validation and release

- **Bench checklist** (`docs/bench-test.md`):
  - flash procedure;
  - boot and menu smoke test;
  - receive audio with DNR off and levels 1–15 (recorded, with SNR measured);
  - transmit sanity checks (power, ALC, spectral purity unchanged);
  - CAT suite;
  - 24-hour soak;
  - rollback to stock verified.
- **Releases:** semantic versioning of patch sets, a signed tag, CHANGELOG, and the
  build manifest. Release assets are the tool and patch definitions only, never images.
- **Exit gate:** checklist signed off for the release on at least one FT-991A. Rollback
  tested.

## Cross-cutting

- **Scope:** extended TX only as an opt-in menu item, off by default; no always-on
  unlock; no redistribution of Yaesu or third-party firmware (see `SAFETY.md`, ADR 0001).
- **Evidence rule:** patches may depend only on facts tagged **verified** in the notes.
- **Risks:**

| Risk | Mitigation |
|---|---|
| Bricking during a flash | Stock rollback via Yaesu updaters (confirm the boot-mode recovery procedure in Phase 2); flash one CPU at a time |
| No DSP CPU headroom for NLMS | Measure in Phase 2; NLMS adds about one multiply-add per tap; fall back to tuned tables only |
| No C674x / H8SX emulator for automated testing | Host-compiled C plus reference model; consider a minimal instruction emulator for the hooked routine if needed (ADR) |
| MAIN↔DSP protocol is too constrained for new parameters | Reuse the existing DNR level channel first; extend only when the channel is understood |
| Yaesu releases new stock firmware | Patches pin their base hash; port them by re-running the drift tests |

## Order of work

Phase 1 → Phase 2 (DSP maps first) → Phase 3 → Phase 2 (MAIN maps) → Phase 4 → Phase 5.
DNR v2 needs no MAIN changes, so it can ship first on its own, using the existing DNR
1–15 control.
