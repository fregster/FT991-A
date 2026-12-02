# Bench procedure: DSP no-op hook (our compiled C in the audio chain)

| field | value |
|---|---|
| ID | dsp-noop-hook |
| Version | 1 |
| Owner | WS6 D6.3 |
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

Decide whether code compiled by our C toolchain (ADR 0007) runs inside the FT-991A DSP
audio chain without changing anything. Image **N** sends every 48-sample block through
our hook: the hook calls the stock DNR and then an empty kernel, so the audio should be
**identical to stock** at every DNR setting. This closes the bench half of the WS6 D6.3
gate (`docs/workstreams/WS6-dsp-integration.md`). It also tests, on its own, two things
every later DSP patch relies on:

- the DSP boot loader accepts a longer `.dat` record (the record at 0x1181EAC4 grows from
  96 to 412 bytes and ends at 0x1181EC60; the file is 316 bytes longer than stock), and
  the gap 0x1181EB24–0x1181EC5F is free at run time. Both are unverified until N passes step 5.1; the static evidence is in
  `analysis/dsp/dnr_v2a.md` §4.5;
- our compiled code follows the C6000 calling convention at the DNR call site (it returns
  to the right place, with the stack and the registers stock relies on intact).

If N passes, a later failure of a real kernel (DNR v2 stage B) is in the kernel, not in the
integration.

## 2. Images under test

DSP only; MAIN and TFT stay stock. Build each image locally and check its SHA-256 before
flashing. Never commit images. `<stock>` is the official `AH067_V0112.dat`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock DSP V01.12 | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **N** | no-op hook (diagnostic, **not for release**) | `uv run ft991a build <stock> patches/dsp-noop-hook/dsp-noop-hook.toml -o build-N` | `58956bb87205c7a08827ba827cbd64b279f1cedfc983d0ff1355373c1197cc99` (124,288 bytes) |

Updater: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`. Run it on your own
Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply. The antenna socket goes to a signal generator through
  a step attenuator, or to a 50 Ω termination.
- PC with the FT-991A USB driver: the CAT COM port and the USB audio codec.
- Audio recorder on the PC: 48 kHz, 16-bit or better, mono, from the radio's USB audio
  output. Fix the PC input level once and do not touch it again (no AGC on the PC side).
- Signal generator able to give an unmodulated carrier (a 1 kHz tone in USB).
- Settings held fixed for both images. Note them in the log.

  | setting | value |
  |---|---|
  | mode, frequency | USB, 14.200 MHz (generator at 14.2010 MHz for a 1 kHz tone) |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, DNF, NOTCH, CONTOUR, APF | all off |
  | AF gain (speaker) | low, fixed; the recording comes from USB audio |
  | USB audio output level (menu) | fixed; record the menu value |

- DNR control: the front panel or CAT `NR0n;` (on/off) and `RL0nn;` (level 01–15), sent
  by you from the PC. Record which you used.

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_1612-B.pdf`,
   "How to Update the DSP Firmware"). DSP write mode is entered by holding
   [F(M-LIST)] + [MENU(SETUP)] + [BAND] while pressing [POWER].
2. **Prove the rollback first.** Flash **S** with FW-DSP.exe (`flash-dsp`, stock to
   stock) and pass `smoke-test`. This shows the updater, cable and COM port work before
   the modified file goes in.
3. Check the SHA-256 of **N** and of FW-DSP.exe against section 2, and record them. A
   mismatch is a stop condition.
4. Set the radio up as in section 3 and save the settings (power-cycle once and check
   they persist).
5. With **S** still in the radio, make the reference recordings of steps 5.2 and 5.3
   (file names `S-…`).

## 5. Steps

### 5.1 Flash N and boot

1. Flash **N** (`flash-dsp`, section 5 of that procedure) and power-cycle.
   **Expect:** the radio starts normally, with a display and receive audio.
   **Record:** boots yes or no, and any error shown.
2. Run `smoke-test`.
   **Expect:** it passes exactly as with S.
   **Record:** passed yes or no.

