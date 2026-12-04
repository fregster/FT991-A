# WS7 status: cat-dispatch (branch `ws7-cat-dispatch`)

- Done: a vendor CAT command table (`patches/cat-ext/`, D7.3 step 1). Both dispatchers search
  8 vendor slots at 0x407C0 after the stock scan fails; PR #198. Empty, it changes no answer. It
  replaces the table relocation planned in `cat_dispatch.md` §6 (#195). The golden test runs
  both real dispatchers for all 113 stock codes and every unknown code against stock.
- Next: YN (0 auto, 1 LMS, 2 Wiener, 3 NLMS) and YL (01–15, the stock DNR level), in slots
  0 and 1. YP stays reserved (deferred).
- Blocked: YN value 3 waits for WS2's ID 0x7B value for NLMS (menu 162 value 3).
- Bench: none of its own; covered by the YN/YL bench run.
- Code space: MAIN 0x40700–0x407FF (code 0x40700–0x40797, table 0x407C0–0x407FF), with
  rows in the `analysis/main/menu.md` §7 free-flash table for it and for `rx-state-bits`
  (0x40600–0x406FF).
