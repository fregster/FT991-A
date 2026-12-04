# CW decoder lab gates (WS5 D5.6, plan C1): SET

- Status: **SET**: set by the maintainer, 2026-12-04; G15 changed to ≤ 10,000
  serial-basis cycles. Proposed by WS5 on 2026-12-04 (plan
  `docs/plans/swr-and-cw-decode.md`, decision 6); every other gate is as proposed.
- Source of truth: `lab/ft991a_lab/cwdec_gates.py` (`STATUS`, `GATES`). The table below
  is generated from it and a test keeps the two identical.
- Signals: `lab/ft991a_lab/cw_signals.py`. Metrics: `lab/ft991a_lab/cw_metrics.py`.

## How these gates were frozen

1. The signal sets, the metrics and these gates were committed **before the decoder model
   existed** and before any signal was decoded. The commit order on the D5.6 branch is the
   record, as for WS11's NLMS refinement (#174).
2. The model is then built and tuned on the **development set** only
   (`lab/reports/cwdec-dev.md`).
3. The **held-out set** has the same cells, realised from a disjoint seed range (70,000+
   against 10,000+), so its text, noise, fading and jitter share nothing with the
   development set. It has four runs per gated cell (development: two) and 50-character
   texts (development: 40). `cwdec_eval.evaluate_set` refuses to run it while `STATUS` is
   `"PROPOSED"`.
4. To set the gates, the maintainer edits the values in `cwdec_gates.py` if wanted, sets
   `STATUS = "SET"` in a commit of its own, and regenerates this table. After that commit
   the model may still be tuned on the development set, but the held-out set is run once,
   and its result is the verdict.
5. **Round 2.** On 2026-12-04 the maintainer declined the round-1 model, which missed G1,
   G4 and G5 on the held-out set (`cwdec-heldout1-results.md`), and kept the gates
   unchanged. That held-out set (70,000+) has been seen, so it joins the development set.
   A new held-out set, with the same cells and run counts from seeds 130,000+, was
   committed before any round-2 model change. It is run once, and its result is the
   round-2 verdict.

## Proposed gates

<!-- generated: cwdec_gates.markdown_table() -->
| gate | signal | limit |
|---|---|---|
| G1 | machine CW 15-30 WPM, SNR ≥ +3 dB | CER ≤ 2% |
| G2 | machine CW 40 WPM, SNR ≥ +6 dB | CER ≤ 5% |
| G3 | Farnsworth 25 WPM at 12 and 18 WPM overall, SNR ≥ +6 dB | CER ≤ 3% |
| G4 | hand-sent (moderate fist) 15-25 WPM, SNR ≥ +10 dB | CER ≤ 8% |
| G5 | QSB 0.1 and 0.5 Hz Rayleigh, mean SNR ≥ +10 dB | CER ≤ 10% |
| G6 | off-pitch ±100 Hz (SNR ≥ +6 dB) and drift ±1 Hz/s (+10 dB) | CER ≤ 3% |
| G7 | QRM: CW at ±200 Hz and carrier at ±250 Hz, both at equal level, +10 dB | CER ≤ 3% |
| G8 | noise only, each bandwidth 25/50/100/250 Hz | ≤ 1 false character per minute |
| G9 | carrier only at the pitch (+10 and +30 dB), with its on and off edges | ≤ 1 false character per minute |
| G10 | machine CW 15-40 WPM, SNR ≥ +6 dB | every run acquires within ≤ 10 characters |
| G11 | machine CW 15-40 WPM, SNR ≥ +6 dB | median acquisition ≤ 5 characters |
| G12 | machine CW 15-40 WPM and Farnsworth (character speed), SNR ≥ +3 dB | WPM estimate within ±10% at the end of every run |
| G13 | machine CW 15-40 WPM, SNR ≥ +6 dB | median latency ≤ 3 dots + 50 ms |
| G14 | 20 WPM at +6 dB, whole input scaled by -30, 0 and +20 dB | CER spread across levels ≤ 1% (absolute) |
| G15 | cost model, any setting, serial (pessimistic) pricing | ≤ 10,000 cycles in the worst 48-sample block (serial estimate) |
| G16 | state layout of the model | ≤ 1,536 B of state |
<!-- end generated -->

Rate gates (G1–G9) apply **per cell**: each cell's runs are pooled (summed edit distance
over summed reference length, or summed false characters over summed minutes), and every
cell in the selection must meet the limit. A cell is one condition, for example "machine
20 WPM, +3 dB". The decoder runs at its defaults (bandwidth 100 Hz, AFC on) except in the
noise-only cells, which run each bandwidth. CER counts word spaces as tokens and a
procedure sign as one token.

Reported but **not gated**: WER; the 50 % CER SNR for each bandwidth (20 WPM); the poor
fist (σ 20 % marks, 35 % gaps); CER below the gated SNRs; and the acquisition time in
seconds.

## Why these values

