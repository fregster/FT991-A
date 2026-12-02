# Bench procedure: DSP release bundle (smoke and regression)

| field | value |
|---|---|
| ID | bundle-dsp |
| Version | 1 |
| Owner | WS9 D9.4 |
| Targets | DSP |
| Radio activity | flash, receive only |
| Needs first | `flash-dsp` (rollback drill with S), `smoke-test`, `dsp-noop-hook`, `dnr-v2b` (phases 1 and 2), or `dnr-v2a` for the fallback; `bundle-main` |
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

Decide whether the DSP bundle can be released under the MAIN bundle **MB**: DNR v2b with
the v2a parameter rows (**DB**), or, if `dnr-v2b` has not passed, DNR v2a alone (**DV**,
the fallback). It is the gate of the `dsp-bundle` product. Record which image you ran; the
product's `output_sha256` must be that image's hash.

## 2. Images under test

DSP only. MAIN holds **MB**, which passed `bundle-main` (`f5868370…4925e7`); TFT stays
stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0112.dat`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock DSP V01.12 | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **DB** | DSP bundle: DNR v2b, no-borrow layout, with the v2a parameter rows | `uv run ft991a build <stock> patches/dnr-v2b/dnr-v2b-noborrow.toml patches/dnr-v2a/dnr-v2a-params.toml -o build-DB` | `5f9da9c60abae935d96a0d14bd792da9ea0e457ba74e5380222b8b79979fec74` |
| **DV** | fallback: DNR v2a alone | `uv run ft991a build <stock> patches/dnr-v2a/dnr-v2a.toml -o build-DV` | `f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072` |

Updater: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- A receive antenna on the antenna socket (no test equipment on it in this procedure).
- PC audio recorder on the radio's USB audio output: 48 kHz, 16-bit, mono, input level
  fixed for the whole run.
- Settings held fixed: USB mode on a band with voice signals; IPO on, ATT off, RF gain max;
  AGC AUTO; NB and notch off; menus 160–162 at their defaults.

## 4. Before you start

1. DSP write mode and the FW-DSP steps as in `flash-dsp`.
2. **Prove the rollback with stock first:** flash **S** with `flash-dsp` as a
   stock-to-stock reflash, with **MB** in MAIN, and pass `smoke-test`. This proves the
   DSP update path through MB's bridge before a modified DSP image goes in.
3. Check the logs of every procedure in "Needs first" say PASS, and decide **DB** or
   **DV** (DV only if `dnr-v2b` did not pass).

## 5. Steps

### 5.1 Flash and boot

1. Flash **DB** (or **DV**), power-cycle, then `smoke-test`.
   **Expect:** normal start-up; DSP still shows V01.12; `smoke-test` passes.
   **Record:** image and hash; boots yes/no; `smoke-test` result.

### 5.2 Noise reduction under MB

1. USB, DNR off then on at levels 5 and 15: record 30 s each.
   **Expect:** clean audio, noise lower with DNR on, no clicks, dropouts or tones.
2. With **DB**: menu 162 `AUTO`, `WIENER`, `LMS` on USB, 30 s each; then CW and DATA-U
   with `AUTO`. **Expect:** the same character as the `dnr-v2b` step 5.7 recordings.
   With **DV**: skip this step (menus 160–162 have no effect on DV).
3. DNF on, with a carrier or a tone in the passband: **Expect:** it is notched.
4. Receive for 30 minutes on USB with DNR on (level 8) and DNF on.
   **Expect:** no reset, silence, crackle or change.
   **Record:** recording file names and SHA-256; pass/fail per step.

Leave the DSP bundle in the radio if `bundle-tft` follows (`PLAN.md`, session BT).
`tx-sanity` runs in this session too, as `PLAN.md` says.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the DSP version is wrong, or the radio restarts by itself;
- audio drops out, mutes, clicks, howls or carries a tone with DNR or DNF on or off;
- any step sounds different from the recordings of the part's own procedure.

## 7. Rollback

1. If the TFT bundle is in the radio, roll it back first (`bundle-tft` section 7).
2. Flash **S** with FW-DSP (`flash-dsp` section 7), power-cycle, `smoke-test`.
3. If the DSP update fails through **MB**, flash MAIN to stock S (`flash-main` section 7)
   and repeat step 2 with stock MAIN.
4. Check: DSP V01.12; DNR on level 5 sounds as stock.

## 8. Results log

Copy into `docs/bench/logs/bundle-dsp-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`.

| field | value |
|---|---|
| image run (DB or DV) and SHA-256 as flashed; MAIN image in the radio | |
| 5.1 boot, `smoke-test` | |
| 5.2 DNR levels; menu 162 (DB only); DNF; 30 min soak | |
| recordings (file names and SHA-256) | |
| stop conditions hit | |
| rollback done and checked | |
| Result | PASS / FAIL / STOPPED |
