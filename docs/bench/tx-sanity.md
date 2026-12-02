# Bench procedure: transmit sanity check (power, ALC, spectral purity)

| field | value |
|---|---|
| ID | tx-sanity |
| Version | 1 |
| Owner | WS9 D9.1 |
| Targets | none |
| Radio activity | transmit into a dummy load |
| Needs first | the flash procedure for the image under test, and `smoke-test` on it |
| Status | draft |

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

Specific to this procedure:

- The spectrum analyser sees the transmitter only through a sampler or a power attenuator
  rated for the full output (100 W HF/50 MHz, 50 W 144/430 MHz), with enough attenuation
  that the analyser input stays below its damage level (typically 40 dB plus the
  analyser's own input attenuator). Work out the level at the analyser input before the
  first carrier.
- Choose the test frequencies from section 3 that are inside your licence and your
  region's band plan; skip any that are not, and record that.
- The DSP shapes transmit audio. A bad DSP image can produce a distorted or wide signal,
  which is why this check runs into a dummy load before any on-air use.

## 1. Purpose

Show that an image under test transmits exactly like stock: the same output power at each
setting, the same ALC behaviour, the same harmonic and spurious levels, and (for MAIN
images) the same transmit limits. Run it after `smoke-test` for every MAIN or DSP image
before it is used on air, and for every release candidate. Stock is measured first, on the
same day and the same equipment, as the baseline.

## 2. Images under test

| label | what | how to get it | expected SHA-256 |
|---|---|---|---|
| **S** | all three CPUs stock (MAIN V02.07, DSP V01.12, TFT V02.00) | official downloads | as in `flash-main`, `flash-dsp`, `flash-tft` section 2 |
| **X** | stock except the one CPU under test | the feature procedure's section 2 | the feature procedure's section 2 |

This procedure flashes nothing itself. Images are put on the radio with `flash-main`,
`flash-dsp` or `flash-tft`.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply that can deliver at least 25 A. A supply ammeter is
  useful.
- 50 Ω dummy load, at least 100 W continuous, good to 450 MHz (or separate loads for HF
  and VHF/UHF).
- In-line wattmeter for 1.8–450 MHz (or one per range), the same one for S and X.
- Spectrum analyser covering at least 3× the highest test frequency (1.5 GHz for 435 MHz),
  behind a sampler or power attenuator as in the Safety section.
- PC with USB audio to the radio for the ALC test, and an audio tone source (a 1 kHz tone
  at a fixed PC output level).
- Radio settings held fixed for S and X:

  | setting | value |
  |---|---|
  | TX max power menus 137–140 | 100, 100, 50, 50 W (stock defaults) |
  | MIC GAIN, PROC, VOX, MONITOR | 50, off, off, off |
  | Extended TX (when a MAIN image adds it) | **off** |
  | SSB TX BPF (menu 110) | 1 (100–2900 Hz) |
  | DATA mode audio source | USB (menu 070 DATA IN SELECT = rear and 072 DATA PORT SELECT = USB) |
  | Antenna tuner | off |

- Test frequencies (skip any outside your licence and record it):

  | band | frequency | maximum power |
  |---|---|---|
  | 40 m | 7.100 MHz | 100 W |
  | 20 m | 14.200 MHz | 100 W |
  | 10 m | 28.500 MHz | 100 W |
  | 6 m | 50.200 MHz | 100 W |
  | 2 m | 145.000 MHz | 50 W |
  | 70 cm | 435.000 MHz | 50 W |

## 4. Before you start

1. The image under test has been flashed with its flash procedure and has passed
   `smoke-test`. **Prove the rollback with stock first** has been done for that CPU in
   this session (it is part of the flash procedure's section 4).
2. **Hash checks:** the log of the flash procedure shows the hash of the image now on the
   radio; copy it into this log.
3. **Baseline:** if there is no S baseline from today on this equipment, flash S (the
   stock file of the CPU under test, with its flash procedure), run section 5, then flash
   X and run section 5 again. A baseline from another day or other equipment is not valid.
4. Connect radio → wattmeter → dummy load (with the sampler or attenuator to the analyser
   where the step needs it). Check the SWR is below 1.2 at low power on each band before
   any high-power carrier.

## 5. Steps

Do 5.1–5.4 for **S** first, then the same for **X**.

### 5.1 Output power

For each test frequency, in CW mode with a key-down carrier (straight key, or the keyer
off and the key held), or in FM mode with PTT and no audio:

1. Set power to 5 W. Key for 5 s. **Record** the wattmeter reading.
2. Set power to 50 % (50 W HF/6 m, 25 W 2 m/70 cm). Key for 5 s. **Record.**
3. Set power to maximum (100 W or 50 W). Key for 10 s. **Record**, and the supply
   current if you can.
4. Unkey; wait at least 30 s before the next band.

**Expect for X:** within ±10 % (±1 W at 5 W) of S at every point.

### 5.2 ALC

On 14.200 MHz, DATA-USB (or USB with menu 106 SSB MIC SELECT = rear and 109 SSB PORT SELECT
= USB), power 50 W, meter on ALC (front panel, or the meter select menu):

1. Send the 1 kHz tone from the PC at a fixed level that gives a mid-scale ALC reading on
   S. Write the PC level down and use it unchanged for X.
2. Key for 10 s. **Record** the ALC meter reading (segments, or `RM4;` answer if you read
   it over CAT), the output power, and whether the power holds steady.

**Expect for X:** the same ALC reading (±1 segment, or ±10 counts on `RM4;`) and the same
power (±10 %).

### 5.3 Spectral purity

At maximum power on each test frequency, carrier as in 5.1, analyser through the sampler
or attenuator:

1. Measure the carrier, the 2nd and 3rd harmonics, and the largest non-harmonic spur from
   0.5× to 3× the carrier frequency. Use the same RBW, reference level and attenuator for S
   and X. Key for no more than 15 s per sweep set.
2. **Record** each level in dBc.

**Expect for X:** no harmonic or spur more than 3 dB worse than S, and every one below
the limit that applies to you (for example, in the US, 47 CFR §97.307: at least 43 dB
below the carrier on HF and 60 dB on VHF; check your own regulations).

### 5.4 Transmit limits (MAIN images only)

This is the only step that tries to key outside a band, and only to check that the radio
**refuses**. Key for at most 1 s, at 5 W, into the dummy load.

1. On S, find one frequency just above the top edge of a band (for example 10 kHz above
   the 20 m band edge your radio's region allows) where S **refuses** to transmit. Try to
   key into the dummy load at 5 W. **Record** "refused".
2. On X, with extended TX **off**, try the same frequency at 5 W.

**Expect for X:** refused, exactly as S. If X transmits there, unkey at once; it is a stop
condition.

## 6. Stop conditions

Unkey at once, stop, record, and roll back the CPU under test (section 7) if any of these
happen:

- Any power reading for X outside ±10 % of S, or power that drifts or pulses during a
  carrier.
- High SWR, a high-SWR warning, or the radio reducing power on its own.
- ALC reading or power at the fixed tone level clearly different from S.
- Any harmonic or spur more than 3 dB worse than S, or above the limit that applies to
  you.
- X transmits on a frequency where S refuses (5.4), or the extended-TX item is on when it
  should be off.
- The radio transmits when it should not (on power-up, on a menu change, on opening a COM
  port) or does not stop transmitting when unkeyed. Pull the DC supply if unkeying does
  not stop it.
- The radio, dummy load or attenuator gets unusually hot, smells, or draws unusual
  current.

## 7. Rollback

This procedure flashes nothing. On a stop, roll back the CPU under test with its flash
procedure's section 7 (`flash-main` or `flash-dsp`; `flash-tft` for a TFT image), run
`smoke-test`, and repeat 5.1 on one band to confirm the radio is back to the S figures.

## 8. Results log

Copy `logs/TEMPLATE.md` to `logs/tx-sanity-<YYYY-MM-DD>.md`, fill in the common header,
and add:

```
Equipment: wattmeter …, dummy load …, analyser …, sampler/attenuator … dB
Analyser settings (RBW, ref level, input attenuation):

Output power (W):
| frequency | S 5 W | S 50 % | S max | X 5 W | X 50 % | X max | within ±10 %? |
|---|---|---|---|---|---|---|---|
| 7.100 | | | | | | | |
| 14.200 | | | | | | | |
| 28.500 | | | | | | | |
| 50.200 | | | | | | | |
| 145.000 | | | | | | | |
| 435.000 | | | | | | | |

ALC (14.200 MHz, 50 W, fixed tone level …):
| image | ALC reading | power (W) | steady? |
|---|---|---|---|
| S | | | |
| X | | | |

Spectral purity (dBc):
| frequency | S 2nd | S 3rd | S worst spur (freq) | X 2nd | X 3rd | X worst spur (freq) | worse than S by > 3 dB? |
|---|---|---|---|---|---|---|---|

Transmit limits (MAIN images): frequency tried … S: refused/transmitted, X: refused/transmitted
Frequencies skipped (outside licence):
```
