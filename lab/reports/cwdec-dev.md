# CW decoder lab: development report and held-out verdict (WS5 D5.6)

Plan item C1 (`docs/plans/swr-and-cw-decode.md`).

The maintainer set the gates on 2026-12-04 (`lab/reports/cwdec-gates.md`). G15 is now
≤ 10,000 serial-basis cycles; every other gate is as proposed.

After that the model was tuned on the **development set only** (sections 3–5). It was
then committed (`f1aef89`), and the **held-out set was run once**, with no change
afterwards (section 6).

The numbers below come from two generated reports, which are not edited by hand:

- `lab/reports/cwdec-dev-results.md` (development, 240 runs, about 50 s);
- `lab/reports/cwdec-heldout1-results.md` (held-out, 486 runs, about 2 min).

To reproduce them:

```sh
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --out lab/reports/cwdec-dev-results.md
PYTHONPATH=lab uv run python -m ft991a_lab.cwdec_eval --set held-out --out lab/reports/cwdec-heldout1-results.md
```

## 1. What was built

| piece | module | notes |
|---|---|---|
| Morse table | `morse.py` | Written from ITU-R M.1677-1: letters, figures, punctuation, É and the procedure signs. A heap-ordered tree index; `<HH>` is handled on its own. |
| Signal generator | `cw_signals.py` | Seeded. Machine, Farnsworth and hand-sent keying; QSB, off-pitch, drift, QRM, level, noise only and carrier only. The development and held-out seed ranges do not overlap. |
| Metrics | `cw_metrics.py` | CER and WER (edit distance, pooled per cell), false characters per minute, acquisition, latency, WPM error. |
| Gates | `cwdec_gates.py`, `cwdec-gates.md` | Proposed before the model existed (`cf5f1b8`); set by the maintainer (`2640864`). |
| Reference model | `cwdec.py` | Section 2. |
| Cost model | `cwdec_cost.py` | C674x cycles and memory, priced on the nominal and serial bases. |
| Evaluation | `cwdec_eval.py` | Runs a set, computes every gate and writes the results report. It refuses the held-out set until `STATUS = "SET"`. |

SNR is the power of the tone with the key down, over the noise power in 500 Hz.

## 2. Model design (summary; the module docstring is the specification)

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

## 3. Development-set results (final model, 240 runs)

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

## 4. Tuning log (development set only)

**Before the gates were set** (model version `3598b63`):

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

## 5. Known limitations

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

## 6. Held-out verdict (run once, after `f1aef89`; no tuning since)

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
