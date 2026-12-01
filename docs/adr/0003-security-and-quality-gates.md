# ADR 0003: Security and quality gates beyond coverage

- Status: accepted
- Date: 2026-12-01

## Context

ADR 0002 set the baseline: ruff, mypy, 100 % branch coverage and Hypothesis. Coverage
shows that code ran, not that the tests would catch a wrong result. The repository is
public, and its CI handles a token that can read private firmware. Each gate below was
checked to catch what it is meant to catch before it was adopted.

## Decision

### Test strength

- **Mutation testing** (mutmut) runs on every PR. The score must not fall below
  `[tool.ft991a.mutation] min_score` in `pyproject.toml` (93 % at adoption: 760 of 815
  mutants detected). The remaining survivors are error-message wording and equivalent
  mutants (for example `"ascii"` vs `"ASCII"`, or omitted default arguments). The
  threshold only ratchets upwards. The first run exposed about 20 real gaps (boundary
  conditions, and a patch that could insert bytes instead of overwriting them); tests
  were added for all of them.
- **pytest-randomly** (catches tests that depend on running order) and
  **pytest-timeout** (60 s; catches hangs). A Hypothesis `ci` profile runs 1,000
  derandomised examples per property.
- **Golden tests in CI** run against real stock files from a private companion
  repository, through a read-only token held in the `firmware` environment.
  `FT991A_REQUIRE_FIRMWARE=1` turns a missing file into a failure, so the job can never
  pass by skipping.

### Project-specific rules (each with its own tests in `tools/semgrep/`)

- Every `struct` format string must start with `<` or `>`, and every
  `int.from_bytes` / `to_bytes` call must name its byte order. The DSP is little-endian
  and the H8SX is big-endian, so the code must never rely on a default.
- Library code never writes files; only `cli.py` does.
- **import-linter**: layering (`cli`/`guard` → firmware models → codecs → errors), and no
  `socket`, `http`, `urllib`, `ssl` or `subprocess` imports anywhere in the package.

### Supply chain and CI

- Every Action is pinned to a full commit SHA (Dependabot updates the pins). Every
  workflow starts with `permissions: {}` and grants each job only what it needs.
  `persist-credentials: false` is set on every checkout.
- **zizmor** (pedantic), **actionlint** and JSON-schema checks run on the workflows and
  the Dependabot config.
- **CodeQL** (`security-and-quality`, Python and Actions), **OpenSSF Scorecard**,
  **dependency review** on PRs (fails on any severity; licence allowlist), and
  **pip-audit** on the locked dependency set.

### Repository settings (applied through the GitHub API)

- **Ruleset on `main`:**
  - pull requests required; all review threads must be resolved;
  - required status checks;
  - linear history (squash merges only);
  - no force pushes and no deletion of `main`;
  - commit signatures required. GitHub signs squash merges, so commits on `main` are
    signed even when contributors' local commits are not.
- Secret scanning with push protection, private vulnerability reporting, Dependabot
  alerts and security updates.
- The default `GITHUB_TOKEN` is read-only, and Actions may not approve pull requests.
- Workflows from outside contributors need approval before they run.

## Consequences

- PR CI takes a few minutes longer (mutation testing about 1 minute, CodeQL about 2).
- A required approving review is not enforced while the project has a single maintainer,
  because GitHub does not let authors approve their own PRs. Raise it to 1 when a second
  maintainer joins.
- The `golden` job only runs once the private firmware repository and its token exist.
  Until then it passes with a notice, and the golden tests remain a local gate (see
  CONTRIBUTING).
