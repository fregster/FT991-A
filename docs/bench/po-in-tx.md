# Bench procedure: PO in transmit in the status frames (WS8 New layout, split needles)

| field | value |
|---|---|
| ID | po-in-tx |
| Version | 1 |
| Owner | WS8 (scope layouts, §7.8 N3) |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `tx-sanity` on stock, `tx-status-bit` passed (frame 0x20 keeps flowing in TX) |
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

- Set TX power to 5 W (menu) before the first carrier and keep it there, except in step 5.5,
  which uses 5 W and 20 W only.
- Every carrier is 10 seconds or less, with at least 30 seconds between carriers.

## 1. Purpose

Decide whether `patches/po-in-tx/` can be released as the MAIN side of the New layout's split
TX needles. In transmit only, the set writes PO into two BCD nibbles of the status frames that
the stock TFT does not draw (`analysis/tft/po_in_tx.md`). Nothing visible should change with
the stock TFT. The run must show:

- the patched MAIN boots, receives and transmits normally, with the stock TFT;
- the display looks and behaves the same as with stock MAIN in receive and in transmit. In
  particular, **the VFO-A frequency digits do not change or flicker during transmit**, and
  the screen does not flicker while the output power changes (step 5.4). This is
  [unverified] in the note: in TX the status frame is now resent each time PO moves;
- rollback to stock MAIN works.

What this run cannot show: the PO value itself. The stock TFT does not display those nibbles.
The New-layout TFT image will read them, and its bench procedure checks the value and the
scale (both needles agree with METER = PO).

## 2. Images under test

`<stock>` is the official `AH067_V0207.SFL`. Build locally and check the SHA-256 before
flashing. Never commit images.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **P** | po-in-tx | `uv run ft991a build <stock> patches/po-in-tx/po-in-tx.toml -o build-P` | `77656f7550f1a27e6b9c95bbaad7fd41c6d6fbde0a53aecede733b5d3d0da628` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.
The TFT and the DSP stay stock for the whole run.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC for flashing only.
- 50 Ω dummy load rated for at least 100 W continuous, with an in-line wattmeter, on the
  HF/50 MHz antenna socket. Nothing else on that socket.
- A camera or phone that records video of the display.
- Settings held fixed: CW mode on 14.050 MHz (or another frequency inside your licence),
  TX power 5 W, VOX off, break-in off, meter on SWR (so the stock meter does not show PO).

## 4. Before you start

- Run `flash-main` with **S** first to prove the rollback path, then `smoke-test`, and
  `tx-sanity` on stock if it has not been run on this radio.
- `tx-status-bit` must have passed: it shows that frame 0x20 keeps flowing in TX.
- Save memories and settings: a MAIN reset after the update clears them.
- Check the SHA-256 of **P** and of the updater against section 2.
- Close every PC program that can key the radio. Flashing uses the updater only.

## 5. Steps

### 5.1 Reference video on stock

1. With **S** flashed and the settings of section 3, start the video on the display.
2. Key a 10-second CW carrier (key down) into the dummy load. While it runs, step the meter
   selection SWR → PO → ALC → SWR with the radio's own meter control. Unkey.
3. Record the wattmeter reading and what the display did: TX indication, frequency digits,
   meter, scope.

### 5.2 Flash P

1. Flash **P** with `flash-main`. Run `smoke-test`.
2. Expected: the radio boots, the main screen looks as on stock, receive works.

### 5.3 Receive

1. Watch the main screen for one minute: tune (including the 10 Hz step), enter a frequency
   on the keypad, change mode, toggle ATT, IPO and the clarifier, and switch between the
   scope modes.
2. Expected: every change shows on the display as on stock. Nothing new appears. The
   frequency digits read as on stock.

### 5.4 Transmit: nothing visible changes

1. Start the video. Repeat step 5.1.2 exactly.
2. Expected:
   - the wattmeter shows about 5 W, as in 5.1;
   - the VFO-A frequency digits stay exactly as in 5.1: no changed digit, no flicker;
   - the meter selection changes show during the carrier, as in 5.1;
   - no part of the screen flickers or redraws more than in 5.1.
3. Repeat once in SSB (USB, PTT for 10 seconds) while speaking into the microphone, so that
   the output power keeps changing. Expected: as above; compare the screen with a stock SSB
   transmission recorded the same way (flash **S** for that only if needed, at the end).
4. Compare the videos of 5.1 and 5.4 frame by frame around key-down, during the carrier and
   around key-up.

### 5.5 Transmit at a second power

1. Set TX power to 20 W. Key one 10-second CW carrier into the dummy load. Unkey. Set TX
   power back to 5 W.
2. Expected: as in 5.4. The wattmeter shows about 20 W.

## 6. Stop conditions

- The patched MAIN does not boot, or `smoke-test` fails: roll back (section 7).
- Any difference from stock in power, meter or display behaviour: stop transmitting, roll
  back, and record it.
- The frequency digits change or flicker in TX, or the screen flickers in TX and not on
  stock: record it with the video timestamps and roll back. The set then needs a rate limit
  (`analysis/tft/po_in_tx.md` §5) before release.
- The radio does not return to receive on unkey: switch the radio off, roll back.

## 7. Rollback

Flash **S** with `flash-main` and run `smoke-test`. Restore saved memories and settings.

## 8. Results log

Write a log in `docs/bench/logs/` from `logs/TEMPLATE.md`, with:

- image SHA-256s actually flashed, and the updater hash;
- wattmeter readings in 5.1, 5.4 and 5.5;
- for 5.4.2, yes or no for: digits unchanged, no flicker, meter selection changes shown;
- anything that differed from stock, with the video timestamps.
