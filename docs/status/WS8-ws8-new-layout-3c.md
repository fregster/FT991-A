# WS8 status: ws8-new-layout-3c (New layout PR 3c)

- Done (PR 3c; `scope_layouts.md` §7.5, §7.8, §7.10, §7.11, `layout_state2.md` §20):
  - Tiles: the status hook's band starts at y 54 and draws the four tiles (`_tiles`) in an
    `nl-text-11` mask font (0x0C0CD000, `kind = "bytes"`), equal to the model pixel for
    pixel for every tile state [verified by emulation]. Under NEW the engine's tap routine
    adds the four tile entries (codes 5-8, tile 4 sends 9 for VOX) to table 0 and raises
    its count to 9; Classic puts it back to 5 [verified by emulation; Classic hit grid
    pinned before 3c unchanged]. Codes 5-9 act only with MAIN `tile-keys`.
  - Memory tag: channel badge and large tag (`nl-tag` mask font, 0x0C0CE000) in memory
    states with a channel; non-printable bytes as spaces in model and hook alike.
  - DG-ID: literal 0x0C009C28 (only holder of 0x0C013B86, one `mov.l` + `jsr/n`
    [verified, golden census]) routed to the status hook's entry +4: the DG-ID text in the
    VFO-A box under NEW, stock otherwise.
  - §7.11 TX rows: the meter hook saves the whole context (read back, stock fallback) and
    draws the outer scale name and `PO` / red `PO TX`.
- Not drawn yet (outside 3c): the right-column badges and the VFO-B row digits.
- Bench: `docs/bench/scope-layout.md` 5.11 steps 10-14 and their stop condition.
