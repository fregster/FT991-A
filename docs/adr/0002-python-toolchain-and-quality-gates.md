# ADR 0002: Python toolchain and quality gates

- Status: accepted
- Date: 2026-12-01

## Context

Firmware tooling must be exactly right: an encoder bug produces a bad image that is
flashed onto real hardware. The reverse-engineering scripts that bootstrapped the project
(`analysis/*/scripts`) were exploratory, untyped and untested.

## Decision

- **Python ≥ 3.12, standard library only at runtime.** No third-party runtime
  dependencies, so the supply-chain surface is small.
- **uv** for environments and a committed lockfile (`uv.lock`). CI installs with
  `--locked`.
- **ruff with `select = ["ALL"]`**: any rule that is ignored is listed with a reason in
  `pyproject.toml`. ruff also formats the code.
- **mypy `--strict`** over both `src` and `tests`.
- **pytest with `--cov-fail-under=100` (branch coverage)**. Warnings are errors, and
  markers and xfails are strict.
- **Hypothesis property tests** for every codec: encode/decode round-trips, and checks
  that patching changes only the target bytes.
- **Golden tests** against the real stock files, run locally. They assert byte-exact
  re-encoding and, as an end-to-end check of the patch engine, reproduce the known
  third-party images from stock.
- **pre-commit** runs the same gates locally as in CI: pre-commit-hooks, gitleaks, ruff,
  mypy, pytest and the firmware guard.
- **CI** on Linux (Python 3.12–3.14) and Windows. macOS was dropped (2026-12-01): it is the
  maintainer's development platform, where pre-commit runs everything, and hosted macOS runners
  stalled repeatedly. Dependabot keeps actions and dependencies up to date.
- Production code lives in `src/ft991a`. `analysis/` stays a lab notebook, outside the
  gates. Code moves out of `analysis/` only by being rewritten to this standard.

## Consequences

- The coverage requirement forces defensive branches either to be tested or to be
  removed as unreachable.
- DSP and H8SX code written in later phases (C or assembly) will need its own gates
  (warnings as errors, host-side unit tests, static analysis). See `docs/PROGRAM.md`.
