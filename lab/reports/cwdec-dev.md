# CW decoder lab: development report and held-out verdicts (WS5 D5.6)

Plan item C1 (`docs/plans/swr-and-cw-decode.md`). The gates are in
`lab/reports/cwdec-gates.md`; they were set on 2026-12-04 and have not been changed.

There have been two rounds.

- **Round 1** (part B below): tuned on the development set, then judged once on the
  held-out set (seeds 70,000 onward). It failed G1, G4 and G5. The maintainer declined
  to accept it and chose one more lab round.
- **Round 2** (part A):
  1. A fresh held-out seed range (130,000 onward, same cells and run counts) was
     committed and merged into `integration` with PR #250, before any model change.
     The commit order is the record.
  2. The round-1 held-out set joined the development set, which now has 726 runs.
  3. The model was rebuilt and tuned on that development set, then committed on
     branch `ws5-d56b-cw-fading` (`feat(lab): round-2 CW detector built for fading`).
  4. The new held-out set was run once, in the next commit (`test(lab): round-2
     held-out verdict for the CW decoder`). Nothing has been tuned since.

Generated reports (do not edit by hand):

| report | set | runs | time |
|---|---|---|---|
| `cwdec-dev-results.md` | development (round 2) | 726 | about 3 min |
| `cwdec-heldout2-results.md` | held-out, round 2 | 486 | about 2 min |
| `cwdec-heldout1-results.md` | held-out, round 1 (seen; now development) | 486 | |

To reproduce them:

```sh
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --out lab/reports/cwdec-dev-results.md
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --set held-out --out lab/reports/cwdec-heldout2-results.md
```

# Part A: round 2

## A1. Why the detector changed

The round-1 detector was a moving-average envelope with noise and mark trackers, and a
threshold at mid-level. The round-1 misses had one root cause: marks near the noise were
detected late or not at all. There are two cases.

- **Fades.** At 0.5 Hz, the mark-level tracker cannot follow the fade. A mark at the
  bottom of a fade falls under a threshold set from the level at the top.
- **Weak marks.** At +3 dB, the moving average turns each edge into a ramp. A threshold
  at half the mark level dates the edge late, so the mark comes out short and the gap
  before it long. This is what pushed G1 (30 WPM, +3 dB) and G4 over their limits.

Some diagnostics (development set, round-1 model):

- 28 % of the marks at +3..6 dB local SNR were missed under fading, against about 9 %
  in steady signals at the same SNR.
- 28 % of the characters in the QSB 0.5 Hz, +10 dB mean cell contain an element whose
  local SNR is below 0 dB.

**A bound on G5.** Steady CW at 0 dB decodes at about 10–25 % CER. If every element is
decoded with the error rate that steady CW has at its local SNR, the G5 cell comes out
at about **11 % CER**. That is a bound for any detector of this class: one that decides
element by element, without a language model or a look-ahead across the fade. So
G5 ≤ 10 % is probably out of reach for this design, whatever it is tuned to. This was
recorded before the held-out run, and the round-2 aim was to approach it, not to beat it.

## A2. The round-2 detector

The module docstring (section 4) is the specification. In summary:

1. **Coherent one-pole.** A complex one-pole on the channel output, with τ = 0.15
   reference dots, is applied before the magnitude. It averages the tone coherently
   while the AFC holds it, before the noise is rectified (the gain was measured only
   through the gates, not on its own). It is then followed by a short moving average (0.6 reference dots,
   at most 40 ms).
2. **Separate noise and mark trackers.**
   - The noise tracker learns only in a confirmed space: a gap longer than the average
     window plus a 5 ms guard. The tail of the previous mark is therefore never learnt as
     noise.
   - The noise tracker creeps upward under a key-down only when the key has been down for
     more than the longest legal run of dashes. That is a carrier, not a mark.
   - The mark tracker is a rise 5 ms / fall 30 ms / release 1 s tracker, as before.