*If N boots and passes the smoke test, record it: this is the bench evidence that the
boot loader accepts the longer record and that our hook returns correctly. The hook runs
on every audio block whether DNR is on or off, so a fault in it would show at once (no
audio, a crash or repeated resets).*

### 5.2 DNR off

1. DNR off. Generator off, 50 Ω on the input. Record 10 s (`<img>-off-noise.wav`).
2. Generator carrier for a 1 kHz tone at −107 dBm (S5–S6). Record 10 s
   (`<img>-off-tone.wav`).
   **Expect:** N sounds and measures the same as S (tone level within 0.5 dB, same noise
   floor, no new tones or clicks).
   **Record:** tone level and noise level for S and N (any audio meter or editor), and
   "same as S" yes or no.

### 5.3 DNR on

For levels 1, 5, 8, 12 and 15:

1. Generator at the 1 kHz tone, about −120 dBm (just audible over the noise with DNR off;
   use the same value for S and N). Set the level, turn DNR on and wait 5 s.
2. Record 10 s (`<img>-L<nn>-weak.wav`).
   **Expect:** N is indistinguishable from S at the same level: the same amount of noise
   reduction and the same artefacts, if any.
   **Record:** NR heard (0 none … 5 strong), artefacts, and "same as S" yes or no.
3. **Fade-in** (level 5 only): turn DNR off → on while recording (`<img>-fade.wav`).
   **Expect:** about the same settling time as S (about 0.8 s).

### 5.4 Long run

1. DNR on at level 8, generator at the weak tone. Leave the radio receiving for 30
   minutes, then listen and record 10 s (`N-long.wav`).
   **Expect:** no change in sound, no resets, no lock-up. This catches a slow stack or
   memory fault that the short steps would miss.
   **Record:** any reset, silence or change, and when it happened.

## 6. Stop conditions

Stop testing N and **roll back to S (section 7) immediately** if any of these happen:

- A hash in section 2 does not match.
- The updater reports an error, or the transfer stops part way. Follow the official
  guide's retry advice; if the retry fails, roll back.
- The radio does not start, or it starts with no receive audio, a frozen display or
  repeated resets.
- At any step, N sounds clearly different from S: louder or quieter by more than about
  1 dB, distorted, clicks, missing audio, or a DNR that behaves differently.
- The radio gets hot, smells or draws unusual current.
- Anything makes you unsure whether the radio is safe. Stopping is always allowed.

When a stop condition is hit, record it with the step, level and file name. A stop on N
blocks every later DSP C patch until the cause is understood.

## 7. Rollback

1. Enter DSP write mode (section 4, step 1) and flash **S** (SHA-256 `56e94400…3dc2c5`)
   with FW-DSP.exe (`flash-dsp`, section 7).
2. Power-cycle, run `smoke-test`, then repeat 5.2 and compare with the S recordings.
3. Record that the rollback succeeded.

DSP write mode is run by a boot loader that is resident in the radio and not in the
`.dat`. N does not touch it (`analysis/dsp/NOTES.md` §7.1), so a bad application image
should not stop the rollback path. This is [inferred]: it has not been proven on a radio.
Step 4.2 tests the path with stock before N is flashed.

## 8. Results log

Copy `logs/TEMPLATE.md` to `docs/bench/logs/dsp-noop-hook-<YYYY-MM-DD>.md`, fill in its
common header, and paste this below it. Do not commit the recordings themselves unless
the maintainer decides to; list their names and SHA-256.

```
Rollback proven with S before testing (4.2): yes/no
N and FW-DSP.exe SHA-256 checked: yes/no
Settings as in section 3: yes/no (differences: …)

| step | S | N | same as S | notes |
|---|---|---|---|---|
| 5.1 boots / smoke-test | — | | — | |
| 5.2 DNR off, noise level | | | | |
| 5.2 DNR off, tone level | | | | |
| 5.3 level 1 | | | | |
| 5.3 level 5 (and fade-in s) | | | | |
| 5.3 level 8 | | | | |
| 5.3 level 12 | | | | |
| 5.3 level 15 | | | | |
| 5.4 30 min at level 8 | — | | — | |

Stop condition hit (where): none / …
Rollback to S at the end: done / result:
Recordings (file, SHA-256):
Notes:
```
