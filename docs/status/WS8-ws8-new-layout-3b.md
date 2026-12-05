- Done (PR 3b, the New layout's scope; `scope_layouts.md` §7.13, `layout_state2.md` §13,
  §20):
  - Engine with 7 state indices (Classic 0-4, New SPLIT 5, New SPECTRUM ONLY 6): the NEW
    index (bit 3 of 0x0C31CFC9), the tap rule (NEW toggles 0 <-> 4, nothing in TX), the
    forced path, menu 158 in both styles. The New indices have their own tables in
    Classic's reserve, derived from `new_layout.engine_data` [verified by emulation].
  - Frame: hook kind 6 calls our frame routine in place of the frame blit; it saves the
    whole drawing context (its own 684-byte area 0x0C0D5A00, read back) and draws the
    accent outline and SPLIT's divider through the stock fill. Equal to the model pixel for
    pixel, both sub-states, every accent [verified by emulation].
  - Row colours: rebuilt every sweep by a routine the painter calls at column 0 of a New
    block, from the waterfall's own palette and window; the stock 29-step mapping (floor,
    not round) without `tft-waterfall` [verified by emulation, every v and menu 118 value].
  - Frequency markers: the RX (152) and TX (167) lines are drawn over the New spectrum
    from lines derived at 40 and 113 rows, through a cell map as Classic states 3-5 do
    [verified by emulation against the model]; Classic's marker routine is pinned by a
    `markers` digest from before 3b.
  - History clear deferred to the next sweep (pad flag 0x0C001B86), once per toggle;
    Classic never sets it or runs the sweep.
  - Classic unchanged: digests of the engine before 3b (blits, meter, bar rows, taps, start
    state, path); S1 alone taps as before; one intended change, every state byte of 5 or
    more taps to 0.
- Bench: `docs/bench/scope-layout.md` 5.11 (New scope) and the Classic-unchanged stop
  condition; needs a MAIN with menu-display for menu 159.
- Next (3c): tiles with tap-to-toggle, the memory tag, the §7.11 TX parity rows.
