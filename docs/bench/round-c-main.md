# Bench procedure: bench round, configuration C (final): MAIN, and everything together

| field | value |
|---|---|
| ID | round-c-main |
| Version | 1 |
| Owner | WS9 D9.3 (bench round) |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `round-c-dsp` |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

One checklist of the single bench round (`docs/bench/PLAN.md`): configuration C (final),
session C-M, last of the round. It merges the checks of every feature procedure listed under "Covers", so
this page is all you work from for this image. The feature procedures stay as the
reference for why each check exists; their own steps are not run separately.

Covers: `menu-dsp`, `dnr-v2b` (5.7), `scope-frame` (with 5.5, menu items 155–157), `ext-tx`, `ext-tx-label` (5.2–5.5), `tx-status-bit`, `po-in-tx` (5.3–5.5), `new-layout` (5.2 in transmit, 5.3, 5.4), `tile-keys` (5.4–5.7, when TF sends tile codes 5–9), `rx-state-bits` (5.3), `cat-build-id`, `cat-dnr`, `scope-spans`, `cat-conformance` (5.2–5.3), `tx-sanity`, `scope-layout` (5.9), the display-menu and layout procedures (when they land).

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

Decide whether the final MAIN image MF can be released, and whether all three final
images work together: the DNR menus drive Wiener and NLMS in the final DSP, the display menus and
waterfall settings drive the final TFT, extended TX is opt-in, default-off and shown on
the TFT, and nothing stock changes. After this session the radio is "final", as a user
would have it.

## 2. Images under test

