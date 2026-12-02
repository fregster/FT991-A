# Bench procedure: tap-to-toggle tiles, MAIN side (WS8 scope layouts §7.5)

| field | value |
|---|---|
| ID | tile-keys |
| Version | 1 |
| Owner | WS8 D8.3 |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `cat-build-id` (new MAIN records are programmed), `tx-sanity` on stock; and a TFT image T that sends touch codes 5–9, proven with stock MAIN in its own TFT session (**does not exist yet**, see section 4) |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

Specific to this procedure:

- **The dummy load and wattmeter stay on the HF/50 MHz socket for the whole run**, even in
  the steps that are meant not to transmit. A tuner tune cycle transmits a carrier; the
  wattmeter is how you see one.
- The only intended transmissions are the panel TUNER holds (steps 5.2 and 5.7), each a
  single tune cycle. Never hold a tune for longer than the radio's own cycle.
- Unplug the microphone, and keep it unplugged, before the VOX steps. VOX on with a live
  microphone can key the transmitter.
- Set TX power to 5 W (menu) before you start and keep it there.

## 1. Purpose

Decide whether `patches/tile-keys/` can be released as the MAIN side of the New layout's
tap tiles (`analysis/tft/scope_layouts.md` §7.5, "Tap to toggle"). The run must show:

- a tap on each tile code toggles the right function, exactly as the matching panel key
  or F-menu function does: ATT, IPO (IPO → AMP1 → AMP2 → IPO), TUNER on/off, SPLIT, VOX;
- **TUNER safety:** holding the TUNER tile for 5 s, or sliding onto it and holding, never
  starts a tune: no carrier, 0 W on the wattmeter. The panel TUNER key still tunes, as
  stock;
- a hold on any tile does nothing beyond the tap action (no quick split on SPLIT);
- rollback to stock MAIN works.

## 2. Images under test

`<stock>` is the official `AH067_V0207.SFL`. Build locally and check the SHA-256 before
flashing. Never commit images.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S** | MAIN | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **K** | MAIN | tile-keys | `uv run ft991a build <stock> patches/tile-keys/tile-keys.toml -o build/tile-keys-K` | `e3d896849ec820a07db3ff8af256ae5b22d637b07baefbae829b85b13576ebc8` |
| **T** | TFT | a TFT image that sends (1, code) on touch-down and (0, 0) on lift for codes 5–9: the New layout, or a bench overlay WS8 will supply | **not built yet**; its own procedure will give the build command and hash | its own procedure, section 2 |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.
The DSP stays stock. The TFT stays at **T** for the whole run (it was proven with stock
MAIN before this run, so only MAIN changes here).

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC for flashing only.
- 50 Ω dummy load rated for at least 100 W continuous, with an in-line wattmeter, on the
  HF/50 MHz antenna socket. Nothing else on that socket.
- Microphone unplugged (section Safety).
- A camera or phone that records video of the display and the wattmeter together.

Settings held fixed:

| setting | value |
|---|---|
| frequency | 14.200 MHz (or another frequency inside your licence) |
| mode | USB |
| TX power | 5 W |
| internal tuner | fitted and enabled in the menu as on stock (record the setting) |
| VOX | off at the start |
| split | off at the start |
| LOCK | off, except in step 5.6 |
| meter | PO |

## 4. Before you start

- **This procedure waits for image T.** The New layout's tiles (or a WS8 bench overlay)
  are not built yet. Do not start until T exists, has its own procedure, and has passed it
  with stock MAIN (where codes 5–9 do nothing: they are `rts` in stock MAIN).
- Run `flash-main` with **S** first to prove the rollback path, then `smoke-test`, and
  `tx-sanity` on stock if it has not been run on this radio.
- `cat-build-id` must have passed: it shows the updater programs new MAIN records, and K
  has 52 bytes of new code at 0x3E240.
- Save memories and settings: a MAIN reset after the update clears them.
- Check the SHA-256 of **K**, **T** and the updater against section 2.
- Close every PC program that can key the radio. Flashing uses the updater only.

## 5. Steps

### 5.1 Stock MAIN ignores the tiles

1. With MAIN **S** and TFT **T**, start the video. Tap each tile (codes 5–9) once, then
   hold each for 5 s.
2. **Expect:** nothing changes (no ATT, IPO, tuner, split or VOX change) and the wattmeter
   stays at 0 W. Stock MAIN has `rts` in every slot of keys 53–57.
3. **Record:** any change, per tile.

### 5.2 Control: the panel TUNER hold tunes (stock)

1. Still on **S**, hold the front-panel TUNER key until a tune cycle starts, then let go.
2. **Expect:** the radio tunes into the dummy load: a short carrier on the wattmeter, the
   tuner indicator shows tuning, then tuned.
