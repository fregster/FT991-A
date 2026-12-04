# Bench procedure: vendor CAT commands YN (DNR engine) and YL (DNR level)

| field | value |
|---|---|
| ID | cat-dnr |
| Version | 1 |
| Owner | WS7 D7.3 |
| Targets | MAIN |
| Radio activity | receive only |
| Needs first | `round-c-main` 5.1 (MF flashed, `smoke-test` passed), with DF in the DSP and TF in the TFT |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**. It has no session of its own: it runs inside session C-M, as step 5.2
step 6 of `round-c-main`, on the image already in the radio.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

Specific to this procedure:

- Type only the commands in the tables below. In particular never type `TX`, `MX`, `AC`
  or any `EX` set other than the ones listed: a typing slip can key the radio.
- Use the **Enhanced** COM port only (`docs/bench/README.md`, "USB and COM ports").
- Every `YN` set writes the menu block to EEPROM, as an `EX` set does. The steps send
  about 15; do not repeat them in a loop.

## 1. Purpose

Decide whether the vendor CAT commands `YN` and `YL` (`patches/cat-dnr/`,
`docs/cat/vendor-commands.md`) can be released with `main-final`:

- `YN` reads and sets the same setting as menu 162 DNR ALGORITHM, with the YN numbering
  (0 AUTO, 1 LMS, 2 Wiener, 3 NLMS), keeps it over a power cycle, and the DSP follows it;
- `YN3;` selects NLMS (menu 162 `NLMS`), and every malformed form answers `?;`;
- `YL` reads and sets the stock DNR level (01–15) exactly as `RL0` does, and never
  switches DNR on or off;
- `RL`, `NR` and `EX162` answer exactly as before.

It also records whether a `YL` or `YN` set produces any auto-information output, which
static analysis could not settle (`patches/cat-dnr/README.md`, "Auto-information").

## 2. Images under test

The image in the radio from `round-c-main`: **MF** in MAIN, **DF** in the DSP and **TF** in
the TFT. Their build commands and SHA-256 are in section 2 of `round-c-main`,
`round-c-dsp` and `round-c-tft`; this procedure copies no hash. Nothing is flashed here.

## 3. Equipment and setup

- The PC and cable of session C-M, with a serial terminal on the **Enhanced** COM port that
  sends typed text without a line ending (local echo on, no CR/LF translation), as in
  `cat-build-id` section 3.
- An antenna for band noise (the steps listen to band noise only).
- Settings: USB on a quiet 20 m or 40 m frequency, AGC as usual, `AI` off (`AI0;`).
  Menu 162 at `AUTO` and DNR on with a level you note (`RL0;` answers it).

## 4. Before you start

1. `round-c-main` 5.1 has passed in this session (MF boots, `smoke-test` passes).
2. Note the current DNR level and DNR state: type `RL0;` and `NR0;`. **Record:** both
   answers. Section 7 restores them.

## 5. Steps

5.1. Stock answers. Type, one at a time, waiting for each answer:

| type | expect |
|---|---|
| `NR0;` | `NR01;` (DNR on, as set in section 3) |
| `RL0;` | `RL0nn;`, the level noted in section 4 |
| `EX162;` | `EX1620;` (AUTO) |

   **Record:** each answer.

5.2. YN reads and sets. Type in this order:

| type | expect | then check |
|---|---|---|
| `YN;` | `YN0;` | |
| `YN1;` | nothing | |
| `YN;` | `YN1;` | `EX162;` → `EX1622;`; menu 162 shows `LMS` |
| `YN2;` | nothing | |
| `YN;` | `YN2;` | `EX162;` → `EX1621;`; menu 162 shows `WIENER` |
| `YN0;` | nothing | |
| `YN;` | `YN0;` | `EX162;` → `EX1620;`; menu 162 shows `AUTO` |
| `YN3;` | nothing | `YN;` → `YN3;`; `EX162;` → `EX1623;`; menu 162 shows `NLMS` |
| `YN0;` | nothing | `YN;` → `YN0;` |
| `YN4;` | `?;` | |
| `YN00;` | `?;` | |
| `YNA;` | `?;` | |
| `yn;` | nothing, or `?;` (lower case is ignored, ADR 0006) | |

   **Record:** every answer and each menu 162 reading.

5.3. Menu to CAT. Set menu 162 to `LMS` with the dial and leave the menu. Type `YN;`.
   **Expect:** `YN1;`. Set it back to `AUTO`; `YN;` gives `YN0;`.
   **Record:** both answers.

