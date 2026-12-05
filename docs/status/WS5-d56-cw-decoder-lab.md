- Done: D5.6 CW decoder lab (plan C1) in `lab/`, rounds 1 and 2.
  - ITU-R M.1677-1 Morse table, a seeded signal generator, metrics, and gates G1–G16.
    The maintainer set the gates on 2026-12-04, with G15 at ≤ 10,000 serial-basis
    cycles. The gates have not been changed since.
  - **Round 1** held-out verdict (seeds 70,000 onward): 13 of 16 gates met; G1, G4 and
    G5 failed. The maintainer declined the model and chose one more round.
  - **Round 2** (the record is the commit order):
    - a fresh held-out range, seeds 130,000 onward (merged with PR #250, before any model change);
    - the old held-out set joined the development set (726 runs);
    - a new detector built for fading: a coherent one-pole, a gated noise tracker, an
      onset threshold near the noise, and edge re-dating (branch `ws5-d56b-cw-fading`).
  - Round-2 development results: 15 of 16 gates met.
    - G1 is 1.1 %, G4 6.5 % and G5 20.9 %.
    - For comparison, the round-1 model on the same set gave G1 3.4 %, G4 8.3 % and
      G5 39.3 %.
  - **Round-2 held-out verdict (run once, after the model commit): 13 of 16 gates met.**
    - G4 now passes (5.9 %).
    - G1 fails at 2.02 % (one error over the limit).
    - G3 fails at 5.3 %.
    - G5 fails at 19.6 %.
    - The G1 and G3 failures are single runs that went wrong at acquisition.
  - Cost is 9,715 serial cycles in the worst block, and state is 1,438 B.
  - Reports: `lab/reports/cwdec-dev.md`, `cwdec-dev-results.md`,
    `cwdec-heldout2-results.md` and `cwdec-heldout1-results.md`.
- **Decision (maintainer, 2026-12-05): accept the round-2 model for C2.**
  - The G1, G3 and G5 misses stay on record against the gates as set.
  - G5 is **not** redefined.
- Next:
  - C2 (WS5 D5.7, the C kernel against this model), once this PR merges;
  - then a small follow-up round (D5.6c): the cold-start fix for the word threshold and
    acquisition, aimed at G1 and G3, with a third held-out range.
- Blocked: nothing.
