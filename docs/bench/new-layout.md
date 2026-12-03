# Bench procedure: New layout meter and VFO-A digits (WS8, split needles, Saira digits and the Classic fallback)

| field | value |
|---|---|
| ID | new-layout |
| Version | 1 |
| Owner | WS8 (scope layouts, New layout §7.8) |
| Targets | TFT |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-tft` (rollback drill with S), `smoke-test`, `tx-sanity` on stock; MAIN with menu 159 (`menu-display`) and, for 5.3 step 3, `po-in-tx` passed |
| Status | draft |

Format: `docs/bench/TEMPLATE.md` (WS9 D9.1). Written by an agent; **only the human
maintainer runs it**. This first version covers the meter hook only; PR 2 adds the scope,
digits, tiles and status line to it before it is reviewed. It is a source procedure: WS9
folds its checks into the single bench round's final TFT session (`round-c-tft`) with its
generator, so it is not scheduled on its own.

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

Only the TFT is flashed here. MAIN must already carry menu 159 (and `po-in-tx` for 5.3
step 3) from its own procedures; this run does not change MAIN.

## 1. Purpose

Decides whether the New-layout meter hook is safe to carry in PR 2: with menu 159 =
CLASSIC the meter is exactly stock, with 159 = NEW the arcs and split needles follow the
meter, and switching back to CLASSIC restores the stock bar and peak hold.

## 2. Images under test

TFT only. Build locally and check the SHA-256 before flashing. Never commit images.
`<stock>` is the official `TFT_AH067M_V02-00.bin`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock TFT V02-00 | official download | `7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4` |
| **N** | New-layout art, needle routine and meter hook | `uv run ft991a build <stock> patches/scope-layout/new-layout.toml -o build-N` | `79d03579b7a5eed2056be39393b465b5a30c4af08fd3ddab635c75a926b3bc3e` |

Updater: the official `TFW.exe` V02.00, SHA-256
`56c762cf26ff4521f66b7328d985c8e1494e04a9d48d1f2abd2f0d12ae432c7a`.

Run `uv run ft991a preflight <image> --stock <stock> --manifest build-N/manifest.json
patches/scope-layout/new-layout.toml` and attach the report to the log.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V bench supply, a PC with the FT-991 virtual COM port driver,
  and a USB cable.
- A 50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter.
- A phone camera that can record video.
- Settings held fixed:

  | setting | value |
  |---|---|
  | mode and frequency | USB on 14.100 MHz (receive); CW on 14.050 MHz (transmit steps) |
  | TX power | 10 W |
  | VOX | off |
  | menu 159 | as each step says |

## 4. Before you start

1. **Prove the rollback with stock first:** run `flash-tft` as a stock-to-stock reflash of
   **S** and pass `smoke-test`.
2. Check the SHA-256 of **N** and of `TFW.exe` against section 2. A mismatch is a stop
   condition.
3. Record the firmware versions: hold [A=B] + [A/B] and press [POWER].
4. On **S**, with 159 = CLASSIC, record a short video of the meter in receive (a steady
   signal) and in transmit (METER = PO, then SWR), for comparison.

## 5. Steps

### 5.1 Flash N and boot

1. Flash **N** with TFW, then run `smoke-test`.
2. **Expect:** with 159 = CLASSIC the whole screen is identical to the video from 4.4.
   **Record:** any difference.

### 5.2 CLASSIC is stock (N)

1. Receive a steady signal, then transmit 5 s into the dummy load with METER = PO, ALC,
   SWR and VDD in turn.
2. **Expect:** the bar, the peak hold and the scale labels behave exactly as on **S**.
   **Record:** any difference.

### 5.3 NEW draws the arcs and split needles (N)

1. Set menu 159 = NEW. **Expect:** the outer arc shows the S scale and its needle follows
   the signal; the PO arc shows no needle in receive. The scale-name labels are not drawn
   yet (they come with the text routine). **Record:** a video.
2. Transmit 5 s into the dummy load with METER = PO, then SWR. **Expect:** the outer arc
   changes to the selected meter's scale and its needle points where the stock bar would
   end on the same printed scale (compare with the video from 4.4). With METER = PO the PO
   needle shows as well; with SWR it is hidden (unless `po-in-tx` is on MAIN).
3. Only with `po-in-tx` on MAIN: transmit 5 s with METER = SWR. **Expect:** the PO needle
   shows and follows the output power. **Record:** the wattmeter reading and a photo.

### 5.4 Back to CLASSIC restores the stock meter [inferred]

In NEW the stock bar width and peak-hold state are not updated. That the stock routine
redraws them from fresh values once CLASSIC is selected again is inferred, not proven.

1. In NEW, receive a strong signal for 10 s, then remove it.
2. Set menu 159 = CLASSIC.
3. **Expect:** within one second the stock bar shows the present level (not the level from
   before NEW), the peak hold settles as on stock, and the meter background and labels are
   complete. **Record:** a video of the switch and the next 5 s.
4. Repeat 1-3 after a 5 s transmission with METER = SWR in NEW.

### 5.5 VFO-A digits (N)

1. With menu 159 = CLASSIC, tune VFO-A across 7.074.00, 14.074.00 and 430.000.00 MHz.
   **Expect:** the stock digits, exactly as on **S**.
2. Set menu 159 = NEW and repeat. **Expect:** white Saira digits right-aligned at the top
   right (x 172-318, y 4-28) on black, as `MMM.kkk.hh`, with leading MHz zeros blank
   (` 7.074.00`, `14.074.00`, `430.000.00`), and no trace of the stock digits. Tuning the
   10 Hz digit never shifts the others sideways. **Record:** a photo of each.
3. In NEW, type a frequency on the keypad and stop half-way. **Expect:** the typed digits
   show and the rest stay blank, with no garbage. **Record:** a photo.
4. In NEW, transmit 5 s into the dummy load. **Expect:** the digits do not change or
   flicker. **Record:** a video.
5. Set menu 159 = CLASSIC. **Expect:** the stock digits return within one second.

## 6. Stop conditions

Stop and go to section 7 (rollback) if any of these happens:

- the display stays blank, freezes, shows garbage, or the radio restarts by itself;
- 5.1 or 5.2: anything differs from stock with 159 = CLASSIC;
- 5.3: a needle points outside its arc, or the meter area flickers or tears;
- 5.4: the stock bar or peak hold stays wrong for more than a few seconds after the switch
  (record it: this disproves the inferred redraw);
- the wattmeter shows anything unexpected, or the radio keys without PTT;
- TFW reports an error or stalls (follow `tft-waterfall.md` section 6).

## 7. Rollback

1. Flash **S** with TFW, using the steps in `tft-waterfall.md` section 7. TFT update mode
   is entered by MAIN, which stays as it was.
2. Check the versions and repeat 5.2 step 1 on stock.
3. If TFT update mode no longer works at all, stop, record exactly what happens, and report
   it in a WS8 issue.

## 8. Results log

Copy into `docs/bench/logs/new-layout-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S and N as flashed; preflight report attached | |
| 4.1 stock-to-stock reflash: messages, time | |
| 5.1 N flash: messages, time; CLASSIC screen identical? | |
| 5.2 CLASSIC bar, peak hold, labels in RX and TX: same as stock? | |
| 5.3 NEW: S needle in RX; TX scale swap; needle vs stock bar end; PO needle (N2, #172) | |
| 5.4 back to CLASSIC: bar and peak hold correct within 1 s? (inferred redraw) | |
| 5.5 VFO-A digits: CLASSIC stock; NEW Saira digits, leading blanks, keypad, TX, back to stock | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |
