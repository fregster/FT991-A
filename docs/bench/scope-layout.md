# Bench procedure: scope layouts, stages S1 to S3b (WS8, tap catching, the layout engine, states 2 to 5)

| field | value |
|---|---|
| ID | scope-layout |
| Version | 7 |
| Owner | WS8 scope layouts S1, S2, S3 |
| Targets | TFT |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-tft` (stock-to-stock rollback drill), `smoke-test`; step 5.9 has its own (it runs in a later session) |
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

**Receive only, except 5.9.** Do not transmit at any point in this procedure except in
5.9. Turn VOX off, set TX power to minimum, and close every PC program that can key the
radio (logging, digital modes, CAT tools) except the one the procedure names.

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.
Only step 5.9 transmits, at 5 W, for 10 seconds or less with at least 30 seconds between
carriers.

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

**S2 (section 5.6 onwards)** adds the layout engine. Since S3b a scope tap cycles state 1
(stock), state 2 (Compact), states 3 and 4 (full screen, no meter) and state 5 (SPECTRUM
ONLY, full screen). 5.6 checks that state 1 draws exactly as stock and the tap cycle; 5.7
checks state 2; 5.8 states 3, 4 and 5; 5.9 the transmit fallback (it needs #85). 5.6 starts with a
**writability gate**: the state byte 0x0C001B80 lies in the image pad, which is only
inferred to be writable
(`analysis/tft/layout_state2.md` §7).

**Keep MAIN and DSP stock for the whole run, except MAIN image X in 5.9.**

## 2. Images under test

TFT only. Build locally and check the SHA-256 before flashing. Never commit images.
`<stock>` is the official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **L** | S1 scope layout alone | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml -o build-L` | `11e805f1ef14fa152eb7178999e6873a83b948d5ee098c800041120c99adc46f` |
| **LW** | S1 with `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml patches/tft-waterfall/tft-waterfall.toml -o build-LW` | `652f8b9f358bbe449ec2e3dbd302895b24b324b748289ca936fb4a6a90e30dd0` |
| **L2W** | S1, S2 (engine: states 1 to 5 by tap) and `tft-waterfall` | `uv run ft991a build <stock> patches/scope-layout/scope-layout.toml patches/scope-layout/scope-layout-s2.toml patches/tft-waterfall/tft-waterfall.toml -o build-L2W` | `6d5bf44e868c564bb4884736caaba5f4c27f24a9c96fc26078a278c11871b598` |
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
   - 5.7 needs 5.6 passed, including its writability gate, with the same **L2W**;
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

### 5.6 S2 engine: state 1 and the tap cycle (L2W)

A scope tap cycles state 1 (stock) → 2 (Compact) → 3 → 4 → 5 → 1. States 3 to 5 hide the
meter and use the full height for the scope; state 5 is SPECTRUM ONLY, forced whatever
menu 115 says (`analysis/tft/layout_state2.md` §17, §19).

State 1 behaviour is unchanged from round 1 (drawing and touch area identical to stock); only
the cycle order after state 2 changed (wrap table at 0x0C001B81: `01 04 00 00 00` →
`01 02 03 04 00`).

1. Flash **L2W**, then run `smoke-test`. Do not tap the scope yet.
2. Take the same photos as the reference in 4.6, in both modes and with the same menu 117
   colours.
   - **Expect:** every photo identical to stock: the meter, the box, the frame, the
     spectrum fill and colours, the waterfall, the span labels and the R/T markers.
3. **Writability gate.** Set WATER FALL mode (menu 115) and tap the scope once.
   - **Expect:** within about a second, the compact layout (state 2): a shorter meter, a
     taller frame, a 20-row spectrum over a 50-row waterfall.
   - **If nothing changes, stop here.** The state byte in the pad is not writable at run
     time. (The same inferred fact covers touch table 0 at 0x0C258E80, which S3b rewrites
     for the tap areas; step 5 checks it. It also covers the New layout's
     drawing-context save area at 0x0C0D5D00; `new-layout.md` 5.6 step 2 checks that.) Record it, roll back (section 7), and report it to WS8. It is a safe failure:
     state 1 is stock.
4. Tap four more times, a few seconds apart.
   - **Expect:** state 3, state 4, state 5, then state 1 (stock) again. States 3 to 5
     have no meter; 5.8 checks what they show.
   - Then tap ten more times, about once every 5 seconds.
   - **Expect:** the display cycles compact, 3, 4, SPECTRUM ONLY, stock, twice.
   - **Record:** the sequence and the time from a tap to the new display. The redraw
     timer's unit is unverified, so measure it: the expected delay is one redraw period.
