# Bench procedure: TFT release bundle (smoke and regression)

| field | value |
|---|---|
| ID | bundle-tft |
| Version | 1 |
| Owner | WS9 D9.4 |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `flash-tft` (rollback drill with S), `smoke-test`, `tft-waterfall`, `bundle-main`, `bundle-dsp` |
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

Decide whether the TFT bundle **TB** (the 64-step waterfall, the full-range window and
trace, and the frame-0x21 settings copy from MAIN) can be released with the release-1
MAIN and DSP bundles in the radio. After this session the radio holds all three bundles, as a user
would. It is the gate of the `tft-bundle` product.

## 2. Images under test

TFT only. MAIN holds **MB** (`bundle-main`) and DSP holds the DSP bundle (`bundle-dsp`).

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **TB** | TFT bundle (the same image as `tft-waterfall`'s W) | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml -o build-TB` | `363789e987ddcd6997ac68ff9a61712b1f096a4f726a1b79e4fc7ca5ff734c06` |

Updater: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`, on your own Windows PC
with Microsoft .NET Framework 3.5.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- A receive antenna on the antenna socket (no test equipment on it in this procedure).
- A camera or screenshot method for the scope.
- Settings held fixed: USB mode; IPO on, ATT off, RF gain max; menu 115 SPECTRUM, then
  WATER FALL; menus 117 and 118 at their defaults; scope in continuous sweep.

## 4. Before you start

1. TFT update mode and the TFW steps as in `flash-tft`.
2. **Prove the rollback with stock first:** flash **S** with `flash-tft` as a
   stock-to-stock reflash, with MB and the DSP bundle in the radio, and pass `smoke-test`.
3. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results; for **TB** they are those of `tft-waterfall` (same SHA-256).
   Copy the go-ahead into this log.
4. Check the logs of every procedure in "Needs first" say PASS.

## 5. Steps

### 5.1 Flash and boot

1. Flash **TB**, power off and on, then `smoke-test`.
   **Expect:** normal start-up; TFT still shows V02.00; `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result.

### 5.2 All three bundles together

1. Scope in SPECTRUM, then WATER FALL, at 100 kHz, 1000 kHz and 5 kHz.
   **Expect:** the 64-step palettes, the full-range waterfall and the raw (stock) trace,
   since stock MAIN code sends zeros in frame 0x21 bytes 0x62–0x64 (release 1 has no
   `scope-frame`); the 5 kHz span shows a peak.
   Photograph each.
2. Change the menu 118 colour through all eight values. **Expect:** eight palettes, no
   corruption.
3. Use the radio for 30 minutes on a band with signals: tune, change mode and band, DNR and
   DNF on and off, touch the scope and the menu screens.
   **Expect:** no freeze, reset, artefact or audio change.
   **Record:** photos; pass/fail per step.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the display stays blank, freezes, or the radio restarts by itself;
- the scope or waterfall shows corruption, wrong colours or a wrong trace;
- anything in 5.2 step 3 behaves differently from the parts' own procedures.

## 7. Rollback

1. Flash **S** with TFW (`flash-tft` section 7). TFT update mode is entered through MAIN,
   so it works even when the display is blank; if it fails through **MB**, flash MAIN to
   stock S first (`flash-main` section 7) and retry.
2. Check: TFT V02.00 and the stock scope look.
3. Then, if the bench day ends here, roll back DSP (`bundle-dsp` section 7) and MAIN
   (`bundle-main` section 7) in that order.

## 8. Results log

Copy into `docs/bench/logs/bundle-tft-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`.

| field | value |
|---|---|
| SHA-256 of S and TB as flashed; MAIN and DSP images in the radio | |
| maintainer's go-ahead for TB | |
| 5.1 boot, `smoke-test` | |
| 5.2 scope at three spans; eight palettes; 30 min with all three bundles | |
| stop conditions hit | |
| rollback done and checked | |
| Result | PASS / FAIL / STOPPED |
