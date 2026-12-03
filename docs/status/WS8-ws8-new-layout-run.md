- Done: New-layout scope toggle, design and host model (`analysis/tft/scope_layouts.md`
  §7.13, §7.7 row colour table, §7.11 rows). Needle calibration (§7.8): verified chain from
  the stock meter table T and scale art; TX arcs regenerated at the stock tick positions
  (pins changed); `tests/golden/test_meter_calibration.py`. AGC/NB/DNR decode (#99) with
  status-line badges and the EXT TX clock badge (approved as designed, maintainer,
  2026-12-03). The PO needle reads one accessor (`po_step`).
- Done (PR 2): the meter hook (arcs and split needles, §7.8) and the VFO-A digits hook
  (Saira Semi Condensed Italic 30 px/em, #169, one image per character; §7.5), both
  emulation-tested against the model and falling back to stock with 159 = CLASSIC; the
  engine data for SPLIT and SPECTRUM ONLY on S3a's interface (`engine_data`).
- Next (PR 2, when #206 and #211 merge): WS9's generated round files, tft-final with
  new-layout and its pin, the full tft-final golden test. Then PR 3a: the status line and
  its badges; PR 3b: painter blocks, scroll records, kind-3 entries, the toggle, tiles,
  memory tag and TX parity.
- Bench: `docs/bench/new-layout.md` is the source procedure (5.4 the inferred hand-back to
  CLASSIC, 5.5 the digits); WS9 folds it into round C's TFT session (`round-c-tft`).
- Open: reusing descriptor/cell 0x0C37D2A4 is inferred until differential emulation
  against hash-pinned stock proves it. What the stock blit draws for our keyed glyphs on
  the real screen is unverified until the bench.