5. Tap areas (maintainer decision 2026-12-03). In states 3, 4 and 5, tap the top rows of
   the scope (just under the info row, about y 100) once each.
   - **Expect:** each tap advances the state, as a tap lower down does.
   - In states 1 and 2, tap the same place (the meter area). **Expect:** nothing
     happens, as on stock: their area stays stock's (y 137-197).
   - **Record:** each result.
6. Power off and on.
   - **Expect:** the radio starts in state 1 (a MAIN without `menu-display`, or menu 158
     at 1 ORIGINAL). Menu 158 values 2-5 are 5.10.
7. Leave it sweeping for 30 minutes, 6 minutes in each state.
   - **Expect:** no freeze and no garbage on the screen.
8. Do not transmit here.
9. **Record:** the photos, side by side with the stock ones, the gate result, the tap
   sequence and any difference.

### 5.7 State 2 (L2W)

1. With **L2W** from 5.6, start in WATER FALL mode and state 1. Tap the scope once.
   - **Expect:** the compact layout (state 2).
2. Check the geometry against `analysis/tft/layout_state2.md` §4: meter 90-119, R/T markers
   at y 121, frame 129-201, WATER FALL spectrum 130-149, waterfall 151-200, span labels at
   y 191. **Record:** photos.
3. Switch to SPECTRUM mode (menu 115) in state 2.
   - **Expect:** option (b) of §12.4: the 73-row frame, and the stock 59-row spectrum with
     its floor at the frame bottom (y 142-200), with 12 rows of headroom at the top that
     the trace never reaches. The centre marker lines are the stock 59-row ones.
   - Switch back to WATER FALL mode. **Expect:** the compact WATER FALL layout again,
     without a tap.
4. In state 2, set menu 117 to three different colours in turn.
   - **Expect:** the fill uses the chosen colour in both modes.
5. In state 2, watch the meter's bar zone while the S-meter moves.
   - **Expect:** the bar clears and redraws cleanly between y 103 and y 107. The scale
     text in rows 11, 26 and 28 of the stock meter is thinned. This is a known cosmetic
     loss; record whether it is readable.
6. Watch the waterfall for a minute in state 2.
   - **Expect:** it scrolls smoothly over all 50 rows, with no torn or repeated band.
7. Open MENU, a pop-up and the memory list from state 2, then close them.
   - **Expect:** the other screens' meters and boxes look as on stock (WS8 decision:
     only the scope main screen is compact), and the main screen comes back in state 2.
8. Do not transmit here. Transmit behaviour is checked in 5.9.

### 5.8 States 3, 4 and 5 (L2W)

Geometry: `analysis/tft/layout_state2.md` §19. In all three the meter is gone and the
scope frame runs from about y 96 to y 202 (106 rows), the trace area y 97-201.

1. In WATER FALL mode, tap until state 3.
   - **Expect:** no meter; a 51-row spectrum (y 97-147) over a 52-row waterfall
     (y 149-200), in a 106-row frame. **Record:** photos.
2. Switch to SPECTRUM mode (menu 115) in state 3.
   - **Expect:** one 104-row spectrum filling the frame (y 97-201), with no seam or
     repeated band near y 142 (the join between its two parts). Its fill reaches the frame
     bottom at the noise floor and the top at full scale.
   - Switch back to WATER FALL. **Expect:** state 3's split layout again, without a tap.
     The waterfall may show old rows until they scroll out (known, cosmetic).
3. Tap once (state 4), in WATER FALL mode.
   - **Expect:** a 29-row spectrum (y 97-125) over a 74-row waterfall (y 127-200).
   - Watch the waterfall for two minutes. **Expect:** it scrolls smoothly over all 74
     rows, with no torn, frozen or repeated band near y 185 (the join into its tail).
   - Switch to SPECTRUM mode. **Expect:** the 104-row spectrum, as in step 2.
4. Tap once (state 5).
   - **Expect:** the 104-row spectrum whatever menu 115 says, and no waterfall.
   - Change menu 115 to WATER FALL and back. **Expect:** it stays SPECTRUM ONLY.
5. In each of states 3, 4 and 5, set menu 117 to two other colours.
   - **Expect:** the fill uses the chosen colour, top part and bottom part alike.
