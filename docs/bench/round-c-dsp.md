# Bench procedure: bench round, configuration C (final): DSP

| field | value |
|---|---|
| ID | round-c-dsp |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | DSP |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `round-c-tft` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration C (final),
session C-D. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `dnr-v2b` (5.1–5.6), `dsp-noop-hook` (DNR off identical to stock), `tx-sanity`, the WS10/WS11 DSP procedures (when they land).

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

**Receive and transmit.** Transmit only in the steps that say so, into the dummy load, and never with the signal generator connected. Swap the generator for the dummy load and back with the radio in receive and TX power at minimum.

## 1. Purpose

Decide whether the final DSP image DF is safe and correct under the release-1 MAIN, which sends none of the new IDs, so every mode runs the LMS path: compiled C in the audio chain, DNR off identical to stock, the new DNF, resets, the heaviest load. The Wiener path is checked in C-M, once the final MAIN sends the menu values.

## 2. Images under test

DSP only. MAIN holds MB and TFT holds TF.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-DSP** | DSP | stock `AH067_V0112.dat` | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **DF** | DSP | final: DNR v2 stage B (under AUTO, Wiener for voice and NLMS for CW and data) with the v2a parameter rows, the bit-identical LMS kernel and the idle wait | `uv run ft991a build <stock> patches/dnr-v2b/dnr-v2b-nlms.toml patches/dnr-v2a/dnr-v2a-params.toml patches/perf-idle/perf-idle.toml patches/perf-lms/perf-lms.toml patches/dnr-guard/dnr-guard.toml -o build-DF` | `6f85894c66360f26e9d32bc4d89489aa114b6998da8f0d1edcd326291222d636` |

Updater, DSP: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`, on your own Windows PC.

**Pins.** Round C runs when the final images are complete. The pins above are today's
"final" from the parts merged so far; `PLAN.md` ("Final products") lists the parts still to
land, and this table and `release/products.toml` are updated as each one lands. Checks for
a part that has not landed are marked *(when … lands)*: skip them and write "not in image"
in the log.

## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
3. MAIN holds **MB**, TFT holds **TF**.

## 5. Steps

### 5.1 Flash and boot

1. Flash **DF** with `flash-dsp` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

Signal generator on the antenna socket. Name every recording `DF-<what>.wav`, the same steps
as round A 5.2.

### 5.2 DNR off, DNF off (`dnr-v2b` 5.2, `dsp-noop-hook`)

1. `DF-off-noise`, `DF-off-tone`. **Expect:** the same as S and DV: tone level within
   0.5 dB, same noise character. This is the check that our compiled C returns through the
   audio chain exactly as stock (D1's sign-off counts as smoke evidence only).

### 5.3 DNR on, LMS path (`dnr-v2b` 5.3)

1. Weak tone, levels 1, 5, 8, 12, 15 (`DF-L<nn>-weak`); strong tone with the −13 dBm step
   at the same levels (`DF-L<nn>-strong`). **Expect:** indistinguishable from DV.

### 5.4 DNF (`dnr-v2b` 5.4)

1. `DF-dnf-tone`. **Expect:** the tone falls clearly within a few seconds and stays down
   (a different algorithm from S: no 5 s hand-over cycle).
2. `DF-dnf-sweep`. **Expect:** the notch follows the tone.
3. `DF-dnf-noise`. **Expect:** no tones, clicks or level jumps.
4. Overload: −30 dBm for 5 s, back to −90 dBm (`DF-dnf-ovl`). **Expect:** no lasting
   distortion or silence.

### 5.5 Resets and mode changes (`dnr-v2b` 5.5)

1. DNF on, tone at −90 dBm: USB → CW → USB, 20 m → 40 m → 20 m, power-cycle (`DF-resets`).
   **Expect:** audio returns after each change; the DNF re-adapts.

### 5.6 Heaviest load (`dnr-v2b` 5.6)

1. CW, DNR level 8, DNF on, weak tone, 30 minutes (`DF-long`). **Expect:** no change in
   sound, no reset, lock-up or dropout.

### 5.7 DSP extras

1. `perf-lms` and `perf-idle` (in DF; P1 has passed): DNR off and on as 5.2 and 5.3.
   **Expect:** identical to the recordings above (they change timing, not sound).
2. NLMS (`dnr-v2b-nlms`) is in DF but does not run in this session: MB sends no mode
   class, so every mode takes stage A (5.3). C-M 5.3 checks NLMS on CW and data.
3. *(APF, WS11)* the checks its procedure adds, here.

### Transmit sanity (`tx-sanity` on DF)

Into the dummy load only, at the points and settings of `tx-sanity` section 3, compared
with the stock numbers from round A (`round-a-stock` 5.1 step 4).

1. Output power at each point. **Expect:** within ±10 % of stock (±1 W at 5 W).
2. ALC on a steady carrier. **Expect:** the same reading as stock (±1 segment, or ±10
   counts on `RM4;`).
3. Spectral purity on the analyser. **Expect:** no harmonic or spur more than 3 dB worse
   than stock, and every one within the limits in `tx-sanity` 5.3.
4. Transmit limits (MAIN changed): key at the out-of-band points of `tx-sanity` 5.4.
   **Expect:** refused, exactly as stock. If the radio transmits there, unkey at once; it
   is a stop condition.
   **Record:** the four tables of `tx-sanity` section 8, for this image.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);
- DNR off is not identical to S (5.2): our code changes the audio chain;
- audio drops out, mutes, clicks, howls or resets at any point.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-c-dsp-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 DNR off vs S | |
| 5.3 levels vs DV | |
| 5.4 DNF: levels 0/3/10 s; sweep; noise; overload | |
| 5.5 resets | |
| 5.6 30 min CW | |
| 5.7 extras in image / not in image | |
| `tx-sanity` tables | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
