# WS9: Validation, bench tests and release

## Goal

Make sure nothing reaches users without a written, repeatable, human-run hardware check
and a known rollback. Provide the tools that make those checks fast:
- a CAT client and conformance suite;
- audio capture and metrics;
- a release pipeline that ships tools and patch sets, never images.

## Why

Agents cannot touch the radio. The quality of the bench procedures and tooling decides
how safely and quickly the maintainer can validate every other workstream's output.

## Inputs

- The official update manuals (local docs) for the flash and rollback procedure.
- `analysis/cat/commands.yaml` (documented commands, and dangerous commands to
  deny-list).
- WS5's metrics harness (D5.1) for on-air audio comparisons.
- `SAFETY.md`, `docs/PROGRAM.md` Phase 5.

## Owns

`docs/bench/`, `src/ft991a/cat/` (host CAT client and conformance suite) and its tests,
the release workflow, and the release process documents.

## Depends on

Nothing for D9.1–D9.3.

## Deliverables

| ID | Deliverable | Gate |
|---|---|---|
| D9.1 | **Bench procedure format and the base procedures**: flash MAIN, DSP and TFT; roll back; smoke test; transmit sanity check (power, ALC, spectral purity unchanged); and a results-log template. | Reviewed by the maintainer. Every procedure has explicit stop conditions. |
| D9.2 | **CAT client and conformance suite.** A serial client (optional extra, e.g. `ft991a[cat]` with pyserial, ADR needed: runtime deps were stdlib-only) and a suite generated from `commands.yaml`: read-only by default; set commands restore the previous state; a hard deny-list for dangerous commands. A stock-regression mode records answers and diffs them later. | 100 % tested against a simulated radio. The real-radio run is performed only by the human. |
| D9.3 | **Audio capture and comparison tool**, using WS5 metrics, for A/B runs of DNR off and levels 1–15. | Tested with recorded synthetic signals. |
| D9.4 | **Release pipeline**: semantic-versioned patch sets, release-please changelog, signed tags, build provenance attestation; release assets are tools and patch sets only. | Dry-run release on a tag in a fork or test repo. |
| D9.5 | **Tier A SWR sweep tool** (plan `docs/plans/swr-and-cw-decode.md`) W1: `ft991a cat swr-scan`, stock CAT only, PC-side interlocks, CSV and plot. | CAT simulator tests for every abort path; mutation gate. |
| D9.6 | **Bench round D** (plan `docs/plans/swr-and-cw-decode.md`): `swr-scale` (B0, stock radio, settles the detector law), `swr-protect` (P4), `swr-sweep` (W4), `cw-decode` (C6); dummy load and resistive loads only. | Procedures in `docs/bench/`; `PLAN.md` gains round D; PASS logs. |
| D9.7 | **SWR PROTECT into `main-final`** (plan `docs/plans/swr-and-cw-decode.md`) P5 (maintainer, 2026-12-04: no separate product first). | D9.6 `swr-protect` PASS; ADR 0008 checks. |

## Risks and open questions

- The CAT-over-USB virtual COM port and CP210x driver behaviour differ between operating
  systems. Document them in the procedures.

## Status

- **D9.1 done:** merged in #37. It covers the bench format (`docs/bench/TEMPLATE.md`,
  checked by `tests/test_bench_procedures.py`), the standard safety blocks, the base
  procedures `flash-main`, `flash-dsp`, `flash-tft`, `smoke-test` and `tx-sanity`, and the
  results-log template. WS4's `dnr-v2a.md` was brought into the format; no step changed.
- **D9.2** in two PRs:
  - **Done:** #39 merged ADR 0005 (accepted by the maintainer: pyserial as the optional
    `cat` extra), the layering contract and the lock file.
  - **Done:** #43 merged `src/ft991a/cat/`: the guarded transport with the hard
    deny-list, the simulated radio, the read-only conformance suite generated from
    `analysis/cat/commands.yaml`, opt-in set checks that restore and verify the previous
    value, stock-regression record and diff, and `python -m ft991a.cat`.
- **Bench plan, done:** #101 merged `docs/bench/PLAN.md`, which sequences every
  procedure into one-chip sessions (M1, D1, D2, T1, T2, M2, F1–F3, D3, M3, D4) with
  prerequisites, build commands, decisions, rollbacks and estimates.
  `tests/test_bench_plan.py` checks that every procedure is scheduled, every scheduled
  procedure exists or names its open PR, sessions follow what they need, and every build
  command matches its procedure. No session has been run yet.
- **Issue #51, in review** (#107): the client may send the plain reads `YI;` and `YX;` of
  registered vendor commands
  (`src/ft991a/cat/vendor.py`, kept in step with `docs/cat/vendor-commands.md` by a test);
  every other vendor form stays refused. The suite probes each vendor read after the
  documented reads (`?;` = not in this build, skipped), and `diff` leaves them out unless
  `--include-vendor`. New procedure `docs/bench/cat-conformance.md`, scheduled in M1 and M2.
- **D9.4 part 1, in review** (#106): ADR 0008 (accepted by the maintainer, 2026-12-02) designs the
  release bundle. `src/ft991a/release.py` and `ft991a release check | bundle | build` add
  the tooling, `release/products.toml` lists three candidate products (dnr-v2a,
  scope-spans, tft-waterfall), and `docs/release/README.md` is the user guide. Every
  candidate is blocked until its bench log says `Result: PASS`. A local dry run built
  every candidate from a reproducible bundle and the real stock files, to the pinned hashes.
- **D9.4 part 2, in review** (#110, stacked on #106):
  `.github/workflows/release.yml` (release-please, GitHub-signed tags, wheel, bundle of
  the ready products, `SHA256SUMS`, provenance attestations before upload; dormant unless
  the repository variable `RELEASES_ENABLED` is `true`, and never runs in the firmware
  repository), the release-please config, `ft991a release bundle --ready`, and
  `docs/release/DRY-RUN.md`. The procedure is for the dry run in the private, empty
  `fregster/FT991-A-release-test`.
- Next: the dry run itself, after #110 is merged and reviewed; its log goes in
  `docs/release/logs/`. Then D9.3 (audio capture, using WS5's merged metrics).
- Blocked: no product can ship before its bench run. M3/D4 (`dnr-v2b` phase 2) need a
  bench procedure for WS7's MAIN image (#94). Extended TX cannot be released before WS8's
  TFT indicator (#53) has a procedure.
