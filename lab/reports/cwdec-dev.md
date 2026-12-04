# CW decoder lab: development-set report (WS5 D5.6)

Plan item C1 (`docs/plans/swr-and-cw-decode.md`). This report covers the **development
set only**. The held-out set has not been run, and the code refuses to run it
(`cwdec_eval.HeldOutLockedError`) while `cwdec_gates.STATUS` is `"PROPOSED"`.

The numbers below come from `lab/reports/cwdec-dev-results.md`, which is generated and
must not be edited by hand. To reproduce it (about 50 s):

```sh
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --out lab/reports/cwdec-dev-results.md
```

## 1. What was built

| piece | module | notes |
|---|---|---|
| Morse table | `morse.py` | Written from ITU-R M.1677-1: letters, figures, punctuation, É and the procedure signs. A heap-ordered tree index gives a 128-byte table; `<HH>` (eight dots) is handled on its own. |
| Signal generator | `cw_signals.py` | Seeded and deterministic. Machine, Farnsworth and hand-sent keying (jitter, ratio drift, speed drift), raised-cosine edges, white noise, QSB, off-pitch, drift, CW and carrier QRM, level, noise-only and carrier-only. Two sets of seeds, development and held-out, that do not overlap. |
| Metrics | `cw_metrics.py` | CER and WER by edit distance, pooled per cell. False characters per minute, acquisition (the first word of at least two tokens decoded in full), latency, and WPM error. |
| Gates | `cwdec_gates.py`, `cwdec-gates.md` | G1–G16, frozen as **PROPOSED** in commit `cf5f1b8`, before the model existed in the repository. |
| Reference model | `cwdec.py` | Described in section 2. |
| Cost model | `cwdec_cost.py` | C674x cycles and memory. Unit costs follow `wnr_cost`, and the serial prices follow WS10 D10.1. |
| Evaluation | `cwdec_eval.py` | Runs a set, computes every gate and writes the results report. |

SNR is the power of the tone with the key down, over the noise power in 500 Hz.

## 2. Model design

The model takes 12 kHz audio in blocks of any size. The tests show that the output does
not depend on the block size.

1. **Decimating band-pass.** A 34-tap boxcar³ (CIC-equivalent) FIR, rotated to the pitch,
   decimates to 1 kHz. Every alias of 0 Hz has a null, and the pass band is within 2.8 dB
   at ±125 Hz.
2. **AFC and spectral squelch.** Every 32 ms a 32-point Hann FFT is taken. It is
   equalised for the decimator droop and averaged (α = 0.25). The peak within ±150 Hz is
   refined with a parabola, and AFC locks only with a 6 dB margin. The squelch compares
   the peak bin with the mean of the other bins: it opens at 5 dB, with 1 dB hysteresis.
3. **Channel filter.** A 4th-order Butterworth low-pass on I/Q, at the menu bandwidth of
   25, 50, 100 or 250 Hz.
4. **Detector.** A moving-average envelope, about 0.8 of a dot long and at most 40 ms.
   - A noise tracker follows a gated mean (0.3 s when below the threshold, 5 s above it).
   - A mark-level tracker rises in 5 ms, falls in 30 ms and is released after 2 s.
   - The threshold is at 0.5 of the way from noise to mark, with 0.2 hysteresis and a
     3 dB level squelch.
   - The debounce is a quarter of a dot (5–12 ms), and edges are dated back by it.
5. **Timing.**
   - A history of 12 marks is split by two-means (ratio ≥ 1.8).
   - The element gap is the median of the short gaps, and the character gap is twice
     that.
   - Long gaps are split by two-means, and the word threshold is the geometric mean of
     the two clusters.
   - WPM = 1200 / u, where u = (dot + dash/3) / 2.
6. **Cold start.** Events are buffered until 8 marks and 3 long gaps are known (or 48
   events), then replayed. After 3 s of closed squelch the model cools down and learns
   again.

## 3. Results (development set, 240 runs)

### Gate preview

These figures are for development only. They are not a verdict.

| gate | limit | development value | worst cell | meets |
|---|---|---|---|---|
| G1 machine 15–30 WPM ≥ +3 dB | CER ≤ 2 % | 1.9 % | 30 WPM, +3 dB | yes |
| G2 machine 40 WPM ≥ +6 dB | CER ≤ 5 % | 0.0 % | | yes |
| G3 Farnsworth ≥ +6 dB | CER ≤ 3 % | 0.0 % | | yes |
| G4 hand-sent ≥ +10 dB | CER ≤ 8 % | 12.6 % | hand 25 WPM, +20 dB | **no** |
| G5 QSB ≥ +10 dB | CER ≤ 10 % | 33.3 % | QSB 0.5 Hz, +10 dB | **no** |
| G6 off-pitch and drift | CER ≤ 3 % | 1.0 % | | yes |
| G7 QRM | CER ≤ 3 % | 1.9 % | CW −200 Hz | yes |
| G8 noise only | ≤ 1 false character per minute | 0.00 | | yes |
| G9 carrier only | ≤ 1 false character per minute | 0.00 | | yes |
| G10 worst acquisition | ≤ 10 characters | 3 | | yes |
| G11 median acquisition | ≤ 5 characters | 0 | | yes |
| G12 WPM estimate | ±10 % | 14.6 % | 40 WPM, +3 dB | **no** |
| G13 median latency | ≤ 3 dots + 50 ms | −15 ms | | yes |
| G14 level spread | ≤ 1 % | 1.0 % | | yes |
| G15 worst block | ≤ 6,000 cycles | 3,288 nominal (8,712 serial) | | yes (nominal) |
| G16 state | ≤ 1,536 B | 1,264 B | | yes |

