# Coordinator: CI on integration

- Pushes to `integration` now run `ci.yml` (all jobs except the mutation gate, which stays
  on batches into `main`). Before this, only pull requests ran CI, so `integration` itself
  was never tested after a squash merge.
- The Windows test job (`test (py3.14, windows-latest)`) is now a required status check in
  the `integration` ruleset, as it already was for `main`. It was not required before, so
  #211, #213, #215 and #217 merged with it red: `tools/bench/gen_rounds.py` has failed on
  Windows since #211 (path separators). #216 carries the fix.
- CONTRIBUTING.md is updated to match.
