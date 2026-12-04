# Bench procedure: SWR scale, PO validity and settling on a stock radio (bench B0)

| field | value |
|---|---|
| ID | swr-scale |
| Version | 1 |
| Owner | WS9 D9.5 (plan item B0) |
| Targets | none |
| Radio activity | transmit into a dummy load |
| Needs first | `smoke-test` and `tx-sanity` on the stock radio (session A-M) |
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

Specific to this procedure:

- Besides the 50 Ω dummy load, steps 5.2 to 5.4 use **non-inductive resistive loads of
  100, 150 and 300 Ω**, each rated for at least 10 W continuous. They are mismatched on
  purpose. Use them only at 5 W, as the steps say, never at higher power.
- **TX power 5 W, AM**, for every carrier in this procedure. The tool refuses more than
  10 W; the procedure never uses more than 5 W.
- **Menu 036 TX TOT = 1 min** for the whole run. The tool refuses to start without a
  TOT of 1 to 3 minutes: if the PC stops while the radio is keyed, the TOT is the only
  thing on the radio that ends the carrier.
- **Unplug the microphone.** In AM a live microphone would modulate the carrier.
- Every carrier is 10 seconds or less (the tool keys for well under a second per point),
  with at least 30 seconds between scans.
- **How to unkey by hand**, if the tool ever leaves the radio transmitting: press and
  release the front-panel MOX key; if the radio still transmits, switch it off with the
  power key. Know where both are before step 5.1.

## 1. Purpose

