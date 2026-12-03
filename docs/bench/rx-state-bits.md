# Bench procedure: AGC, NB and DNR bits in the status frames (WS7, issue #99)

| field | value |
|---|---|
| ID | rx-state-bits |
| Version | 1 |
| Owner | WS7, for WS8's New-layout tiles |
| Targets | MAIN |
| Radio activity | flash, receive only |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `cat-build-id` (new MAIN records are programmed) |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**.

## Safety

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

## 1. Purpose

Decide whether `patches/rx-state-bits/` can be released. The set writes AGC, NB and DNR
state into bits of the common status block that the stock TFT never reads
(`patches/rx-state-bits/README.md`). With the stock TFT nothing visible may change. The run
must show:

- the patched MAIN boots and receives normally;
- the display looks and behaves exactly as with stock MAIN while AGC, NB and DNR are changed,
  including the SWAP soft keys that show those functions;
- rollback to stock MAIN works.

What this run cannot show: the values of the new bits. WS8's tile procedure checks them with
the TFT image that reads them.

## 2. Images under test

`<stock>` is the official `AH067_V0207.SFL`. Build locally and check the SHA-256 before
flashing. Never commit images.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **R** | rx-state-bits | `uv run ft991a build <stock> patches/rx-state-bits/rx-state-bits.toml -o build-R` | `ee64a4cd724cf59a8934c479fd15a030931fcd160618d5a52c14cbbb650de1b0` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`. The TFT and the DSP stay
stock for the whole run.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC for flashing only.
- An antenna or a signal generator for band noise or a carrier; a camera or phone that
  records video of the display.
- Settings: USB on 14.100 MHz (or any receive frequency), scope on. Assign NB, AGC and DNR to
  three of the SWAP soft keys for SSB (operating manual, function keys).

## 4. Before you start

1. Run `flash-main` with **S** (stock) first to prove the rollback path, then `smoke-test`.
2. Save memories and settings.
3. Check the SHA-256 of **R** and of the updater against section 2.

## 5. Steps

### 5.1 Reference video on stock

1. With **S** and the settings of section 3, start the video. Step AGC through every
   setting, NB off/on, DNR off/on, then change mode to CW, AM and FM and back to USB.
2. Record what the display showed at each step (the soft keys, the MULTI-knob label, the
   icon band, the clock).

### 5.2 Flash R

1. Flash **R** with `flash-main`, then do the reset from the guide. Run `smoke-test`.
   **Expect:** normal start-up; the main screen looks as on stock.

### 5.3 Same sequence on R

1. Repeat 5.1.1 exactly, with video.
   **Expect:** frame by frame the same as 5.1. In particular the clock (frame byte 39, the
   byte at the hook) shows the right time and keeps running, the soft keys show the same
   states, and no icon appears, blinks or disappears that did not on stock.
2. Use the radio for 10 minutes: menus, band and mode changes, memory channels, the C4FM
   screens if you have a C4FM signal.
   **Expect:** identical to stock.

## 6. Stop conditions

- The patched MAIN does not boot, or `smoke-test` fails: roll back (section 7).
- Any difference from 5.1 on the display: record it with the video timestamp, roll back.
- The clock shows a wrong value or stops: roll back (the hook stores that byte).

## 7. Rollback

Flash **S** with `flash-main` and run `smoke-test`. Restore saved memories and settings.

## 8. Results log

Write a log in `docs/bench/logs/` from `logs/TEMPLATE.md`, with:

- image SHA-256s actually flashed, and the updater hash;
- for 5.3.1, same as 5.1 yes/no for each AGC setting, NB, DNR and mode change, and the clock;
- anything that differed from stock, with the video timestamps.
