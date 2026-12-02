- Done: New-layout scope toggle, design and host model (`analysis/tft/scope_layouts.md`
  §7.13, §7.7 row colour table, §7.11 rows). Needle calibration (§7.8): verified chain from
  the stock meter table T and scale art; TX arcs regenerated at the stock tick positions
  (pins changed); `tests/golden/test_meter_calibration.py`. AGC/NB/DNR decode (#99) with
  provisional status-line badges. The PO needle reads one accessor (`po_step`).
- Next: PR 2 SH-2A code that needs no engine change: the needle routine (stock fill path,
  span tables), then digits, tiles, badges, tag and the status line, each emulation-tested;
  then the New record and scope parts on S3a's split interface.
- Blocked: PR 2 waits for #151 (freed-tail `[[section]]`) and the engine's S3a (split
  mechanism, about 12-07). Open: AGC/NB/DNR placement and the clock (maintainer to decide;
  built to the provisional design). AGC codes and EXT TX bit agreed with WS7 (pending merge). Reusing descriptor/cell
  0x0C37D2A4 is inferred until PR 2's differential emulation against hash-pinned stock
  (maintainer-approved) proves it, with static checks and build diffs as well.
