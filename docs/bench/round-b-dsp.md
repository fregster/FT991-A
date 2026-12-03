# Bench procedure: bench round, configuration B (release 1): DSP

| field | value |
|---|---|
| ID | round-b-dsp |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | DSP |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `round-a-stock`, `round-b-main` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration B (release 1),
session B-D. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `dnr-v2a` (5.1–5.4), `tx-sanity`.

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

Decide whether the release-1 DSP image DV (DNR v2 stage A) can be released (`dsp-bundle`) under the release-1 MAIN: the grown DSP record boots, DNR off is stock, every level is no worse than stock, transmit is unchanged, and rollback works.

## 2. Images under test

DSP only. MAIN holds MB (session B-M); TFT is stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-DSP** | DSP | stock `AH067_V0112.dat` | official download | `56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5` |
| **DV** | DSP | release 1: DNR v2 stage A | `uv run ft991a build <stock> patches/dnr-v2a/dnr-v2a.toml -o build-DV` | `f7bbffbfcfbd75f8d1052a7bfd32ff483705dd19aac04f70dbd6acc034e47072` |

Updater, DSP: the official `FW-DSP.exe` 2.1.0.3, SHA-256
`07ca8d4d1627548dab2d66aa7f0e1f138a8dacdaac030fad42d8856a330c6a95`, on your own Windows PC.

## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
3. MAIN holds **MB** from session B-M; TFT is stock.

## 5. Steps

### 5.1 Flash and boot

1. Flash **DV** with `flash-dsp` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

Signal generator on the antenna socket. Name every recording `DV-<what>.wav`, the same steps
and levels as round A 5.2, so each compares with its `S-` file.

### 5.2 DNR off (`dnr-v2a` 5.1)

1. `DV-off-noise`, `DV-off-tone`. **Expect:** the same as S.

### 5.3 Levels 1–15 (`dnr-v2a` 5.2, 5.3)

1. Weak tone at round A's level, DNR on at 1–15 (`DV-L<nn>-weak`). **Record:** tone
   audible; noise reduction 0–5; artefacts.
2. Strong tone at levels 1, 5, 8, 12, 15 (`DV-L<nn>-strong`), with the −13 dBm step.
   **Expect (the gate):** at each level DV is no worse than S: if S stays stable, DV does;
   DV recovers no slower than S.

### 5.4 Timing (`dnr-v2a` 5.4)

1. `DV-fade` at level 5 and `DV-fast` at level 12. **Expect:** about 1.7 s to settle at
   level 5 (S: about 0.8 s), and a fast start of about 1.25 s at level 12 (S: about 2.0 s).
   A clear mismatch is noted, not a stop condition.

### 5.5 DNF and long run

1. `DV-dnf-tone`, `DV-dnf-sweep`, `DV-dnf-noise` as round A. **Expect:** as S (v2a does
   not change the DNF).
2. 30 minutes in CW at level 8 with DNF on (`DV-long`). **Expect:** no change, no reset.

### Transmit sanity (`tx-sanity` on DV)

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
- any level where DV is worse than S (howl, divergence, slower recovery);
- audio drops out, mutes, clicks or carries a tone that S does not.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-b-dsp-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 DNR off vs S | |
| 5.3 levels: the "DV no worse than S" table, 1–15 | |
| 5.4 settling times | |
| 5.5 DNF; 30 min run | |
| `tx-sanity` tables | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
