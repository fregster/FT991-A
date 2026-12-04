# WS9: PLAN parts table, tiles and the menu 158 start state

- In review: PLAN's "Parts still to land" splits the New-layout row into the status line
  (WS8 PR 3a, #219) and the painter (PR 3b), which brings the tiles that send touch codes
  5–9 (the `tile-keys` steps in C-M 5.5); the spectrum-only row becomes the menu 158 start
  state (WS8 PR 4), checked in C-M 5.4.
- Next, after PR 4: lift C-T 5.3's "SPECTRUM ONLY from menu 158 waits for TF" through
  `tools/bench/gen_rounds.py`. MAIN sends the full value 1–5 in frame 0x21 byte 0x52
  (value − 1; bits 1–2 plus bit 4), so the new text must not say "bit 4" alone.
- In review: the final products carry every merged feature. `main-final` gains `cat-ext`;
  `dsp-final` gains `perf-lms` and `perf-idle` (WS2: bit-identical under v2b-noborrow, idle
  safe), so P1 now gates C-D. `tests/test_final_products.py` requires every `patches/*/`
  set to be in a final product or excluded with a reason.
- Next: the DF swap `dnr-v2b-noborrow` → `dnr-v2b-nlms` (after WS2's step-2 PR, `dnr-v2b-nlms`, merges; kernel via #205), with the pin
  WS2 hands over.
