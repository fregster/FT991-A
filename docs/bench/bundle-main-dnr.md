# Bench procedure: MAIN release bundle with the DNR menus, release 2 (smoke and regression)

| field | value |
|---|---|
| ID | bundle-main-dnr |
| Version | 1 |
| Owner | WS9 D9.4 |
| Targets | MAIN |
| Radio activity | flash, receive only |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `cat-conformance` (stock recording), `cat-build-id`, `scope-spans`, `menu-dsp`, `dnr-v2b`, `bundle-main` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

The release bundles are one image per chip, the way a user installs them
(`release/products.toml`, `docs/release/README.md`). Their parts have each passed their
own procedure; this one checks the combination. The release gate needs its log with
`Result: PASS` before the bundle ships (`ft991a release check`).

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

Decide whether the release-2 MAIN bundle **MB** (the release-1 MAIN bundle plus the
DNR/DNF menu items 160–162, in one image) can be released: every part still works as its
own procedure found, no stock behaviour changes, and rollback works. It is the gate of the
`main-bundle-dnr` product, which ships with `dsp-bundle-wiener`.

## 2. Images under test

MAIN only; DSP and TFT stay stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0207.SFL`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **MB** | MAIN bundle, release 2 | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml patches/menu-dsp/menu-dsp.toml -o build-MB2` | `ee452736ae3155cdfd2b7e19f82bc8b4662f989e9d6e7875d5f274ed20b7a63b` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- A receive antenna, or a 50 Ω termination, on the antenna socket.
- The CAT client (`uv run python -m ft991a.cat`) on the Enhanced COM port, and the stock
  recording `stock.json` from `cat-conformance` 5.1, made after a reset with the same
  settings.
- Settings held fixed: USB mode; VFO-A 14.100 000 MHz; IPO on, ATT off, RF gain max; NB,
  DNR, DNF and notch off; every menu item at its default after the reset.

## 4. Before you start

1. MAIN program mode, as in `flash-main`: DC off, hold [TXW] + [SPLIT], switch the external
   supply on (do not touch POWER). **The update ends with a reset** (hold [F(M-LIST)] and
   press [POWER]): write down any settings you want to keep.
2. **Prove the rollback with stock first:** flash **S** with `flash-main` as a
   stock-to-stock reflash and pass `smoke-test`, unless that was done earlier in this
   session on the same PC, cable and radio.
3. Check that the version screen (hold [A=B] + [A/B] and press [POWER]) shows DSP V01.12
   and TFT V02.00, and that the logs of every procedure in "Needs first" say PASS.

## 5. Steps

### 5.1 Flash and boot

1. Flash **MB**, do the reset step, then `smoke-test`.
   **Expect:** normal start-up; `smoke-test` passes; MAIN still shows V02-07.
   **Record:** boots yes/no; `smoke-test` result.

### 5.2 Each part, briefly

1. `YI;` in a CAT terminal. **Expect:** `YI01CATID001;`. `BG;` **Expect:** `?;`.
2. Menu 116: turn down from 100 kHz. **Expect:** 50, 20, 10, 5 kHz, then it stops.
   At 5 kHz with a carrier or a signal near the centre, the scope shows a peak.
3. Menu: the end of the list. **Expect:** 154–159 show `--- (NOT INSTALLED)`, then 160,
   161 and 162 with the values in `menu-dsp` 5.2; 162 wraps to 001.
4. `EX160;` `EX161;` `EX162;`. **Expect:** `EX1600;` `EX1611;` `EX1620;` (defaults).
   **Record:** pass/fail per line.

### 5.3 Stock behaviour unchanged

1. Run `cat-conformance` 5.2–5.3 on **MB** (label `MB`).
   **Expect:** `fail 0`; `YI;` passes as a vendor read; the diff against `stock.json`
   shows `0 difference(s)`.
2. Receive for 15 minutes on a band with signals: tune, change mode (USB, CW, FM, DATA-U),
   use the scope at 100 kHz and 1000 kHz, DNR and DNF on and off.
   **Expect:** everything as stock.
   **Record:** summary and diff lines; anything unusual.

Leave **MB** in the radio if `bundle-dsp-wiener` follows in this bench day (`PLAN.md`,
session BD2). `tx-sanity` runs in this session too, as `PLAN.md` says.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank, or it restarts by itself;
- any answer in 5.2 differs from the expected one;
- `cat-conformance` shows a `fail` line or a stock answer that changed;
- anything in 5.3 step 2 behaves differently from stock.

## 7. Rollback

1. If a DSP or TFT bundle is in the radio, roll that back first (`bundle-tft` and
   `bundle-dsp-wiener` section 7), while MB still carries the update bridge.
2. Flash **S** with YFSW024 (section 4 step 1), then the reset step.
3. Check: MAIN V02-07; `YI;` answers `?;`; the menu ends at 153; menu 116 stops at 50 kHz.

## 8. Results log

Copy into `docs/bench/logs/bundle-main-dnr-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`.

| field | value |
|---|---|
| SHA-256 of S and MB as flashed | |
| 5.1 boot, `smoke-test` | |
| 5.2 `YI;`/`BG;`; menu 116; menu end; `EX160–162` | |
| 5.3 `cat-conformance` summary and diff; 15 min receive | |
| stop conditions hit | |
| rollback done and checked | |
| Result | PASS / FAIL / STOPPED |