6. In each of states 3, 4 and 5, watch the soft-key bar (y 206 down) and the area under
   the scope while the S-meter would move.
   - **Expect:** no meter, no bar flicker, and the soft-key bar untouched.
7. Open MENU, a pop-up and the memory list from states 3, 4 and 5, then close them.
   - **Expect:** the other screens look as on stock, and the main screen comes back in the
     same state.
8. Do not transmit here.

### 5.9 Transmit: the meter comes back (L2W with a MAIN that has tx-status-bit)

**Needs first (this step only):** a MAIN image with `tx-status-bit` (#85): **X** from
`tx-status-bit.md`, or the round's final MAIN (MF in `round-c-main`, which runs this step
as its 5.7, the last transmit step of session C-M). Before this step, with that MAIN:
`tx-status-bit` PASS, including its step 5.4 (frame 0x20 keeps flowing during transmit),
and `tx-sanity` PASS. Without such a MAIN the TFT never sees transmit, so states 3, 4 and 5
stay without a meter in TX: record that as "not run", not as a failure. If the TFT image
does not hold states 3-5, record "not in TF" and skip the step.

1. TFT **L2W** (or the round's TFT image holding states 3-5) and the MAIN above. Set up
   as `tx-sanity` section 3: 50 Ω dummy load with a wattmeter and nothing else on the
   antenna socket, 14.050 MHz (or another frequency inside your licence), TX power 5 W,
   meter on PO, extended TX (menu item 154) **OFF** if the MAIN image has it.
2. In each of states 1, 2, 3, 4 and 5 in turn, key a 10 s CW carrier, then 10 s of SSB
   with PTT and no audio (at least 30 s between carriers).
   - **Expect, every state:** the main screen keeps updating through transmit (frequency,
     meter, scope frame), and within about a second of unkeying the state is as before.
   - **State 1:** as with the stock TFT. **State 2:** the compact layout, its meter
     showing PO.
   - **State 3:** while TX is on, state 1 (the stock meter with PO and the stock scope).
   - **State 4:** while TX is on, state 2 (compact).
   - **State 5:** while TX is on, the stock meter and the stock 59-row SPECTRUM display
     (state 1's geometry, SPECTRUM forced).
   - **Any state:** a tap on the top rows of the scope area (about y 100) while TX is on
     does nothing (stock's area in transmit).
3. **Record:** video of each carrier, the delay from key-down and key-up to the change,
   and the wattmeter reading.
4. If you flashed X only for this step, flash MAIN **S** back.

### 5.10 Menu 158 sets the start state (L2W with a MAIN that has menu-display)

**Needs first (this step only):** a MAIN image with `menu-display` (#164, #159): the
round's final MAIN (MF in `round-c-main`, which runs this step in its 5.4 item 1). Without
it the TFT never receives menu 158: record "not run", not a failure. The TFT copies frame
0x21 (and 'p') byte 0x52 on receipt and, in Classic (159 = CLASSIC), sets the state to the
158 value whenever that value changes; the first frame after power-on counts as a change
(`analysis/tft/layout_state2.md` §22).

1. TFT **L2W** (or the round's TFT image), MAIN as above, menu 159 = CLASSIC, receive only.
2. Set menu 158 to 1 ORIGINAL, 2 COMPACT, 3 FULL SCREEN, 4 FULL COMPACT and 5 SPECTRUM ONLY
   in turn; leave the menu after each.
   - **Expect:** the main screen changes at once to state 1, 2, 3, 4 and 5 (5.6-5.8 show
     each state).
3. With menu 158 at each value 1-5, power off and on.
   - **Expect:** the radio starts in that state.
4. With menu 158 at 3, tap the scope twice.
   - **Expect:** state 4, then state 5 (the tap cycle of 5.6). Change any other setting
     (for example the span, or menu 115): the state stays where the taps left it. Power
     off and on: state 3 again.
5. Set menu 159 = NEW, then change menu 158.
   - **Expect:** the New layout; changing 158 while NEW does not touch the Classic state.
     Back to CLASSIC: the state of the current menu 158 value (the switch itself counts as
     a change).
6. **Record:** the state seen after each change and each power-on, and the delay from
   leaving the menu to the new layout.

### 5.11 New layout scope: SPLIT and SPECTRUM ONLY (L2W with a MAIN that has menu-display)

**Needs first (this step only):** as 5.10 (menu 159 reaches the TFT only with that MAIN).
Design: `analysis/tft/scope_layouts.md` §7.13. Under NEW the engine draws the frame itself
and colours the spectrum fill by row; nothing in this step changes Classic.

1. Classic first: with 159 = CLASSIC, photograph states 1 to 5 as in 5.6-5.8, and compare
   them with the photos of those steps.
   - **Expect:** identical. Any difference is a stop condition (section 6).
2. Set 159 = NEW, receive only, WATER FALL mode, a band with signals.
   - **Expect:** SPLIT: the frame in the accent colour (menu 006), the spectrum (y 90-129)
     filled from the floor up in the waterfall's colours, a grey divider at y 130 and the
     waterfall below (y 131-201). Changing menu 115 (SPECTRUM / WATER FALL) does not change
     the layout.
3. Tap the scope once.
   - **Expect:** SPECTRUM ONLY: the fill takes the whole interior (y 90-202), no divider.
     Tap again: SPLIT, and the waterfall starts again from empty (the history clear).
4. With `tft-waterfall`, change menus 155 and 156 (ref, k) and 118 (palette).
   - **Expect:** the fill's colours follow the waterfall's at once in both sub-states.
5. Change menu 006 through its values.
   - **Expect:** the frame outline takes each accent colour; values past the last take BLUE.
6. Frequency markers, in SPLIT then SPECTRUM ONLY: with a span of 100 kHz, turn the dial
   so the receive frequency moves across the scope, then switch SPLIT on (TX on VFO-B
   inside the span), then key into the dummy load (as 5.9).
   - **Expect:** in receive, a dashed green vertical line at the receive frequency and,
     with SPLIT on, a dashed red one at the transmit frequency, in both sub-states;
     transmitting, the lines stay where they were. Each line spans the spectrum only:
     y 90-129 in SPLIT (not over the divider or the waterfall), y 90-202 in SPECTRUM
     ONLY, and ends in a solid bottom pixel. Off the span, no line is drawn.
7. Key into the dummy load (as 5.9) and tap the scope while transmitting.
   - **Expect:** nothing changes; after unkeying the sub-state is the one before keying.
8. Rapid toggles, in receive: tap the scope 10 times as fast as you can (SPLIT <-> SPECTRUM
   ONLY) while turning the main dial.
   - **Expect:** every tap toggles (10 taps end in the sub-state you started in), the
     display never freezes, the frequency follows the dial throughout, and there is no
     tearing or half-drawn frame. Each toggle clears the history once, in the interrupt
     that paints the next sweep.
9. Set 159 = CLASSIC.
   - **Expect:** Classic, the state of the current menu 158 value, drawn as in step 1,
     with its marker lines as stock.
10. **Tiles (New, receive), with a MAIN that has `tile-keys` (round C MAIN).** With
    159 = NEW, tap each tile once, then again.
    - **Expect:** the four tiles at y 55-74 read ATT, IPO, TUNER and SPLIT (or RPT / VOX),
      each value white when on and grey when off, in the accent colours; a tap on ATT
      or IPO steps that function, a short tap on TUNER switches the tuner on or off (a
      hold never tunes), and the tile follows. Tile 4 toggles SPLIT; with VOX on and no split or repeater shift it reads
      VOX and toggles VOX. Nothing above y 54 changes, and the arc meter is untouched.
11. **Tiles under Classic.** Set 159 = CLASSIC and tap where the tiles were.
    - **Expect:** exactly the Classic touch behaviour of 5.6-5.8 (no tile codes).
12. **Memory tag (New).** Recall a memory with a 12-character tag that uses `-` and `/`,
    then one without a tag, then a PMS channel and a 5 MHz channel, and QMB / HOME.
    - **Expect:** a blue channel badge at x 134-168, y 31-47 (`M-12`, `P-1L`, `5M-01`,
      `QMB`, `HOME`); with a tag, the tag large and light blue, right-aligned to the right
      edge in the VFO-B row, every character drawn; a long tag in the smaller font.
13. **DG-ID (New, C4FM).** With a DG-ID memory set, wait for the 3 s alternation.
    - **Expect:** the VFO-A digit box shows the DG-ID text in light blue, right-aligned,
      and nothing of the stock DG-ID images at x 45-276; the digits return on the next
      phase. With 159 = CLASSIC the stock DG-ID display is unchanged.
14. **Meter labels (New).** Receive, then key into the dummy load (as 5.9) with METER on PO,
    then SWR, ALC, COMP, ID and VDD.
    - **Expect:** in receive `S` top left of the arc and `PO` in grey at its lower left; in
      transmit the selected meter's name top left and `PO TX` in red. After unkeying,
      grey `PO` and `S` again.
15. **Top of screen (New), receive.** With SPLIT off and on, then CLAR on (RX, TX, RX TX),
    then a memory with a tag, one without a tag, the same memory with SPLIT on, and C4FM
    (a station heard with GM on, if one is available).
    - **Expect:** nothing of the stock header shows: no stock `VFO-A`, mode or `RF-P`
      labels at the left, no stock clock at the top right (only the status-line clock),
      no stock bar line under the arc box, and the arc box has an accent outline. The
      VFO-A digits show on black. The right column shows the state badge, the VFO-A mode,
      then `VFO-B` and its mode, or `CLAR` and `RX` / `TX` / `RX TX` with the offset in grey
      (`+0120`) in the VFO-B row. Memory with a tag: the blue badge and the large tag; no
      tag: the VFO-B row in grey. Memory with SPLIT: a small blue channel badge in place
      of `VFO-B`, the VFO-B digits in grey, and the tag (light blue) in place of the
      AGC / NB / DNR badges. C4FM: the sub-mode (`DN`, `VW`, `AN`) under the mode badges,
      the callsign in the VFO-B row with the distance and `km` / `mile` (or a red
      `EMERGENCY` badge) under it, and `R:` + ID on the status line.
16. **Top of screen (New), transmit.** Repeat 15 with the dummy load (as 5.9) for SPLIT and
    CLAR.
    - **Expect:** as 15, with the transmit meter; nothing stock shows through on keying
      or unkeying.
17. **Record:** photos of each sub-state with two accent colours and with the RX and TX
    markers, the tap results, the rapid-toggle result (video), and any flicker of the
    frame, the divider or the markers; photos of the tiles on and off, the memory badge
    and tag, the DG-ID text and the meter labels in RX and TX; photos of every state in
    15 and 16.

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
- 5.6 step 4, 5.7 or 5.8: the screen shows a mix of two layouts that does not clear
  within a few seconds;
- 5.8: anything is drawn over the soft-key bar;
- 5.9: the power, the wattmeter or the radio behaves differently from `tx-sanity`, or the
  screen keeps the transmit layout after unkeying;
- 5.11 step 1 or 9: any Classic state differs from its photo in 5.6-5.8 (the New layout's
  scope must leave Classic unchanged);
- 5.11: the frame, the divider or the fill is drawn outside the scope frame, or the screen
  outside the scope changes on a tap;
- 5.11 step 6: a marker line missing, at the wrong frequency, or drawn outside the
  spectrum rows;
- 5.11 steps 10-14: a tile tap that toggles the wrong function or none, a Classic tap that
  differs from 5.6-5.8, or a tile, badge, tag, DG-ID text or meter label drawn outside its
  box;
- 5.11 step 8: a freeze, a lost or doubled tap, the dial lagging or skipping, or display
  tearing during the rapid toggles;
- 5.11 steps 15-16: any stock header item (labels, clock, bar line) visible in y 0-53, the
  VFO-A digits hidden or on a white box, a badge or box interior in the wrong colour, a
  badge or text drawn outside its box, or a flicker of stock content on any state change.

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
| 5.6 L2W: writability gate (a tap shows the compact layout)? tap sequence; delay from tap to new display |
| 5.6 L2W: upper-scope tap in states 3-5; power-on in state 1; 30-minute run | |
| 5.7 L2W: state-2 geometry; SPECTRUM mode; colours; bar zone; meter rows readable; waterfall scroll; other screens stock | |
| 5.8 L2W: states 3, 4, 5 geometry (photos); 104-row spectrum seam at y 142; state-4 waterfall join at y 185; menu 115 ignored in state 5; colours; soft-key bar untouched; other screens | |
| 5.10 L2W + MF: menu 158 values 1-5 at once and after power-on; taps after a start state; NEW leaves the Classic state | |
| 5.9 L2W (or the round TFT) + a MAIN with tx-status-bit: states 1-5 in TX, CW and SSB (meter back in 3 and 4, state-1 geometry in 5, screen updating); delays; wattmeter; or "not run" (no #85) or "not in TF" | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
