# Bench procedure: TFT waterfall and trace (WS8 D8.3 items 3 and 4, D8.4)

| field | value |
|---|---|
| ID | tft-waterfall |
| Version | 3 |
| Owner | WS8 D8.3, D8.4 |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `flash-tft` (stock-to-stock rollback drill), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). The TFT update and rollback steps follow
`analysis/tft/display_options.md` §6.4. Written by an agent; **only the human maintainer
runs it**.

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

This is the first modified TFT (display) firmware in the project. The run decides two things:

- whether the TFT update path is safe for our images. This is the first time that is tested:
  a stock-to-stock reflash, a patched image, and a rollback, all with the official TFW;
- whether `patches/tft-waterfall/` can be released. That means:
  - the 64-step waterfall palettes;
  - the reference-level/range window, now on full 10-bit samples (D8.4);
  - the averaged and peak-hold spectrum traces;
  - no frozen display, no extra lag, and no change elsewhere on the screen.


**Keep MAIN and DSP stock for the whole run.** If the display fails, recovery then needs
only the TFT path, and MAIN, which bridges that path, is known good. See
`display_options.md` §6.3.

## 2. Images under test

TFT only.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **W** | 64-step waterfall; window and trace follow MAIN, so with stock MAIN: full range, raw (stock) trace | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml -o build-W` | `ce9f22e428fc3933f8d4d19f57341c9e33271048e8051c7f90a6fa664417c289` |
| **A** | W with the averaged-trace overlay (full range, averaged trace, locked) | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml patches/tft-waterfall/bench-averaged.toml -o build-A` | `d7f085837b59ea838e6455314b90621170d762730b39536ac51c09d688e209d4` |
| **B** | W with the window overlay (window 32–159, peak-hold trace, locked) | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml patches/tft-waterfall/bench-window.toml -o build-B` | `bbeb10b6d40753361959e147f5f801fb83e81fd973aae717ce871f11333c54af` |

Updater: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`. Run it on your own
Windows PC with Microsoft .NET Framework 3.5.

Pre-flight checks:

- **Done for you by `ft991a build`**, which refuses an image that fails them:
  - the size is unchanged (0x2A0010 bytes);
  - the reset vectors are unchanged;
  - nothing writes into or points into the NOR flash driver or the flash window;
  - only the declared bytes change.
- **Done by `tests/golden/test_tft_waterfall.py`:** the bytes outside the patch set are
  identical to stock.
- **Check yourself:** the SHA-256 values above, and that MAIN shows V02-07 and DSP V01-12.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V bench supply that will not drop out. Turn off USB selective
  suspend and PC sleep for the whole run.
- PC with the FT-991 virtual COM port driver; USB cable to the radio.
- Signal generator: an unmodulated carrier, then a keyed or slowly swept carrier, through a
  step attenuator and the TX protection above. Use a 50 Ω termination when no carrier is
  needed. A real antenna is used only in step 5.6.
- A camera to photograph the scope. One photo per step is enough.
- Settings held fixed:
  - USB mode on 14.100 MHz;
  - IPO on, ATT off, RF gain at maximum;
  - menu 116 at 100 kHz;
  - continuous sweep.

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
   attached. Run `flash-tft` section 4 step 3 on **W** (and on any bench overlay image).
   `ft991a build` already refuses, for the display target, writes to the reset vectors,
   writes into or references to the dead NOR-flash driver, and flash-window literals
   (`display_options.md` §12); record that the build succeeded and the image hash matched
   section 2. Do not flash **W** until the go-ahead is written in the log.
6. Photograph the stock scope in SPECTRUM and in WATER FALL mode (menu 115), with the
   generator carrier at S9 at the centre. These photos are the reference. Also count the
   sweeps over 30 s in SPECTRUM mode at 100 kHz and at 1000 kHz (used in step 5.5).

## 5. Steps

### 5.1 Flash W and boot

1. Flash **W** (section 4 step 1).
   - **Expect:** "TFT firmware complete"; the radio starts and the display looks normal.
   - **Record:** the TFW messages, the time taken, and the versions screen. The TFT version
     stays V02-00, because the version string is not changed.
2. Menu 115 = SPECTRUM, generator off. **Expect:** the trace looks and moves like stock (raw
   trace: a stock MAIN sends zeros in frame 0x21 bytes 0x62–0x64, which means stock
   behaviour).
3. Check the rest of the screen against stock: frequency, mode, meters, menu, touch keys
   (open and close MENU, change a menu value with the touch screen, use [BAND] and [MODE] on
   the screen). **Expect:** identical.