Settle, on a **stock** radio, the facts the SWR features depend on, which static analysis
could not (WS3 SWR-scan note, PR #240; plan item B0):

- **RM6 against true SWR**: what the stock SWR meter's raw value means, on three or four
  bands, with known loads. This settles the detector law, and so the scale of the scan
  tool, SWR PROTECT's curve (ADR 0013, PR #230) and the HI-SWR threshold.
- **PO validity at 5 W**: the `RM5` value at 5 W AM on each band, which sets the scan's
  PO threshold (`--po-min`, provisionally 20).
- **Settling**: how long after `TX1;` the meters are stable.
- **The tool's interlocks** on a real radio: refusals, abort on another transmit source,
  Ctrl-C, restore, and what happens if the link drops while keyed.
- **`FT3` + `FB` while keyed** (plan F0.6): does the transmit frequency follow VFO-B
  during a carrier, and does the stock band-edge check still hold?

It closes plan item B0. Nothing is flashed: the radio stays stock throughout. Until this
run passes, every SWR the tool prints is labelled provisional.

## 2. Images under test

none. The radio stays stock (MAIN V02-07, DSP V01-12, TFT V02-00). Record the three
version numbers from the radio's version screen in the log.

## 3. Equipment and setup

- FT-991A, stock, on a stable 13.8 V supply; USB cable to the PC.
- PC with this repository and `uv`; the serial extra installed once: `uv sync --extra cat`.
- 50 Ω dummy load rated for at least 100 W continuous, with an in-line wattmeter
  (forward and reflected power, or SWR) between the radio and the load.
- Non-inductive resistive loads of 100, 150 and 300 Ω (nominal SWR 2:1, 3:1 and 6:1),
  rated for at least 10 W, with short leads and a coaxial connector.
- Ideally an antenna analyser or a reference SWR meter, to measure each load's real SWR
  at each test frequency (resistors and their leads are not ideal at 28 MHz).
- Optional: a second receiver or an SDR near the bench, to watch the transmit frequency
  in step 5.7.
- The HF/50 MHz antenna socket carries only the wattmeter and the load under test.

Settings held fixed:

| setting | value |
|---|---|
| mode, power | set by the tool (AM, 5 W) and restored after each scan |
| menu 036 TX TOT | 1 min |
| menu 031 CAT RATE | 38400 (or pass `--baud` with the menu value) |
| menu 032 CAT TOT | 10 ms or longer |
| Auto Information | off |
| internal tuner | off |
| VFO | VFO-A, VFO mode (not memory), split off, RIT and XIT off |
| VOX | off |
| microphone | unplugged |
| meter | SWR |

Test frequencies, inside every region's allocation:

| band | frequency (MHz) | scan range for step 5.5 (MHz) |
|---|---|---|
| 80 m | 3.600 | 3.550-3.750 |
| 40 m | 7.100 | 7.010-7.190 |
| 20 m | 14.100 | 14.010-14.340 |
| 10 m | 28.500 | 28.010-29.000 |

If one of these is outside your licence or busy, pick another frequency inside the same
band and record it.

## 4. Before you start

1. The radio is stock and `smoke-test` and `tx-sanity` have passed on it (session A-M).
   No image is flashed in this procedure, so there is no rollback drill to repeat.
2. Run the tool on the simulated radio, at the desk:
   `uv run python -m ft991a.cat swr-scan --simulate --band 20m --start 14.01 --stop 14.34 --power 5 --i-have-a-dummy-load-or-antenna`.
   **Expect:** 21 point lines, a text plot whose first and last points read
   `INVALID: over range`, and `restored MD02; PC050; FA014200000;`. Exit status 0.
3. Find the Enhanced COM port as in `cat-conformance` section 4, step 1. Close every
   other program that can use either COM port or key the radio.
4. Set menu 036 TX TOT to 1 min, unplug the microphone, and set the other settings in
   section 3.
5. If you have an analyser, measure each load's SWR at each test frequency now, and
   record it (section 8, table B). Otherwise the nominal values (1.0, 2.0, 3.0, 6.0) are
   used and the log says so.

## 5. Steps

In every command, `<port>` is the Enhanced COM port. Each run writes a CSV; keep them all
and list them in the log. Wait at least 30 seconds between runs.

### 5.1 Refusals (no transmission)

For each line below, set the radio as the first column says, run the command, and set
the radio back.

| radio state | command | expect |
|---|---|---|
| tuner ON | `uv run python -m ft991a.cat swr-scan --port <port> --band 20m --start 14.1 --stop 14.101 --points 2 --power 5 --i-have-a-dummy-load-or-antenna` | `error: the tuner is on …`, exit 2, no transmission |
| SPLIT on | the same command | `error: split is on …`, exit 2, no transmission |
| memory mode | the same command | `error: before the scan: the radio is not in VFO mode …`, exit 2 |
| TX TOT off (menu 036 = OFF) | the same command | `error: set menu 036 TX TOT to 1-3 min …`, exit 2 |
| as section 3 | the same command, `--band 40m` | `error: … is not inside 40m …`, exit 2 |
| as section 3 | the same command, `--power 20` | `error: power must be 5-10 W, not 20`, exit 2 |
| as section 3 | the same command without `--i-have-a-dummy-load-or-antenna` | `error: swr-scan transmits …`, exit 2 |

**Expect:** each refusal as listed; the TX indicator never lights; the wattmeter never
moves. **Record:** pass or fail per line.

### 5.2 RM6 against true SWR (the scale)

For each band in section 3 and each load (50, 100, 150, 300 Ω), with the load on the
wattmeter:

1. Run
   `uv run python -m ft991a.cat swr-scan --port <port> --band <band> --start <f> --stop <f + 0.001> --points 2 --power 5 --po-min 1 --csv b0-<band>-<ohms>.csv --i-have-a-dummy-load-or-antenna`,
   where `<f>` is the test frequency in MHz. `--po-min 1` makes every point with any PO
   count, so the raw values are always printed.
2. While it runs, read the wattmeter's forward and reflected power (or SWR) and the
   radio's own SWR meter.

**Expect:** two short carriers per run, exit status 0, `restored …` at the end, and the
radio back in its own mode and power. **Record** (table C): `po_raw`, `swr_raw`, `hi_swr`
and `swr_provisional` for both points, the wattmeter reading, and the load's measured or
nominal SWR.

### 5.3 PO validity at 5 W

From the 50 Ω runs of step 5.2, `po_raw` is the PO meter at 5 W on each band.

**Record** (table D): `po_raw` per band, and the wattmeter's forward power. Also note the
lowest `po_raw` of all the runs in 5.2, including the mismatched loads. This decides the
default `--po-min`: it must sit clearly below every value seen at 5 W.

### 5.4 Settling time

On 20 m, into the 50 Ω load and then into the 300 Ω load, run
`uv run python -m ft991a.cat swr-scan --port <port> --band 20m --start 14.1 --stop 14.11 --points 5 --power 5 --po-min 1 --min-settle 0 --csv b0-settle-<ohms>.csv --i-have-a-dummy-load-or-antenna`.

**Expect:** `reads` and `settle_s` in the CSV show how many polls (about 50 ms apart)
it took until two readings agreed. **Record** (table E): `reads` and `settle_s` per point.
Note whether the first readings after key-up were 0 (stale), as the static analysis
predicts.

### 5.5 A full scan, and restore

For each band in section 3, into the 50 Ω load, then on 20 m into the 150 Ω load:

1. Note the radio's mode, power and frequency.
2. Run a default 21-point scan over the band's range in section 3:
   `uv run python -m ft991a.cat swr-scan --port <port> --band <band> --start <low> --stop <high> --power 5 --csv b0-scan-<band>-<ohms>.csv --i-have-a-dummy-load-or-antenna`.
3. Time the run with a stopwatch from the first to the last carrier.

**Expect:** 21 points, each `valid`; a flat plot (all points about the same SWR) into
the 50 Ω and the 150 Ω load; the T/R relay clicks twice per point; no other relay
clicks inside the band (record any); exit status 0; the mode, power and frequency of
step 1 back afterwards. **Record** (table F): duration, the SWR range across the band,
relay clicks, and whether the restore matched.

### 5.6 Interlocks while keyed

On 20 m into the 50 Ω load, start the 21-point scan of step 5.5 and then, in separate
runs:

1. **Ctrl-C** in the terminal during the scan. **Expect:** `ABORTED: interrupted
   (interrupted by SIGINT)`, the carrier stops at once, the radio is in receive, and
   `restored …`; exit status 1.
2. **Press the front-panel MOX key** during a carrier. **Expect:** the tool stops with
   `ABORTED: point <n>: the radio left CAT transmit (TX answered 2)` (or `0`), and once
   MOX is released the radio is in receive and restored. If the tool instead prints
   `WARNING: could not confirm the radio is in receive`, release MOX; that is also a
   pass, because the tool refused to restore while the radio was transmitting.
3. **Change the mode on the front panel** between two points. **Expect:** `ABORTED:
   point <n>: frequency, mode or power changed …`, receive, restore.
4. **The link drops while keyed** (residual risk, optional): start a scan with
   `--points 51`, and pull the USB cable during a carrier. **Expect:** the radio keeps
   transmitting into the dummy load (the PC cannot unkey it) until the TX TOT ends the
   carrier after about 1 minute, or until you press MOX or switch the radio off. The
   tool exits with status 3 and `WARNING: could not confirm the radio is in receive`.
   This step measures the residual risk that ADR 0014 records. Skip it if you are not
   comfortable with a 1-minute carrier at 5 W into the dummy load; record "skipped".

**Record** (table G): what the tool printed, its exit status, how long the carrier
lasted after the event, and whether the radio was restored.

### 5.7 `FT3` + `FB` while keyed (plan F0.6)

This step does not use the scan tool. It needs a serial terminal program on the Enhanced
port (38400 8N2, no flow control), and ideally a second receiver or SDR to watch the
carrier. Close the terminal before any other step.

1. On the radio: 20 m, VFO-A 14.100 MHz, A→B so VFO-B is also 14.100 MHz, SPLIT on (TX on
   VFO-B), AM, 5 W, into the 50 Ω load.
2. In the terminal, send `TX1;`. The radio transmits on 14.100 MHz.
3. Send `FB014110000;`. Watch the carrier on the second receiver and the radio's display
   for 2 seconds.
4. Send `TX0;`. The carrier stops.
5. Optional, only if a second receiver is watching: repeat steps 2-4 with
   `FB014351000;` (just outside 20 m everywhere). The stock band-edge check should refuse
   the change or stop the carrier. If the carrier appears on 14.351 MHz, send `TX0;` at
   once; that is a stop condition, and an important result.
6. SPLIT off; VFO-B back as it was.

**Expect:** unknown; this is what the step finds out. **Record** (table H): whether the
carrier moved to 14.110 MHz, whether it dropped out or clicked while moving, whether the
display followed, and what happened in step 5 (refused, unkeyed, or transmitted out of
band).

## 6. Stop conditions

Stop transmitting at once (Ctrl-C, then MOX or the power key if needed), record what
happened, and do not go on to the next step if:

- any line of step 5.1 transmits, or is not refused as listed;
- the carrier continues after the tool has printed `ABORTED`, a summary or `restored`
  (except in step 5.6 items 2 and 4, where MOX or the dropped link holds it on purpose);
- the tool exits with status 3 in any step other than 5.6 items 2 and 4;
- the wattmeter shows more than 6 W forward, or the TX power was not 5 W when keyed;
- a load gets hot, smells or changes value;
- the radio does not return to the mode, power and frequency it had before a scan
  (other than after a stop);
- in step 5.7, the carrier appears outside the amateur band;
- the radio shows HI-SWR on the 50 Ω load;
- anything else the General block covers.

## 7. Rollback

not applicable (nothing is flashed). Afterwards: set TX power, mode and menu 036 TX TOT
back to your usual values, plug the microphone back in, and put the antenna back.

## 8. Results log

Write the log as `docs/bench/logs/swr-scale-<YYYY-MM-DD>.md`, starting with the common
header in `logs/TEMPLATE.md`. The CSV files stay local unless the maintainer decides to
commit them; the log lists their names and SHA-256. Add these tables:

**A. Radio and tool**

| item | value |
|---|---|
| MAIN / DSP / TFT versions | |
| last three digits of the serial number | |
| PC operating system, `uv run python -m ft991a.cat --help` works | |
| repository commit | |

**B. Loads** (measured SWR at each frequency, or "nominal")

| load | 3.600 | 7.100 | 14.100 | 28.500 |
|---|---|---|---|---|
| 50 Ω | | | | |
| 100 Ω | | | | |
| 150 Ω | | | | |
| 300 Ω | | | | |

**C. RM6 against true SWR** (one row per band and load)

| band | load | true SWR | po_raw | swr_raw | hi_swr | swr_provisional | wattmeter | radio meter |
|---|---|---|---|---|---|---|---|---|

**D. PO at 5 W**

| band | po_raw (50 Ω) | lowest po_raw (any load) | wattmeter forward W |
|---|---|---|---|

**E. Settling**

| load | point | reads | settle_s | first readings 0? |
|---|---|---|---|---|

**F. Full scans**

| band | load | duration s | SWR min-max | relay clicks inside the band | restored |
|---|---|---|---|---|---|

**G. Interlocks**

| event | tool output | exit status | carrier stopped after | restored |
|---|---|---|---|---|
| Ctrl-C | | | | |
| MOX | | | | |
| mode change | | | | |
| link drop (or skipped) | | | | |

**H. `FT3` + `FB` while keyed**

| check | result |
|---|---|
| carrier moved to 14.110 MHz | |
| dropout or click while moving | |
| display followed | |
| `FB014351000;` while keyed (or skipped) | |

`Result: PASS` if every step met its Expect and no stop condition occurred (steps 5.6
item 4 and 5.7 record findings and do not fail the run unless a stop condition occurs).
Otherwise `Result: FAIL`, with the step.
