# Bench procedure: scope layouts, stage S1 (WS8, tap catching)

| field | value |
|---|---|
| ID | scope-layout |
| Version | 2 |
| Owner | WS8 scope layouts S1 |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `flash-tft` (stock-to-stock rollback drill), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). The TFT update and rollback steps follow
`analysis/tft/display_options.md` §6.4 and `docs/bench/tft-waterfall.md`. Design:
`analysis/tft/scope_layouts.md`. Written by an agent; **only the human maintainer runs it**.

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

## 1. Purpose

S1 of the scope layouts adds a touch area over the scope. A tap there is caught inside the
display and advances a layout counter that nothing reads yet. This run decides whether S1
is harmless, which means that with S1 installed:

- tapping, holding or sliding on the scope does exactly what it does on stock, which is
  nothing visible;
- the soft keys and every other touch screen behave as on stock;
- the display never freezes or misbehaves, however many taps it gets.

The counter itself cannot be seen in S1. Optional step 5.5 makes it visible with the
bench-only image **LT**, where each tap steps the spectrum trace mode instead; S2's
procedure checks the layout cycling. The golden test
`tests/golden/test_scope_layout.py` already checks that a scope tap reaches the new code
and that every soft key still reaches its own.

**Keep MAIN and DSP stock for the whole run.**

## 2. Images under test

TFT only. Build locally and check the SHA-256 before flashing. Never commit images.
`<stock>` is the official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **L** | S1 scope layout alone | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml -o build-L` | `a2f825c608d7fb26c0755bddfaa7077e4ec59dd7451c5b092ef9997f64baa7db` |
| **LW** | S1 with `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml patches/tft-waterfall/tft-waterfall.toml -o build-LW` | `3c1cae694188379b5799e3f37056d3f72cfa7818cb3195897dfa547bdbfec440` |
| **LT** | bench only, never released: S1 counter on the trace mode, with `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/bench-trace.toml patches/tft-waterfall/tft-waterfall.toml -o build-LT` | **not buildable** since #62: `ft991a build` refuses the pair (see step 5.5) |

Updater: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`.

Run `uv run ft991a preflight <image> --stock <stock> --manifest <build dir>/manifest.json
<patch sets>` on each image and attach the report to the log.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V bench supply, a PC with the FT-991 virtual COM port driver,
  and a USB cable.
- A 50 Ω termination on the antenna socket, or a receive antenna.
- A phone camera that can record video, to compare touch behaviour with stock.
- Settings held fixed:
  - USB mode on 14.100 MHz;
  - menu 116 at 100 kHz;
  - continuous sweep;
  - key beep on (so that any key event is audible).

## 4. Before you start

1. Read section 4 of `tft-waterfall.md` for how to enter TFT update mode and run TFW.
2. **Prove the rollback with stock first: stock to stock.** Run `flash-tft` as a
   stock-to-stock drill with **S** and pass `smoke-test`. If this fails, stop.
3. On stock **S**, record a short video of each step in section 5 (taps, hold, slides).
   These are the reference.
4. Record the firmware versions: hold [A=B] + [A/B] and press [POWER].
5. Run the preflight on **L** and **LW** and check the SHA-256 values in section 2.
   Flash a modified TFT image only with the maintainer's written go-ahead in the log.

## 5. Steps

### 5.1 Flash L and boot

1. Flash **L**, then run `smoke-test`.
   - **Expect:** "TFT firmware complete"; normal start-up; the screen looks identical to
     stock.
   - **Record:** the TFW messages, the time taken, and the versions screen.

### 5.2 Taps on the scope (L)

Do each of these in both WATER FALL and SPECTRUM mode (menu 115).

1. Tap the scope 10 times, about once a second, at the centre, near each corner, and on
   the span labels at the bottom.
   - **Expect:** nothing happens, exactly as on stock. There is no beep unless stock
     beeped, no frequency change, and no menu.
   - **Record:** any difference from the stock video.
2. Tap quickly: 20 taps in about 5 seconds.
   - **Expect:** as step 1. The display keeps sweeping.
3. Hold a finger on the scope for 5 seconds, then release.
   - **Expect:** as on stock.
4. Slide a finger from a soft key up onto the scope and release there. Then slide from the
   scope down onto a soft key and release there.
   - **Expect:** the same result as the same gesture on stock: whichever key stock
     activates (or none).
   - **Record:** what happens, and whether it matches stock.

### 5.3 Everything else (L)

1. Use every soft key on the main screen: METER (cycle), RF PWR, MIC GAIN, SWEEP (short
   and long press).
2. Open and use: MODE tiles, BAND keypad, F(M-LIST) function menu, MENU (change a value
   with the touch screen and back it out), the memory list, the clock settings.
3. While a pop-up or menu is open, tap where the scope would be.
   - **Expect:** the pop-up's own behaviour, the same as on stock.
4. **Expect:** all of section 5.3 identical to stock.

### 5.4 With tft-waterfall (LW)

1. Flash **LW**, then run `smoke-test`.
2. Repeat 5.2 step 1 and 5.3 step 1.
   - **Expect:** the 64-step waterfall and averaged trace as in `tft-waterfall`, and taps
     on the scope still do nothing visible.
3. Leave it sweeping for 30 minutes, tapping the scope now and then.
   - **Expect:** no freeze and no garbage on the screen.

### 5.5 Optional: see the counter (LT, bench only)

**Not available at present.** Since #62 the `tft-waterfall` set copies MAIN's trace mode into the same byte at every sweep, so `ft991a build` refuses LT. Skip this step until a replacement is agreed (WS8 is proposing one).


1. Flash **LT**, then run `smoke-test`. SPECTRUM or WATER FALL mode, a steady band noise or
   carrier on the scope.
2. The trace starts averaged (smooth). Tap the scope once, about every 5 seconds, 8 times.
   - **Expect:** the trace steps averaged → peak-hold (slowly falling peaks) → raw (stock,
     noisy) → raw → averaged, and repeats. One step per tap, never two; holding or
     sliding a finger on the scope does not step it.
   - **Expect:** otherwise as 5.2: no beep, no frequency change, no menu.
3. **Record:** the sequence seen, and any tap that stepped twice or not at all.
4. Flash **LW** or **S** afterwards. **LT** is never left on the radio.

## 6. Stop conditions

Stop and go to section 7 (rollback) if any of these happens:

- the display stays blank, freezes, shows garbage, or the radio restarts by itself;
- a tap or slide on the scope changes the frequency, mode or a setting, opens anything,
  or beeps where stock did not;
- a soft key or any touch screen stops responding or does something different from stock;
- TFW reports an error or stalls (follow `tft-waterfall.md` section 6).

## 7. Rollback

1. Flash **S** with TFW, using the steps in `tft-waterfall.md` section 7. TFT update mode
   is entered by MAIN, which stays stock.
2. Check the versions and repeat 5.2 step 1 on stock.
3. If TFT update mode no longer works at all, stop, record exactly what happens, and report
   it in a WS8 issue.

## 8. Results log

Copy into `docs/bench/logs/scope-layout-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S, L and LW as flashed; preflight results attached | |
| 4.2 stock-to-stock reflash: messages, time | |
| 5.1 L flash: messages, time; screen identical? | |
| 5.2 taps, fast taps, hold, slides (WATER FALL and SPECTRUM): same as stock? | |
| 5.3 soft keys, MODE, BAND, F menu, MENU, memory list, clock, pop-ups: same as stock? | |
| 5.4 LW: waterfall as expected; taps; 30-minute run | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
