# Security policy

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private reporting instead:
**Security → Report a vulnerability** on this repository. We aim to acknowledge reports
within 7 days.

In scope:

- the `ft991a` tooling: parsers for untrusted firmware files, the encoder, patch
  application and the CLI;
- anything that could make a build produce a different image from the one its patch set
  and manifest describe;
- the CI and release pipeline: workflow injection, token exposure, supply chain.

Out of scope: Yaesu's own firmware and flashers. Report those to Yaesu.

## How this repository is protected

| Control | Where |
|---|---|
| No firmware or flashers in git (content-aware guard) | `src/ft991a/guard.py`, pre-commit and CI |
| Secret scanning (gitleaks locally; GitHub push protection) | `.pre-commit-config.yaml`, repository settings |
| Actions pinned to commit SHAs, least-privilege tokens | `.github/workflows/*`, checked by zizmor and actionlint |
| CodeQL (Python and Actions), OpenSSF Scorecard | `codeql.yml`, `scorecard.yml` |
| Vulnerable or unlicensed dependency blocking | `dependency-review.yml`, `pip-audit` CI job, Dependabot |
| No network or subprocess use in the library; only the CLI writes files | import-linter contract, Semgrep rules in `tools/semgrep/` |
| Protected `main`: pull requests only, required checks, linear history, no force pushes | Repository ruleset |
| Real-firmware tests via a read-only token, never exposed to fork PRs | `golden` job and the `firmware` environment |

See [ADR 0003](docs/adr/0003-security-and-quality-gates.md) for the rationale.
