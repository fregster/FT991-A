# Bench procedure: SWR PROTECT, menu item 163 (WS7 D7.7)

| field | value |
|---|---|
| ID | swr-protect |
| Version | 1 |
| Owner | WS7 D7.7 |
| Targets | MAIN |
| Radio activity | flash, transmit into a dummy load |
| Needs first | `flash-main` (rollback drill with S), `smoke-test`, `tx-sanity` on S, `swr-scale` (B0) |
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

- **Mismatched loads on purpose.** Besides the 50 Ω dummy load, section 5 uses
  **non-inductive resistive loads of 100, 150, 300 and 1000 Ω** (nominal SWR 2:1, 3:1, 6:1
  and 20:1). Each must be rated for the power its step uses: **at least 100 W for 10 s**
  for the 100 and 150 Ω loads, at least 25 W for the 300 and 1000 Ω loads. Never use an
  open or shorted feeder; the 1000 Ω load stands in for them.
- **Every key-down is at most 3 seconds**, in CW with the MOX key or CAT `TX1;`, with at
  least 30 seconds between key-downs into a mismatched load. The step gives the power;
  never use more.
- **Stock S has no protection.** On S (section 5.1) the radio puts the full set power into
  the mismatch, so 5.1 uses the lowest power that gives a reading.
- **Menu 036 TX TOT = 1 min** for the whole run, and know where the MOX key and the power
  key are: if the radio stays keyed, press MOX; if it still transmits, switch it off.
- Leave SWR PROTECT **ON** when you finish if you keep image P (section 7).

## 1. Purpose

Decide whether SWR PROTECT (`patches/swr-protect/`, ADR 0013) can go into `main-final`:

- **OFF is stock:** with menu 163 OFF, power into each load is what stock S gives.
- **ON caps by the measured reflection** on the ADR 0013 curve (scale from B0), lights the
  HI-SWR indicator while it caps, and returns to the set power at key-up.
- **A gross mismatch ends the transmission** within about 0.3 s, and the radio refuses
  to transmit until every PTT source is released. CAT `TX1;` is cleared, not re-keyed.
- **Readings are ignored while the internal tuner tunes**, and the tune still completes.
- **Default ON** from every reset (B-F0.1), **cap response** through both drive channels
  (B-F0.3), and `YS;` answers as registered.

It also proves `patches/main-loop-ext/` on a radio: the stage only runs through it.
Until B0 has settled the detector law, every threshold here is provisional; record what
you see and the maintainer compares it with the curve.

## 2. Images under test

MAIN only; DSP and TFT stay stock.

Build locally and check the SHA-256 before flashing. Never commit images. `<stock>` is the
official `AH067_V0207.SFL`.

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | stock MAIN V02-07 | official download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **P** | menu-ext + cat-ext + main-loop-ext + swr-protect | `uv run ft991a build <stock> patches/menu-ext/menu-ext.toml patches/cat-ext/cat-ext.toml patches/main-loop-ext/main-loop-ext.toml patches/swr-protect/swr-protect.toml -o build-P` | `44d88008d82577e344adb6e5537217c1c9d5f9e7aa9d7a007dfb9cd6a67cfefa` |

Updater: the official `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`, on your own Windows PC.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply, with a USB cable to the PC and a CAT terminal on the
  Enhanced COM port. Close every other program that can key the radio.
- The 50 Ω dummy load and the resistive loads of the safety section, each on a short lead
  with a coaxial connector, after an **in-line wattmeter** that reads forward and reflected
  power (or SWR) on 20 m.
- Optional, for reaction time (5.6): an RF detector or power sampler on the line to a
  scope channel, with channel 2 on the rear DATA-jack PTT line as the trigger.
- B0's load table (`swr-scale` log): each load's measured SWR at 14.100 MHz and the `RM6`
  reading it gave. If B0 has not measured a load, use the nominal SWR and say so.

Settings held fixed:

| setting | value |
|---|---|
| frequency | 14.100 MHz, VFO-A, split, RIT and XIT off |
| mode | CW, key-down with MOX or CAT `TX1;` |
| menu 036 TX TOT | 1 min |
| VOX, break-in | off |
| internal tuner | off, except in 5.5 |
| meter | SWR |
| CAT | 38400 bps (or your usual rate), Auto Information off |

