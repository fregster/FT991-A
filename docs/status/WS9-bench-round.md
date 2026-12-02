- In review: the bench is one round (maintainer decision): A stock, B release 1, C final,
  one session per chip each, one merged checklist per image (`docs/bench/round-*.md`,
  `docs/bench/PLAN.md`). 9 flashes for the whole round; C flashes TFT first and MAIN last,
  so extended TX only goes in with the TFT indicator in the radio.
- `release/products.toml`: release 1 (`main-bundle`, `dsp-bundle`, `tft-bundle`) and final
  (`main-final`, `dsp-final`, `tft-final`), each gated on `round-a-stock` and its own
  round checklist. Single-feature and release-2 products are gone (never flashed in the
  round). Final pins are from the parts merged so far; PLAN.md lists the parts still to land.
- Found: a patch set with `[[generated]]` images (`new-layout`) cannot be built from a
  release bundle: `release.build_product` passes no fonts and bundles cannot carry font
  files. `tft-final` leaves `new-layout` out until WS9 adds that.
- D1 sign-off and the M1 and T1 flashes count as smoke evidence only (`round-a-stock`).
- Next: rerun the D9.4 dry run once #163 merges.
