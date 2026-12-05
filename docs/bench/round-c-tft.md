# Bench procedure: bench round, configuration C (final): TFT

| field | value |
|---|---|
| ID | round-c-tft |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `round-b-tft` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration C (final),
session C-T, first of round C. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `scope-layout` (5.2–5.4, 5.6, 5.7), `tft-waterfall` (5.5, 5.6), `ext-tx-label` (5.1, under the release-1 MAIN), `new-layout` (5.1, 5.2 in receive), the New-layout status line and painter (when they land).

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

Decide whether the final TFT image TF is safe under the release-1 MAIN and DSP, before the final MAIN drives its new features. Round C flashes TFT first and MAIN last, so extended TX can only be turned on once the TFT that shows its indicator is in the radio.

## 2. Images under test

TFT only. MAIN holds MB and DSP holds DV.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-TFT** | TFT | stock `TFT_AH067M_V02-00.bin` | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **TF** | TFT | final: release 1 plus the scope-tap layout engine (S1), the layout engine S2 (tap cycle: state 1 → state 2 Compact → states 3, 4 → state 5 SPECTRUM ONLY) and the EXT TX header label | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml patches/scope-layout/scope-layout.toml patches/scope-layout/scope-layout-s2.toml patches/ext-tx-label/ext-tx-label.toml patches/scope-layout/new-layout.toml -o build-TF` | `ea2ff000e6c44f7b5fcc118a025d187750a92020a4b4b7fcc3b55e5b254ca859` |

Updater, TFT: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a` (needs .NET Framework 3.5), on your own Windows PC.

**Pins.** Round C runs when the final images are complete. The pins above are today's
"final" from the parts merged so far; `PLAN.md` ("Final products") lists the parts still to
land, and this table and `release/products.toml` are updated as each one lands. Checks for
a part that has not landed are marked *(when … lands)*: skip them and write "not in image"
in the log.

**Do not flash the earlier TF**
(`040aee77b6cf21bf4fcacf333981bbe762bd7e01463fae2a6fdda27ea5fc6cc5`): it locked the display
on a scope tap and under menu 159 = NEW. The pin above is the image with that fixed
(`analysis/tft/layout_state2.md` §23); its build command is unchanged.

## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
3. MAIN holds **MB**, DSP holds **DV** (round B left them so).
4. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results. Copy the go-ahead into the log.

## 5. Steps

### 5.1 Flash and boot

1. Flash **TF** with `flash-tft` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

### 5.2 Release-1 look kept (`tft-waterfall` 5.5, 5.6)

1. SPECTRUM and WATER FALL at 100 and 1000 kHz, signal generator carrier at S9. **Expect:** as round B
   (MB sends the defaults: Classic layout, state 1). Sweeps per 30 s as round A ±1.

### 5.3 Scope taps (`scope-layout` 5.2–5.4)

1. Tap the scope once, twice quickly, and hold 2 s; tap the scope edges.
   **Expect:** with this image, the layout state cycles inside the TFT; in state 1 the
   screen is exactly stock; no beep, frequency change or menu unless round A's stock
   tap did the same.
2. The tap cycle (`scope-layout` 5.6–5.8), menu 115 set to WATER FALL. The **first** tap
   is the pad's run-time writability check. **Expect:** taps cycle state 1 (stock) →
   state 2 (Compact: shorter meter, as `scope-layout` 5.7) → states 3 and 4 (no meter,
   full-height scope, as `scope-layout` 5.8) → state 5 (SPECTRUM ONLY, full height,
   whatever menu 115 says) → state 1, exactly stock again. In state 5, menu 115 changes
   do not leave SPECTRUM ONLY. After a power cycle the radio starts in state 1. The meter
   coming back in transmit is `scope-layout` 5.9, run in C-M; the start state from menu
   158 is `scope-layout` 5.10, run in C-M 5.4. In every state the waterfall keeps
   scrolling and there is no garbage at the edges.
3. Menus, pop-ups and touch keys in every state. **Expect:** as stock.

### 5.4 Header label off (`ext-tx-label` 5.1)

1. The top right of the screen on every page where the radio can transmit (main screen,
   scope hidden by the band, mode or keypad page, MENU, F menu, memory list).
   **Expect:** the clock, exactly as round A's photos. MB has no extended TX, so `EXT TX`
   never appears.

### 5.5 New-layout image, CLASSIC stays stock (`new-layout` 5.1, 5.2 in receive)

MB has no menu 159, so the display style is CLASSIC throughout this session.

1. The whole screen, then a steady received signal with METER at PO, ALC, SWR and VDD
   in turn. **Expect:** identical to round A's photos and meter video: the bar, the peak
   hold and the scale labels behave exactly as stock.

### 5.6 Stability

1. 30 minutes of normal use, cycling the layout now and then. **Expect:** no freeze,
   reset or artefact.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);
- a tap changes frequency, mode or a setting;
- `EXT TX` appears, or the clock is missing, under MB;
- anything in CLASSIC differs from stock;
- any layout state shows corruption, or the screen does not return to stock in state 1.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-c-tft-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| maintainer's go-ahead for TF | |
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 photos; sweeps | |
| 5.3 taps; states seen; parts not in image | |
| 5.4 clock on every page, no label | |
| 5.5 New-layout image: CLASSIC as stock | |
| 5.6 30 min | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
