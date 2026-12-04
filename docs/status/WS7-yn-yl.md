- Done: D7.3 step 2, vendor CAT `YN` (DNR engine: 0 AUTO, 1 LMS, 2 Wiener; the menu-162
  setting) and `YL` (DNR level 01–15, an alias of `RL0`) in cat-ext slots 0 and 1
  (`patches/cat-dnr/`, #195). `YN` sets go through the stock `EX162` set path (EEPROM save,
  DSP ID 0x7B); `YL` sets through the stock `RL` handler. Verified in the H8SX interpreter
  on both ports against `EX162` and stock `RL0`. Registry entries now "proposed"; the WS9
  suite probes `YN;` and `YL;`. `main-final` carries cat-ext and cat-dnr (re-pinned).
- Next: YN 3 = NLMS together with menu 162 value 3 (#192), once WS2's NLMS DSP image
  (`ws2-nlms-select`) is on integration. YP stays reserved (deferred).
- Blocked: `YN3;` answers `?;` until then.
- Bench: new procedure `cat-dnr` (row added to `docs/bench/README.md`, which
  `tests/test_bench_procedures.py` requires); it runs inside C-M as `round-c-main` 5.2
  step 6 and is listed under that checklist's Covers.
- Code space: MAIN 0x40800–0x408FF (row in `analysis/main/menu.md` §7.3).