The curve (ADR 0013, watts rounded down), for reading the results:

| load | nominal SWR | ρ | cap |
|---|---|---|---|
| 50 Ω | 1:1 | 0 | none |
| 100 Ω | 2:1 | 0.33 | none (cap 100 W starts at about 2.06:1) |
| 150 Ω | 3:1 | 0.50 | 48 W |
| 300 Ω | 6:1 | 0.71 | 5 W |
| 1000 Ω | 20:1 | 0.90 | 5 W, then trip (ρ ≥ 0.80 for 20 samples) |

## 4. Before you start

1. The B0 run (`swr-scale`) has passed and its log is committed. Copy its load table into
   section 8 table B.
2. **Prove the rollback with stock first:** flash **S** with `flash-main` as a
   stock-to-stock reflash, then pass `smoke-test`; pass `tx-sanity` on **S**.
3. Check the SHA-256 of **P** and of the updater against section 2.
4. Disconnect the antenna. Connect the wattmeter and the 50 Ω dummy load.

## 5. Steps

### 5.1 Stock reference (on S)

1. RF PWR 20 W. For the 100, 150 and 300 Ω loads in turn: key down for 2 s.
   **Expect:** forward power about 20 W into each (stock has no cap).
   **Record:** forward and reflected power, and whether HI-SWR lights.
2. CAT `EX163;` and `YS;`. **Expect:** `?;` both.

### 5.2 Flash P; default state (B-F0.1)

1. Flash **P** with YFSW024. Before the reset step, if the radio starts, open menu 163.
   **Expect:** `163 TX GNRL  SWR PROTECT`, value `ON`. **Record:** a photo.
2. Do the reset step of the update, then pass `smoke-test`. Open menu 163.
   **Expect:** `ON`.
3. Full reset (FAST + LOCK, operating manual p. 11). **Expect:** `ON`.
4. Set 163 to `OFF` (one step anticlockwise), power-cycle. **Expect:** `OFF`.
5. Menu reset (MENU + POWER). **Expect:** `ON`.
6. Menu 162 turned one step clockwise gives 163; 163 one step clockwise gives 001.
7. CAT, one at a time:

   | send | expect |
   |---|---|
   | `EX163;` | `EX1631;` |
   | `EX1630;` | `?;` (every set of 163 is refused) |
   | `YS;` | `YS1100000;` |
   | `YS0;` | `?;` |

   **Record:** each value and answer.

### 5.3 Cap response (B-F0.3) and OFF is stock

Each key-down 2 s, with 30 s between them.

1. 163 `ON`, 50 Ω load, RF PWR 100 W. **Expect:** about 100 W, HI-SWR off.
2. 100 Ω load, RF PWR 100 W. **Expect:** at least 90 W.
3. 150 Ω load, RF PWR 100 W. **Expect:** forward power falls within a fraction of a second
   to about the cap for B0's measured SWR (48 W at 3.0:1) and stays there; HI-SWR lit.
   **Record:** forward and reflected power, `YS;` while keyed (P2 is the cap).
4. Unkey, key again into the 150 Ω load at RF PWR 30 W. **Expect:** about 30 W (the cap is
   released at key-up and 30 W is below it); HI-SWR as on S.
5. 300 Ω load, RF PWR 20 W. **Expect:** about 5 W (the 5 W floor holds); HI-SWR lit.
6. 163 `OFF`. Repeat steps 3 (at 20 W, as on S) and 5. **Expect:** the numbers of 5.1.
   Set 163 back to `ON`.

### 5.4 Trip and release

1. 1000 Ω load, RF PWR 20 W, key with **MOX**. **Expect:** RF stops within about 0.3 s,
   while MOX is still on; no output until MOX is pressed off. `YS;` while MOX is still on
   answers `YS1` + cap + `1` + ρ + `;`, with ρ at least 80.
2. Press MOX off. `YS;` **Expect:** P3 `2` (tripped earlier, now released).
3. Change to the 50 Ω load, press MOX, 2 s. **Expect:** about 20 W: the trip is gone.
4. 1000 Ω load, CAT `TX1;`. **Expect:** RF stops within about 0.3 s, `TX;` answers `TX0;`
   and the radio is in receive; it does not key again by itself.
