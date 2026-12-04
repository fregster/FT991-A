# WS8 status: scope layout S3b (states 3, 4 and 5-full; transmit fallback)

- Done: states 3, 4 and full-screen 5 (layout_state2.md §19): the 106-row frames and 104-row centre lines derived from stock, the split 104-row SPECTRUM through the idle waterfall cell, state 4's 74-row waterfall with its tail in C, the mode-gated scroll (moved to the freed tail), the hidden meters (hook kind 4, bar-zone clear on row 205 only), the transmit state map (states 3/4 draw as 1/2 in TX, state 5 in state-1 geometry with SPECTRUM forced) the full tap cycle 1 → 2 → 3 → 4 → 5, and per-state tap areas (states 3-5 the whole frame, states 1-2 and transmit stock's; maintainer decision 2026-12-03). All proven by emulation against stock and the host models.
- Next: bench run; then the menu-158 start state (WS7 #159).
- Blocked: none for the merge (c2 #199 and S3a #206 merged). The transmit fallback needs MAIN's tx-status-bit (#85) on the radio.
- Bench: docs/bench/scope-layout.md 5.8 (states 3-5, receive) and 5.9 (transmit; Needs first: tx-status-bit #85 PASS with frame 0x20 flowing in TX). 5.9 is scheduled by WS9 as round-c-main 5.7 (session C-M).
