# Bench procedure: faster scope painters (WS10 D10.8, `perf-tft-paint`)

| field | value |
|---|---|
| ID | perf-tft-paint |
| Version | 1 |
| Owner | WS10 D10.8 |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `flash-tft` (stock-to-stock rollback drill), `smoke-test`; `tft-waterfall` passed for images W and PW |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). It follows WS8's `tft-waterfall` procedure for
the TFT update, the scope checks and the rollback. Written by an agent; **only the human
maintainer runs it**.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

## 1. Purpose

Decides whether `patches/perf-tft-paint/` can be released: the two scope column painters
are rewritten to use about 4.5 times fewer instructions, and must draw exactly what stock
draws. The run checks that the scope looks the same as stock (and as `tft-waterfall`
alone), that the sweep rate does not drop, and that nothing freezes. Closes the bench gate
of WS10 D10.8.

**Keep MAIN and DSP stock for the whole run**, as in `tft-waterfall`.

## 2. Images under test

TFT only. Build locally and check the SHA-256 before flashing. Never commit images.
`<stock>` is the official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **P** | stock with the faster painters | `uv run ft991a build <stock> patches/perf-tft-paint/perf-tft-paint.toml -o build-P` | `9b172b4c356cf9d1b9b086afef645b6daf5d3d22940b363a881bc37299972366` |
| **W** | `tft-waterfall` alone (the tft-bundle image) | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml -o build-W` | `e796086c978025caf82a6eee0d79edf799333241e190eb9f308cbbfe7965f068` |
| **PW** | W with the faster painters | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml patches/perf-tft-paint/perf-tft-paint.toml -o build-PW` | `34d8e7b3217bad829497cf0f50be83387b2b601018f42660590ac65902f72200` |

