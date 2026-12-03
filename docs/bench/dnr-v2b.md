# Bench procedure: DNR v2 stage B (Wiener NR and WS5's DNF in compiled C)

| field | value |
|---|---|
| ID | dnr-v2b |
| Version | 3 |
| Owner | WS6 (stage B) |
| Targets | DSP |
| Radio activity | flash, receive only |
| Needs first | **`dsp-noop-hook` passed**, `dnr-v2a` run (for image V), `flash-dsp` (rollback drill with S), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

Phase 1 (sections 5.1–5.6) runs with MAIN stock. Phase 2 (section 5.7) runs with WS7's
MAIN image, which must first be proven alone. **Do not run either before `dsp-noop-hook`
has passed.** That procedure is the only test
that our compiled C returns correctly through the DNR call site on a real radio. If it
has not passed, a failure here cannot be told apart from an integration fault. WS2 #60
is answered: the stock DNF's RAM is safe to borrow once all three calls into the stock DNF
are redirected (`analysis/dsp/NOTES.md` §7.4, verified static). Image **B** does not
borrow it anyway (the no-borrow layout, recommended in `patches/dnr-v2b/README.md`); the
canary image **C** (session 2, step 9) tests WS2's residual risk on the radio. **Nothing
goes on a radio until `dsp-noop-hook` has passed** (maintainer decision).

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

Image **B** runs our compiled C at five stock call sites (`patches/dnr-v2b/README.md`):

- the DNR call site;
- the DNF call site, where WS5's DNF replaces the stock one;
- the start-up call to the stock DNF init (our set-up);
- the INT5 call to the stock DNF init, which now only raises a flag; the DNF is reset at
  the start of its next block, never in interrupt context;
- the start-up call to the parameter initialiser, after which the gates of IDs
  0x7A–0x7D are opened, before the first audio block.

