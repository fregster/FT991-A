# ADR 0004: DSP reference models live in `lab/`, outside the production package

- Status: proposed
- Date: 2026-12-01

## Context

WS5 builds host reference models of the radio's DSP algorithms (the stock and FTDX10
leaky-LMS DNR, an FFT Wiener noise reduction, and later DNF, AGC, contour and APF),
synthetic test signals and a metrics harness. The models are the specification that the
C99 kernels (WS5 D5.4) and the C674x integration (WS6) are tested against.

The WS5 brief placed the models in `src/ft991a/models/`. That package is under the
production gates of ADR 0002 and ADR 0003: a standard-library-only runtime, 100 % branch
coverage, a mutation-score ratchet, and import-linter layers. The models need:

- **float32 arithmetic with a stated rounding order**, so that they match the C674x
  (`mpysp`/`addsp`) and the future C kernels. The standard library has no float32 type;
  emulating it with `struct` round trips is slow and easy to get subtly wrong.
- **Throughput.** One evaluation runs 128-tap LMS filters over minutes of 12 kHz audio,
  for three parameter sets, fifteen levels and several signals.
- **FFTs, spectra and filters** for the metrics and the Wiener model.

Options considered:

1. **Pure Python in `src/ft991a/models/`.** Keeps every gate, but is about 100× slower,
   needs a hand-written FFT and float32 emulation, and adds code to the shipped package
   that no user of the CLI runs.
2. **numpy as a runtime dependency of `ft991a`.** Breaks the stdlib-only runtime decision
   of ADR 0002 for code users never need. Rejected.
3. **A separate lab package in `lab/` with numpy as a dev-only dependency group.**

## Decision

Option 3.

- `lab/ft991a_lab/` is a separate, unpublished package (the wheel still contains only
  `src/ft991a`). Its tests live in `lab/tests/`.
- **numpy** is the only new dependency, in a dev-only `lab` dependency group, installed by
  default for development (`[tool.uv] default-groups`). pip-audit covers it (it audits all
  groups). scipy is not used; the few filters the lab needs are written out, which also
  keeps their float32 behaviour explicit.
- numpy's declared licence is `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` (the
  extra terms cover code it vendors). Zlib and CC0-1.0 are not on the dependency-review
  allowlist, so the workflow exempts `pkg:pypi/numpy` by name instead of widening the
  allowlist for every dependency. **This is a licensing decision for the maintainer**: the
  alternative is to add Zlib and CC0-1.0 to the allowlist. Neither affects the published
  package, which does not depend on numpy.
- **Gates for `lab/`:** ruff (all rules), ruff format, mypy `--strict`, and a separate
  pytest session (pre-commit hook `pytest-lab`) with **100 % branch coverage of
  `ft991a_lab`**. Metrics are tested against known answers; models are tested against
  documented behaviour of the firmware.
- **Not applied to `lab/`:** the mutation-score ratchet (it is configured for
  `src/ft991a` and would multiply CI time on numeric code) and the Semgrep byte-order
  and no-file-write rules (the lab parses no firmware and its report generator writes
  files by design).
- A new import-linter contract forbids `numpy` and `scipy` in `ft991a`, so the
  production package cannot pick up the lab's dependency by accident.
- **Graduation rule** (as for `analysis/`): if production code ever needs something from
  the lab (for example a DNR table generator for a WS4 patch set), it is rewritten in
  pure Python into `src/ft991a/` with the full production gates.
- Test signals are generated synthetically at run time from fixed seeds. No recordings
  are committed or downloaded.

## Consequences

- The WS5 brief's `src/ft991a/models/` becomes `lab/ft991a_lab/`.
- Every developer environment installs numpy (about 20 MB). CI test jobs install it too;
  wheels exist for every Python and OS in the matrix.
- Lab code is held to the same static and coverage standard as production code but not to
  the mutation ratchet. Model fidelity rests on known-answer tests and on the C kernels'
  cross-checks in D5.4.