### Machine CW: CER (%) against SNR in 500 Hz

| speed | −3 dB | 0 dB | +3 dB | +6 dB | +10 dB | +20 dB |
|---|---|---|---|---|---|---|
| 15 WPM | 205 | 8.1 | 0.0 | 1.0 | 1.0 | 1.0 |
| 20 WPM | 115 | 9.1 | 0.0 | 0.0 | 0.0 | 0.0 |
| 25 WPM | 173 | 17.5 | 1.0 | 1.0 | 0.0 | 0.0 |
| 30 WPM | 118 | 37.1 | 1.9 | 0.0 | 0.0 | 0.0 |
| 40 WPM | 90 | 49.0 | 12.1 | 0.0 | 0.0 | 0.0 |

The SNR at 50 % CER (20 WPM) is −2.3, −2.1, −1.2 and −0.1 dB for 25, 50, 100 and 250 Hz.
The narrower filters gain less than the bandwidth ratio would suggest, because the
envelope smoothing already averages over about a dot.

## 4. Known limitations (development set)

- **Weak signals.** At or below −3 dB, once the squelch opens, the model prints garbage.
  The CER is above 100 % because of insertions.
- **Hand-sent CW** (G4) is at 2–13 % at +10 dB and above. The fixed two-means split cannot follow a
  fist whose ratio drifts within a character.
- **QSB** (G5) is the weakest class. In a 0.5 Hz fade the mark-level tracker and the
  squelch close during the troughs, and words are split or lost. At a +6 dB mean the
  model prints garbage.
- **Speed estimate at 40 WPM, +3 dB** (G12): noise shortens the marks and biases u.
- **The first character can be lost** at acquisition: one character in 15 WPM runs
  (the 1.0 % floor), and at 40 WPM in the unit test.
- **A catastrophic run at 25 Hz.** One seed of the cell "BW 25 Hz, 20 WPM, +10 dB" has a
  CER of 144 %: its timing collapsed into one cluster, and it decoded every element as a
  character (`E`/`T`). The other seed is perfect. The cause is not yet found. The likely
  suspect is the 25 Hz filter's ringing (its group delay is of the same order as a
  20 WPM dot) during warm-up. This failure is not covered by a gate, because G1–G3 use
  the 100 Hz default, but it must be fixed before C2.
- **G15 on the serial cost model.** The worst block is 8,712 cycles, which is over the
  6,000 proposed. The gate was written against the nominal estimate. Either way the
  figure is 0.6 % of the block budget, and the maintainer should decide which basis the
  gate uses. This question is raised in the PR.

## 5. Tuning and ablations (development set only)

Each change below was judged on the development set alone. The held-out set has never
been rendered against the model.

| change | outcome |
|---|---|
| Noise floor taken as the minimum envelope | Squelch opened in noise. Replaced by the gated mean. |
| Level squelch only | Could not separate weak signals from noise. Added the equalised spectral squelch, which gives 0 false characters per minute. |
| Peak tracker for the mark level | Overshot. Replaced by the rise/fall/release tracker. |
| Debounce not capped | Feedback ran away to long debounces. Capped at 12 ms. |
| Squelch closure resetting the run | Word spaces went missing. Closure now ends only a key that is down. |
| Lead-in gap learnt | Polluted the gap clusters. Gaps are learnt only after a mark, and the word threshold is a geometric mean. |
| Look-back buffer before the squelch opens | Worse overall. Rejected. |
| Learning only above 9 dB spectral SNR | Broke weak 15 WPM. Rejected. |
| Smoothing 0.6, hysteresis 0.3, squelch 6 dB | Each worse than 0.8, 0.2 and 5 dB. Rejected. |

## 6. Cost

The estimate is 1,408 cycles in a typical block and 3,288 in the worst block (nominal).
The serial figures are 3,512 and 8,712. State is 1,264 B and constants are 480 B. The
code size is not estimated beyond the brief's ≤ 3 KB target, because there is no C yet
(C2).

## 7. Held-out evaluation: **PENDING**

The held-out evaluation has **not been run**. It waits for the maintainer to review
`lab/reports/cwdec-gates.md`, adjust the gates if needed, and set
`cwdec_gates.STATUS = "SET"` in a separate commit. After that, and with no change to the
model, it is run as:

```sh
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --set held-out --out lab/reports/cwdec-heldout-results.md
```

That report is the verdict. If the model is changed after the held-out run, the
held-out set has been seen, and a new set of seeds is needed.