### 5.2 Waterfall palettes (W)

1. Menu 115 = WATER FALL. Generator carrier at S9 at the centre, then swept slowly across the
   span, or keyed on and off.
2. For each menu 118 value, photograph the waterfall: BLUE, GRAY, GREEN, ORANGE, PURPLE, RED,
   SKY BLUE and MULTI.
3. **Expect:**
   - noise shows as dark colours and the carrier as a bright line;
   - the colour steps are visibly finer than stock;
   - each menu value shows a different ramp.
4. **Record** for each value: the ramp seen, whether there is any banding, and whether the
   colour legend in the backdrop image now disagrees with the waterfall. The legend is part of
   the stock artwork and is not changed.

### 5.3 Averaged trace (A)

1. Flash **A** (section 4 step 1). Menu 115 = SPECTRUM. Generator off (50 Ω). Photograph the noise floor.
   - **Expect:** a smoother, less jumpy floor than the stock photo.
2. Key the carrier on and off about once a second.
   - **Expect:** the trace rises and falls over about 2–4 sweeps instead of at once.
   - **Record:** how many sweeps it takes to rise.
3. Repeat in WATER FALL mode. The half-height spectrum uses the same trace. The waterfall
   itself must stay unsmoothed: a keyed carrier still shows sharp on/off edges.

### 5.4 Window and peak-hold (B)

1. Flash **B**.
2. WATER FALL mode, generator off.
   - **Expect:** the noise floor sits near black or in the darkest colours, darker than in
     W.
   - **Record:** the photo, and whether the floor is fully black. If it is, the reference
     level of 32 counts is above the floor. Note it; the window values are only bench values.
3. Carrier at −110, −90, −73 and −53 dBm.
   - **Expect:** clearly different colours for each level, and saturation (the brightest
     colour) only at the strongest levels.
   - **Record:** the colour at each level.
4. SPECTRUM mode. Key the carrier once, for 2 s at S9.
   - **Expect:** the trace jumps up, then falls slowly at about 4 detector counts per sweep.
     The full fall takes several tens of sweeps.
   - **Record:** how long it takes to fall back to the floor.

### 5.5 Load and stability (B)

1. Count sweeps over 30 s in SPECTRUM mode, at 100 kHz and at 1000 kHz. Compare with the stock
   count, which you measured the same way in section 4 step 6.
   - **Expect:** the same, within 1 sweep. The trace hook and the 10-bit sampler (D8.4) add a
     few dozen instructions per point in the interrupt.
   - **Also check for display lag (D8.4 gate):** key the carrier on and off about once a
     second and compare by eye with the stock video or photos. The waterfall and trace must
     follow the key without any extra delay.
2. Leave the radio sweeping continuously for 30 minutes in WATER FALL mode, then 30 minutes in
   SPECTRUM mode.
   - **Expect:** no freeze, no garbage on the screen, and touch and menu still responding.
3. Cycle through all spans (menu 116) and both sweep modes, manual and continuous.
   - **Expect:** a normal display at every span.

### 5.6 Normal use (W)

1. Flash **W** again. Tune a band on an antenna (receive only) for 15 minutes using the scope.
   - **Expect:** the radio behaves as with stock, apart from the new look.

## 6. Stop conditions

Stop and go to section 7 (rollback) if any of these happens:

- the display stays blank, freezes, shows garbage, or the radio restarts by itself;
- touch keys or menus stop responding;
- the sweep count drops by more than 1 sweep in 30 s;
- TFW reports an error. If the transfer stalls (no progress for 2 minutes and no message):
  1. Wait 5 more minutes.
  2. Close TFW, remove the DC cable, and start the update again from section 4 step 1 with
     **S**.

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

Copy into `docs/bench/logs/tft-waterfall-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S, W and B as flashed | |
| 4.4 stock-to-stock reflash: messages, time | |
| 5.1 W flash: messages, time; trace like stock; rest of screen identical? | |
| 5.2 palettes (per menu 118 value): ramp, banding, legend mismatch | |
| 5.3 (A) averaged trace: floor smoother? rise in sweeps; waterfall edges sharp? | |
| 5.4 window: floor colour; colours at −110/−90/−73/−53 dBm; peak-hold fall time | |
| 5.5 sweeps / 30 s at 100 and 1000 kHz (stock vs B); display lag vs stock; 60-minute run result | |
| 5.6 normal use | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