**SNR reference.** SNR is the key-down tone power over the noise power in **500 Hz**,
with white noise over 0–6 kHz (the IF filter before the zero-in tap is not modelled,
because its bandwidth at the tap is not known statically). In the default 100 Hz decoder
bandwidth the same signal is 7 dB higher: +3 dB in 500 Hz is +10 dB in 100 Hz. A dot at
20 WPM lasts 60 ms, so a filter matched to it is about 17 Hz wide; +3 dB in 500 Hz is then
about +18 dB per dot, well above the level where an envelope detector stops making
element errors. The gated SNRs are therefore not near the theoretical limit; they are
where a sound textbook decoder should be close to error-free, which is what an on-radio
decoder needs to be useful. The weak-signal limit is reported instead (the 50 % CER SNR),
so that a better or worse model shows up without failing a gate.

**G1, 2 % CER.** About one wrong character per 50, one line of a QSO. The plan's
indicative value was 2 % at +6 dB for 15–40 WPM (`analysis/dsp/cw_decode.md` §5); this
proposal is 3 dB stricter for 15–30 WPM, the bulk of on-air CW, and splits off 40 WPM.

**G2, 40 WPM at 5 %.** A 40 WPM dot is 30 ms: 30 samples at the decoder's 1 kHz rate,
with the 100 Hz channel filter's rise time (about 7 ms) and the debounce taking a fifth of
it. 40 WPM is a contest speed, where a decoder is a convenience, so a looser limit and
3 dB more signal are proposed.

**G3, Farnsworth at 3 %.** The characters are sent at 25 WPM, so the elements are as easy
as G1's; the only new difficulty is that character and word gaps are stretched (at
25/12 WPM a character gap is 8.3 dots). The gate checks that the gap thresholds adapt
instead of reading every character gap as a word gap. A word-gap error costs one token,
so 3 % allows about one per 30 characters.

**G4, hand-sent at 8 % and +10 dB.** The moderate fist has σ 10 % on every mark and
20 % on every gap, a dash/dot ratio that wanders over 2.6–3.4, and a ±10 % speed drift
over 20 s. Spacing errors are the main failure (a long element gap splits a character; a
short character gap runs two together), and no decoder fully recovers what the sender
did not send, so the limit is four times G1's, at +7 dB more signal. The plan's
indicative value (8 % at +10 dB, σ 15 %) is kept.

**G5, QSB at 10 %.** Rayleigh fading spends about 10 % of the time more than 10 dB below
its mean, and characters keyed in a deep fade are lost to any decoder. At 0.5 Hz the fades
are a few characters long; at 0.1 Hz the level changes slowly, which tests the trackers'
release. The plan's indicative value is kept.

**G6 and G7, off-pitch and QRM at 3 %.** Operators rarely zero-beat exactly, so ±100 Hz
off the pitch (outside the default ±50 Hz channel) must decode almost as well as on it.
That needs an automatic frequency control (AFC) or a wide bandwidth; the gate does not
prescribe which. Equal-level QRM 200 to 250 Hz away is ordinary on a busy band and must
be rejected by the channel filter (a 4th-order filter is more than 20 dB down there). A
small allowance over G1 covers the AFC's lock-in at the start.

**G8 and G9, one false character per minute.** On an empty band the decoder should be
almost silent: false text annoys users more than missed text (`cw_decode.md` §8). One
per minute is visible but not distracting. A tuning carrier at the pitch must not print
text either; its on and off edges are inside the window, so a single `T` per edge would
fail the gate. The development set runs 2 minutes of noise per bandwidth and the held-out
set 6, so on the held-out set the limit means at most 6 characters per bandwidth.

**G10 and G11, acquisition.** Acquisition is the number of characters keyed before the
first fully correct word of two or more characters. The decoder starts with no knowledge
of the speed or the level; it must learn the dot length from the first few elements. Five
characters is about one word: the first word may be lost, the second should not be.

**G12, WPM within ±10 %.** The speed estimate is displayed and sent over CAT, and the
gap thresholds depend on it. ±10 % is one step of a typical keyer speed knob at 20 WPM
(2 WPM). For Farnsworth the reference is the character speed (25 WPM), since that is what
the elements show.

**G13, latency.** A character cannot be emitted before the gap after it is long enough to
rule out another element: a character gap is 3 dots, so the decision is made a little
after 2 dots. The limit allows 3 dots plus 50 ms for the filters and the debounce, so a
character appears before the next one starts at any machine speed. At 20 WPM that is
230 ms.

**G14, level independence.** The level at the zero-in tap is not known statically
(`signals.py` docstring), so the decoder must be scale-invariant. Scaling the whole input
by 50 dB must not change the CER by more than one point.

**G15 and G16, cost.** From the plan (C1/C2): at most 6k cycles per 4 ms block (0.4 % of
the 1,474,560-cycle budget) and about 1.5 KB of state; C2 adds 3 KB of code. G15 and G16
are the lab's estimates (operation counts and a state layout); C2 measures the C kernel.
As set, G15 allows 10,000 cycles priced on the serial basis (WS10 D10.1: every dependent
float operation pays the full latency), in place of the proposed 6,000 on an unstated
basis.

## Open for the maintainer

- The SNR levels: stricter (for example G1 at 0 dB) makes the model work harder for
  weak signals; looser makes the gate a smoke test.
- Whether G2 (40 WPM) should be gated at all, or reported only.
- Whether the poor fist should have a gate (for example CER ≤ 20 % at +20 dB).
- Whether G8 should apply to every bandwidth or only to the default 100 Hz. Narrow
  bandwidths make noise look like slow CW, so 25 Hz is the hardest case.
