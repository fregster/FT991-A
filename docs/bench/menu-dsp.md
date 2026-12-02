# Bench procedure: DNR and DNF menu items 160–162 on MAIN (WS7 menu-dsp)

| field | value |
|---|---|
| ID | menu-dsp |
| Version | 1 |
| Owner | WS9, for WS7's `menu-ext` + `menu-dsp` (#84) |
| Targets | MAIN |
| Radio activity | flash, receive only |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `cat-build-id` (new MAIN records are programmed), `dnr-v2b` sections 5.1–5.6 (phase 1) |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

This is the procedure that proves WS7's MAIN image **M** on its own, which `dnr-v2b` step
5.7 asks for before its phase 2 ("WS7's procedure"). It is bench session M3 in
`PLAN.md`; `dnr-v2b` step 5.7 session 1 (the audio checks with M and the stock DSP) runs
in the same session, straight after section 5 here.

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

Decide whether WS7's MAIN image **M** (the shared menu extension plus menu items 160–162,
which send the DNR and DNF settings to the DSP) is safe with the stock DSP and TFT:

- the radio boots and runs normally with M;
- the menu ends at 162, items 154–159 show the placeholder `--- (NOT INSTALLED)`, and the
  three new items step through their values and stop at both ends;
- CAT `EX160;`, `EX161;` and `EX162;` answer as `patches/menu-dsp/README.md` says, and
  every stock answer is unchanged (`cat-conformance`);
- the settings survive a power cycle and return to their defaults on a menu reset;
- rollback to stock MAIN works.

It is the MAIN half of the `dnr-v2b` and `menu-dsp` release products. With the stock DSP
the new items have no audible effect (the stock DSP drops IDs 0x7A–0x7D); `dnr-v2b`
step 5.7 checks that by ear.

## 2. Images under test

MAIN only; DSP and TFT stay stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0207.SFL`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **M** | menu extension + DNR/DNF items 160–162 | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/menu-dsp/menu-dsp.toml -o build-M` | `9608ee5220098f85d4ce7766cae6b6b6217abd40cbbf6aa478d3fa47ed0d3eb3` (721,056 bytes) |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- A 50 Ω termination or a receive antenna on the antenna socket.
- A CAT terminal on the PC (any serial terminal on the Enhanced COM port), and the
  `cat-conformance` recordings `stock.json` from earlier in this session or from M1 with
  the same settings.
- Settings held fixed: USB mode; VFO-A 14.100 000 MHz; IPO on, ATT off, RF gain max; NB,
  DNR, DNF and notch off; every other menu item at its default after the reset.

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, "How to
   Update the MAIN Firmware"). MAIN program mode: DC off, hold [TXW] + [SPLIT], switch the
   external supply on (do not touch POWER); the display stays blank.
2. **The update procedure ends with a reset** (hold [F(M-LIST)] and press [POWER]), which
   returns menu settings to defaults. Write down any menu settings you want to keep.
3. **Prove the rollback with stock first:** flash **S** (stock MAIN) with `flash-main` as a
   stock-to-stock reflash, and pass `smoke-test`. Skip this if it was already done in this
   bench session on the same PC, cable and radio.
4. Confirm `dnr-v2b` sections 5.1–5.6 have passed (`dnr-v2b` step 5.7 runs only then), and
   that the DSP and TFT are stock: the version screen (hold [A=B] + [A/B] and press
   [POWER]) shows DSP V01.12 and TFT V02.00.

## 5. Steps

### 5.1 Flash and boot

1. Flash **M** with YFSW024, then do the reset step from the guide, then `smoke-test`.
   **Expect:** normal start-up; `smoke-test` passes; the version screen still shows MAIN
   V02-07.
   **Record:** boots yes/no; `smoke-test` result; versions shown.

### 5.2 Menu

