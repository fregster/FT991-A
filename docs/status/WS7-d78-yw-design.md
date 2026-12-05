- Done: D7.8 (plan W2), `YW` SWR sweep command design. Registry **transmits** column (all
  existing codes `no`; `YW` the only `yes`, status reserved), the `YW` entry with its full
  grammar, reason codes and the twelve-control mapping (`docs/cat/vendor-commands.md`), the
  design note `docs/cat/yw-sweep.md`, grammar and 28 conformance cases
  (`src/ft991a/cat/yw.py`), and the host model of the state machine in the CAT simulator
  (`src/ft991a/cat/yw_sim.py`) with a test for every control, including a Hypothesis
  property that only a prepare answered and then echoed at once can key. Registry tests
  (`tests/test_vendor_transmits.py`) check that only `yes` codes describe keying, that the
  client cannot send `YW`, and that no MAIN patch set writes a keying bit or calls a keying
  routine unless its code transmits.
- Next: D7.9 (`patches/swr-sweep/`) against this model, after D7.7 (P2).
- Decisions wanted from the maintainer (flags in `docs/cat/yw-sweep.md`): restore vs
  parking on the minimum (control 9 vs plan W5/C0); refuse vs cap-anyway with SWR PROTECT
  off; how the conformance cases reach the radio (the client refuses `YW`; ADR 0014 says a
  new PC keying feature needs its own decision).
- Open for D7.9 (unverified today): whether the sweep's FA/mode/meter changes reach EEPROM
  (restore after a power cycle); a verified "any front-panel action" hook; the sweep RAM
  needs about 272 B, more than the 256 B row 0xFFB500–0xFFB5FF (overflow proposed at
  0xFFB660–0xFFB6FF).
- Bench: none now. `docs/bench/swr-sweep.md` (W4) is written with D7.9; the `keys`
  conformance cases run only into a dummy load.