3. **Onset threshold.** With the key up, the threshold for the next key-down is the
   lower of:
   - the usual relative threshold (0.55 of the noise-to-mark span); and
   - twice the noise level.

   This catches a mark at the bottom of a fade.
4. **Edge re-dating.** A mark caught low on its ramp is dated from the point where it
   crosses the usual level, if it does so later. Otherwise its start is moved back by
   the linear-ramp estimate `(usual − height) × window`. The gap before it is held and
   reported together with the mark, so both are corrected together. This is what keeps
   the mark and gap lengths unbiased, and keeps Farnsworth timing (G3) intact.
5. **Timing.** Long gaps are kept in units of the current speed, so a drifting fist no
   longer smears the word-gap clusters. Everything else is as in round 1.

**Rejected in round 2** (development set):

- An IIR (one-pole) envelope in place of the moving average: unstable at the short
  dot lengths, and the decay tail polluted the noise estimate.
- A matched-filter envelope with a separate time constant.
- An SNR cap on the onset threshold.
- Several onset-dating modes: a settle window, and a model shift with no crossing check.
  The latter made hand-sent CW worse for marks that do cross the usual level; this is why
  the actual crossing is used when there is one.
- A rise-time estimator, a second moving average, guard lengths scaled with the window,
  and an adaptive noise gate.

None of these helped the gated cells, and all were removed from the code.

## A3. Development results (726 runs)

| gate | limit | round-1 model | round-2 model | meets |
|---|---|---|---|---|
| G1 | CER ≤ 2 % | 3.4 % | 1.1 % | yes |
| G2 | CER ≤ 5 % | | 0.3 % | yes |
| G3 | CER ≤ 3 % | | 0.0 % | yes |
| G4 | CER ≤ 8 % | 8.3 % | 6.5 % | yes |
| G5 | CER ≤ 10 % | 39.3 % | 20.9 % | **no** |
| G6 | CER ≤ 3 % | | 1.2 % | yes |
| G7 | CER ≤ 3 % | | 0.6 % | yes |
| G8 / G9 | ≤ 1 false character per minute | | 0.00 / 0.00 | yes |
| G10 / G11 | acquisition ≤ 10 / median ≤ 5 characters | | 5 / 0 | yes |
| G12 | WPM ±10 % | | 4.3 % | yes |
| G13 | median latency ≤ 3 dots + 50 ms | | −19.5 ms | yes |
| G14 | level spread ≤ 1 % | | 0.3 % | yes |
| G15 | ≤ 10,000 serial cycles | | 9,715 | yes |
| G16 | ≤ 1,536 B | | 1,438 B | yes |

- On the development set, the round-2 model meets 15 of the 16 gates.
- G1 and G4 now pass with margin.
- G5 roughly halves, but stays about twice the limit.
- Weak signals improved: CER at 0 dB fell from about 26 % to about 14 %.

The development work was stopped at this point. G5 is about twice the limit, and the
bound in A1 puts the limit out of reach for this class of detector. The next gains would
have come from fitting to the development seeds.

## A4. Cost and state (C674x model, `cwdec_cost.py`)

| | nominal | serial |
|---|---|---|
| typical block | 1,460 cycles | 3,694 cycles |
| worst block | 3,626 cycles | **9,715 cycles** (G15 ≤ 10,000) |

State is **1,438 B** (G16 ≤ 1,536 B), and the constants take 480 B.

The new detector adds the following state:

- the coherent state and its coefficient: 12 B;
- the onset level, usual threshold, smoothed value and window length: 16 B;
- the counters, the crossing offset and the held gap: 16 B.

Two changes keep the worst block within budget.

- **Replay.** The cold-start replay is costed as a C version would run it: a slice of
  4 events per block, spread over 24 blocks (96 ms). It is not a replay of the whole
  buffer in one go.
- **History.** The history copy is the block's last 33 samples, not the whole block.

Even so, G15 has only 2.9 % to spare.

