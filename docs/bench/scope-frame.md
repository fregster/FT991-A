# Bench procedure: scope settings in frame 0x21 (WS8 D8.3 item 4, MAIN side)

| field | value |
|---|---|
| ID | scope-frame |
| Version | 1 |
| Owner | WS8 D8.3 |
| Targets | MAIN, TFT |
| Radio activity | flash, receive only |
| Needs first | `flash-main` (rollback drill with S), `flash-tft`, `tft-waterfall` (image W works), `smoke-test` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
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

Decide whether `patches/scope-frame/` can be released. It is the first MAIN patch set that
adds code in unused flash (`[[section]]`), so the run also checks that the official updater
programs records beyond the stock end. That has been [unverified] until now
(`patches/README.md`, MAIN sections).

The run must show:

- the patched MAIN boots and the radio works normally, with the TFT stock and with the patched
  TFT **W**;
- with the bench defaults (image **D**) and a menu reset, the patched TFT follows MAIN: the
  waterfall uses the window 32–159 and the trace is peak-hold;
- rollback to stock MAIN works.

## 2. Images under test

`<stock>` is the official `AH067_V0207.SFL`. Build locally and check the SHA-256 before
flashing. Never commit images.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **F** | scope-frame, values 0 | `uv run ft991a build <stock> patches/scope-frame/scope-frame.toml -o build-F` | `eaa6fb05333452c2e867c9adb8fcb9409ec46e9c947b7a08a0b373cf0451886d` |
| **D** | F with bench defaults (ref 32, k 16, peak-hold) | `uv run ft991a build <stock> patches/scope-frame/scope-frame.toml patches/scope-frame/bench-defaults.toml -o build-D` | `94c62790f862d76c1ce7492b318c20a9d9f3ea55589bb89b0413fd85aab51083` |
| **W** | patched TFT | `docs/bench/tft-waterfall.md` section 2 (image W, at the pin in that procedure) | see there |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.
TFT: the official `TFW.exe` as in `tft-waterfall`.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- Signal generator with an unmodulated carrier, through a step attenuator and the TX
  protection above. A 50 Ω termination when no carrier is needed.
- A camera to photograph the scope.
- Settings held fixed: USB mode on 14.100 MHz; IPO on, ATT off, RF gain max; menu 116 at
  100 kHz; continuous sweep.

## 4. Before you start

1. Read the official update guide ("How to Update the MAIN Firmware"). **The MAIN update ends
   with a reset**, which returns menu settings to defaults: write down the settings you want
   to keep.
2. **Prove the rollback with stock first:** flash **S** over the stock MAIN with `flash-main`
   as a stock-to-stock reflash, and pass `smoke-test`.
3. Check every SHA-256 in section 2 and record the firmware versions (hold [A=B] + [A/B] and
   press [POWER]).
4. Photograph the stock scope in SPECTRUM and WATER FALL modes with a carrier at S9 at the
   centre (the reference).

## 5. Steps

### 5.1 F with a stock TFT

1. Flash **F** with YFSW024, then do the reset from the guide.
   **Expect:** normal start-up; versions unchanged (MAIN V02-07).
2. Use the radio for 10 minutes: menus (including 115–118), band and mode changes, scope.
   **Expect:** identical to stock. A stock TFT ignores frame bytes 0x62–0x64, which are 0.
   **Record:** boots yes/no; any difference.

### 5.2 F with the patched TFT

1. Flash **W** (TFT) as in `tft-waterfall` section 5.1.
2. **Expect:** the 64-step waterfall at full range, and a trace that looks and moves like stock
   (all three values are 0).

### 5.3 D: values from MAIN reach the TFT

1. Flash **D** (MAIN), then do the reset from the guide. The reset copies the bench defaults
   into the menu block.
2. WATER FALL mode, generator off. **Expect:** a darker noise floor than in 5.2 (the window
   starts at 32 counts).
3. Carrier at −110, −90, −73 and −53 dBm. **Expect:** distinct colours, with saturation only
   at the strongest levels, as in `tft-waterfall` step 5.4.
4. SPECTRUM mode. Key the carrier once for 2 s at S9. **Expect:** peak-hold: the trace jumps
   up, then falls about 4 counts per sweep.
5. Power-cycle. **Expect:** the same behaviour (the values are kept in EEPROM).
6. Count sweeps over 30 s at 100 and 1000 kHz. **Expect:** the same as stock, within 1 sweep.

### 5.4 Back to values 0

1. Flash **F** and do the reset. **Expect:** the 5.2 look again (the reset writes `00 00 00`).

## 6. Stop conditions

Stop and go to section 7 if any of these happens:

- the radio does not start, restarts by itself, or the display freezes or shows garbage;
- the updater reports an error or stalls (no progress for 2 minutes and no message);
- menus, CAT or the scope behave differently from stock in step 5.1;
- the sweep count drops by more than 1 sweep in 30 s.

## 7. Rollback

1. Flash **S** (stock MAIN) with YFSW024 and do the reset. MAIN program mode needs no working
   display.
2. If the TFT is patched, flash the stock TFT as in `tft-waterfall` section 7.
3. Check the versions and compare the scope with the photos from section 4 step 4.

The bytes at EEPROM 0x27E–0x280 are harmless with a stock MAIN, which never reads them. The
reset in step 1 sets them to 0 anyway.

## 8. Results log

Copy into `docs/bench/logs/scope-frame-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S, F, D and W as flashed | |
| 4.2 stock-to-stock reflash | |
| 5.1 F + stock TFT: boots; identical to stock? | |
| 5.2 F + W: full range, stock-like trace? | |
| 5.3 D + W: floor colour; colours at −110/−90/−73/−53 dBm; peak-hold; kept after power-cycle; sweeps / 30 s | |
| 5.4 back to F: stock look again? | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