MAIN stays stock in this version, so MAIN never sends the new parameter IDs (WS7 #84). In
that state B is designed to behave as follows:

- **DNR, every mode:** stage-A LMS, exactly as v2a's image **V**. B carries the same v2a
  parameter rows and the same −10/+10 dB scaling, now in C.
- **DNF off:** identical to V and S. Both the stock DNF and ours clip at ±0.9 and pass the
  audio through.
- **DNF on:** WS5's DNF at NORMAL speed instead of the stock DNF. It sounds different by
  design.

Phase 1 decides whether B is safe and correct with MAIN stock. It covers:

- the boot loader accepts the record grown to 11,912 bytes;
- the top of the data area is free at run time;
- the DSP keeps up with the cycle load;
- the LMS path is unchanged;
- WS5's DNF works on the radio.

**Phase 2** (section 5.7) covers:

- the Wiener path for voice;
- the switch between Wiener and LMS when the mode changes;
- the DNR ALGORITHM override (menu 162, approved);
- DNR RESPONSE (menu 160);
- DNF SPEED (menu 161).

It needs WS7's MAIN image with the new senders and menu items (#84). The
one-CPU-per-session rule (`docs/bench/README.md`) still holds, so phase 2 takes two
sessions, in the order the maintainer decided:

1. **Session 1: MAIN only.** WS7's MAIN image with the DSP stock (S), proven on its own
   with WS7's bench procedure.
2. **Session 2: DSP only.** Keep that proven MAIN, and change only the DSP to **B**.

**Why session 1 is safe** [verified static; WS2 #8, NOTES §12.3 and §12.5 in #103]:

- **Stock start-up.** The stock DSP's start-up (the parameter initialiser 0x1180EF84,
  called at 0x11814FC0) clears the link's gate table at `0x1183210C + 2·id` and opens
  exactly 53 IDs; 0x7A–0x7D are not among them, and nothing else writes the table.
- **Stock DSP ignores our IDs.** The receiver skips the store for any ID whose gate
  halfword is zero, and still acknowledges it. No stock code reads those fields. So a
  stock DSP's audio is unchanged whatever MAIN sends there.

## 2. Images under test

DSP only; MAIN and TFT stay stock. Build each image locally and check its SHA-256 before
flashing. Never commit images. `<stock>` is the official `AH067_V0112.dat`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock DSP V01.12 | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **V** | v2a complete (from `dnr-v2a`) | `uv run ft991a build <stock> patches/dnr-v2a/dnr-v2a.toml -o build-V` | `f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072` (124,192 bytes) |
| **B** | v2b, no-borrow layout, with the v2a parameter rows (**not for release**) | `uv run ft991a build <stock> patches/dnr-v2b/dnr-v2b-noborrow.toml patches/dnr-v2a/dnr-v2a-params.toml -o build-B` | `3d0a3370f3bfd4af6ebfcd3055ed613021e73cc20abb17da44b88fe87609648e` (135,788 bytes) |
| **C** | B's code plus the canary over the stock DNF's RAM (**bench only**; session 2, step 9) | `uv run ft991a build <stock> patches/dnr-v2b/dnr-v2b-canary.toml patches/dnr-v2a/dnr-v2a-params.toml -o build-C` | `ea63b8b9af71aec4f8ff28758302dbf7c11c4220f29a5ea2f9a66ac086a47505` (136,332 bytes) |

The borrow layout (`patches/dnr-v2b/dnr-v2b.toml`, with the parameter rows
`4ebe105c9f3f52b05f98c8d93d4114a42de874b0e257c4793805c52ef53ba8c3`) is not run in this
version; C decides whether a later version may use it.

Updater: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`. Run it on your own
Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply. The antenna socket goes to a signal generator through
  a step attenuator, or to a 50 Ω termination.
- PC with the FT-991A USB driver: the CAT COM port and the USB audio codec.
- Audio recorder on the PC: 48 kHz, 16-bit or better, mono, from the radio's USB audio
  output. Fix the PC input level once and do not touch it again (no AGC on the PC side).
- Signal generator able to give an unmodulated carrier.
- Settings held fixed for every image. Note them in the log.

  | setting | value |
  |---|---|
  | mode, frequency | USB, 14.200 MHz (generator at 14.2010 MHz for a 1 kHz tone), unless a step says otherwise |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, NOTCH, CONTOUR, APF | all off |
  | AF gain (speaker) | low, fixed; the recording comes from USB audio |
  | USB audio output level (menu) | fixed; record the menu value |

- DNR control: the front panel or CAT `NR0n;` (on/off) and `RL0nn;` (level 01–15). DNF
  control: the front panel DNF function (or the CAT command the CAT manual gives for it).
  Record which you used.

## 4. Before you start

1. Confirm that `dsp-noop-hook` has passed and its log is committed. If not, **stop**.
2. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_1612-B.pdf`,
   "How to Update the DSP Firmware"). DSP write mode is entered by holding
   [F(M-LIST)] + [MENU(SETUP)] + [BAND] while pressing [POWER].
3. **Prove the rollback first.** Flash **S** with FW-DSP.exe (`flash-dsp`, stock to
   stock) and pass `smoke-test`.
4. Check the SHA-256 of **V**, **B**, **C** and FW-DSP.exe against section 2, and record
   them. A mismatch is a stop condition.
5. Set the radio up as in section 3 and save the settings (power-cycle once and check
   they persist).
6. Make the reference recordings of steps 5.2–5.4 with **S** (file names `S-…`), then
   flash **V**, run `smoke-test`, and repeat them (`V-…`).

## 5. Steps

### 5.1 Flash B and boot

1. Flash **B** (`flash-dsp`, section 5 of that procedure) and power-cycle.
   **Expect:** the radio starts normally, with a display and receive audio.
   **Record:** boots yes or no, and any error shown.
2. Run `smoke-test`.
   **Expect:** it passes exactly as with S.
   **Record:** passed yes or no.

*B runs our code on every block (the DNF call site, whether DNF is on or off) and at
start-up (the parameter initialiser and the DNF set-up). A fault in the load or the memory
layout would show here: no audio, a crash or repeated resets.*

### 5.2 DNR off, DNF off

1. DNR off, DNF off. Generator off, 50 Ω on the input. Record 10 s
   (`<img>-off-noise.wav`).
