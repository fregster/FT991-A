- Done: D5.6 CW decoder lab (plan C1) in `lab/`.
  - ITU-R M.1677-1 Morse table, a seeded signal generator (development and held-out
    sets) and metrics.
  - Gates G1–G16 were proposed, then set by the maintainer on 2026-12-04, with G15 at
    ≤ 10,000 serial-basis cycles.
  - Reference model `cwdec.py`, cost model and evaluation.
  - Tuning was on the development set only.
    - The 25 Hz timing collapse is fixed.
    - Hand-sent decoding improved: an undefined run is split once, and overlong marks
      are clipped.
    - The speed estimate is now free of threshold bias.
    - A decode-quality gate silences weak noise.
  - The development set meets 15 of the 16 gates.
  - **The held-out verdict (run once) meets 13 of the 16 gates:** G1 (4.1 %), G4
    (8.8 %) and G5 (QSB, 40.8 %) fail.
  - Cost is 9,753 serial cycles in the worst block, and state is 1,394 B.
  - Reports: `lab/reports/cwdec-dev.md`, `cwdec-dev-results.md` and
    `cwdec-heldout1-results.md`.
- Next: the maintainer decides how to handle the three failing gates. The options are:
  - accept the model for C2 with the misses on record; or
  - fund a new detector for QSB and +3 dB, which would then need a new held-out seed
    range.

  After that, C2 (the C kernel).
- Blocked: nothing.
