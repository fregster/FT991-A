- Done: New-layout scope toggle, design and host model (`analysis/tft/scope_layouts.md`
  §7.13, §7.7 row colour table, §7.11 rows). Needle calibration (§7.8): verified chain from
  the stock meter table T and scale art; TX arcs regenerated at the stock tick positions
  (pins changed); `tests/golden/test_meter_calibration.py`. AGC/NB/DNR decode (#99) with
  status-line badges and the EXT TX clock badge (approved as designed, maintainer, 2026-12-03). The PO needle reads one accessor (`po_step`).
- Done (PR 2, local): the SH-2A needle routine (stock clip/colour/fill calls, inclusive
  rects, emulation-tested); the engine data for SPLIT and SPECTRUM ONLY on S3a's interface
  (`engine_data`); AGC badges on WS7's rx-state-bits codes.
- Next: place the needle routine and data in the freed tail; once S3a merges, the New
  painter blocks, scroll records and kind-3 entries; then digits, tiles, badges, tag and
  the status line, each emulation-tested.
- Bench: `docs/bench/new-layout.md` is the source procedure (meter steps so far, 5.4 the
  inferred hand-back to CLASSIC); WS9 folds it into round C's TFT session (`round-c-tft`).
  PLAN's session N1 is a placeholder until then (WS9 to relax the bench tests).
- Blocked: PR 2 opens after the engine's S3a (split mechanism, about 12-07). AGC codes and EXT TX bit agreed with WS7 (pending merge). Reusing descriptor/cell
  0x0C37D2A4 is inferred until PR 2's differential emulation against hash-pinned stock
  (maintainer-approved) proves it, with static checks and build diffs as well.
