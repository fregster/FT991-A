# Bench procedure: bench round, configuration A: stock baseline (all three chips)

| field | value |
|---|---|
| ID | round-a-stock |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | MAIN, DSP, TFT |
| Radio activity | flash, transmit into a dummy load |
| Needs first | none |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration A (stock),
sessions A-M, A-D and A-T, one chip each. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `cat-conformance` (5.1), `tx-sanity` (stock numbers), `ext-tx` (5.1, 5.2), `tx-status-bit` (5.1), `po-in-tx` (5.1), `rx-state-bits` (5.1), `scope-spans` (stock reference), `tft-waterfall` and `scope-layout` (stock photos), `dnr-v2a` and `dnr-v2b` (S recordings), `dsp-noop-hook` (S reference).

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

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

**Receive and transmit.** Transmit only in the steps that say so, into the dummy load, and never with the signal generator connected. Swap the generator for the dummy load and back with the radio in receive and TX power at minimum.

## 1. Purpose

Prove the rollback path of every chip (a stock-to-stock reflash of each, the template's
"prove the rollback with stock first") and record every stock reference that rounds B and
C compare against: CAT answers, transmit numbers, audio recordings and scope photos. It
decides nothing about our images; a stop here means the bench path, not our code, is the
problem.

## 2. Images under test

Stock only.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-MAIN** | MAIN | stock `AH067_V0207.SFL` | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **S-DSP** | DSP | stock `AH067_V0112.dat` | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **S-TFT** | TFT | stock `TFT_AH067M_V02-00.bin` | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |

Updater, MAIN: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

Updater, DSP: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`, on your own Windows PC.

Updater, TFT: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a` (needs .NET Framework 3.5), on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to a Windows PC with the FT-991A driver.
- 50 Ω dummy load rated for at least 100 W, in-line wattmeter, spectrum analyser through
  a power attenuator (as in `tx-sanity` section 3).
- Signal generator with a step attenuator and the TX protection above: unmodulated
  carrier, settable from −130 to −13 dBm.
- Audio recorder on the radio's USB audio output: 48 kHz, 16-bit, mono, PC input level
  fixed for the whole round (every configuration).
- A camera or screenshot method for the display; a video for the transmit steps.
- The CAT client (`uv run python -m ft991a.cat`) on the Enhanced COM port.
- Settings held fixed for the whole round, written into the log once:

  | setting | value |
  |---|---|
  | receive tests | USB, 14.200 MHz, generator at 14.2010 MHz (1 kHz tone) |
  | IF width, shift | 2400 Hz, centre |
  | AGC | FAST |
  | RF gain, IPO, ATT | max, IPO on (AMP off), ATT off |
  | NB, NOTCH, CONTOUR, APF | off |
  | AF gain; USB audio output level (menu) | low, fixed; fixed, value recorded |
  | scope | menu 115 SPECTRUM (WATER FALL where a step says), span 100 kHz, continuous sweep |

## 4. Before you start

