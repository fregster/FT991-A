- Done: New-layout art and host model (`patches/scope-layout/new-layout.toml`,
  `tools/display/new_layout.py`), PR 1 of 2. 13 generated images, pinned. It builds alone and
  with `tft-waterfall`, and preflight T7 passes. Nothing draws the art yet. The VFO-A digits
  use `saira-italic` as a placeholder (about 18 rows) until WS1 vendors a condensed face
  (#156).
- Next: PR 2, run-time drawing on the layout engine: New-layout record and painter
  parameter blocks, needles, digits, tiles, RF-P bar, memory badge and tag, accent; meter
  calibration; bench procedure section.
- Blocked: PR 2 waits for PR #141 (layout engine) and the freed-tail `[[section]]` tooling
  (#151); the condensed VFO-A face (#156); T6 skipping generated pixel data (#157, a
  warning only).
