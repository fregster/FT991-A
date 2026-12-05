# WS8 status: scope layout piece c2 (state 2 is live)

- Done: state 2 (Compact) selectable; tap cycle 1 -> 2 -> 5. Blit hook v2 (descriptor writes at blit time, cell map, rule P0), 60-byte painter blocks (split 0, fill 0), mode 3 in the model, state-2 painter blocks, 50-row scroll, bar-zone clear hook; tables and the bar-zone hook in the freed tail ([[section]], #151). Proven by differential emulation (tests/golden/test_scope_state2.py and the painter, scroll and path tests). Design: analysis/tft/layout_state2.md §17.
- Next: S3a, the split-buffer mechanism (§15.2).
- Blocked: none once the branch carries #151 and 5-lite.
- Bench: docs/bench/scope-layout.md v5: L2W is now the c2 image (new pin; states 1, 2 and 5 by tap); 5.6 gate is "a tap shows the compact layout"; 5.7 checks state 2 on L2W; the C2W row is gone. WS9's T2 needs the new L2W pin.