## A5. Held-out verdict, round 2 (run once after the model commit; no tuning since)

Seeds 130,000 onward; 486 runs. These seeds were never used during development.

| gate | limit | held-out | worst cell | verdict |
|---|---|---|---|---|
| G1 | CER ≤ 2 % | 2.02 % (5 / 247) | machine 15 WPM, +6 dB | **FAIL** |
| G2 | CER ≤ 5 % | 0.0 % | | PASS |
| G3 | CER ≤ 3 % | 5.3 % | Farnsworth 25/12 WPM, +6 dB | **FAIL** |
| G4 | CER ≤ 8 % | 5.9 % | hand 15 WPM, +10 dB | PASS |
| G5 | CER ≤ 10 % | 19.6 % | QSB 0.5 Hz, +10 dB mean | **FAIL** |
| G6 | CER ≤ 3 % | 1.7 % | off-pitch −100 Hz, +6 dB | PASS |
| G7 | CER ≤ 3 % | 0.4 % | QRM carrier −250 Hz | PASS |
| G8 | ≤ 1 false character per minute | 0.00 | | PASS |
| G9 | ≤ 1 false character per minute | 0.00 | | PASS |
| G10 | ≤ 10 characters | 5 | | PASS |
| G11 | ≤ 5 characters | 0 | | PASS |
| G12 | ±10 % | 7.3 % | machine 40 WPM, +3 dB | PASS |
| G13 | ≤ 3 dots + 50 ms | −20 ms | | PASS |
| G14 | ≤ 1 % | 0.0 % | | PASS |
| G15 | ≤ 10,000 serial cycles | 9,715 | | PASS |
| G16 | ≤ 1,536 B | 1,438 B | | PASS |

**The model passes 13 of the 16 gates and fails G1, G3 and G5.**

- **G4** now passes (5.9 %; it was 8.8 % in round 1).
- **G1** is much better than round 1 (4.1 % → 2.02 %), but misses by one error in 247
  characters.
  - Every other G1 cell is at most 1.6 %, including 30 WPM at +3 dB, which failed in
    round 1.
  - The five errors all fall in one run, at acquisition: its first word `HW` was read
    as `EIEET` before the timing had settled.
- **G3** (Farnsworth 25/12 WPM, +6 dB, 5.3 %) is a new failure.
  - Three of the four runs are perfect, and the neighbouring cells are 1.2 % (+3 dB)
    and 0.0 % (+10 dB).
  - All 13 errors are in one run, at acquisition: a space was printed after every
    character of the first three groups. Farnsworth character gaps are long, so the
    long gaps form a single cluster until enough word gaps are seen. Until then, the
    word threshold sits below the character gap (inferred from the decoded text).
  - The development set had no such run. This is a cold-start weakness, not a detector
    one.
- **G5** fails as expected (19.6 %), below the 20.9 % seen in development.

The three failures above were diagnosed after the verdict was committed, for this
report only. Nothing was changed. The round-2 held-out set has now been seen.

**Unresolved.**

- **G5** needs either a different gate or a different class of decoder, one with
  look-ahead or character-level inference across the fade.
- **G1 and G3** both fail at acquisition, in a single run each. A cold-start word
  threshold suited to Farnsworth is the obvious next step. Any such change needs
  another fresh held-out range before it can be judged.
- **G15** has 2.9 % of headroom on the serial basis.

# Part B: round 1 (kept for reference)