1. Open the menu and turn the dial up from item 150 to the end.
   **Expect:** 151, 152, 153, then 154–159 each show `--- (NOT INSTALLED)`, then
   `160 RX DSP  DNR RESPONSE`, `161 RX DSP  DNF SPEED`, `162 RX DSP  DNR ALGORITHM`. One
   more step wraps to 001; one step down from 001 shows 162.
2. Item 160: **Expect** `NORMAL` (default); turn up: `FAST`, then it stays at `FAST`; turn
   down: `NORMAL`, then it stays.
3. Item 161: **Expect** `NORMAL` (default); the values are `SLOW`, `NORMAL`, `FAST`, and the
   dial stops at both ends.
4. Item 162: **Expect** `AUTO` (default); the values are `AUTO`, `WIENER`, `LMS`, and the
   dial stops at both ends.
5. Open item 154 and turn the dial. **Expect:** nothing changes and nothing is saved.
   **Record:** pass/fail per line, and anything else you see.

### 5.3 CAT reads

Reads only; change the values on the front panel.

1. With 160 `NORMAL`, 161 `NORMAL`, 162 `AUTO`: send `EX160;`, `EX161;`, `EX162;`.
   **Expect:** `EX1600;`, `EX1611;`, `EX1620;`.
2. Set 160 `FAST`, 161 `FAST`, 162 `LMS` on the front panel; read again.
   **Expect:** `EX1601;`, `EX1612;`, `EX1622;`.
3. Send `EX153;`. **Expect:** the stock answer for item 153. Send `EX154;`.
   **Expect:** `?;` (no item installed).
   **Record:** each answer.

### 5.4 Keeps and resets

1. Leave 160 `FAST`, 161 `FAST`, 162 `LMS`. Power-cycle. **Expect:** the three values are
   kept.
2. Do the menu reset from the operating manual. **Expect:** 160 `NORMAL`, 161 `NORMAL`, 162
   `AUTO`, and every stock item at its default.
   **Record:** pass/fail per line.

### 5.5 Stock behaviour unchanged

1. Run `cat-conformance` 5.2–5.3 on **M** (label `M`) with every setting at its default.
   **Expect:** `fail 0`; the diff against `stock.json` shows `0 difference(s)`.
2. Turn DNR on (level 5) and DNF on, then off again; change mode USB → CW → DATA-USB → USB.
   **Expect:** behaviour as stock.
   **Record:** the summary and diff lines, and pass/fail for step 2.

Then go straight on to `dnr-v2b` step 5.7, session 1, with M left in the radio.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank, or it restarts by itself;
- the menu shows anything other than the items in 5.2, does not wrap 162 → 001 → 162, or
  an item's dial goes past its end values;
- a stock menu item or a stock CAT answer changes (5.5);
- `EX160;`, `EX161;` or `EX162;` gives any answer other than the ones in 5.3;
- any audible change with DNR or DNF (5.5 step 2, or `dnr-v2b` step 5.7 session 1).

## 7. Rollback

1. Flash **S** (stock `AH067_V0207.SFL`, hash above) with YFSW024 using the procedure in
   section 4 step 1, then the reset step.
2. Check: the version screen shows MAIN V02-07; the menu ends at 153 and wraps to 001;
   `EX160;` answers `?;`.
3. The setting byte (EEPROM 0x282) may keep a non-zero value after the rollback. Stock
   MAIN never reads it, and the next M flash starts from it; the menu reset clears it.

## 8. Results log

Copy into `docs/bench/logs/menu-dsp-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`.

| field | value |
|---|---|
| SHA-256 of S and M as flashed | |
| 5.1 boot, `smoke-test`, versions | |
| 5.2 menu: end and wrap, 160, 161, 162, 154 | |
| 5.3 CAT answers (defaults; changed; `EX153;`, `EX154;`) | |
| 5.4 power cycle; menu reset | |
| 5.5 `cat-conformance` summary and diff; DNR/DNF and mode changes | |
| stop conditions hit | |
| rollback done and checked | |
| Result | PASS / FAIL / STOPPED |
