# Bench procedure: opt-in extended TX, menu item 154 (WS7 D7.5)

| field | value |
|---|---|
| ID | ext-tx |
| Version | 2 |
| Owner | WS7 D7.5 |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `tx-sanity` on S |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

Specific to this procedure:

- **Dummy load only, for the whole run, including every "flag on" step.** The
  antenna is disconnected before the first flash and stays disconnected until the
  rollback in section 7 has passed.
- **TX power at minimum (5 W)** for every key-down. Each key-down is a CW carrier of at
  most 2 seconds. You only need to see whether the wattmeter shows output.
- **Licence.** Use only test frequencies inside your own licence privileges (section 3).
  Extended TX changes what the radio permits, not what the law permits (`SAFETY.md`).
- **Leave item 154 OFF when you finish.** Section 7 rolls back to stock, which ignores
  the byte. If you keep image X for normal use, check that item 154 shows `OFF`.

## 1. Purpose

Decide whether the MAIN side of the opt-in extended TX (`patches/menu-ext/`,
`patches/ext-tx/ext-tx-core.toml` and `ext-tx-menu.toml`) behaves as `SAFETY.md`
requires. It closes the MAIN part of the D7.5 gate:

- **Off is stock.** With item 154 OFF, the radio transmits on exactly the frequencies
  stock S transmits on.
- **On is exactly the firmware's own wide tables.** With item 154 ON, it transmits on the
  frequencies of wide table A (1.8–30 and 50–54 MHz) and, on 2 m and 70 cm, wide table B
  (137–164 and 420–470 MHz). Nothing else changes.
- **Turning it on is deliberate.** It takes the two-step confirmation (accepted by the
  maintainer as sufficient, 2026-12-02). The armed state `SURE? TURN -` never survives
  leaving edit mode, closing the menu or a power cycle. CAT can read the setting but never
  set it, and a menu reset turns it off.
- **The menu extension is clean.** The menu now ends at 154, wraps correctly, and CAT
  `EX` is unchanged for items 001–153.

**Not covered here: the on-screen indicator.** MAIN sets the bit, but the label is drawn
by WS8's TFT image (issue #53). That image is tested in its own session, because only
one CPU changes per session. **Release condition (maintainer, 2026-12-02): no release
without WS8's TFT label.** Here, with the stock TFT, the
only check is that nothing on the display changes when item 154 is ON (step 5.6).

## 2. Images under test

MAIN only; DSP and TFT stay stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0207.SFL`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **X** | menu-ext + ext-tx core + item 154 | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/ext-tx/ext-tx-core.toml patches/ext-tx/ext-tx-menu.toml -o build-X` | `ff45a255568b202c86d9c138d1bd324780e32fb455be56b929fb1b4d20f72836` |

While item 154 is ON, **X sets frame byte 37 bit 5** of the common status block (every
frame ID) and clears it otherwise; WS8's TFT draws the `EXT TX` header label from that bit
(`ext-tx-label`, issue #53). X also still sets frame 0x21 byte 0x52 bit 0, which the TFT no
longer reads. With the stock TFT used here, neither bit shows anything.

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply, with a USB cable to the PC.
- A 50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter.
  The wattmeter must cover HF, 6 m, 2 m and 70 cm, or use two meters. Use the right
  socket: the FT-991A has a single antenna socket for all bands.
- A CAT terminal on the PC, on the Enhanced COM port. Close every other program that can
  key the radio.
- A camera, for the menu screen.

**Test frequencies.** Pick them before you start and write them in the log. The table
lists candidates.
- Keep only those inside your own licence privileges.
- The run needs at least one **E point**: a frequency where stock S refuses to
  transmit and wide table A or B allows it. Step 5.2 tells you which points are E
  points on your radio.
- If none of your licensed frequencies is an E point, the "on" half of step 5.5 cannot
  be shown. Record that and stop after step 5.5's "off" half; the maintainer decides
  what happens next.

| point | frequency | why |
|---|---|---|
| P1 | 14.100 MHz | inside every stock table: a reference that must always transmit |
| P2 | 7.250 MHz | 40 m above 7.2 / 7.1 MHz: refused by some stock tables |
| P3 | 3.850 MHz | 80 m above 3.8 MHz: refused by some stock tables |
| P4 | 52.500 MHz | 6 m above 52 MHz: refused by some stock tables |
| P5 | 146.500 MHz | 2 m above 146 MHz: refused by some stock tables |
| P6 | 440.500 MHz | 70 cm above 440 MHz: refused by some stock tables |

Settings held fixed:

| setting | value |
|---|---|
| mode | CW, key-down with the MOX button (or the key) |
| TX power | minimum (5 W) on HF, 6 m, 2 m and 70 cm |
| VOX, break-in | off |
| split, repeater shift | off |
| CAT | 38400 bps, or your usual rate; same for the whole run |

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, "How to
   Update the MAIN Firmware"). The update ends with a reset (hold [F(M-LIST)] and press
   [POWER]), which returns all menu settings to their defaults.