Updater: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`.

Pre-flight checks:

- **Done for you by `ft991a build`**, which refuses an image that fails its display
  pre-flight (size, reset vectors, flash driver and window, declared bytes only).
- **Done by `tests/golden/test_perf_tft_paint.py`:** only the two loop regions differ from
  stock, and the painters write the same bytes as stock in our SH-2A interpreter.
- **Check yourself:** the SHA-256 values above, and that MAIN shows V02-07 and DSP V01-12.

## 3. Equipment and setup

As `tft-waterfall` section 3: FT-991A on a stable 13.8 V supply, PC with the FT-991 driver
and USB cable, a signal generator with TX protection and a step attenuator, a 50 Ω
termination, and a camera (or phone video at 30 frames/s or more) for the scope.

Settings held fixed:

| setting | value |
|---|---|
| mode, frequency | USB, 14.100 MHz |
| IPO, ATT, RF gain | IPO on, ATT off, maximum |
| menu 116 (span) | 100 kHz, then 1000 kHz where a step says so |
| sweep | continuous |
| menu 117 (spectrum colour) | each value in turn where a step says so, otherwise its default |

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, "How to
   Update the TFT Firmware"). TFT update mode:
   1. Radio off, all cables out.
   2. Connect USB.
   3. Hold [F(M-LIST)] + [BAND] + [MODE], then press and hold [POWER].
   4. Run TFW.exe, choose the Enhanced COM port, "File Select" the `.bin`, then "Update".
   5. Wait for "TFT firmware complete".
   6. Power off with [POWER], click "End", then unplug the USB cable.
2. **Never interrupt the write phase.** Do not unplug anything, power off or let the PC sleep.
   Watch for silent stalls: if the TFW progress bar stops for more than 2 minutes without a
   message, note the time and the last percentage. Do not power off yet; see section 6.
3. Record the firmware versions: hold [A=B] + [A/B] and press [POWER].
4. **Prove the rollback with stock first: stock to stock** (`flash-tft` as a stock-to-stock
   drill). Flash **S** over the stock TFT and record every
   TFW message and how long it took. Check that the radio starts normally and the versions are
   unchanged. If this fails, stop: the problem is the path, not our image.
5. **Pre-flight and go-ahead for a modified TFT image.** `flash-tft` allows a modified
   TFT image only with the maintainer's written go-ahead and the pre-flight results
   attached. Run `flash-tft` section 4 step 3 on **P** and **PW**.
   `ft991a build` already refuses, for the display target, writes to the reset vectors,
   writes into or references to the dead NOR-flash driver, and flash-window literals
   (`analysis/tft/display_options.md` §12); record that the build succeeded and the image hash matched
   section 2. Do not flash **P** or **PW** until the go-ahead is written in the log.
6. Photograph the stock scope in SPECTRUM mode for every menu 117 value, and in WATER
   FALL mode for two of them, with the generator carrier at S9 at the centre. These photos
   are the reference. Also count the sweeps over 30 s in SPECTRUM mode at 100 kHz and at
   1000 kHz (used in step 5.2).
7. **Images for comparison.** The stock photos of step 6 are the reference for **P**.
   For **PW**, take the same photos with **W** flashed, or reuse photos from a passed
   `tft-waterfall` run with the same settings.

## 5. Steps

### 5.1 Flash P and compare with stock

1. Flash **P** (section 4 step 1).
   - **Expect:** "TFT firmware complete"; the radio starts and the display looks normal.
   - **Record:** the TFW messages and the time taken.
2. Menu 115 = SPECTRUM, carrier at S9 at the centre. For each menu 117 value, photograph
   the scope.
   - **Expect:** each photo matches the stock photo for that value: the same colours and
     shading in the filled spectrum, the same height, no gaps, stripes or one-pixel
     offsets, and the right-hand edge drawn as in stock.
   - **Record:** any difference, with the menu 117 value.
3. Menu 115 = WATER FALL, same carrier. Photograph the small spectrum above the waterfall
   for at least two menu 117 values.
   - **Expect:** as step 2. The waterfall itself is not drawn by the changed code and must
     look as stock.
4. Key the carrier on and off about once a second, in both modes.
   - **Expect:** the spectrum follows the key as in stock, with no extra delay.

### 5.2 Sweep rate and load (P)

1. Count sweeps over 30 s in SPECTRUM mode at 100 kHz and at 1000 kHz, as in section 4
   step 6.
   - **Expect:** the same as stock or more. The change removes work from the scope
     interrupt; it adds none.
   - **Record:** both counts, and the stock counts.
2. Leave the radio sweeping for 30 minutes in SPECTRUM mode, then 30 minutes in WATER
   FALL mode.
   - **Expect:** no freeze, no garbage, touch and menus still respond.
3. Cycle through all spans (menu 116) and both sweep modes.
   - **Expect:** a normal display at every span.

### 5.3 With tft-waterfall (PW)

1. Flash **PW**.
2. Repeat 5.1 steps 2-4 and 5.2 step 1, comparing with **W** instead of stock.
   - **Expect:** the same as **W**: the 64-step waterfall and its palettes are untouched,
     and the spectrum painters draw as in **W**.

### 5.4 Normal use (PW)

1. Tune a band on an antenna (receive only) for 15 minutes using the scope.
   - **Expect:** the radio behaves as with **W**.

## 6. Stop conditions

Stop and go to section 7 (rollback) if any of these happens:

- the display stays blank, freezes, shows garbage, or the radio restarts by itself;
- any photo differs from its reference (a wrong colour, a gap, a stripe or an offset
  column in the spectrum);
- touch keys or menus stop responding;
- the sweep count drops by more than 1 sweep in 30 s;
- TFW reports an error, or a transfer stalls (as `tft-waterfall` section 6).

## 7. Rollback

1. Flash **S** with TFW (section 4 step 1). TFT update mode is entered by MAIN, which stays
   stock, so it still works when the patched display is frozen or blank. Follow the steps
   blind if necessary: the TFT screen is not used in update mode.
2. Check the versions (hold [A=B] + [A/B] and press [POWER]) and the stock scope look (compare
   with the photos from section 4 step 6).
3. **If TFT update mode no longer works at all** (TFW cannot connect after several tries with a
   stock MAIN):
   1. Stop. Do not keep retrying.
   2. Record exactly what happens.
   3. Report it in a WS8 issue.

   The TFT loader lives in flash outside the image. None of our images can write it: the
   build refuses any reference to the flash driver. Recovering a lost loader would need a
   hardware programmer or debug access to the TFT board. That is a separate, documented
   repair, and it is not part of this procedure.

## 8. Results log

Copy into `docs/bench/logs/perf-tft-paint-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S, P, W and PW as flashed | |
| 4.4 stock-to-stock reflash: messages, time | |
| 5.1 P flash; SPECTRUM photos per menu 117 value match stock? WATER FALL spectrum matches? keyed carrier | |
| 5.2 sweeps / 30 s at 100 and 1000 kHz (stock vs P); 60-minute run; spans | |
| 5.3 PW: photos match W? sweeps / 30 s (W vs PW) | |
| 5.4 normal use | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
