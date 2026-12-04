# Bench procedure: bench round, configuration B (release 1): MAIN

| field | value |
|---|---|
| ID | round-b-main |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `round-a-stock` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration B (release 1),
session B-M. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `cat-build-id`, `scope-spans`, `cat-conformance` (5.2–5.3), `tx-sanity`, the empty menu extension (`ext-tx` 5.3 steps 2–4 without item 154).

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

Decide whether the release-1 MAIN image MB can be released (`main-bundle`): vendor `YI` answers, the 5/10/20 kHz spans work, the empty menu extension changes nothing, no stock CAT answer or transmit figure changes, and rollback works.

## 2. Images under test

MAIN only. DSP and TFT are stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-MAIN** | MAIN | stock `AH067_V0207.SFL` | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **MB** | MAIN | release 1: menu extension, scope spans, vendor `YI` | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml -o build-MB` | `48ab04479e013badff522fce6ce2a34faefe0bf61250a3c07aecd4f6e02631e7` |

Updater, MAIN: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

As `round-a-stock` section 3: the same radio, supply, PC, recorder level, generator,
dummy load, analyser and fixed settings, so every result compares with round A.

## 4. Before you start

1. `round-a-stock` has passed on this PC, cable and radio: it **proved the rollback with
   stock first** for every chip. If the bench day was interrupted since, repeat that
   chip's stock-to-stock reflash and `smoke-test` before this image.
2. Check the SHA-256 of the image and of the updater against section 2. A mismatch is a
   stop condition.
3. DSP and TFT are stock (round A left them so).

## 5. Steps

### 5.1 Flash and boot

1. Flash **MB** with `flash-main` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

### 5.2 Vendor CAT `YI` (`cat-build-id`)

1. `YI;` five times. **Expect:** `YI01CATID001;` every time; display and audio unchanged.
2. `YI1;` **Expect:** `?;`. `BG;` **Expect:** `?;` (as stock).

### 5.3 Scope spans (`scope-spans`)

1. Menu 116, down from 100 kHz. **Expect:** 50, 20, 10, 5 kHz, then it stops. Up: it stops
   at 1000 kHz. Menu 115 keeps its value.
2. CAT `EX11600;` then `EX116;` **Expect:** `EX11600;`. Likewise `01`, `02`, `03`, `07`.
   `EX11608;` **Expect:** `?;`.
3. Signal generator carrier at S9 at the centre, for each span 1000, 100, 20, 10, 5 kHz:
   photograph the scope. **Expect:** a peak at the centre; at 5 kHz the peak is no wider
   than about half the scope (the span labels are blank at 5/10/20 kHz: known, not a
   failure). Move the carrier by span/4. **Expect:** the peak moves a quarter width.
4. Power-cycle at 10 kHz. **Expect:** kept.

### 5.4 Menu extension, no item installed

1. Item 153, one step clockwise. **Expect:** item 001; from 001 anticlockwise: 153.
2. `EX153;` **Expect:** the stock answer. `EX154;` **Expect:** `?;`.

### 5.5 Stock behaviour (`cat-conformance` 5.2–5.3)

1. With every setting at its default after the reset, record `MB.json` and diff it with
   `stock.json`. **Expect:** `fail 0`; `YI;` passes as a vendor read; `0 difference(s)`.
2. Receive for 15 minutes on an antenna (generator disconnected): tune, change band and
   mode, DNR and DNF on and off, scope at 100 and 1000 kHz. **Expect:** as stock.

### Transmit sanity (`tx-sanity` on MB)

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
- `YI;` gives any other answer, or a stock CAT answer changes;
- the transmit limits differ from stock, or any `tx-sanity` figure is out of its limit.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-b-main-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 `YI;` answers | |
| 5.3 menu 116, CAT, span photos | |
| 5.4 menu end and wrap | |
| 5.5 `cat-conformance` summary and diff; 15 min receive | |
| `tx-sanity` tables | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
