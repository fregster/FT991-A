# ADR 0015: SWR sweep amendments: park on the minimum, the curve always applies, bench conformance may send `YW`

- Status: accepted (2026-12-05, maintainer)
- Date: 2026-12-05
- Amends: [ADR 0012](0012-vendor-commands-that-transmit.md) controls 2 and 9, and
  [ADR 0014](0014-cat-client-keys-only-for-the-swr-scan.md) (who may key over CAT).

## Context

The `YW` design (WS7 D7.8, `docs/cat/yw-sweep.md`) found four points that ADR 0012 and
ADR 0014 do not settle. The maintainer decided them on 2026-12-05:

1. ADR 0012 control 9 restores the frequency after a sweep. The plan also proposed parking
   the VFO on the minimum-SWR frequency (W3/C0). The two conflict.
2. ADR 0012 control 2 caps sweep power by the SWR PROTECT curve, but does not say what
   happens when SWR PROTECT is turned off. The D7.8 design refused to sweep in that case.
3. The sweep needs about 272 B of RAM, more than the 256 B planned.
4. ADR 0014 lets only the tier A scan key over CAT, so the `YW` conformance cases cannot
   run on the radio in the bench round.

## Decision

### 1. Park on the minimum (amends ADR 0012 control 9)

When a sweep ends normally:

- mode, power, split and meter selection are restored, as before, once receive is
  confirmed;
- the **frequency is set to the valid point with the lowest SWR**. A tie goes to the
  point nearest the original frequency;
- if no point is valid, or the sweep was stopped or aborted (any stop condition of
  control 7), the **original frequency is restored**. Parking only follows a complete
  sweep with at least one valid point.

Every sweep point is already inside the stock region limits (control 4), so a parked
frequency is always one the radio may transmit on. The tier A PC tool (`swr-scan`) does
the same, so both sweeps behave alike.

### 2. The curve always applies (amends ADR 0012 control 2)

A sweep applies the SWR PROTECT curve (ADR 0013) to its own power **whether or not the SWR
PROTECT menu item is on**. The menu item controls normal transmit only. The sweep no longer
refuses to run when SWR PROTECT is off. D7.7 exposes the curve and cap calculation as a
routine that does not depend on the menu state, and the sweep calls it.

### 3. RAM

The sweep gets **512 B** in the project RAM area (0xFFB500–0xFFB7FF; `analysis/main/f0_facts.md`
F0.5), registered by WS7.

### 4. Bench conformance may send `YW` (amends ADR 0014)

- The WS9 CAT conformance suite may send `YW` commands (prepare, start, status, page and
  stop) **only** when it is run under a `docs/bench/` procedure whose setup requires a
  dummy load, and only through one fixed, tested entry point. A test fails if anything
  else sends `YW1` or `YW2`.
- The suite never sends `TX1;`. `CatClient.key()` stays reserved for the tier A scan.
- The deny-list is otherwise unchanged. Agents still never run any of it against a radio
  (CLAUDE.md rule 3).

## Follow-ups (WS3 D3.8)

- **Power cycle during a sweep:** whether stock writes the sweep's frequency, mode or
  meter changes to EEPROM. If it does, a power cut mid-sweep brings the radio up in
  receive on a sweep frequency in AM: in band and harmless, but not restored. The D7.9
  design must either avoid the EEPROM writes or document the outcome.
- **"Any front-panel action" (control 7):** a verified hook for key, dial and touch
  events. **D7.9 does not ship until it exists.**

## Consequences

- After a sweep, the radio is left tuned to the best match, ready to use.
- A user who turns SWR PROTECT off for normal transmit still gets capped sweeps.
- The `YW` conformance cases can run in bench round D, under a dummy-load procedure.
- The D7.8 design, its simulator model and tests, the tier A tool and D7.7 change to
  match.