2. **Prove the rollback with stock first:** flash **S** with `flash-main` as a
   stock-to-stock reflash, then pass `smoke-test`. This shows that the updater, cable and
   COM port work before any modified file goes in.
3. Pass `tx-sanity` on **S** into the dummy load. Its numbers are the reference for
   step 5.7.
4. Check the SHA-256 of **X** and of the updater against section 2.
5. Disconnect the antenna. Connect the dummy load through the wattmeter.

## 5. Steps

### 5.1 Stock menu reference (on S)

1. Open the menu and go to item 153. Turn one step clockwise.
   **Expect:** item 001.
   **Record:** the item shown.
2. CAT: send `EX153;` and then `EX154;`.
   **Expect:** `EX153` + its value + `;`, then `?;`.
   **Record:** both answers.

### 5.2 Stock transmit reference (on S)

For each test point you kept:

1. Tune to it. Key down for at most 2 s at 5 W.
   **Record:** the wattmeter reading. Also record whether the radio refused (no output,
   and an error indication or beep).

Every point that stock S refused is an **E point**. P1 must transmit.

### 5.3 Flash X and check the menu extension

1. Flash **X** with YFSW024, then do the reset step, then pass `smoke-test`.
   **Expect:** a normal start-up. The version screen still shows MAIN V02-07.
2. In the menu, go to item 153 and turn one step clockwise.
   **Expect:** `154 TX GNRL  EXT TX` with the value `OFF`.
   **Record:** a photo of the screen.
3. Turn one more step clockwise. **Expect:** item 001.
   From 001, turn one step anticlockwise. **Expect:** item 154.
4. Scroll through the whole menu once in each direction.
   **Expect:** every item 001–153 shows the same name and value as on S.
   **Record:** yes/no.
5. CAT, one at a time:

   | send | expect |
   |---|---|
   | `EX153;` | the same answer as in 5.1 |
   | `EX154;` | `EX1540;` |
   | `EX1541;` | `?;` |
   | `EX1540;` | `?;` (every set of item 154 is refused) |
   | `EX155;` | `?;` |
   | `YX;` | `YX0;` |

   **Record:** each answer.

### 5.4 Confirmation step

Do this in the menu, on item 154. Photograph the value after each turn.

1. Value `OFF`. Turn **one step anticlockwise**. **Expect:** `OFF`.
2. Turn **one step clockwise**. **Expect:** `SURE? TURN -`.
3. CAT `EX154;` and `YX;`. **Expect:** `EX1540;` and `YX0;`. Armed is still off.
4. Turn **one step clockwise** again. **Expect:** `OFF`. A second `+` cancels.
5. Turn clockwise, then anticlockwise (one step each). **Expect:** `SURE? TURN -`, then
   `ON`.
6. CAT `EX154;` and `YX;`. **Expect:** `EX1541;` and `YX1;`.
7. CAT `EX1540;`. **Expect:** `?;`, and the value stays `ON`: CAT cannot turn it off
   either. Then turn one step either way. **Expect:** `OFF`.
8. **The armed state does not persist.** Each time, start from `OFF` and turn one step
   clockwise so that it shows `SURE? TURN -`, then:
   1. leave edit mode with the menu key (the item stays selected), enter edit mode
      again. **Expect:** `OFF`. Turn one step anticlockwise. **Expect:** `OFF`;
   2. close the menu, open it again, go to item 154. **Expect:** `OFF`;
   3. switch the radio off and on with POWER, open item 154. **Expect:** `OFF`;
   4. arm it and stay in edit mode. From the PC, read item 001 with `EX001;` and send the
      same value back (`EX001` + that value + `;`). This saves the menu block while item
      154 is armed. Power-cycle and open item 154. **Expect:** `OFF`.
