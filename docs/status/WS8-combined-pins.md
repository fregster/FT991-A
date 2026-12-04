# WS8 status: combined-image pins in one file

- Done: every combined-image pin (patch sets built together on stock) moves to one file, tests/golden/combined_pins.toml, with one sorted line per build in a section per owning test. The ext-tx-label, new-layout, scope-frame, scope-layout, scope-layout-s2 and tft-waterfall golden tests and the bundle test's New-layout builds read it through tests/golden/combined_pins.py. Two pull requests that move different pins now touch different lines.
- Checks: tests/golden/test_combined_pins.py checks the shape (one pin per line, sections and keys sorted, every patch set exists, every section is read by a test) and that release/products.toml agrees wherever both files pin the same build (today tft-waterfall and scope-frame). products.toml stays where it is because the release tooling reads it.
- Not moved: single-set pins that also pin a size (scope-spans, dnr-v2a and similar), and the pins the patch READMEs repeat for people. A README pin that drifts is not tested.
- Bench: none (no image changes; every pin is unchanged).
