# Blind A/B listening set: stage A (LMS) against the Wiener NR

For the maintainer (WS5; see `lab/reports/d5.3-wiener-nr.md` §5). The audio is not in
the repository. Render it locally from synthetic signals (no recordings):

```
PYTHONPATH=lab uv run python -m ft991a_lab.listening --out /path/outside/the/repo
```

This writes, per scenario `NN` (voice in white, pink, fading or impulsive noise, CW, a
steady carrier), 12 kHz 16-bit mono WAV files:

- `NN-noisy.wav`: the input, unprocessed;
- `NN-A.wav` and `NN-B.wav`: stage A at level 1 and the Wiener NR at level 10, in a
  random order per scenario. Both are time-aligned to the input and matched to its RMS
  level, so delay and loudness do not give the answer away.

`key.csv` says which is which. **Do not open it until you have listened.**

## Suggested procedure

1. Use headphones at a comfortable fixed volume.
2. For each scenario, play `noisy`, then `A` and `B` as often as you like.
3. Note which of A and B you prefer and why: noise level, "watery" or musical residue,
   muffled or clipped speech, and onsets.
4. Then open `key.csv` and add your notes to a WS5 issue. A preference with a reason is
   more useful than a score.

`--seconds` sets the length (default 12, of which the first 4 s of settling are cut) and
`--seed` changes the signals and the A/B order.