1. Read the official update guide for each chip (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`)
   and the `flash-main`, `flash-dsp` and `flash-tft` procedures.
2. Check the SHA-256 of the three stock files and the three updaters against section 2.
3. **A MAIN update ends with a reset** that clears memories and settings: save them first.
4. The **rollback is proven with stock first** in this very round: each session below is a
   stock-to-stock reflash of its chip followed by `smoke-test`. Do not flash any modified
   image in round B or C on a PC, cable or radio whose stock reflash has not passed here.
5. Evidence from before the round (the D1 sign-off, the M1 and T1 flashes) counts as smoke
   evidence only: note it in the log; it does not replace any check below.

## 5. Steps

### 5.1 Session A-M (MAIN)

1. Flash **S-MAIN** with `flash-main` (stock to stock), do the reset, run `smoke-test`.
   **Expect:** passes. **Record:** updater messages and time taken.
2. `cat-conformance` 5.1: record `stock.json` and `stock-2.json` and diff them.
   **Expect:** `fail 0`; `denied 2`; `skipped 5` (`YI;`, `YL;`, `YN;`, `YS;`, `YX;`); `0 difference(s)`.
3. Menu: go to item 153 and turn one step clockwise. **Expect:** item 001. `EX153;`
   answers with its value; `EX154;` answers `?;`. Menu 116 turned down stops at 50 kHz.
4. `tx-sanity` on S-MAIN (dummy load): the stock numbers for power, ALC, spectral purity
   and the transmit limits. These are the references for rounds B and C.
5. `ext-tx` 5.2: the stock transmit reference at each of its test points (5 W, at most
   2 s each, dummy load). **Record:** transmits or refused, per point.
6. `tx-status-bit` 5.1 and `po-in-tx` 5.1: the reference video of the display through a
   10 s CW carrier into the dummy load, stepping the meter selection (PO, ALC, SWR, VDD)
   while it runs, then
   10 s SSB with PTT and no audio while the output power is turned up and down, then a
   10 s carrier at about 20 W. Note the VFO-A digits throughout. Then a short video of
   the meter on a steady received signal (the `new-layout` 4.4 reference).
7. AGC, NB and DNR reference (receive only; `rx-state-bits` 5.1): video of the display
   while AGC steps through every setting, NB and DNR go off and on (also from the SWAP soft
   keys), and the mode goes to CW, AM and FM and back to USB. Note the soft keys, the
   MULTI-knob label, the icon band and the clock.

### 5.2 Session A-D (DSP)

Generator on the antenna socket, dummy load off. Name every recording `S-<what>.wav`.

1. Flash **S-DSP** with `flash-dsp` (stock to stock), power-cycle, run `smoke-test`.
2. DNR off: 10 s with 50 Ω (`S-off-noise`), 10 s with the tone at −107 dBm (`S-off-tone`).
3. Weak tone: set the generator once so the tone is just audible with DNR off (about
   −120 dBm); note the level; it is used in every configuration. DNR on at levels 1–15,
   10 s each (`S-L<nn>-weak`).
4. Strong tone: levels 1, 5, 8, 12, 15 at −33 dBm for 20 s, then −13 dBm for 10 s, then
   back to −120 dBm (`S-L<nn>-strong`). **Record:** howl, growing tone or slow recovery.
5. Fade-in: level 5, DNR off → on (`S-fade`); level 12 likewise (`S-fast`).
   **Record:** settling time.
6. DNF: DNR off, tone at −90 dBm; DNF off 3 s, then on for 10 s (`S-dnf-tone`); sweep the
   tone 500 Hz → 2.5 kHz over 20 s with DNF on (`S-dnf-sweep`); generator off with DNF on
   (`S-dnf-noise`).
7. Long run: CW, DNR level 8, DNF on, weak tone, 30 minutes; record the last 10 s
   (`S-long`). **Expect:** no change.

### 5.3 Session A-T (TFT)

1. Flash **S-TFT** with `flash-tft` (stock to stock), power off and on, run `smoke-test`.
   **Record:** every TFW message and the time taken.
2. Carrier at S9 (−73 dBm) at the scope centre. Photograph SPECTRUM and WATER FALL at
   100 kHz and 1000 kHz, and the main screen, the menu screen and one pop-up.
3. Count the sweeps over 30 s in SPECTRUM at 100 kHz and at 1000 kHz.
4. Tap the scope area once, twice quickly, and hold for 2 s. **Record:** what stock does
   (the reference for the layout taps in round C).

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);
- a stock-to-stock reflash fails: the bench path is not safe for any modified image.

## 7. Rollback

Nothing to roll back: every image in this round is stock. If a stock reflash failed part
way, follow that chip's `flash-*` procedure, section 7.

## 8. Results log

Copy into `docs/bench/logs/round-a-stock-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| pre-round evidence (D1 sign-off, M1 and T1 flashes): smoke only | |
| SHA-256 of the three stock files and updaters | |
| 5.1 MAIN drill; `cat-conformance` summary and `stock.json` SHA-256; menu; `tx-sanity` tables; `ext-tx` points; TX and PO video; AGC/NB/DNR video | |
| 5.2 DSP drill; weak-tone level used; recordings | |
| 5.3 TFT drill; photos; sweeps per 30 s at 100 and 1000 kHz; tap behaviour | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
