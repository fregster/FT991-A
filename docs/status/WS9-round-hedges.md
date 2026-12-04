# WS9: round checklists after S3b and New layout PR 2

- In review: the round-C checklists drop the conditions that #213 (scope-layout states
  3–5 and the transmit fallback) and #215 (New layout in TF) have met:
  - C-T 5.3: the duplicate "states beyond state 1" step is merged into the tap-cycle step;
  - C-T 5.5 and C-M 5.8 (New layout), and C-M 5.7 (scope layout in transmit), now always run;
  - their "(or not in TF)" log-row escapes are gone; the tile-keys one stays (tile codes 5–9
    are not in TF yet).
- PLAN "Parts still to land": the scope-layout S2/S3 row is removed; the New-layout row
  now lists only the status line (PR 3a) and painter (PR 3b).
- Edited through `tools/bench/gen_rounds.py`, then regenerated.
