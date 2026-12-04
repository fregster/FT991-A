- Done: D7.6 (plan P1), SWR PROTECT curve and host model, `src/ft991a/swr_protect.py`
  with `tests/test_swr_protect.py`, PR #248. The curve follows ADR 0013 exactly (12 W
  reflected budget, tail 33/10/5 W at 4:1/5:1/6:1 linear in rho, 5..100 W) in exact
  rational arithmetic; `table()` gives the 101-byte patch table (SHA-256
  `e73570eb…8824cb`, pinned by a golden test). The host model `step()` is integer-only
  (stock rho = 100·min(REF, FWD−1)//FWD, FWD < 10 invalid), with a 5-sample floor-average
  window, fast attack, release only in RX, hold on invalid samples (settle, ATU, ATAS,
  TX-enable off, low FWD) and a trip latch at rho ≥ 80 % for 20 consecutive valid
  samples, cleared only in RX with every PTT source released. Tests: unit, Hypothesis
  properties (including an independent oracle of the dynamics) and envelope scenarios
  (SSB, CW, FM, AM, ATU tune, open feeder, rising SWR). Mutation: 211 of 212 mutants
  killed; the survivor (`<=` to `<` at a tail anchor) is equivalent.
- Assumptions (unverified, bench P4): one model tick = one SWR sample every 10 ms (stock
  10-tick gate, 1 ms tick inferred), so window 5, trip 20 and settle 3 samples; settle
  30 ms is WS3's starting value. The detector law (voltage ratio) is inferred until B0.
- Note for the ADR 0013 table: at 2.33:1 (rho 40 %) the exact cap is 75 W (12 / 0.16);
  the ADR's 74 W comes from floating-point rounding. The table here says 75. At "5.06:1"
  the ADR means rho 67 % (SWR 5.06 rounded), which gives 9 W.
- Note for P2: the window needs about 5 bytes of RAM plus counters (about 9 bytes), more
  than ADR 0013's 4-byte estimate; size it in the F0.5 RAM audit.
- Next: D7.7 (P2 MAIN patch set `patches/swr-protect/`, P3 `SAFETY.md`), after F0.1–F0.4.
- Blocked: P2 waits for WS3 D3.7 (F0.1–F0.4).
