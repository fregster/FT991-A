# WS7: ADR 0013, SWR PROTECT

- In review: ADR 0013 (accepted by the maintainer, 2026-12-04; straight into `main-final` after its bench). A default-on MAIN backstop:
  `cap = min(user power, 12 W / rho^2, tail)`, with the tail at 33/10/5 W at 4/5/6:1 and a
  trip at 9:1. Fast attack, release at key-up, and invalid readings hold. OFF is identical
  to stock.
- Next: WS3 verification of the default-ON storage bit and the detector law, then the
  dummy-load bench procedure. Evidence is in `analysis/main/swr_protect.md` (WS3 PR).
- Blocked: the thresholds are provisional until the bench confirms the detector law.
