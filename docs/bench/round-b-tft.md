# Bench procedure: bench round, configuration B (release 1): TFT

| field | value |
|---|---|
| ID | round-b-tft |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | TFT |
| Radio activity | flash, receive only |
| Needs first | `round-a-stock`, `round-b-main`, `round-b-dsp` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration B (release 1),
session B-T. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `tft-waterfall` (5.1, 5.2, 5.5, 5.6).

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

Decide whether the release-1 TFT image TB can be released (`tft-bundle`), with MB and DV in the radio: after this session the radio is release 1, as a user would have it.

## 2. Images under test

TFT only. MAIN holds MB and DSP holds DV.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-TFT** | TFT | stock `TFT_AH067M_V02-00.bin` | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **TB** | TFT | release 1: 64-step waterfall, window and trace | `uv run ft991a build <stock> patches/tft-waterfall/tft-waterfall.toml -o build-TB` | `ce9f22e428fc3933f8d4d19f57341c9e33271048e8051c7f90a6fa664417c289` |

Updater, TFT: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a` (needs .NET Framework 3.5), on your own Windows PC.

## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
3. MAIN holds **MB**, DSP holds **DV**.
4. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results (`flash-tft` section 4 step 3). Copy the go-ahead into the log.

## 5. Steps

### 5.1 Flash and boot

1. Flash **TB** with `flash-tft` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

### 5.2 Waterfall and trace (`tft-waterfall` 5.1, 5.2)

1. SPECTRUM, signal generator off. **Expect:** the trace looks and moves like stock (raw trace:
   MB sends zeros in frame 0x21 bytes 0x62–0x64).
2. WATER FALL; carrier at −110, −90, −73 and −53 dBm. **Expect:** the 64-step palette,
   full range: smooth steps, distinct colours, no banding or garbage. Photograph each and
   compare with round A.
3. Menu 118 through all eight colours. **Expect:** eight palettes, weakest signal darkest.

### 5.3 Load and stability (`tft-waterfall` 5.5)

1. Sweeps per 30 s at 100 and 1000 kHz. **Expect:** the same as round A, within 1 sweep.
2. Change span through every value (including 5, 10, 20 kHz) and back. **Expect:** a
   normal display at each.

### 5.4 Release 1 in use (`tft-waterfall` 5.6)

1. 30 minutes of normal use on an antenna: tune, band and mode changes, DNR and DNF, the
   menus, touch, pop-ups. **Expect:** as stock apart from the new look; no freeze,
   artefact or audio change.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);
- the scope or waterfall shows corruption, wrong colours or a frozen trace;
- touch or the menus stop responding.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-b-tft-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| maintainer's go-ahead for TB | |
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 photos at four levels; eight palettes | |
| 5.3 sweeps per 30 s; spans | |
| 5.4 30 min with release 1 | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
