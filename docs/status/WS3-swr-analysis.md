# WS3: SWR scan and SWR PROTECT analysis notes

- In review: `analysis/main/swr_scan.md` (sweep feasibility across tiers A, B and C:
  measurement, the TX gate, protections, display, budget) and
  `analysis/main/swr_protect.md` (SWR measurement timing, the power-cap point, hooks,
  storage, scale, budget). Every claim is tagged; `scripts/swr_thresholds.py` computes
  the thresholds. These are the evidence for ADRs 0012 and 0013.
- Next (S0): trace FT3 + FB during TX, filter and relay switching, the PTT-source bits,
  indexed accesses to 0xFFB445, and the identity of the DAC channels. Write the
  dummy-load bench outline as a WS9 procedure.
- Blocked: the detector law and main-loop period need the bench.
