- D9.4 dry run, 2026-12-02: first run FAIL at step 2 (the guard refused
  `scope-layout-s2.toml`, fixed by #163); second run **PASS** except attestation, which
  a private user-owned repository cannot store (`docs/release/logs/dry-run-2026-12-02-2.md`).
  v0.2.0 in the dry-run repository: three assets, GitHub-verified tag, uv.lock updater verified.
- Open: attestation is unproven. The maintainer decides whether to repeat with the
  dry-run repository public for one run before setting `RELEASES_ENABLED` in the public
  repository.
