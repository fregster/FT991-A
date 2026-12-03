- D9.4 dry run, 2026-12-02: first run FAIL at step 2 (the guard refused
  `scope-layout-s2.toml`, fixed by #163); second run **PASS** except attestation, which
  a private user-owned repository cannot store (`docs/release/logs/dry-run-2026-12-02-2.md`).
  v0.2.0 in the dry-run repository: three assets, GitHub-verified tag, uv.lock updater verified.
- Decided (maintainer, 2026-12-03): attestation is accepted as unproven. Releases may be
  enabled without a proven attestation run; the first real release checks it
  (`docs/release/DRY-RUN.md`). `ALLOW_UNATTESTED` stays off in the public repository.
