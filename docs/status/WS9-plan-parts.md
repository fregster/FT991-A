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
- In review: the DF swap is folded in after #223. `dsp-final` is `dnr-v2b-nlms` +
  `dnr-v2a-params` + `perf-lms` + `perf-idle` (pin 4d809226…, reproduced from a local
  build; WS2's endorsed set). `dnr-v2b-noborrow` is excluded as superseded. NLMS cannot run
  in C-D (MB sends no mode class), so C-M 5.3 now checks it on CW and data under AUTO.
- Merged #222 and #224: `main-final` keeps integration's `cat-ext` + `cat-dnr` (pin
  b9418483…, reproduced locally), and the menu-158 start-state row leaves "Parts still to
  land" (#222 landed it).
