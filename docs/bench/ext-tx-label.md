# Bench procedure: extended-TX label on the TFT (WS8, issue #53)

| field | value |
|---|---|
| ID | ext-tx-label |
| Version | 1 |
| Owner | WS8, issue #53 |
| Targets | TFT, MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-tft` (stock-to-stock rollback drill), `smoke-test`, `tft-waterfall` (the TFT update path is safe for our images), `flash-main`, `ext-tx` (the MAIN side of extended TX passed), `tx-sanity` on stock MAIN |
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

- **Dummy load only, for the whole run.** The antenna is disconnected before the first
  flash and stays disconnected until section 7 has passed.
- **TX power at minimum (5 W); every key-down is a CW carrier of at most 2 seconds**, on
  14.100 MHz only (inside every stock table, so this run never needs extended TX to
  transmit). Item 154 is turned ON only to show the label.
- **Leave item 154 OFF when you finish.**

## 1. Purpose

Decide whether `patches/ext-tx-label/` can be released, and with it whether extended TX can
(`SAFETY.md`: no release of extended TX without this TFT image). The run must show:

- with a stock MAIN, image **L** draws exactly as stock, clock included;
- with WS7's extended-TX MAIN, `EXT TX` appears at the top right, in place of the clock,
  whenever item 154 is ON, on **every** page where the radio can transmit (main screen,
  scope hidden by the band, mode or keypad page, MENU, F menu, memory list), and stays
  while transmitting;
- the label disappears and the clock comes back as soon as item 154 is OFF.

It runs in two stages, each changing one chip:

| stage | starts from | changes | steps |
|---|---|---|---|
| E1 | MAIN S, TFT S | TFT to **L** | 5.1 |
| E2 | MAIN S, TFT L | MAIN to **X** | 5.2–5.5 |

## 2. Images under test

`<stock>` is the official `TFT_AH067M_V02-00.bin`. Build locally and check the SHA-256
before flashing. Never commit images.

| label | CPU | what | how to get it | expected SHA-256 |
|---|---|---|---|---|
| **S** (TFT) | TFT | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **L** | TFT | the label set alone | `uv run ft991a build <stock> patches/ext-tx-label/ext-tx-label.toml -o build-L` | `1ce7b965bd796b6b51027ce510a9bebbb8804ea6ca8ae7c210c2c15cb2ed4310` |
| **S** (MAIN) | MAIN | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **X** | MAIN | WS7's extended-TX image **that sets frame byte 37 bit 5** for item 154 | `docs/bench/ext-tx.md` section 2, image X, at the version that includes the bit (WS7, issue #53) | as in `ext-tx.md` section 2 |

**Check before E2 that X includes the bit.** `ext-tx.md` section 2 must name frame byte 37
bit 5 (or `patches/ext-tx/README.md` must). An X without it never shows the label: do not
run E2 with it, and record that.

Updaters: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`, and `YFSW024.exe`,
SHA-256 `039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own
Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply, with a USB cable to the PC.
- A 50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter for
  HF.
- A camera. One photo per screen is enough.
- If you use memory tags: one memory channel with a 12-character tag (for 5.2 step 4).

Settings held fixed:

| setting | value |
|---|---|
| frequency, mode | 14.100 MHz, CW |
| TX power | minimum (5 W) |
| VOX, break-in | off |
| menu 006 DISPLAY COLOR | BLUE (stock default), except in 5.2 step 3 |
| clock | set, so that it is visible on stock |

## 4. Before you start

1. **Prove the rollback with stock first:** `flash-tft` with stock **S** as a
   stock-to-stock reflash, then `smoke-test`. For E2 the MAIN drill is `flash-main` with
   stock **S**, then `smoke-test`. Each holds for the rest of the session.
2. Check the SHA-256 of **L**, **X** and both updaters against section 2.
3. `flash-tft` allows a modified TFT image only with the maintainer's written go-ahead and
   the pre-flight results; run `flash-tft` section 4 step 3 on **L** and record that the
   build succeeded and the hash matched.
4. On stock, photograph the header (top of the screen) on the main screen and in the MENU.
   These are the reference.
5. Disconnect the antenna. Connect the dummy load through the wattmeter.

## 5. Steps

### 5.1 Stage E1: L with stock MAIN

1. Flash **L** with TFW, then `smoke-test`.
   **Expect:** a normal start-up; TFT version V02-00.
2. Compare the main screen, the MENU, the F menu and the memory list with the section 4
   photos.
   **Expect:** identical, clock included. A stock MAIN never sets the bit.
   **Record:** any difference.
3. Key down for 2 s at 5 W on 14.100 MHz. **Expect:** the stock TX display; no label.

### 5.2 Stage E2: flash X, label in receive

1. Flash **X** with YFSW024, do the reset step, then `smoke-test` (TFT stays **L**).
2. Item 154 OFF. **Expect:** the header is stock, clock visible. Then turn item 154 ON (the
   two-step confirmation of `ext-tx` 5.4) and leave the menu.
   **Expect:** magenta `EXT TX` at the top right, where the clock was; nothing else in
   the header changes; the text is readable at arm's length.
   **Record:** a photo.
3. Step menu 006 through all seven colours. **Expect:** the label is readable on every
   one. Set BLUE again.
4. Select the memory channel with a 12-character tag (if you have one).
   **Expect:** the tag and the label do not overlap.
5. Change menu 008 (dimmer) to its lowest and highest values. **Expect:** readable in both.
   Restore it.

### 5.3 Every page

With item 154 ON, open each page and photograph the header:

| page | how |
|---|---|
| main screen, WATER FALL and SPECTRUM (menu 115) | normal |
| main screen with the band list, the mode list and the keypad over the scope | tap BAND, MODE, the frequency keypad |
| MENU | MENU key, and while editing item 154 itself |
| F menu | F key |
| memory list | M-LIST |

**Expect:** `EXT TX` on every one. **Record:** the photos and any page without it.

### 5.4 Transmitting

On each page of 5.3, key down for 2 s at 5 W on 14.100 MHz.
**Expect:** the label stays visible for the whole key-down and after it; the stock TX meter
swap happens as on stock.
**Record:** the pages checked, and any page where the radio refused to transmit (that page
then needs no label).

### 5.5 Turning it off

1. In the MENU, turn item 154 OFF. **Expect:** the label disappears on the MENU page
   itself, without leaving it; the clock is back.
2. Leave the menu. **Expect:** no label on the main screen.
3. Turn item 154 ON again, power-cycle. **Expect:** the label is there from the first main
   screen. Then turn it OFF.
4. Menu reset with item 154 ON. **Expect:** OFF, no label.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank or freezes, or it restarts by itself;
- with a stock MAIN (5.1), anything on screen differs from stock;
- any TFW or YFSW024 error, or a write that stalls for more than 2 minutes;
- with item 154 ON, any page where the radio transmits shows no label (5.3, 5.4);
- with item 154 OFF, the label is shown anywhere, or the clock does not come back;
- the label overlaps or garbles anything except the clock.

## 7. Rollback

1. Set item 154 to `OFF`.
2. **MAIN first** (MAIN program mode needs no working display): flash stock MAIN **S** with
   YFSW024 and do the reset step (`ext-tx` section 7).
3. Then flash stock TFT **S** with TFW (`flash-tft` section 7). TFT update mode is entered
   by MAIN, so it works even if the patched display is frozen; follow the steps blind if
   necessary.
4. Check the versions (hold [A=B] + [A/B] and press [POWER]) and that the header matches the
   section 4 photos.

## 8. Results log

Copy into `docs/bench/logs/ext-tx-label-<YYYY-MM-DD>.md`, after the common header of
`logs/TEMPLATE.md`.

| field | value |
|---|---|
| SHA-256 of L and X as flashed | |
| X includes frame byte 37 bit 5 (where it says so) | |
| 5.1 L with stock MAIN identical to stock | |
| 5.2 label in receive (photo), colours, tag, dimmer | |
| 5.3 pages with the label (photos) | |
| 5.4 pages checked while transmitting; pages that refused TX | |
| 5.5 off, power-cycle, reset | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
