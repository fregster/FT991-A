# Bench procedure: DNR v2 stage A (WS4 D4.3)

| field | value |
|---|---|
| ID | dnr-v2a |
| Version | 1 |
| Owner | WS4 D4.3 |
| Targets | DSP |
| Radio activity | flash, receive only |
| Needs first | `flash-dsp` (rollback drill with S), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

## 1. Purpose

Compare the FT-991A DSP receive noise reduction (DNR) on stock firmware, the third-party
"DNR NEWGEN BACKPORT" and DNR v2a, with DNR off and at levels 1–15. The run decides
whether v2a can be released, by closing these items of the gate in
`analysis/dsp/dnr_v2a.md` §5:

- the DSP boot loader accepts the grown record that carries the wrapper, and the wrapper
  range is free at run time. Both are unverified until V passes step 5.1; the static
  evidence is in spec §4.5;
- with DNR off, v2a sounds and measures the same as stock;
- **the release gate, relative to stock** (maintainer decision, 2026-12-02): at every
  level 1–15 and on every test signal, V is **no worse than S at the same level and
  signal**. It must diverge no more often, and recover no slower, than S. The model half
  of this gate passes (WS5, `lab/reports/d5.2-dnr-lms-evaluation.md`, PR #34). WS5 also
  found that stock diverges at full scale in the model, so "never diverges" is not the
  criterion;
- the input level that reaches the DNR is suitable for the FTDX10 scaling (compare V with P).

It also measures the fade-in and fast-start durations, which checks the 12 kHz processing
rate that is inferred in `analysis/dsp/NOTES.md` §9.

## 2. Images under test

DSP only; MAIN and TFT stay stock. Build each image locally and check its SHA-256 before flashing. Never commit images.
`<stock>` is the official `AH067_V0112.dat`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock DSP V01.12 | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **T** | third-party backport (reference) | `uv run ft991a build <stock> tests/golden/patchsets/third-party-dnr-retune.toml -o build-T` | `4d600ac2170b7104d1b1ff29d57c11fcd09fc8923377ef9405c3df28b1a58136` |
| **P** | v2a parameters only (diagnostic, **not for release**) | `uv run ft991a build <stock> patches/dnr-v2a/dnr-v2a-params.toml -o build-P` | `e94e94af4ada224e817149d81390bb21fac99155cc2d7ea716ccb64e4f5ac9ac` |
| **V** | v2a complete: P plus the −10/+10 dB wrapper (diagnostic name `not-for-release` until this run passes) | `uv run ft991a build <stock> patches/dnr-v2a/dnr-v2a.toml -o build-V` | `f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072` (124,192 bytes) |

Updater: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`. Run it on your own
Windows PC.

V is 220 bytes longer than stock: it grows one record of the `.dat`. FW-DSP.exe accepts
files up to 256 KiB.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply. The antenna socket goes to a signal generator through
  a step attenuator, or to a 50 Ω termination. Use a real antenna only in step 5.4.
- PC with the FT-991A USB driver: the CAT COM port and the USB audio codec.
- Audio recorder on the PC: 48 kHz, 16-bit or better, mono, from the radio's USB audio
  output. Fix the PC input level once and do not touch it again (no AGC on the PC side).
- Signal generator able to give: an unmodulated carrier; a 1 kHz-modulated AM or SSB
  test tone; and (optionally) a noise source.
- Settings held fixed for every image. Note them in the log.

  | setting | value |
  |---|---|
  | mode, frequency | USB, 14.200 MHz (generator at 14.2010 MHz for a 1 kHz tone) |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, DNF, NOTCH, CONTOUR, APF | all off |
  | AF gain (speaker) | low, fixed; the recording comes from USB audio |
  | USB audio output level (menu) | fixed; record the menu value |

- DNR control: the front panel or CAT `NR0n;` (on/off) and `RL0nn;` (level 01–15),
  sent by you from the PC. Record which you used.

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_1612-B.pdf`,
   "How to Update the DSP Firmware"). DSP write mode is entered by holding
   [F(M-LIST)] + [MENU(SETUP)] + [BAND] while pressing [POWER].
2. **Prove the rollback first.** Flash **S** (stock) with FW-DSP.exe and check the radio
   receives normally. This shows the updater, cable and COM port work before any
   modified file goes in.
3. Record the stock DSP version shown by the radio (if it shows one) and the four
   SHA-256 values from section 2.
4. Make sure the radio is set up as in section 3, then save the settings (power cycle once
   and check they persist).

## 5. Steps

Do sections 5.1–5.4 for each image, in the order **S, T, P, V**. After every flash:
power the radio off and on, then do the reset step the official guide gives after an
update (if it gives one).

### 5.1 Boot and DNR off

1. Flash the image (section 4, step 1) and power-cycle.
   **Expect:** the radio starts normally, with a display and receive audio.
   **Record:** boots yes or no, and any error shown.
   *For V, this step is the first test of the grown DSP record. If V boots and steps 2–3
   match S, record it: this is the bench evidence that promotes the wrapper range from
   inferred to verified free (spec §4.5).*
2. DNR off. Generator off, 50 Ω on the input. Record 10 s (file `<img>-off-noise.wav`).
3. Generator carrier for a 1 kHz tone at −107 dBm (S5–S6). Record 10 s
   (`<img>-off-tone.wav`).
   **Expect for V:** the same as S (the wrapper does not scale with DNR off). For T and P:
   also the same as S, because DNR off bypasses the DNR in every image.