2. Generator carrier for a 1 kHz tone at −107 dBm (S5–S6). Record 10 s
   (`<img>-off-tone.wav`).
   **Expect:** B sounds and measures the same as V and S (tone level within 0.5 dB, same
   noise floor, no new tones or clicks).
   **Record:** tone level and noise level for S, V and B, and "B same as V" yes or no.

### 5.3 DNR on (LMS path), DNF off

For levels 1, 5, 8, 12 and 15:

1. Generator at the 1 kHz tone, about −120 dBm (just audible over the noise with DNR off;
   use the same value for every image). Set the level, turn DNR on and wait 5 s.
2. Record 10 s (`<img>-L<nn>-weak.wav`).
   **Expect:** B is indistinguishable from V at the same level. The same code runs, with
   the same tables and the same scaling.
   **Record:** NR heard (0 none … 5 strong), artefacts, and "B same as V" yes or no.

Repeat level 8 in CW (CW mode, 14.050 MHz, generator 700 Hz above, 500 Hz width) and in
DATA-USB (`<img>-cw-L08.wav`, `<img>-data-L08.wav`).
**Expect:** B same as V. With MAIN stock, every mode uses the LMS path.

### 5.4 DNF (WS5's kernel at NORMAL speed)

1. DNR off. Use the 1 kHz tone at −90 dBm, so it
   stands well above the noise. Turn DNF off, record 3 s, turn DNF on, and keep
   recording for 10 s (`<img>-dnf-tone.wav`).
   **Expect (B):** the tone falls clearly within a few seconds and stays down. Behaviour
   differs from S and V: a different algorithm, a different speed and no 5 s hand-over
   cycle.
   **Record:** tone level before DNF on, 3 s after and 10 s after, for S and B; any
   pumping, clicks or distortion.
2. With DNF on, sweep the generator slowly from 500 Hz to 2.5 kHz audio over 20 s
   (`<img>-dnf-sweep.wav`).
   **Expect:** the notch follows the tone. Speech-band noise is not visibly coloured when
   the tone is off.
3. Generator off, DNF on, 50 Ω on the input. Record 10 s (`<img>-dnf-noise.wav`).
   **Expect:** noise like DNF off, with no tones, clicks or level jumps.
4. **Overload.** Generator at −30 dBm for 5 s, then back to −90 dBm (`<img>-dnf-ovl.wav`).
   **Expect:** no lasting distortion or silence after the strong signal. The ±0.9 clip
   applies in every mode, as in stock.

### 5.5 Resets and mode changes

1. DNF on, tone at −90 dBm. Change mode USB → CW → USB, then band 20 m → 40 m → 20 m, then
   power-cycle. Listen after each change (`B-resets.wav` across the sequence).
   **Expect:** audio returns after each change, as with S. The DNF re-adapts. Our reset
   runs at start-up, and whenever INT5 raises the flag: the stock INT5 path re-runs the
   DNF init on every block while bits 12–15 of parameter ID 0x70 are set (NOTES §7.4; what
   ID 0x70 means is not known). B then resets the DNF at the start of its next block.
   **Record:** any change that gives silence, noise bursts or a reset.

### 5.6 Long run under the heaviest load

1. CW mode (the stock load is highest there), DNR on at level 8, DNF on, generator at
   the weak tone. Leave the radio receiving for 30 minutes, then listen and record 10 s
   (`B-long.wav`).
   **Expect:** no change in sound, no resets, no lock-up, no audio dropouts. This catches
   a cycle overrun, a stack fault or a run-time collision in the top of the data area
   that the short steps would miss.
   **Record:** any reset, silence, crackle or change, and when it happened.

### 5.7 Phase 2: WS7's MAIN image (two sessions)

Run this only after 5.1–5.6 have passed and WS7's MAIN PR (#84) has merged. **M** is
WS7's MAIN image. Build it as WS7's procedure says, and check it against the SHA-256
pinned there. Each session changes one CPU only.

