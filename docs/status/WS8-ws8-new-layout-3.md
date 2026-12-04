- Done (PR 3a): the New-layout status line, from the stock sub-display literal 0x0C008BEC
  (five `jsr/n` readers, verified; rule P0 gate, then the 159 style test). It overdraws
  after the stock routine, then restores the whole 684-byte drawing context from a save area
  at 0x0C0D5D00 (the stock fill does write the context: ctx + 50; `layout_state2.md` §22). Content: the accent
  rule, RF/MLT, the 32-segment bar with zones, AGC/NB/DNR badges (hidden in memory states,
  where the VFO-B text shows), HI-SWR, tone and REC/PLAY, VOX, GPS, and the clock or
  magenta EXT TX. Text comes from a mask font painted with stock fills, emulation-tested
  pixel for pixel against the model. `ext-tx-label` is untouched.
- Next (PR 3b): painter blocks, scroll records, kind-3 entries through 0x0C37D2A4 (reuse
  still inferred; differential emulation first), the SPLIT / SPECTRUM ONLY toggle, tiles
  with tap-to-toggle in the same hook, the memory tag, and TX parity. Free space:
  0x0C0CCD20-0x0C0D5CFF.
- Open: the back buffer is inferred (bench 5.6 step 7 watches for flicker). The fill
  count per redraw is unverified for speed. That the loaded image is writable (the
  context save area) is inferred, as for the scope state byte; the hook leaves the stock
  sub display if it is not.
