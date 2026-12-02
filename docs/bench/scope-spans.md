# Bench procedure: scope spans 5/10/20 kHz (WS8 D8.3 item 1)

| field | value |
|---|---|
| ID | scope-spans |
| Version | 1 |
| Owner | WS8 D8.3 |
| Targets | MAIN |
| Radio activity | flash, receive only |
| Needs first | `flash-main` (rollback drill with S), `smoke-test` |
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

Decide whether the `scope-spans` MAIN patch set can be released. It closes the D8.3 item 1
gate:

- the radio boots and runs normally with the patched MAIN;
- menu 116 and CAT `EX116` reach 5, 10 and 20 kHz and still reach 50–1000 kHz, and the
  dial stops cleanly at both ends (no wrap, no change to menu 115);
- at each new span the scope trace is useful: a single carrier shows as a peak at the right
  place, and the detector bandwidth does not smear it across the whole span (the
  open question in `analysis/tft/display_options.md` §10 item 8);
- rollback to stock MAIN with the official updater works.


**Known limitation, not a failure:** at 5, 10 and 20 kHz both span labels under the scope
are blank. The TFT has no label bitmaps for those spans (`display_options.md` §4.4).

## 2. Images under test

MAIN only; DSP and TFT stay stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0207.SFL`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **N** | narrow spans | `uv run ft991a build <stock> patches/scope-spans/scope-spans.toml -o build-N` | `29d9cfb3163acbdb03a100e3486e7c482d5ee26c2bdb8bafea50ab12ac0bb7fc` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC (FT-991 virtual COM port driver).
- Signal generator with an unmodulated carrier, through a step attenuator and the TX
  protection above, into the antenna socket. A 50 Ω termination when no carrier is needed.
- A CAT terminal on the PC (any serial terminal on the Enhanced COM port).
- A camera or screenshot method to photograph the scope for the log.
- Settings held fixed: USB mode; VFO-A 14.100 000 MHz; IPO on, ATT off, RF gain max; NB, DNR,
  notch off; menu 115 SCP DISPLAY MODE = SPECTRUM (repeat step 5.3 once in WATER FALL);
  menu 117 and 118 colours at default; scope in continuous sweep (touch and hold [SWEEP]).

## 4. Before you start

1. Read the official update guide (`FT-991A_Firmware_Ver_Up_Manual_ENG_2405-C.pdf`, "How to
   Update the MAIN Firmware"). MAIN program mode: DC off, hold [TXW] + [SPLIT], switch the
   external supply on (do not touch POWER); the display stays blank.
2. **The update procedure ends with a reset** (hold [F(M-LIST)] and press [POWER]), which
   returns menu settings to defaults. Write down any menu settings you want to keep.
3. **Prove the rollback with stock first:** flash **S** (stock MAIN) with `flash-main` as a
   stock-to-stock reflash, and pass `smoke-test`. This shows the
   updater, cable and COM port work before any modified file goes in.
4. Record the firmware versions (hold [A=B] + [A/B] and press [POWER]) and the SHA-256 values.

## 5. Steps

### 5.1 Flash and boot

1. Flash **N** with YFSW024, then do the reset step from the guide.
   **Expect:** normal start-up; the version screen still shows MAIN V02-07 (the version
   string is not changed).
   **Record:** boots yes/no; versions shown.

### 5.2 Menu 116 and CAT EX116

1. Open menu 116. Turn the dial down from 100 kHz one step at a time.
   **Expect:** 50kHz, 20kHz, 10kHz, 5kHz, then it stays at 5kHz however far you turn.
2. Turn up to the top. **Expect:** it stops at 1000kHz.
3. At 5 kHz, check menu 115 still shows the value you set (the clamp must not disturb it).
4. CAT, one at a time: `EX11600;` `EX116;` → answer `EX11600;`. Repeat for `01`, `02`,
   `03`, `07`. Then `EX11608;` → answer `?;`.
5. Power-cycle at 10 kHz. **Expect:** 10 kHz is kept.
   **Record:** each answer; pass/fail per line.

### 5.3 Trace at each span (detector-bandwidth check)

For each span **1000, 100, 20, 10, 5 kHz** (1000 and 100 are the stock reference):

1. Generator: carrier at 14.100 000 MHz (the scope centre), level about S9 (−73 dBm). Wait for
   three full sweeps.
2. Photograph the scope.
3. **Record:**
   - peak visible yes/no; peak position (centre ± how many pixels or a fraction of the width);
   - **peak width**: the width of the peak at about half its height, as a fraction of the
     scope width (e.g. "1/10");
   - noise floor: smooth, grainy, or stepped;
   - sweep time: count sweeps over 30 s.
4. Move the generator to centre + span/4 (for example 14.101 250 MHz at 5 kHz). **Expect:**
   the peak moves a quarter of the width to the right. **Record** its position.
5. Generator off (50 Ω). Photograph the empty floor.

How to read the result: at a wide span the peak is a few pixels wide; at 5 kHz the peak's
width shows the detector (resolution) bandwidth. If the peak at 5 kHz fills more than about
half the scope width, the narrow span shows no extra detail and the item fails its gate
(record the widths; the decision is the maintainer's).

6. Repeat step 1–3 at 10 kHz with menu 115 = WATER FALL. **Expect:** the waterfall shows a
   line at the centre; labels blank.

### 5.4 Normal use

1. Back to 100 kHz. Tune around a band on an antenna (receive only) for 10 minutes using the
   scope. **Expect:** behaviour identical to stock.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, the display stays blank, or it restarts by itself;
- the dial in menu 116 goes past 5 kHz or 1000 kHz, shows anything other than the eight span
  values, or changes menu 115;
- any CAT `EX116` answer other than the expected ones;
- the scope freezes or the display stops responding at any span.

## 7. Rollback

1. Flash **S** (stock `AH067_V0207.SFL`, hash above) with YFSW024 using the procedure in
   section 4 step 1, then the reset step.
2. Check: the version screen shows MAIN V02-07; menu 116 stops at 50 kHz going down;
   `EX11600;` answers `?;`.
3. If the radio is set to 5/10/20 kHz when you roll back, the reset step returns menu 116 to
   100 kHz. Stock firmware would otherwise still display and use a stored index 0–2 (the
   tables cover it); only the dial limit returns.

## 8. Results log

Copy into `docs/bench/logs/scope-spans-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S and N as flashed | |
| 5.1 boot | |
| 5.2 menu steps (down, up, menu 115 unchanged, power-cycle) | |
| 5.2 CAT answers (00, 01, 02, 03, 07, 08) | |

| span | peak visible | peak position | peak width (fraction) | moved to +span/4? | floor | sweeps / 30 s |
|---|---|---|---|---|---|---|
| 1000 kHz | | | | | | |
| 100 kHz | | | | | | |
| 20 kHz | | | | | | |
| 10 kHz | | | | | | |
| 5 kHz | | | | | | |
| 10 kHz waterfall | | | — | — | | |

| field | value |
|---|---|
| 5.4 normal use | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
