- Done: AGC (OFF sent as 4, 0 = no data), NB and DNR state in common-block bytes 35 and 38 for the TFT (`patches/rx-state-bits/`, issue #99), PR #185. Golden test: the hook against stock for every AGC byte value, NB/DNR and four buffer patterns; sources verified in `analysis/main/rx_state.md`.
- Next: D7.3 (YN/YL/YP). The ext-TX indicator bit (fb37 bit 5) is #186.
- Blocked: the TFT tiles that read these bits (WS8).
- Bench: folded by WS9 into `docs/bench/rx-state-bits.md` (standard Safety blocks), with its
  README row; the bench round runs it as `round-a-stock` 5.1 step 7 (A-M) and
  `round-c-main` 5.4 step 4 (C-M).
