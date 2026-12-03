# Bench procedure: scope layouts, stages S1 and S2 (WS8, tap catching, the layout engine, state 5)

| field | value |
|---|---|
| ID | scope-layout |
| Version | 4 |
| Owner | WS8 scope layouts S1, S2 |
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

**S2 (section 5.6 onwards)** adds the layout engine. With piece (c1) it still has state 1
only: the run checks that the engine draws exactly as stock (5.6). Once piece (c2) makes
state 2 selectable, 5.7 checks the switch. It starts with a **writability gate**: the state
byte 0x0C001B80 lies in the image pad, which is only inferred to be writable
(`analysis/tft/layout_state2.md` §7).

**Keep MAIN and DSP stock for the whole run.**

## 2. Images under test

TFT only. Build locally and check the SHA-256 before flashing. Never commit images.
`<stock>` is the official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **L** | S1 scope layout alone | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml -o build-L` | `a3a876397fbd941213b9b6530b22ac59359d2fa60d65a6c4419e46470d8218bf` |
| **LW** | S1 with `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml patches/tft-waterfall/tft-waterfall.toml -o build-LW` | `37d3eff596c70b6470db1c83afa30f942d24e969e1d2b23fd076076215349e14` |
| **L2W** | S1, S2 (engine with state 1, and 5-lite: state 5 SPECTRUM ONLY by tap) and `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml patches/scope-layout/scope-layout-s2.toml patches/tft-waterfall/tft-waterfall.toml -o build-L2W` | `f21d2f398ad61d4ecba4612e289baaf0feaccccb769d9ea704a11a291c4f727c` |
| **C2W** | as L2W with state 2 selectable (piece c2) | not built yet: piece (c2) adds the command and the hash | not pinned yet |
| **LT** | bench only, never released: S1 counter on the trace mode, with `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/bench-trace.toml patches/tft-waterfall/tft-waterfall.toml -o build-LT` | `ffaa40ac6fea19ec215041c780aaaa74f0ca701f51905e5861cf66d8b7e04617` |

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
6. **Needs first for the S2 steps** (for WS9's `PLAN.md`):
   - 5.6 needs 5.1-5.4 passed with **L** and **LW** in the same or an earlier session. It
     needs nothing from WS7: menu 158 value 5 (#159) is not required, because state 5 is
     reached by tap;
   - 5.7 needs 5.6 passed, including its writability gate, and a pinned **C2W** (piece c2
     merged);
   - on stock **S**, a photo of the main screen in WATER FALL and in SPECTRUM mode, receive
     only, with the meter on S, and the same with menu 117 (spectrum colour) set to two
     other colours. These are the reference for 5.6.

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

LT sets the `tft-waterfall` settings lock, so the trace mode is not taken from MAIN
(frame 0x21) while LT is on the radio. This holds with a stock MAIN too.

1. Flash **LT**, then run `smoke-test`. SPECTRUM or WATER FALL mode, a steady band noise or
   carrier on the scope.
2. The trace starts raw (stock, noisy). Tap the scope once, about every 5 seconds, 8 times.
   - **Expect:** the trace steps raw → averaged (smooth) → peak-hold (slowly falling
     peaks) → raw → raw, and repeats. One step per tap, never two; holding or
     sliding a finger on the scope does not step it.
   - **Expect:** otherwise as 5.2: no beep, no frequency change, no menu.
3. **Record:** the sequence seen, and any tap that stepped twice or not at all.
4. Flash **LW** or **S** afterwards. **LT** is never left on the radio.

### 5.6 S2 engine: state 1, and state 5 SPECTRUM ONLY (L2W)

State 5 (5-lite) is the stock SPECTRUM display, forced whatever menu 115 says, with the
meter kept. In this image a scope tap switches between state 1 and state 5
(`analysis/tft/layout_state2.md` §16).

1. Flash **L2W**, then run `smoke-test`. Do not tap the scope yet.
2. Take the same photos as the reference in 4.6, in both modes and with the same menu 117
   colours.
   - **Expect:** every photo identical to stock: the meter, the box, the frame, the
     spectrum fill and colours, the waterfall, the span labels and the R/T markers.
3. **Writability gate.** Set WATER FALL mode (menu 115) and tap the scope once.
   - **Expect:** within about a second, the scope shows the stock SPECTRUM display: one
     59-row spectrum in the stock frame, with no waterfall. The meter is unchanged.
   - **If nothing changes, stop here.** The state byte in the pad is not writable at run
     time. Record it, roll back (section 7), and report it to WS8. It is a safe failure:
     state 1 is stock.
4. Tap again.
   - **Expect:** back to the stock WATER FALL display (state 1).
   - Then tap eight more times, about once every 5 seconds.
   - **Expect:** the display alternates between WATER FALL and SPECTRUM ONLY.
   - **Record:** the time from a tap to the new display.
5. In state 5, change menu 115 to SPECTRUM and back to WATER FALL.
   - **Expect:** the scope stays SPECTRUM ONLY.
   - Tap once to return to state 1.
   - **Expect:** the scope follows menu 115 again, as on stock.
6. Set SPECTRUM mode (menu 115) and tap the scope twice.
   - **Expect:** nothing visible changes. State 5 looks like stock SPECTRUM mode.
7. In state 5, set menu 117 to two other colours.
   - **Expect:** the spectrum fill uses the chosen colour, as stock does.
8. Open MENU, a pop-up and the memory list from state 5, then close them.
   - **Expect:** the other screens look as on stock, and the main screen comes back in
     state 5.
9. Power off and on.
   - **Expect:** the radio starts in state 1. Menu 158 is not used until WS7's #159.
10. Leave it sweeping for 30 minutes, 15 minutes in each state.
    - **Expect:** no freeze and no garbage on the screen.
11. Do not transmit. Receive only.
12. **Record:** the photos, side by side with the stock ones, the gate result, the tap
    sequence and any difference.

### 5.7 State 2 (C2W, after piece c2)

1. Flash **C2W**, then run `smoke-test`. Start in WATER FALL mode.
2. Tap the scope once.
   - **Expect:** within about a second the screen changes to the compact layout: a shorter
     meter (30 rows), a taller scope frame from y 129 to y 201, a 20-row spectrum over a
     50-row waterfall.
   - The pad's writability was already shown in 5.6 step 3.
   - **If nothing changes, stop here.** Record it, roll back (section 7), and report it
     to WS8.
3. Tap again, and again, eight times in all, about once every 5 seconds.
   - **Expect:** the layouts cycle through the order c2 sets: stock, compact, SPECTRUM
     ONLY, stock, and so on.
   - **Record:** the sequence, and the time from a tap to the new layout. The redraw timer's
     unit is unverified, so measure it: the expected delay is one redraw period.
4. In state 2, check the geometry against `analysis/tft/layout_state2.md` §4: meter 90-119,
   R/T markers at y 121, frame 129-201, WATER FALL spectrum 130-149, waterfall 151-200,
   span labels at y 191. **Record:** photos.
5. Switch to SPECTRUM mode (menu 115) in state 2.
   - **Expect:** the SPECTRUM layout the WS8 director chose for piece c2
     (`analysis/tft/layout_state2.md` §12.4). With option (b): the 73-row frame, and the
     spectrum's floor at the frame bottom, with 12 rows of headroom at the top that the
     trace never reaches.
6. In state 2, set menu 117 to three different colours in turn.
   - **Expect:** the fill uses the chosen colour in both modes.
7. In state 2, watch the meter's bar zone while the S-meter moves.
   - **Expect:** the bar clears and redraws cleanly between y 103 and y 107. The scale
     text in rows 11, 26 and 28 of the stock meter is thinned. This is a known cosmetic
     loss; record whether it is readable.
8. Open MENU, a pop-up and the memory list from state 2, then close them.
   - **Expect:** the other screens' meters and boxes look as on stock (WS8 decision:
     only the scope main screen is compact), and the main screen comes back in state 2.
9. Do not transmit. Transmit behaviour is checked by S3's procedure.

## 6. Stop conditions

Stop and go to section 7 (rollback) if any of these happens:

- the display stays blank, freezes, shows garbage, or the radio restarts by itself;
- a tap or slide on the scope changes the frequency, mode or a setting, opens anything,
  or beeps where stock did not;
- a soft key or any touch screen stops responding or does something different from stock;
- TFW reports an error or stalls (follow `tft-waterfall.md` section 6);
- 5.6: any photo taken before the first tap differs from stock, or state 5 shows anything
  but the stock SPECTRUM display;
- 5.6 step 3: a tap changes nothing (the writability gate);
- 5.7 step 2: a tap changes nothing, or the screen shows a mix of the two layouts that does
  not clear within a few seconds.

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
| 5.6 L2W: photos identical to stock before any tap (both modes, three colours) |
| 5.6 L2W: writability gate (a tap shows SPECTRUM ONLY)? tap sequence; delay from tap to new display |
| 5.6 L2W: menu 115 ignored in state 5; menu 117 colours; other screens; power-on in state 1; 30-minute run | |
| 5.7 C2W: tap sequence; delay from tap to new layout | |
| 5.7 C2W: state-2 geometry; SPECTRUM mode; colours; bar zone; meter rows readable; other screens stock | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
