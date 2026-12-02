- In review (#153): release products for every merged user feature, and bundles per chip
  in `release/products.toml`.
  - Release 1, which does not wait for Wiener: `main-bundle` (menu-ext + scope-spans +
    cat-build-id; after M1 and BM), `dsp-bundle` (DNR v2a; after D1, D2 and BD) and
    `tft-bundle` (after T1 and BT).
  - Release 2: `main-bundle-dnr` (adds menu-dsp, requires `dnr-v2b`) and
    `dsp-bundle-wiener` (dnr-v2b-noborrow + params, requires `main-bundle-dnr`).
  - Single features: `dnr-v2b` and `menu-dsp` (each requires the other) and
    `scope-frame` (requires `tft-waterfall`; in no bundle, since nothing is visible until
    menu items 155–157 exist).
  - Each bundle builds from the real stock file with no overlaps, in either patch-set
    order, to its pin (`tests/golden/test_release_bundle_builds.py`).
- New bench procedures: `menu-dsp` (WS7's MAIN image M on its own, which `dnr-v2b`
  step 5.7 needs; unblocks session M3), and `bundle-main`, `bundle-dsp`, `bundle-tft`,
  `bundle-main-dnr`, `bundle-dsp-wiener` (sessions BM, BD, BT, BM2 and BD2 in
  `docs/bench/PLAN.md`). Each bundle needs its own log as well as its parts' logs.
- Watch: open #135 changes the `dnr-v2b` pins, and with them `dnr-v2b`'s and
  `dsp-bundle-wiener`'s `output_sha256`. The golden test fails until they are updated.
- Next: the D9.4 dry run in `fregster/FT991-A-release-test` once this merges.
