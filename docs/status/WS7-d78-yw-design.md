- Done: D7.8 (plan W2), `YW` SWR sweep command design (PR #267), updated to ADR 0015
  (2026-12-05). The registry gains a **transmits** column: all existing codes are `no`, and
  `YW` is the only `yes` (status reserved). Also done:
  - the `YW` entry with its grammar, reason codes and the twelve-control mapping;
  - the design note `docs/cat/yw-sweep.md`;
  - the grammar and 27 conformance cases (`src/ft991a/cat/yw.py`);
  - a host model of the state machine in the CAT simulator (`yw_sim.py`), with a test for
    every control.
- ADR 0015 changes:
  - a complete sweep with a valid point parks the VFO on the minimum SWR (tie: nearest the
    original frequency, then the lower one); a stopped sweep restores the original frequency;
  - the SWR PROTECT curve always caps the sweep. Reason 36 is dropped, and the model uses
    `ft991a.swr_protect.cap_watts`;
  - RAM is 512 B from 0xFFB500;
  - bench conformance has one entry point, `ft991a.cat.yw_bench.run_yw_bench`. It runs only
    with `docs/bench/swr-sweep.md` and that procedure's dummy-load header. It sends `YW` only
    through `CatClient.send_yw`, which nothing else calls (tested), and never sends `TX1;`.
- Next: D7.9 (`patches/swr-sweep/`), checked against this model, after D7.7 (P2). D7.9 also
  writes `docs/bench/swr-sweep.md` (W4); until it exists the entry point refuses to run.
  WS9 may wire it into the `ft991a cat` command line.
- Blocked: D7.9 does not ship without WS3 D3.8: EEPROM writes during a sweep, and a verified
  hook for any front-panel action.
- Bench: none now.