Round-1 model (its commit in PR #250), judged on the held-out seeds from 70,000 onward
(`cwdec-heldout1-results.md`). Sections B1–B6 are the round-1 report as it stood.
Their development figures are for the round-1 development set (240 runs), and their
section numbers refer to B1–B6.

## B1. What was built

| piece | module | notes |
|---|---|---|
| Morse table | `morse.py` | Written from ITU-R M.1677-1: letters, figures, punctuation, É and the procedure signs. A heap-ordered tree index; `<HH>` is handled on its own. |
| Signal generator | `cw_signals.py` | Seeded. Machine, Farnsworth and hand-sent keying; QSB, off-pitch, drift, QRM, level, noise only and carrier only. The development and held-out seed ranges do not overlap. |
| Metrics | `cw_metrics.py` | CER and WER (edit distance, pooled per cell), false characters per minute, acquisition, latency, WPM error. |
| Gates | `cwdec_gates.py`, `cwdec-gates.md` | Proposed before the model existed; set by the maintainer (both commits in PR #250, in that order). |
| Reference model | `cwdec.py` | Section 2. |
| Cost model | `cwdec_cost.py` | C674x cycles and memory, priced on the nominal and serial bases. |
| Evaluation | `cwdec_eval.py` | Runs a set, computes every gate and writes the results report. It refuses the held-out set until `STATUS = "SET"`. |

SNR is the power of the tone with the key down, over the noise power in 500 Hz.

## B2. Model design (summary; the module docstring is the specification)

1. **Decimating band-pass.** A 34-tap boxcar³ FIR, rotated to the pitch, decimates from
   12 kHz to 1 kHz.
2. **AFC and squelch.** A 32-point Hann FFT every 32 ms, equalised and averaged. The
   peak within ±150 Hz sets the AFC offset. The squelch opens on a spectral line 5 dB
   above the other bins.
3. **Channel filter.** A 4th-order Butterworth at 25, 50, 100 or 250 Hz.
4. **Detector.** A moving-average envelope; noise and mark-level trackers; a threshold
   at 0.5 with 0.2 hysteresis; a debounce of 5–12 ms.
5. **Timing.**
   - Dot and dash come from a two-means split of the last 12 marks. Once warm, a mark is
     learnt as at most 1.5 dashes.
   - The element gap is the median of the short gaps. A gap under two units always
     counts as short.
   - The character threshold is twice the element gap.
   - The word threshold is the harmonic mean of the two long-gap clusters.
   - Speed is `u = (dot + dash/2 + 1.5 gap)/4`.
6. **Characters.**
   - Elements go down the ITU tree.
   - An undefined run is split once, at its longest element gap.
   - A cold-start buffer is replayed once the timing has settled.
7. **Decode quality.**
   - Every mark and element gap is graded against its cluster (within a factor of 1.4).
   - Characters print only while the running grade is at least 0.7.

## B3. Development-set results (final model, 240 runs)

| gate | limit | development | worst cell | meets |
|---|---|---|---|---|
| G1 machine 15–30 WPM ≥ +3 dB | CER ≤ 2 % | 1.9 % | 15 WPM, +3 dB | yes |
| G2 machine 40 WPM ≥ +6 dB | CER ≤ 5 % | 0.0 % | | yes |
| G3 Farnsworth ≥ +6 dB | CER ≤ 3 % | 0.0 % | | yes |
| G4 hand-sent ≥ +10 dB | CER ≤ 8 % | 7.2 % | hand 25 WPM, +20 dB | yes |
| G5 QSB ≥ +10 dB | CER ≤ 10 % | 35.4 % | QSB 0.5 Hz, +10 dB | **no** |
| G6 off-pitch and drift | CER ≤ 3 % | 1.0 % | | yes |
| G7 QRM | CER ≤ 3 % | 1.9 % | CW −200 Hz | yes |
| G8 noise only | ≤ 1 false character per minute | 0.00 | | yes |
| G9 carrier only | ≤ 1 false character per minute | 0.00 | | yes |
| G10 worst acquisition | ≤ 10 characters | 3 | | yes |
| G11 median acquisition | ≤ 5 characters | 0 | | yes |
| G12 WPM estimate | ±10 % | 2.9 % | | yes |
| G13 median latency | ≤ 3 dots + 50 ms | −15 ms | | yes |
| G14 level spread | ≤ 1 % | 1.0 % | | yes |
| G15 worst block, serial | ≤ 10,000 cycles | 9,753 | | yes |
| G16 state | ≤ 1,536 B | 1,394 B | | yes |

On the development set the model meets 15 of the 16 gates. G1 (1.9 % against 2 %), G4
(7.2 % against 8 %) and G14 (1.0 % against 1 %) pass with almost no margin. The
held-out run shows that margin was not enough for G1 and G4 (section 6).

**Weak signals** (machine and bandwidth cells; printed characters as a share of the
reference characters):

| SNR | before the quality gate | after |
|---|---|---|
| −9 dB | 4 % printed, CER 98 % | 0 % printed, CER 100 % |
| −6 dB | 97 % printed, CER 113 % | 12 % printed, CER 93 % |
| −3 dB | 154 % printed, CER 134 % | 41 % printed, CER 79 % |
| 0 dB | 107 % printed, CER 26 % | 96 % printed, CER 26 % |
| +3 dB | 101 % printed, CER 2 % | 101 % printed, CER 2 % |

At −9 dB the decoder is now silent, and at −6 dB nearly so. At −3 dB it still prints
about 40 % of the characters, but its CER is below 100 %: much of what it prints is
right, rather than garbage. The SNR at 50 % CER (20 WPM) is −2.1, −2.1, −1.5 and −0.5 dB
for 25, 50, 100 and 250 Hz.

## B4. Tuning log (development set only)

**Before the gates were set** (the first model version, in PR #250):

- Noise floor taken as the minimum envelope: the squelch opened in noise. Replaced by a
  gated mean.
- Squelch on envelope level alone: could not separate weak CW from noise. Added the
  equalised spectral squelch.
- Mark level taken from a peak tracker: it overshot. Replaced by a rise/fall/release
  tracker.
- Debounce with no upper limit: feedback could run away. Capped at 12 ms.
- Word spaces were being lost: squelch closure now ends only a key that is down.
- Rejected: a look-back buffer, learning only above 9 dB, smoothing 0.6, hysteresis 0.3,
  and a squelch of 6 dB.

**After the gates were set**, the following changes were kept:

| change | cause found | effect (development) |
|---|---|---|
| A gap under two units is always an element gap; the element gap moves only after three short gaps | **Timing collapse at 25 Hz:** a 24 ms noise dropout at the start set the element gap. The character threshold fell to 48 ms, every real 60 ms element gap was then classed as long, and the estimate could never recover. Every element printed as `E` or `T`. | The failing run went from 144 % to 0 % CER. |
| An undefined run is split once at its longest element gap | Hand-sent character gaps read as element gaps formed undefined runs such as `0M`, which were then dropped | G4: 12.6 % → 8.3 % |
| Once warm, a mark is learnt as at most 1.5 dashes | Two dashes run together (a 12 ms gap swallowed) became the dash cluster, and every later dash was read as a dot | G4: 8.3 % → 7.2 % |
| Word threshold at the harmonic mean of the gap clusters | With jitter proportional to the gap, this is where both sides are equally likely to be misread | Small gain on hand-sent |
| `u = (dot + dash/2 + 1.5 gap)/4` | Noise shortens marks and lengthens gaps by the same bias; the old formula used marks only | G12: 14.6 % → 2.9 % |
| Decode-quality gate (tolerance 1.4, rate 0.1, minimum 0.7; the cold-start buffer is graded before it is decoded) | A squelch opened at −3 dB let noise be decoded with a timing learnt from noise | The weak-signal table above; the gated cells are unchanged |

**Tried and rejected after the gates were set:**

- The harmonic mean for the character threshold as well: weak machine CW got worse
  (G1 went to 5.6 %).
- A recursive split, where the single split is not enough: no gain on the gated cells,
  and its cost has no fixed bound.
- A quality minimum of 0.6 or 0.75, a tolerance of 1.3 or 1.5, or a rate of 0.15: either
  more garbage at −3 dB or worse G1 and G4.
- For QSB (G5):
  - a faster noise fall (0.02–0.1 s);
  - a slower noise creep under marks (10–60 s);
  - a faster mark release (0.1–0.5 s);
  - a level squelch of 6 or 8 dB;
  - a spectral squelch of 7 dB.

  The best combination lowered QSB 0.5 Hz at +20 dB from 29 % to 10 %, but at +10 dB it
  stayed at 27–36 %. It also broke Farnsworth (G3: 26–38 % at +6 dB), because the long
  gaps let the mark level fall to the noise. None of these were kept.

## B5. Known limitations

- **QSB (G5).** At 0.5 Hz Rayleigh fading with a +10 dB mean, about 18 % of the time is
  spent below +3 dB, where even steady CW decodes poorly. The trackers cannot follow
  0.5 Hz fades without losing Farnsworth spacing. Reaching G5 probably needs a
  different detector, for example a level reference that follows the fade over a few
  elements while the timing is held. This is open.
- **Weak signals.** At −3 dB the decoder still prints about 40 % of the characters
  (section 3).
- **The first character** can be lost at acquisition. This is the 1.0 % floor at
  15 WPM.
- **Cost.** G15 passes on the serial basis with only 2.5 % to spare (9,753 cycles).
  - The estimate assumes a C version replays the cold-start buffer at 8 events per block
    (48 ms in all); the model replays it in one go.
  - The character split is limited to one cut, so its cost has a fixed bound.

## B6. Held-out verdict (run once, after the round-1 model commit in PR #250; no tuning since)

Held-out set: 486 runs, four per gated cell, 50 characters each.

| gate | limit | held-out | worst cell | verdict |
|---|---|---|---|---|
| G1 | CER ≤ 2 % | 4.1 % | machine 30 WPM, +3 dB | **FAIL** |
| G2 | CER ≤ 5 % | 0.0 % | | PASS |
| G3 | CER ≤ 3 % | 0.0 % | | PASS |
| G4 | CER ≤ 8 % | 8.8 % | hand 25 WPM, +20 dB | **FAIL** |
| G5 | CER ≤ 10 % | 40.8 % | QSB 0.5 Hz, +10 dB | **FAIL** |
| G6 | CER ≤ 3 % | 1.2 % | off-pitch +100 Hz, +6 dB | PASS |
| G7 | CER ≤ 3 % | 0.8 % | QRM CW +200 Hz | PASS |
| G8 | ≤ 1 false character per minute | 0.00 | | PASS |
| G9 | ≤ 1 false character per minute | 0.00 | | PASS |
| G10 | ≤ 10 characters | 5 | machine 15 WPM, +6 dB | PASS |
| G11 | ≤ 5 characters | 0 | | PASS |
| G12 | ±10 % | 3.8 % | Farnsworth 25/18 WPM, +6 dB | PASS |
| G13 | ≤ 3 dots + 50 ms | −16 ms | | PASS |
| G14 | ≤ 1 % | 0.4 % | | PASS |
| G15 | ≤ 10,000 serial cycles | 9,753 | | PASS |
| G16 | ≤ 1,536 B | 1,394 B | | PASS |

**The model passes 13 of the 16 gates and fails G1, G4 and G5.**

- **G1** fails in two cells: 30 WPM at +3 dB (4.1 %) and 15 WPM at +6 dB (2.8 %).
  Every other G1 cell is at most 2.0 %. The development margin of 0.1 % did not survive
  new seeds; +3 dB is the edge of this detector at 30 WPM. The 15 WPM errors are all in
  acquisition, checked afterwards for diagnosis only:
  - one run read its first group `S9TAL` as `S MN T A L` (spaces too early, before the
    word threshold had settled);
  - one run lost its first character;
  - the other two runs were perfect.
- **G4** misses by 0.8 % (8.8 % against 8 %), at +20 dB.
- **G5** fails as it did on the development set.

The held-out set has now been seen. Any further change to the model needs a new
held-out seed range before it can be judged again.