3. **Record:** the peak wattmeter reading and roughly how long you held the key before
   tuning started. This shows the wattmeter catches a tune cycle.

### 5.3 Flash K

1. Flash **K** with `flash-main`. Run `smoke-test`.
2. **Expect:** the radio boots, receive works, the screen is as with **S** under **T**.
3. Set the section 3 settings again (the MAIN reset cleared them).

### 5.4 Taps toggle

For each row, tap the tile (touch and lift within half a second) and compare with the
stock indicators. Tap it again to return. Keep watching the wattmeter.

| tile (code) | expect after one tap | after the next tap(s) |
|---|---|---|
| ATT (5) | ATT on | off |
| IPO (6) | AMP1, then AMP2 | back to IPO after the third tap |
| TUNER (7) | tuner on (indicator), **0 W** | tuner off, 0 W |
| SPLIT (8) | split on | off |
| VOX (9) | VOX on (microphone unplugged) | off |

**Expect** also: if **T** draws the tiles from MAIN's state, each tile agrees with the
stock indicator. Nothing else changes. **Record:** each result, and any power on the
wattmeter.

### 5.5 TUNER safety (dummy load, wattmeter on)

1. Tuner on (tap the tile once). Start the video with the wattmeter in view.
2. Touch the TUNER tile and **hold for 5 s**, then lift.
   - **Expect:** no tune cycle, **0 W** throughout, and the tuner state does not change
     (a hold skips the tap action of TUNER).
3. Tuner off (tap). Repeat step 2.
   - **Expect:** the same: no tune, 0 W, tuner stays off.
4. Touch the scope area (or another tile), **slide onto the TUNER tile** without lifting,
   and hold there for 5 s, then lift.
   - **Expect:** no tune, **0 W**, no change at all (MAIN treats a slide-on as no key).
5. Repeat steps 2 and 4 twice more.
6. **Record:** the wattmeter maximum for each hold (must be 0 W), and the tuner state
   before and after.

### 5.6 Holds on every tile do nothing extra

1. Hold each tile for 5 s, one at a time, then lift.
   - **Expect:** ATT, IPO, VOX: one toggle at touch-down (the tap action), nothing more
     during the hold or on lift. TUNER and SPLIT: no change at all (their tap action runs
     on a short tap only). **SPLIT hold: no quick split**; VFO-B frequency unchanged.
2. Slide from one tile to the next and on to the scope, then lift.
   - **Expect:** no action on the slide or on the lift.
3. Turn LOCK on (front panel). Tap TUNER and SPLIT tiles, then the panel TUNER and SPLIT
   keys (taps only).
   - **Expect:** the tiles behave as the panel keys do under LOCK (stock: the lock does
     not block these keys). Turn LOCK off.
4. **Record:** any action beyond the expected one, with the video time.

### 5.7 The panel keys are unchanged

1. Tap the panel TUNER key (on/off) and the panel SPLIT key (on/off).
2. Hold the panel TUNER key until it tunes, as in 5.2.
   - **Expect:** a tune cycle as on stock, with about the same wattmeter peak as 5.2.
3. **Record:** results and the peak reading.

## 6. Stop conditions

- The patched MAIN does not boot, or `smoke-test` fails: roll back (section 7).
- **Any power on the wattmeter, or any tune indication, in step 5.1, 5.4, 5.5 or 5.6:**
  stop, switch the radio to receive (or off), roll back, and report it. This is the
  safety failure this procedure exists to catch.
- A tile toggles a function other than its own, or a hold changes anything beyond the
  tap action: stop, roll back, record it.
- SPLIT hold changes VFO-B (quick split): stop, roll back.
- The panel TUNER hold no longer tunes in 5.7, or the panel keys behave differently from
  stock: stop, roll back.

## 7. Rollback

Flash **S** with `flash-main` and run `smoke-test`. Restore saved memories and settings.
Tap each tile once and check that nothing happens again (as in 5.1). The TFT stays at
**T**; return it to stock with its own procedure's section 7 if needed, MAIN first.

## 8. Results log

Write a log in `docs/bench/logs/` from `logs/TEMPLATE.md`, with:

- image SHA-256s actually flashed (S, K, and the T in the TFT), and the updater hash;
- 5.2 and 5.7: wattmeter peak of the panel tune and the hold time;
- 5.4: one row per tile, with the result of each tap;
- 5.5: one row per hold or slide-on: tuner state before and after, wattmeter maximum
  (0 W expected);
- 5.6: one row per tile hold, and the LOCK result;
- anything that differed from expectations, with the video timestamps.