**Session 1: M with stock DSP S** (`flash-main`; `smoke-test`; WS7's procedure).

1. With S in the DSP, flash **M**, power-cycle and run `smoke-test`.
   **Expect:** it passes exactly as with stock MAIN.
2. Repeat 5.2 and 5.3 (levels 5 and 15) and 5.4 step 1, as `M+S-…` recordings. Step
   through menus 160, 161 and 162, and change mode USB → CW → DATA-USB → USB.
   **Expect:** audio the same as the S recordings in every step, whatever the new menus
   are set to. The stock DSP ignores IDs 0x7A–0x7D (section 1) [inferred].
   **Record:** "M+S same as S" yes or no for each step. Any difference is a stop
   condition: roll back MAIN (`flash-main`) before anything else.
3. Leave **M** in the radio, with the new menus back at their defaults (NORMAL, NORMAL,
   AUTO).

**Session 2: B under the proven M** (`flash-dsp`; `smoke-test`).

1. Flash **B** into the DSP, power-cycle and run `smoke-test`.
2. **AUTO, voice.** USB with DNR on at levels 5 and 12, and the weak 1 kHz tone of 5.3
   (`MB-usb-L<nn>.wav`).
   **Expect:** Wiener noise reduction: steadier background, no LMS "watery" artefacts.
   The audio is delayed by about 41 ms; that is expected.
   **Record:** NR heard (0–5), artefacts, compared with the V recordings.
3. **AUTO, CW and data.** CW and DATA-USB at level 8 (`MB-cw-L08.wav`, `MB-data-L08.wav`).
   **Expect:** the same as V (the LMS path).
4. **Mode switch.** At level 8, switch USB → CW → USB while recording (`MB-switch.wav`).
   **Expect:** a short gap of up to about 41 ms when Wiener restarts, then normal audio.
   No lasting silence, clicks or resets.
5. **DNR RESPONSE (menu 160).** In USB at level 8, set FAST, then NORMAL
   (`MB-response.wav`).
   **Expect:** FAST has less delay (about 20 ms) and slightly more artefacts. The change
   takes effect within a fraction of a second, without a reset.
6. **DNR ALGORITHM (menu 162).** In USB, set LMS: expect the same as V. In CW, set WIENER:
   expect Wiener on CW. This is the heaviest load, so leave it for 10 minutes. Set it
   back to AUTO (`MB-algo.wav`).
   **Expect:** no crackle or dropouts in the 10 minutes on CW with WIENER.
7. **DNF SPEED (menu 161).** Repeat 5.4 step 1 at SLOW, NORMAL and FAST
   (`MB-dnf-<speed>.wav`).
   **Expect:** the tone falls faster at FAST and slower at SLOW.
8. **Long run.** Repeat 5.6 in USB (Wiener, level 8, DNF on) for 30 minutes
   (`MB-long.wav`).
9. **Canary over the stock DNF's RAM (image C; WS2's check, NOTES §7.4).** C is B plus a
   check: at start-up it fills the whole stock DNF RAM (0x11822000–0x11825C77, which B and
   C never use) with a known pattern, checks 64 words of it on every block (the whole range
   about every quarter second), and **mutes the receive audio for good** if any word has
   changed. Only a power cycle clears the mute. A mute means something in the stock image
   still writes that RAM, so the borrow layout must not be used.
   1. Flash **C** (`flash-dsp`), power-cycle and run `smoke-test`.
      **Expect:** it passes, as with B.
   2. With DNR at level 8 and DNF on, go through: USB, LSB, CW, DATA-USB, AM and FM (one
      minute each); band changes 20 m → 40 m → 80 m → 20 m; DNR off and on; DNF off and
      on; menus 160, 161 and 162 through all their values; a power cycle (`MC-sweep.wav`
      across the sequence).
      **Expect:** receive audio never goes silent apart from the normal short gaps.
      **Record:** "muted" yes or no, and if yes, the last action before it.
   3. Transmit is not covered: this procedure is receive only. WS2 also suggests the
      check across TX/RX changes; that needs a later version with the standard
      dummy-load blocks.
   4. Flash **B** back (or S at the end of the session, section 7).