MAIN only. DSP holds DF and TFT holds TF: after this session the radio is final.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official file of the chip.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S-MAIN** | MAIN | stock `AH067_V0207.SFL` | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **MF** | MAIN | final: release 1 plus DNR menus 160–162, scope settings to the TFT, display menus 158–159, extended TX (item 154), TX flag, New-layout tile keys, PO in TX, waterfall menus 155–157, AGC/NB/DNR state bits, vendor CAT YN/YL | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/scope-spans/scope-spans.toml patches/cat-build-id/cat-build-id.toml patches/menu-dsp/menu-dsp.toml patches/scope-frame/scope-frame.toml patches/menu-display/menu-display.toml patches/ext-tx/ext-tx-core.toml patches/ext-tx/ext-tx-menu.toml patches/tx-status-bit/tx-status-bit.toml patches/tile-keys/tile-keys.toml patches/po-in-tx/po-in-tx.toml patches/menu-waterfall/menu-waterfall.toml patches/rx-state-bits/rx-state-bits.toml patches/cat-ext/cat-ext.toml patches/cat-dnr/cat-dnr.toml -o build-MF` | `53964b0c2633eea80423c0ec720dfc9e411abb2d4b5cfac1c47bd09961113318` |

Updater, MAIN: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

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
3. DSP holds **DF**, TFT holds **TF** (sessions C-D and C-T).
4. **Extended TX stays OFF** until step 5.6. Step 5.6 runs only with TF in the TFT, which
   draws the `EXT TX` header label (`ext-tx-label`; `SAFETY.md`). If the TFT holds any
   other image, skip 5.6; the round C result for MAIN is then STOPPED for extended TX.

## 5. Steps

### 5.1 Flash and boot

1. Flash **MF** with `flash-main` (its section 5), power-cycle, then run `smoke-test`.
   **Expect:** normal start-up; the version screen shows MAIN V02.07, DSP V01.12 and TFT
   V02.00 (our images keep the version strings); `smoke-test` passes.
   **Record:** boots yes/no; `smoke-test` result; the SHA-256 of the file flashed.

### 5.2 Menus and CAT

1. Menu end: items 154–162 as installed: `154 TX GNRL  EXT TX` = `OFF`; `155 WF REF LEVEL` = `0`,
   `156 WF RANGE` = `FULL`, `157 WF TRACE` = `RAW`; `158 SCOPE  SCOPE LAYOUT` =
   `ORIGINAL`; `159 DISPLAY  DISPLAY STYLE` = `CLASSIC`; `160` `NORMAL`, `161` `NORMAL`,
   `162` `AUTO`. The last item wraps to 001 and back. Every item 001–153 is unchanged.
2. CAT reads: `EX154;` `EX1540;`; `YX;` `YX0;`; `EX158;` `EX1581;`; `EX159;` `EX1590;`;
   `EX160;` `EX1600;`; `EX161;` `EX1611;`; `EX162;` `EX1620;`; `EX155;` `EX1550;`; `EX156;` `EX1560;`; `EX157;` `EX1570;`;
   `YI;` `YI01CATID001;`; `YN;` `YN0;`; `YL;` the level `RL0;` answers, as `YLnn;`.
3. Menu 116 reaches 5 kHz (as round B 5.3 steps 1–2).
4. `cat-conformance` 5.2–5.3: `MF.json` against `stock.json`, everything at defaults.
   **Expect:** `fail 0`; `0 difference(s)`.
5. Power-cycle with 155–162 changed; **expect** kept; menu reset: **expect**
   every new item back to its default.
6. YN and YL (`cat-dnr` sections 4–7, with DF and TF in place). Work through `cat-dnr`
   5.1–5.8 and restore the settings as its section 7 says. **Expect:** every answer as its
   tables give; `YN` follows menu 162 both ways and the DSP follows `YN` as it follows the
   menu; `YL` acts exactly as `RL0` and never switches DNR on or off; `YN3;` selects NLMS as menu 162 `NLMS` does.

### 5.3 Wiener, NLMS and the DNR menus (`menu-dsp`, `dnr-v2b` 5.7 session 2)

Signal generator on the antenna socket. Recordings `MF-<what>.wav`.

1. AUTO, USB, levels 5 and 12, weak tone. **Expect:** Wiener: steadier background, no
   "watery" LMS artefacts, about 41 ms extra delay.
2. AUTO, CW and DATA-USB, weak tone at levels 1, 8 and 15, then 0 (`MF-nlms-<mode>-L<nn>`).
   **Expect:** NLMS (`dnr-v2b-nlms`): the noise falls as the level rises and the tone stays;
   no howl, click or dropout; at level 0 the audio is as DNR off. Menu 162 LMS in CW at
   level 8: as DV (stage A). Back to AUTO.
3. USB → CW → USB at level 8. **Expect:** a gap of up to about 41 ms, then normal audio.
4. Menu 160 FAST, then NORMAL. **Expect:** less delay at FAST; no reset.
5. Menu 162 LMS in USB: as DV. WIENER in CW for 10 minutes (heaviest load): no crackle or
   dropout. NLMS in USB and in CW: with a DF that has no NLMS it sounds exactly as AUTO
   (the DSP treats the value as AUTO); *(when DF carries `dnr-v2b-nlms`:* NLMS in every
   mode, as WS2's NLMS checks say*)*. Back to AUTO.
6. Menu 161 SLOW, NORMAL, FAST with the DNF tone. **Expect:** the tone falls slower at SLOW,
   faster at FAST.
7. 30 minutes in USB, Wiener, level 8, DNF on (`MF-long`). **Expect:** no change.

### 5.4 Display menus, layouts and waterfall settings (`scope-frame`, display procedures)

1. Menu 158 through ORIGINAL, COMPACT, FULL SCREEN, FULL COMPACT and SPECTRUM ONLY.
   **Expect:** the TFT changes layout at once and keeps it over a power cycle; scope taps
   still cycle it at run time. SPECTRUM ONLY shows the spectrum-only layout (state 5).
   Follow `scope-layout` 5.10.
2. Menu 159 NEW *(when the New-layout drawing lands)*. **Expect:** the New layout with its
   tiles; a tap on a tile toggles its function as the tile shows (`tile-keys` 5.4: ATT,
   IPO → AMP1 → AMP2 → IPO, TUNER on/off, SPLIT, VOX, each as its panel key). Holds do
   nothing beyond the tap action (`tile-keys` 5.6). Back to CLASSIC: exactly round B's
   look. The TUNER-tile safety check is in 5.5.
3. Waterfall settings from the menu (`scope-frame` 5.5): 155 = `2`, 156 = `1/2`, 157 =
   `PEAK HOLD`. **Expect:** the waterfall window and trace follow at once, as `scope-frame`
   5.3: darker floor with a narrow window, distinct colours at −110/−90/−73/−53 dBm,
   peak-hold falling slowly. Each item stops at its ends (155 `0`/`9`, 156 `FULL`/`1/10`,
   157 `RAW`/`PEAK HOLD`), with no wrap. `EX1573;` gives `?;`. Back to the defaults:
   round B's look.
4. AGC, NB and DNR state (`rx-state-bits` 5.3). Step AGC through FAST, MID, SLOW and AUTO, toggle NB
   and DNR, including from the SWAP soft keys. **Expect:** in the Classic layout the
   display changes exactly as on round A's stock video, clock included. *(When the
   New-layout drawing lands:* the AGC, NB and DNR tiles follow each change.*)*
5. Sweeps per 30 s at 100 and 1000 kHz in every layout. **Expect:** as round A ±1.

### 5.5 Transmit display (`tx-status-bit`)

Dummy load connected, generator disconnected.

1. Video: a 10 s CW carrier, stepping the meter as in round A 5.1 step 6, then 10 s SSB
   with PTT and no audio. **Expect:** the main screen keeps updating through transmit as
   on stock (frame 0x20 keeps flowing); in a full-screen layout the meter comes back in
   transmit *(when S3 lands)*.
2. PO in transmit (`po-in-tx` 5.4–5.5): 10 s SSB while the output power keeps changing,
   then a 10 s carrier at about 20 W. **Expect:** the VFO-A digits do not change or
   flicker in transmit, and the screen does not flicker as the power changes; compare
   with round A's transmit video. *(When the New-layout drawing lands:* both TX needles
   agree with METER = PO.*)*
3. TUNER-tile safety (`tile-keys` 5.5 and 5.7), New layout only, *(when TF sends tile
   codes 5–9)*, wattmeter on. Hold the TUNER tile for 5 s, then slide onto it and hold.
   **Expect:** no tune cycle, **0 W** throughout. Then hold the panel TUNER key.
   **Expect:** a tune cycle as on stock.

### 5.6 Extended TX (`ext-tx` 5.3–5.7, `ext-tx-label` 5.2–5.5), only with TF's label

1. Confirmation: from `OFF`, anticlockwise stays `OFF`; clockwise shows `SURE? TURN -`;
   a second clockwise cancels to `OFF`; clockwise then anticlockwise sets `ON`. CAT
   `EX1540;` cannot turn it off (`?;`). Armed `SURE?` does not survive leaving the menu or
   a power cycle; `ON` does.
2. With `ON`: every page where the radio can transmit (main screen, scope hidden by the
   band, mode or keypad page, MENU, F menu, memory list), in every layout.
   **Expect:** `EXT TX` at the top right in place of the clock, staying while
   transmitting (`ext-tx-label` 5.2–5.5).
3. Transmit at `ext-tx`'s test points, 5 W, at most 2 s each, dummy load only.
   **Expect (ON):** exactly the firmware's own wide tables, as `ext-tx` 5.5. **Expect
   (OFF):** exactly round A's stock results, point by point.
4. Menu reset with `ON`. **Expect:** `OFF`, `YX0;`, the label gone and the clock back at
   once.
5. Leave item 154 **OFF**, then run the transmit sanity below with it OFF.

### Transmit sanity (`tx-sanity` on MF)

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

### 5.7 Scope layout in transmit (`scope-layout` 5.9)

This is a TFT check, but it needs MAIN to send the
transmit flag (`tx-status-bit`, in MF), so it runs here and not in session C-T. Run it
only after 5.5 has shown frame 0x20 still flowing in transmit and the transmit sanity
above has passed, with item 154 **OFF**. Dummy load connected, generator disconnected,
5 W.

1. Follow `scope-layout` step 5.9: Classic layout states 1 to 5 in turn, each with a
   10 s CW carrier and 10 s SSB with PTT and no audio. **Expect:** as `scope-layout` 5.9,
   and the main screen keeps updating through transmit in every state.

### 5.8 New-layout meter (`new-layout` 5.2 in transmit, 5.3, 5.4)

The last transmit check of the round. It is a TFT check, but menu 159 (`menu-display`)
and the PO needle in SWR (`po-in-tx`) need MF, so it runs here. Item 154 **OFF**, dummy
load connected, generator disconnected, 10 W, CW on 14.050 MHz.

1. 159 = CLASSIC: transmit 5 s with METER = PO, ALC, SWR and VDD in turn. **Expect:** the
   bar, the peak hold and the scale labels exactly as round A's transmit video.
2. 159 = NEW, receive a steady signal. **Expect:** the outer arc shows the S scale and its
   needle follows the signal; the PO arc shows no needle in receive. **Record:** a video.
3. Transmit 5 s with METER = PO, then 5 s with METER = SWR. **Expect:** the outer arc
   changes to the selected meter's scale, and its needle points where the stock bar would
   end on the same printed scale (compare with round A's video). The PO needle shows and
   follows the output power in both, because MF carries `po-in-tx`. **Record:** the
   wattmeter reading and a photo.
4. Back to CLASSIC (`new-layout` 5.4; the redraw is inferred, this checks it). In NEW,
   receive a strong signal for 10 s, remove it, then set 159 = CLASSIC. **Expect:** within
   one second the stock bar shows the present level (not the level from before NEW), the
   peak hold settles as on stock, and the meter background and labels are complete.
   **Record:** a video of the switch and the next 5 s. Repeat after a 5 s transmission
   with METER = SWR in NEW.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- a hash in section 2 does not match;
- any check gives a result other than its **Expect** and you cannot explain it from the
  check's own notes;
- an updater write fails or stalls (follow the chip's `flash-*` procedure, section 6);
- with item 154 OFF, the radio transmits anywhere stock does not;
- item 154 turns on without the two-step confirmation, or by CAT;
- extended TX is ON and the TFT shows no `EXT TX` label on any page where it can transmit;
- a hold or slide on the TUNER tile starts a tune, or the VFO-A digits change in transmit;
- in NEW, a needle points outside its arc, or the meter area flickers or tears;
- after 159 goes from NEW back to CLASSIC, the stock bar or peak hold stays wrong for more
  than a few seconds (`new-layout` 5.4: record it, it disproves the inferred redraw);
- Wiener, NLMS or any menu change gives silence, howl or a reset;
- `YN` or `YL` answers other than `cat-dnr` gives, or `YL` switches DNR on or off;
- a stock CAT answer or menu item changes.

## 7. Rollback

Roll back in the order TFT, DSP, MAIN, each to its stock file with its `flash-*`
procedure (section 7), and run `smoke-test` after each. MAIN is the update bridge for the
other two, so it goes last. If a DSP or TFT update fails through a modified MAIN, flash
MAIN to stock first and retry. The radio is back to stock when the version screen and
`cat-conformance` 5.2–5.3 against `stock.json` show no difference.

## 8. Results log

Copy into `docs/bench/logs/round-c-main-<YYYY-MM-DD>.md`, under the common header from
`logs/TEMPLATE.md`. List every recording and photo with its file name and SHA-256.

| field | value |
|---|---|
| 5.1 boot, `smoke-test`, SHA-256 | |
| 5.2 menu list; CAT answers; `cat-conformance` summary and diff; keeps and reset; `cat-dnr` table, sounds and AI notes | |
| 5.3 Wiener and NLMS recordings; menus 160–162; 30 min | |
| 5.4 layouts, style, tiles, waterfall settings 155–157, AGC/NB/DNR changes | |
| 5.5 TX video; PO in TX video at changing power and 20 W; TUNER-tile holds and slide (or not in TF) | |
| 5.6 extended TX: confirmation, indicator, points ON/OFF, reset (or skipped: no indicator) | |
| `tx-sanity` tables (item 154 OFF) | |
| 5.7 Classic states 1–5 in transmit | |
| 5.8 New-layout meter: CLASSIC in TX; NEW needles in RX and TX; PO needle and wattmeter; back to CLASSIC within 1 s | |
| stop conditions hit | |
| rollback done and checked (or the image left in the radio for the next session) | |
| Result | PASS / FAIL / STOPPED |
