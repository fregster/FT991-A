# WS7: ADR 0015, SWR sweep amendments

- In review: ADR 0015 (accepted by the maintainer, 2026-12-05). It amends ADR 0012:
  - a complete sweep parks the VFO on the lowest valid SWR; a stopped sweep, or one
    with no valid point, restores the frequency;
  - the SWR PROTECT curve always caps sweep power, even with the menu item off.

  It gives the sweep 512 B of RAM, and amends ADR 0014 so that bench conformance may
  send `YW` under a dummy-load procedure.
- Added WS3 D3.8: EEPROM writes during a sweep, and a front-panel action hook.
- Next: D7.8 (#267) updates its design, simulator and tests; D7.7 exposes the cap routine
  independently of the menu; the tier A tool parks on the minimum.
