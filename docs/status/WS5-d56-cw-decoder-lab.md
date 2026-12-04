- Done: D5.6 CW decoder lab (plan C1) in `lab/`.
  - ITU-R M.1677-1 Morse table (`morse.py`).
  - Seeded CW signal generator with development and held-out sets (`cw_signals.py`), and
    metrics (`cw_metrics.py`).
  - Gates G1–G16 frozen as PROPOSED (`cwdec_gates.py`, `lab/reports/cwdec-gates.md`),
    committed before the model.
  - Reference model (`cwdec.py`), C674x cost model (`cwdec_cost.py`) and evaluation
    (`cwdec_eval.py`).
  - Development report: `lab/reports/cwdec-dev.md` and the generated
    `cwdec-dev-results.md`.
  - On the development set the model meets 13 of the 16 gates. It misses G4 (hand-sent,
    12.6 %), G5 (QSB, 33 %) and G12 (WPM at 40 WPM, +3 dB, 14.6 %).
  - Estimated cost: 3,288 cycles in the worst block (nominal) and 1,264 B of state.
- Next:
  - Maintainer reviews and sets the gates (`STATUS = "SET"`).
  - Run the held-out set, which is locked until then.
  - Fix the one 25 Hz warm-up collapse.
  - Improve QSB and hand-sent decoding.
  - C2: write the C kernel.
- Blocked: the held-out evaluation, on the maintainer's gate decision.