## 6. Stop conditions

Stop testing B and **roll back to S (section 7) immediately** if any of these happen:

- `dsp-noop-hook` has not passed (section 4, step 1).
- Phase 2: M with stock DSP sounds different from S (session 1), or session 2 is
  started without session 1 having passed.
- A hash in section 2 does not match.
- The updater reports an error, or the transfer stops part way. Follow the official
  guide's retry advice; if the retry fails, roll back.
- The radio does not start, or it starts with no receive audio, a frozen display or
  repeated resets.
- In steps 5.2 or 5.3, B sounds clearly different from V: louder or quieter by more than
  about 1 dB, distorted, clicks, missing audio, or a DNR that behaves differently.
- At any step: crackle, dropouts or periodic clicks. These are the signs of a cycle
  overrun.
- The radio gets hot, smells or draws unusual current.
- Anything makes you unsure whether the radio is safe. Stopping is always allowed.

A canary mute in session 2, step 9 is **not** a safety stop: B and C do not use that RAM.
Record the last action before it, power-cycle (which clears it), and end step 9; it means
the borrow layout must not be used.

When a stop condition is hit, record it with the step, mode, level and file name.

## 7. Rollback

1. Enter DSP write mode (section 4, step 2) and flash **S** (SHA-256 `56e94400…3dc2c5`)
   with FW-DSP.exe (`flash-dsp`, section 7).
2. Power-cycle, run `smoke-test`, then repeat 5.2 and compare with the S recordings.
3. Record that the rollback succeeded.

DSP write mode is run by a boot loader that is resident in the radio and not in the
`.dat`. B does not touch it (`analysis/dsp/NOTES.md` §7.1), so a bad application image
should not stop the rollback path. This is [inferred]. `dsp-noop-hook` and step 4.3 test
the path before B is flashed.

## 8. Results log

Copy `logs/TEMPLATE.md` to `docs/bench/logs/dnr-v2b-<YYYY-MM-DD>.md`, fill in its common
header, and paste this below it. Do not commit the recordings themselves unless the
maintainer decides to; list their names and SHA-256.

```
dsp-noop-hook passed (log): …
Rollback proven with S before testing (4.3): yes/no
V, B, C and FW-DSP.exe SHA-256 checked: yes/no
Settings as in section 3: yes/no (differences: …)

| step | S | V | B | B same as V | notes |
|---|---|---|---|---|---|
| 5.1 boots / smoke-test | — | | | — | |
| 5.2 DNR off, noise level | | | | | |
| 5.2 DNR off, tone level | | | | | |
| 5.3 level 1 | | | | | |
| 5.3 level 5 | | | | | |
| 5.3 level 8 | | | | | |
| 5.3 level 12 | | | | | |
| 5.3 level 15 | | | | | |
| 5.3 CW level 8 | | | | | |
| 5.3 DATA-USB level 8 | | | | | |
| 5.4 DNF tone: before / 3 s / 10 s | | — | | — | |
| 5.4 DNF sweep, noise, overload | | — | | — | |
| 5.5 mode, band, power cycle | | — | | — | |
| 5.6 30 min CW, level 8, DNF on | — | — | | — | |

Phase 2, session 1 (M + S): same as S in 5.2 / 5.3 / 5.4 / menus / mode changes: yes/no (…)
Phase 2, session 2 (M + B):

| step | result | notes |
|---|---|---|
| 5.7.2 AUTO voice, L05 / L12 | | |
| 5.7.3 AUTO CW / data (same as V) | | |
| 5.7.4 mode switch | | |
| 5.7.5 DNR RESPONSE FAST / NORMAL | | |
| 5.7.6 DNR ALGORITHM LMS on USB / WIENER on CW 10 min | | |
| 5.7.7 DNF SPEED slow / normal / fast | | |
| 5.7.8 30 min USB, Wiener level 8, DNF on | | |
| 5.7.9 canary (C): muted in the sweep (last action before it) | | |

Stop condition hit (where): none / …
Rollback to S at the end: done / result:
Recordings (file, SHA-256):
Notes:
```
