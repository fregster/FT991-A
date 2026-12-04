# WS8 status: menu 158 start state (PR 4)

- Done: the Classic layout state follows menu 158 (values 1-5 from frame 0x21 / 'p' byte 0x52 bits 1-2 and 4, sent by WS7's `menu-display`). The TFT sets it on receipt, in the two scope-byte copies of the receive routine, whenever the value changes (the first frame after power-on counts), so it applies at once, survives a power cycle and leaves taps alone until the next change; NEW (159) never touches it. Proven by differential emulation for every byte-0x52 value (`tests/golden/test_scope_start_state.py`); each repurposed pool word has one reader. Corrected the unbacked "no scope before the first 0x21" row in `scope_layouts.md` (no merged code relied on it). S2 combinations and `tft-final` re-pinned; bench rounds regenerated.
- Next: none for PR 4; the New layout's own power-on sub-state from 158 = 5 is New-layout work.
- Blocked: none.
- Bench: `scope-layout` 5.10 (run in C-M 5.4 item 1, needs MF). The 5.6 power-on check now names its condition (menu 158 at 1, or no `menu-display`).