### 5.2 Levels 1–15 on a weak tone in noise

For each level 1, 2, …, 15:

1. Generator at the 1 kHz tone, about −120 dBm: adjust it once, for S, so that the tone is
   just audible over the noise with DNR off, and use that value for every image. Set the
   level, turn DNR on, and wait 5 s.
2. Record 10 s (`<img>-L<nn>-weak.wav`).
3. **Record:** tone audible (yes or no); noise reduction heard (0 none … 5 strong);
   artefacts (none, "watery", ringing, tonal, distortion).

### 5.3 Full-scale stability (the divergence check)

For each level 1–15:

1. Generator at −33 dBm (S9 + 40 dB), 1 kHz tone. DNR on at the level. Record 20 s
   (`<img>-L<nn>-strong.wav`).
2. Step the generator to −13 dBm (S9 + 60 dB) for 10 s, then back to −120 dBm, still
   recording. This catches a filter that diverges on overload and fails to recover.
3. **Record:** any howl, growing tone, sustained distortion, or audio that stays wrong
   after the signal drops. Note seconds to recover.

**Pass criterion (the release gate):** at each level, V is **no worse than S at the same
level and signal**. If S stays stable, V must stay stable. If S diverges, V may diverge
only where S does, and must recover no slower. Fill in the "V no worse than S" column of
the results log.

### 5.4 Timing and on-air listening

1. **Fade-in:** with the weak tone, DNR level 5 (below 8, so there is no fast-start), turn
   DNR **off → on** while recording.
   Measure the time for the noise to settle to its DNR-on level (`<img>-fade.wav`).
   **Expect** about 0.8 s for S and T, and about 1.7 s for P and V (1e-4 vs 5e-5 per
   sample at 12 kHz).
2. **Fast-start:** the same at level 12 (levels 8–15 adapt fast at first). The fast
   adaptation lasts about 2.0 s for S and T and about 1.25 s for P and V.
   A clear mismatch with these figures means the 12 kHz rate assumption is wrong. Note it;
   it is not a stop condition.
3. **On air (optional):** connect an antenna on a busy receive-only band segment (e.g. 40 m
   SSB). Record 30 s each at DNR off, 2, 5, 8, 12 and 15 (`<img>-air-<lvl>.wav`).

## 6. Stop conditions

Stop testing that image and **roll back to S (section 7) immediately** if any of these
happen:

- The updater reports an error, or the transfer stops part way. Follow the official
  guide's retry advice; if the retry fails, roll back.
- The radio does not start, or it starts with no receive audio, a frozen display or
  repeated resets.
- With DNR off, the audio is clearly different from S: louder or quieter by more than
  about 1 dB, distorted, or missing.
- At any level: a sustained howl or a tone that keeps growing, loud distortion, or audio
  that does not recover within about 5 s after the strong signal is removed (5.3 step 2).
- The radio gets hot, smells or draws unusual current.
- Anything makes you unsure whether the radio is safe. Stopping is always allowed.

**Stock as the reference.** WS5's model predicts that stock itself can diverge at full
scale. If the divergence stop condition hits on **S**, record it (level, signal, seconds to
recover) as the reference. There is nothing to roll back to, so power-cycle and carry on
with S's remaining levels. On T, P and V it is a stop condition as written.

When a stop condition is hit, record it with the level, signal and file name. **Do not go
on to the next image** until the cause is understood. A stop on **V** blocks the release.

## 7. Rollback

1. Enter DSP write mode (section 4, step 1) and flash **S** (SHA-256 `56e94400…3dc2c5`)
   with FW-DSP.exe.
2. Power-cycle, then repeat 5.1 steps 2–3 and compare with the S recordings.
3. Record that the rollback succeeded.

DSP write mode is run by a boot loader that is resident in the radio and not in the
`.dat`. The patches do not touch it (`analysis/dsp/NOTES.md` §7.1), so a bad application
image should not stop the rollback path. This is [inferred]: it has not been proven on a
radio. Step 4.2 tests the path with stock before any modified image is flashed.

## 8. Results log

Copy `logs/TEMPLATE.md` to `docs/bench/logs/dnr-v2a-<YYYY-MM-DD>.md`, fill in its common
header, and paste this below it. Do not commit the
recordings themselves unless the maintainer decides to; list their names and SHA-256.

```
Date:                      Tester:              Radio serial (last 3 digits):
MAIN / TFT versions (unchanged):                PC OS / FW-DSP.exe hash checked: yes/no
Rollback proven with S before testing (4.2): yes/no
Settings as in section 3: yes/no (differences: …)

| image | SHA-256 checked | boots | DNR-off same as S | stop condition hit (where) |
|---|---|---|---|---|
| S | | | — | |
| T | | | | |
| P | | | | |
| V | | | | |

Per level (one table per image):
| level | weak: tone audible | NR 0–5 | artefacts | strong: diverged? | recovers (s) | V no worse than S (V's table only) | notes |
|---|---|---|---|---|---|---|---|
| 1 | | | | | | | |
| … | | | | | | | |
| 15 | | | | | | | |

Timing:
| image | fade-in, level 5 (s) | fast-start, level 12 (s) |
|---|---|---|

Rollback to S at the end: done / result:
Recordings (file, SHA-256):
Notes:
```
