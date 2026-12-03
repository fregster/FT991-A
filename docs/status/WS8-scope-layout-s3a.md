# WS8 status: scope layout S3a (split-buffer mechanism)

- Done: the split-buffer mechanism of layout_state2.md §15.2, §18: the painter (split k, row map, fill mode 1) moved to the freed tail; the scroll across the join (8-byte scroll records); the hook's extra blit through the idle cell (kind 3). Each proven by emulation against the host model; states 1 and 2 still proven against stock and the c2 model.
- Next: S3b: states 3, 4 and full-screen 5, the TX fallback (#85's TX bit), the full 5-state cycle and the bench procedure.
- Blocked: none (c2 merged as #199).
- Bench: none (nothing visible changes); the L2W pin in docs/bench/scope-layout.md moves with the S2 pins.
