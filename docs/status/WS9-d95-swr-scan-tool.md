- Done: D9.5 (SWR plan W1), the tier A SWR scan host tool, PR (this one).
  `python -m ft991a.cat swr-scan` (`src/ft991a/cat/swr_scan.py`): stock CAT only, one
  key-up per point, PC-side interlocks (read-only preconditions including TX TOT 1-3 min,
  user-named band, 5-10 W AM/FM read back, 60 s cap, per-point timeouts, abort on any
  anomaly, `TX0;` on every exit path and signal, restore after receive is confirmed),
  invalid points never given an SWR, CSV and text plot. `CatClient.key()` is the one
  keying path (ADR 0014, **proposed**: the maintainer accepts it or asks for changes).
  `TxSimulatedRadio` models TX, `FA` refusal in TX, stale meters, `RM5`/`RM6`/`RI0` and
  power clamping. Verified against the simulator only; 100 % branch coverage.
- Bench: new procedure `swr-scale` (plan B0, stock radio, 5 W into 50/100/150/300 Ω).
  Added to `docs/bench/README.md` (feature table) and to PLAN.md's sessions outside the
  round as `B0`, because `tests/test_bench_plan.py` requires every procedure to be
  scheduled and round D does not exist yet. Move it to round D when the plan adds it.
- Next: B0 on the bench (maintainer); then set `DEFAULT_PO_MIN` and the scale from its
  log, and drop "provisional" once the scale is verified.
- Blocked: the scale, the PO threshold and settling are unverified until B0. ADR 0014
  needs the maintainer's decision.
