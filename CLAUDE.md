# FT-991A firmware project: rules for every agent

This repository adds capabilities to the Yaesu FT-991A as small, auditable patches on the
official firmware. It is a **public** GitHub repo (`fregster/FT991-A`). The plan is
`docs/PROGRAM.md`; work is split into workstreams in `docs/workstreams/`. If you were
started as a workstream director, read `docs/workstreams/README.md` and your own brief
before anything else.

## Hard rules (no exceptions)

1. **Never commit firmware, flashers, decoded images or full disassembly.** This covers
   Yaesu files, third-party files and anything derived from them. Short excerpts (a few
   lines) in notes are fine. The `ft991a-guard` pre-commit hook enforces this; never
   bypass it (`--no-verify` is forbidden).
2. **Never execute vendor or third-party binaries** (`.exe`, firmware) on a real CPU.
   Analysis is static, with one exception the maintainer approved (2026-12-02): code from
   the **official Yaesu firmware images pinned by SHA-256** in `known_files.py` may run in
   **our own emulators** in tests (for example to prove a rewrite is bit-identical to stock).
   Third-party firmware is never emulated, and vendor `.exe` tools are never run.
3. **Never flash a radio, and never send CAT commands to a real radio.** Hardware steps
   are written as procedures for the human maintainer to perform.
4. **Develop → `integration` → `main`.** Branch every piece of work from
   `origin/integration` (never from `main`), name it `ws<N>-<slug>`, and open its pull
   request **into `integration`**. `main` is the release branch: it changes only through the
   coordinator's batch pull request from `integration`, so never push to it, never base a
   branch on it and never open a feature pull request into it. A GitHub "new pull request"
   link defaults to `main`, so set the base to `integration` when you hand one over. No
   stacked pull requests (see `CONTRIBUTING.md`). Directors never merge: the maintainer, or
   the coordinating agent acting with the maintainer's authorisation, reviews and merges.
5. **Ported features are reimplemented, never transplanted.** We take algorithms, ideas
   and parameter values from other Yaesu radios and write our own code. No Yaesu code
   goes into this repository.
6. **Evidence rule.** Every claim about firmware in `analysis/` notes is tagged
   **verified**, **inferred** or **unverified**. A firmware patch may rely only on
   verified facts.
7. **Extended TX** exists only as the opt-in, default-off menu item described in
   `SAFETY.md`. Never build an always-on transmit unlock.
8. Never put personal data (names, e-mail addresses, local home paths) in committed
   files.

## Where things are

| What | Where (local only, git-ignored) |
|---|---|
| Official FT-991A firmware: MAIN V02.07, DSP V01.12, TFT V02.00 (each with its updater) | `firmware/ft991a-official/fw-{main,dsp,tfw}/extracted/` |
| Official FT-991A manuals: operating manual, **CAT manual 1711-D**, update guides | `firmware/ft991a-official/docs/` |
| FTX-1 and FTDX10 firmware (porting research) | `firmware/ftx1/extracted/`, `firmware/ftdx10/extracted/` |
| FTDX101 firmware (porting research) | `firmware/FTDX101/` |
| Icom IC-7300 and IC-7300MK2 firmware (comparison research) | `firmware/icom7300/extracted/`, `firmware/icom7300mk2/extracted/` |
| Third-party mods (reference only) | `YaesuFT991ACUSTOM/` |
| Decoded images and disassembly from earlier analysis | `analysis/*/out/` |

The source page for the official files is the FT-991A product page on yaesu.com (Files
tab). The tooling identifies files by SHA-256 (`src/ft991a/known_files.py`), never by
name. Tests that need real firmware find the files by hash under `$FT991A_FIRMWARE_DIR`,
which defaults to the repo root.

## Knowledge base (read before re-deriving anything)

- `analysis/main/NOTES.md`: FT-991A MAIN, Renesas H8SX, `.SFL` codec.
- `analysis/dsp/NOTES.md`: FT-991A DSP, TI C674x: container, DNR (leaky LMS), tunable
  tables.
- `analysis/ftdx10/NOTES.md`: FTDX10. Its IFDSP shares the FT-991A DSP code base
  (function-level comparison is possible), and its MAIN is also H8SX. Also covers the
  newer `.SFL` format and its CRC-32.
- `analysis/ftdx101/NOTES.md`: FTDX101. Its IFDSP is byte-identical to the FTDX10's (same
  DNR); its extra C674x AF DSP runs the RTTY/PSK/CW decoders and AF-FFT, not NR. MAIN is H8SX
  with the FT-991A parameter IDs (two IFDSP links).
- `analysis/ftx1/NOTES.md`: FTX-1. Its DSP is an NXP RT600 / HiFi4, so the code is
  different; the algorithm sources are its FFT Wiener NR, DNF, AGC, contour and APF.
- `analysis/icom7300mk2/NOTES.md`: Icom IC-7300MK2. `.dat` container decoded (autokey +
  LZSS). MAIN is RZ/A1, the FPGA an Efinix Trion T35, and the DSP an ADI SHARC (ADSP-214xx,
  VISA) that we cannot disassemble yet. Its DSP is a port of the original IC-7300's.
- `analysis/icom7300/NOTES.md`: Icom IC-7300. Plain `3wfU` container (LZSS + MD5); DSP is
  a TI C6745 (C674x, AIS image at 0x11800000) and disassembles with our tic6x tools. Holds
  the two-stage short leaky-LMS NR/notch core and the shared tables that prove the MK2 port.
- `analysis/tft/`, `analysis/cat/`: the FT-991A TFT display firmware and the CAT
  catalogue (once merged).
- `docs/adr/`: decisions already made; do not reopen them without a new ADR.

## Working practice

- Quality gates: `uv run pre-commit run --all-files` must pass. That covers ruff ALL,
  mypy --strict, 100 % branch coverage, Semgrep rules, import-linter, gitleaks,
  zizmor/actionlint and the firmware guard. The mutation-score gate runs on push. See
  `CONTRIBUTING.md`.
- Production code lives in `src/ft991a/`. `analysis/` is a lab notebook outside the
  gates; code graduates from it only by being rewritten to the production standard with
  tests.
- Run Python that reads firmware files with `python -I`, and keep scripts separate from
  data.
- Disassemblers (GNU binutils for tic6x, h8300, rx, arm, xtensa) are built outside the
  repo; see `analysis/ftx1/scripts/README_tools.txt` until WS1 ships
  `tools/toolchain/`. Never vendor toolchains into the repo.
- Be candid: report failures, skipped checks and unverified assumptions plainly.