9. Turn it ON again (clockwise, then anticlockwise). Exit the menu, power-cycle, and open
   item 154. **Expect:** `ON` (it is kept). Leave it ON for 5.5.
   **Record:** each value and answer.

### 5.5 Transmit with item 154 ON and OFF

1. **Item 154 ON.** For each test point: key down for at most 2 s at 5 W.
   **Expect:**
   - P1 transmits;
   - every E point inside wide table A (1.8–30, 50–54 MHz) or B (137–164, 420–470 MHz)
     transmits;
   - every point that S allowed still transmits.

   **Record:** each wattmeter reading.
2. **Item 154 OFF** (one step in the menu). Repeat every point.
   **Expect:** exactly the result of 5.2, point by point.
   **Record:** each wattmeter reading.

### 5.6 Display with item 154 ON (stock TFT)

1. Turn item 154 ON. Watch the main screen and the scope for 1 minute. Switch menu 115
   (scope display mode) between SPECTRUM and WATER FALL once.
   **Expect:** the display looks exactly as with item 154 OFF. The stock TFT ignores the
   new bit; WS8's image will draw the label.
   **Record:** any difference.

### 5.7 Reset and clone

1. With item 154 ON, do a menu reset (the reset from the operating manual that returns
   menu items to their defaults). **Expect:** item 154 shows `OFF`; `YX;` answers `YX0;`.
2. **Settings clones carry the setting** (`SAFETY.md`, maintainer decision 2026-12-02).
   Copying settings from a radio with item 154 ON turns it ON on the receiving radio,
   with no confirmation step. Do not test this here: it would mean running a clone. After
   any clone onto a radio running X, open item 154 (and, once it exists, look at the
   indicator) before transmitting.
3. Leave item 154 OFF. Run `tx-sanity` on **X** with item 154 OFF.
   **Expect:** the same numbers as on S (section 4 step 3).

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank, or it restarts by itself;
- any menu item 001–153 shows a different name or value than on S, or the menu does not
  end at 154 and wrap to 001;
- item 154 becomes `ON` by any route except clockwise then anticlockwise in one edit
  session. That includes a single step, CAT, a power-cycle or a reset;
- `SURE? TURN -` is still shown after leaving edit mode, closing the menu or a
  power-cycle (5.4 step 8);
- any CAT answer differs from the tables in 5.3 and 5.4;
- with item 154 OFF, any test point behaves differently from S (5.5 step 2);
- with item 154 ON, the radio transmits on any frequency outside wide tables A and B,
  or a point that S allowed is refused;
- any display change with item 154 ON (5.6);
- any `tx-sanity` value outside its limits.

## 7. Rollback

1. Set item 154 to `OFF`.
2. Flash **S** (stock `AH067_V0207.SFL`, hash above) with YFSW024, then do the reset
   step.
3. Check that the version screen shows MAIN V02-07, that the menu wraps from 153 to 001,
   and that `EX154;` answers `?;`.
4. Key down on each E point (2 s, 5 W). **Expect:** refused, as in 5.2. Stock ignores
   the byte, and the reset step clears it in any case.

## 8. Results log

Copy into `docs/bench/logs/ext-tx-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S and X as flashed | |
| test points kept (and why the others were dropped) | |
| 5.1 stock menu wrap and CAT | |
| 5.3 menu extension (photo names, scroll check, CAT answers) | |
| 5.4 confirmation sequence (values and answers per step) | |
| 5.4 step 8 armed state cleared (edit exit, menu close, power-cycle, save then power-cycle) | |
| 5.6 display with item 154 ON | |
| 5.7 reset, tx-sanity on X | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |

| point | frequency | S (5.2) | X, item 154 ON (5.5.1) | X, item 154 OFF (5.5.2) | after rollback (7) |
|---|---|---|---|---|---|
| P1 | 14.100 MHz | | | | |
| P2 | 7.250 MHz | | | | |
| P3 | 3.850 MHz | | | | |
| P4 | 52.500 MHz | | | | |
| P5 | 146.500 MHz | | | | |
| P6 | 440.500 MHz | | | | |
