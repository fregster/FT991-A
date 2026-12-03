- In review: release bundles carry the pinned OFL fonts that generated TFT images draw
  with ([ADR 0010](../adr/0010-bundle-carries-fonts.md)), so `ft991a release build` builds
  New layout from a bundle alone.
  - The manifest records each product's fonts as `{name, path, sha256}`.
  - The bundle holds each font at its pinned path, with `OFL.txt` and `README.md`.
  - `release build` accepts only fonts that are pins in the tool, and checks their bytes.
- Interface for WS8: nothing changes for patch-set authors. A `[[generated]]` record names
  a font pinned in `fonts.py`, and the release tooling works out which fonts a product
  needs.
- Verified: the golden test builds `new-layout` and `new-layout` + `tft-waterfall` from a
  bundle made by the release code, to the pins in `patches/scope-layout/new-layout.md`.
  A manual run of `release bundle` then `release build` gave the same hash as
  `ft991a build`.
- Next: add New layout to `tft-final` once its drawing parts land (`docs/bench/PLAN.md`,
  "Parts still to land").