5. 163 `OFF`, 1000 Ω load, RF PWR 5 W, 1 s. **Expect:** about 5 W, no trip (stock).
   Set 163 back to `ON`. **Record:** times, answers and wattmeter readings.

Why 0.3 s, and the one known gap: the trip needs 20 valid samples in a row (10 ms each)
at ρ ≥ 0.80, after a 30 ms settle. The cap drops to 5 W after the first 5. If B0 found
that a 5 W carrier reads FWD below 10 counts, the samples at 5 W are invalid and only
hold the count, so the trip may never complete and the radio stays at 5 W. Then record
it (it is a result, not a stop condition while output stays at or below 5 W) and repeat
step 1 at RF PWR 50 W, which keeps more samples valid before the cap bites.

### 5.5 Tuner hold

1. 150 Ω load, internal tuner on, RF PWR 100 W. Start a tune (hold the TUNE key).
   **Expect:** the tune completes as on stock (the tuner forces 10 W while it tunes, and
   SWR PROTECT ignores those readings); no trip.
2. After the tune, key 2 s. **Expect:** about 100 W with a low SWR; HI-SWR off.
3. Tuner off.

### 5.6 Reaction time (optional, with the scope)

1. 300 Ω load, RF PWR 50 W, trigger on PTT. Key 1 s, 5 times.
   **Record:** time from RF on to the step down to 5 W (expected about 30 ms settle plus
   5 samples of 10 ms, plus the ALC), and the level before the step.

### 5.7 Into the 50 Ω load as usual

1. 163 `ON`. Run `tx-sanity` on **P**. **Expect:** the numbers of S.

## 6. Stop conditions

Stop, do not continue, and roll back (section 7) if any of these happens:

- the radio does not boot, restarts by itself, or a menu item 001–162 differs from S;
- menu 163 is not `ON` after any reset (5.2);
- with 163 `ON`, forward power ever exceeds the set power, or exceeds the curve's cap by
  more than 20 % for longer than 0.5 s;
- with 163 `ON`, a trip does not stop RF within 1 s (5.4) while output is above 5 W, or
  the radio transmits again before every PTT source is released;
- with 163 `OFF`, any reading differs from 5.1 by more than the meter's own spread;
- any CAT answer differs from 5.2 step 7, or `EX163` can be set;
- the tuner fails to tune the 150 Ω load where stock S tunes it;
- any `tx-sanity` value outside its limits.

## 7. Rollback

1. Flash **S** (stock `AH067_V0207.SFL`, hash above) with YFSW024, then do the reset
   step.
2. Check that the version screen shows MAIN V02-07, that menu 162 wraps to 001 (no 163),
   and that `YS;` answers `?;`.
3. Pass `smoke-test`.

If you keep image P for normal use, leave 163 `ON`.

## 8. Results log

Copy into `docs/bench/logs/swr-protect-<YYYY-MM-DD>.md`.

| field | value |
|---|---|
| date | |
| radio serial (last 3 digits only) | |
| firmware versions before / after (MAIN, DSP, TFT) | |
| SHA-256 of S and P as flashed | |
| B0 log used (file name) | |
| 5.2 menu 163 after update, reset step, full reset, power-cycle, menu reset | |
| 5.2 CAT answers | |
| 5.5 tuner hold | |
| 5.6 reaction times | |
| 5.7 tx-sanity on P | |
| stop conditions hit | |
| rollback done and checked | |
| notes | |

Table A, power (forward / reflected W, HI-SWR yes/no):

| load | S, 20 W (5.1) | P ON, 100 W (5.3) | P ON, 20 W (5.3.5) | P OFF (5.3.6) | `YS;` |
|---|---|---|---|---|---|
| 50 Ω | | | | | |
| 100 Ω | | | | | |
| 150 Ω | | | | | |
| 300 Ω | | | | | |
| 1000 Ω (5.4) | | | | | |

Table B, loads (from B0): load, measured SWR at 14.100 MHz, `RM6` reading.