5.4. The DSP follows YN (needs DF). In USB with DNR on at level 8, listen to band noise
   for about 10 s after each of `YN1;` (LMS), `YN2;` (Wiener) and `YN0;` (AUTO).
   **Expect:** the same change in sound as turning menu 162 to `LMS`, `WIENER` and `AUTO`
   (`round-c-main` 5.3 step 5): Wiener a steadier background without LMS's "watery"
   artefacts, and AUTO in USB sounds like Wiener. Then `YN3;` (NLMS): with a DF that has no
   NLMS it sounds exactly as AUTO; with `dnr-v2b-nlms` in DF, as menu 162 `NLMS`. Each change
   takes effect within about a
   second, with at most a short gap; no click, howl or reset.
   **Record:** what you hear for each, and any gap or noise at the switch.

5.5. YL. Type in this order:

| type | expect | then check |
|---|---|---|
| `YL;` | `YLnn;`, the same nn as `RL0;` in section 4 | |
| `YL05;` | nothing | `RL0;` → `RL005;`; `YL;` → `YL05;`; the DNR level on the display is 5 |
| `YL15;` | nothing | `RL0;` → `RL015;` |
| `YL01;` | nothing | `RL0;` → `RL001;` |
| `YL00;` | `?;` | `RL0;` still `RL001;` |
| `YL16;` | `?;` | |
| `YL5;` | `?;` | |
| `YL005;` | `?;` | |
| `YLA5;` | `?;` | |
| `NR0;` | `NR01;` | YL did not change DNR on/off |

   Then turn DNR off with the DNR key (or `NR00;`) and type `YL08;`. **Expect:** nothing,
   `NR0;` still `NR00;`, `RL0;` → `RL008;`. Turn DNR back on.
   Then change the DNR level with the front-panel control and type `YL;`. **Expect:** the
   new level, the same as `RL0;`.
   **Record:** every answer.

5.6. Persistence. Type `YN1;` and `YL07;`, then switch the radio off and on.
   Type `YN;` and `YL;`. **Expect:** `YN1;` and `YL07;`; menu 162 shows `LMS`.
   Then type `YN0;`. **Record:** both answers after the power cycle.

5.7. Auto-information (records a fact; there is no pass or fail on what AI shows). Type
   `AI1;`. Turn the DNR level one step with the front-panel control and note anything the
   terminal shows. Then type `YL09;` and note anything it shows, and `YN2;`, then `YN0;`,
   noting anything shown. Type `AI0;`.
   **Expect:** `YL` and `YN` show nothing of their own: at most what the same change from
   the panel or menu shows (for example an `RL0nn;` line).
   **Record:** exactly what appeared after each, or "nothing".

5.8. Optional, if a PC is connected to the rear CAT jack: repeat the `YN;`, `YN1;`,
   `YN;`, `YN0;`, `YL;` and `YN3;` lines of 5.2 and 5.5 there. **Expect:** the same answers.
   **Record:** the answers, or "not done".

## 6. Stop conditions

Stop, record it, and go to section 7 if:

- any stock answer in 5.1 or in the "then check" columns differs from its **Expect**;
- `YN` or `YL` answers anything other than the table says, or a set gives an answer;
- `YL` switches DNR on or off, or a refused form (`?;`) changes `RL0;` or `YN;`;
- a value does not survive the power cycle in 5.6;
- `YN` changes the sound differently from menu 162 in 5.4, or gives silence, a howl, a
  click that does not stop, or a reset;
- the radio resets, freezes, transmits, or the CAT port stops answering.

## 7. Rollback

Nothing is flashed, so there is nothing to roll back here. Restore the settings: `YN0;`
(or menu 162 `AUTO`), the DNR level and state noted in section 4 (`RL0nn;`, `NR0x;`), and
`AI0;`. If a stop condition was hit, the C-M session stops too: follow `round-c-main`
section 7.

## 8. Results log

Inside the `round-c-main` log, add:

```
cat-dnr (5.2 step 6 of round-c-main)
| step | command | answer | expected | menu 162 / RL0 / NR0 check |
|---|---|---|---|---|
| 5.1 | NR0; / RL0; / EX162; | | NR01; / RL0nn; / EX1620; | |
| 5.2 | (one row per line of the table) | | | |
| 5.3 | YN; after menu LMS / AUTO | | YN1; / YN0; | |
| 5.5 | (one row per line of the table) | | | |
| 5.6 | YN; / YL; after power cycle | | YN1; / YL07; | |

5.4 sound with YN1 / YN2 / YN0:
5.5 DNR off then YL08: NR0 = , RL0 =
5.5 front-panel level then YL:
5.7 AI output after: panel level step / YL09; / YN2; / YN0;:
5.8 rear jack:
Stop condition (step), if any:
```
