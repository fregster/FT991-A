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

## Risks and open questions

- The CAT-over-USB virtual COM port and CP210x driver behaviour differ between operating
  systems. Document them in the procedures.

## Status

- **D9.1** in review (branch `ws9-bench-procedures`): the bench format
  (`docs/bench/TEMPLATE.md`, checked by `tests/test_bench_procedures.py`), standard safety
  blocks, base procedures `flash-main`, `flash-dsp`, `flash-tft`, `smoke-test`,
  `tx-sanity`, and the results-log template `docs/bench/logs/TEMPLATE.md`. WS4's
  `dnr-v2a.md` was brought into the format (header table and Safety section; no step
  changed).
- Next: D9.2 (ADR 0005 for the optional pyserial extra, then the CAT client and
  conformance suite).
