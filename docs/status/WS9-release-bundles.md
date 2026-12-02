- In review: release products for every merged user feature, and one bundle per chip
  (`main-bundle`, `dsp-bundle`, `tft-bundle`) in `release/products.toml`. New products:
  `dnr-v2b` (requires `menu-dsp`), `menu-dsp` (requires `dnr-v2b`), `scope-frame`
  (requires `tft-waterfall`). Each bundle builds from the real stock file with no
  overlaps, in either patch-set order, to its pin (`tests/golden/test_release_bundle_builds.py`).
- New bench procedures: `menu-dsp` (WS7's MAIN image M on its own, which `dnr-v2b`
  step 5.7 needs; unblocks session M3) and `bundle-main`, `bundle-dsp`, `bundle-tft`
  (sessions BM, BD and BT in `docs/bench/PLAN.md`). Each bundle needs its own log as well as
  its parts' logs.
- DSP fallback: if `dnr-v2b` fails, `dsp-bundle` becomes v2a and `main-bundle` drops the
  menus (`docs/release/README.md`); the fallback MAIN image builds but is not pinned yet.
- Watch: open #135 changes the `dnr-v2b` pins, and with them `dnr-v2b`'s and
  `dsp-bundle`'s `output_sha256`. The golden test fails until they are updated.
- Next: the D9.4 dry run in `fregster/FT991-A-release-test` once this merges.
