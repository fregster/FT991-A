# Bench procedure: TX flag in the status frames (WS8 scope layouts, S3 prerequisite)

| field | value |
|---|---|
| ID | tx-status-bit |
| Version | 1 |
| Owner | WS8 D8.3 |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `tx-sanity` on stock |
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

- Set TX power to 5 W (menu) before the first carrier and keep it there.
- Every carrier is 10 seconds or less, with at least 30 seconds between carriers.

## 1. Purpose

Decide whether `patches/tx-status-bit/` can be released as the base for scope-layout stage
S3. The set copies the transmit flag into bit 1 of frame byte 2 of every status frame MAIN
sends to the TFT (`analysis/tft/tx_status_bit.md`). The stock TFT does not read that bit,
so nothing visible should change. The run must show:

- the patched MAIN boots, receives and transmits normally, with the stock TFT;
- the display looks and behaves the same as with stock MAIN, in receive and in transmit;
- **frame 0x20 keeps flowing during transmit**: the main-screen status that comes from it
  still updates while the radio is transmitting (step 5.4). That is [inferred] in the note
  and this step verifies it;
- rollback to stock MAIN works.

What this run cannot show: the value of the bit itself. Nothing on a stock TFT displays it.
The scope-layout S3 TFT image will read it, and its bench procedure checks the value.

## 2. Images under test

`<stock>` is the official `AH067_V0207.SFL`. Build locally and check the SHA-256 before
flashing. Never commit images.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **X** | tx-status-bit | `uv run ft991a build <stock> patches/tx-status-bit/tx-status-bit.toml -o build-X` | `adabc7141bb1cdef30598dcc017b97c6d13cc1c45d12f64e3dd3907914666674` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.
The TFT and the DSP stay stock for the whole run.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC for flashing only.
- 50 Ω dummy load rated for at least 100 W continuous, with an in-line wattmeter, on the
  HF/50 MHz antenna socket. Nothing else on that socket.
- A camera or phone that records video of the display.
- Settings held fixed: CW mode on 14.050 MHz (or another frequency inside your licence),
  TX power 5 W, VOX off, break-in off, meter on PO.

## 4. Before you start

- Run `flash-main` with **S** first to prove the rollback path, then `smoke-test`, and
  `tx-sanity` on stock if it has not been run on this radio.
- Save memories and settings: a MAIN reset after the update clears them.
- Check the SHA-256 of **X** and of the updater against section 2.
- Close every PC program that can key the radio. Flashing uses the updater only.

## 5. Steps

### 5.1 Reference video on stock

1. With **S** flashed and the settings of section 3, start the video on the display.
2. Key a 10-second CW carrier (key down) into the dummy load. While it runs, step the
   meter selection through PO, ALC and SWR with the radio's own meter control (operating
   manual, meter section), then back to PO. Unkey.
3. Record the wattmeter reading and what the display did: TX indication, meter, scope.

### 5.2 Flash X

1. Flash **X** with `flash-main`. Run `smoke-test`.
2. Expected: the radio boots, the main screen looks as on stock, receive works.

### 5.3 Receive

1. Watch the main screen for one minute: tune, change mode, toggle ATT, IPO, NB and the
   AGC setting, and switch between the scope modes.
2. Expected: every change shows on the display as on stock. Nothing new appears.

### 5.4 Transmit: frame 0x20 keeps flowing

1. Start the video. Repeat step 5.1.2 exactly: one 10-second carrier into the dummy load,
   stepping the meter selection PO → ALC → SWR → PO while key down.
2. Expected:
   - the wattmeter shows about 5 W, as in 5.1;
   - the display shows transmit and returns to receive at once on unkey, as in 5.1;
   - **each meter selection change shows on the display while the carrier is still on**.
     The meter selector travels in frame byte 3 of the same status frame (frame 0x20), so
     a change seen during the carrier means the frame is still being sent and accepted in
     TX.
3. Repeat once in SSB (USB, no microphone audio, PTT for 10 seconds) to check a second
   TX path. Expected: as above, with little or no power.
4. Compare the videos of 5.1 and 5.4 frame by frame around key-down and key-up.

## 6. Stop conditions

- The patched MAIN does not boot, or `smoke-test` fails: roll back (section 7).
- Any difference from stock in power, meter or display behaviour: stop transmitting, roll
  back, and record it.
- The radio does not return to receive on unkey: switch the radio off, roll back.
- The meter selection does not change on the display during the carrier in 5.4 but does
  in 5.1: record it (frame 0x20 stops in TX), roll back. S3 then needs another TX source.

## 7. Rollback

Flash **S** with `flash-main` and run `smoke-test`. Restore saved memories and settings.

## 8. Results log

Write a log in `docs/bench/logs/` from `logs/TEMPLATE.md`, with:

- image SHA-256s actually flashed, and the updater hash;
- wattmeter readings in 5.1 and 5.4;
- for 5.4.2, yes or no for each meter selection change during the carrier;
- anything that differed from stock, with the video timestamps.
