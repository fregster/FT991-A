# WS10 D10.6: waterfall scroll as a ring buffer (stopped at the analysis)

- Done: the code that draws the waterfall buffer 0x0C3146B8 is located and recorded with
  tags (`analysis/perf/NOTES.md` §6.5). In stock, one blitter call in 0x0C01584C draws
  it; the line painter writes it through a row variable that is always 0. The stock
  scroll costs about 33.2k instructions a sweep (SH-2A interpreter).
- Stopped: `scope-layout-s2` hooks both the scroll (pool word 0x0C016004) and the blit
  (pool word 0x0C015AB0), with per-state heights and a split buffer. A separate ring set
  would build cleanly with tft-final yet draw every waterfall state wrong, and fixing that
  means editing WS8's hooks. No patch set was built.
- Decision needed (coordinator): (A) a stock-layout-only set that refuses S2, (B) a head
  per state in WS8's engine, or (C) drop until the bench shows IRQ1 time matters.
  Recommendation: (C).
- Stacked on `ws10-d10.8` (D10.8, not yet merged).
