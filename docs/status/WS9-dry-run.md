- D9.4 dry run, 2026-12-02: **FAIL at step 2**, nothing pushed
  (`docs/release/logs/dry-run-2026-12-02.md`). The firmware guard refuses
  `patches/scope-layout/scope-layout-s2.toml` on integration: six `expected` values spell
  out more than 32 stock bytes (#141; the cap came with #150). The dry-run repository's
  settings and variables are in place.
- Next: repeat from step 2 once that file passes the guard.
