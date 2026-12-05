# SWR scan with stock CAT (tier A)

`swr-scan` measures SWR across a frequency range with the radio's own SWR meter. It needs
no firmware change: it uses only stock CAT commands, through the project's CAT client
(`python -m ft991a.cat`). It is a "find the dip" tool, not an antenna analyser.

> **It transmits.** At every point it keys a 5-10 W AM or FM carrier for well under a
> second. Use it only into a dummy load, or into an antenna on a band and at frequencies
> you are licensed for, after checking they are clear.

> **The SWR numbers are provisional.** The tool reads the stock meter's raw value
> (`RM6`, 0-255) and converts it with the stock meter mapping. What that mapping means in
> true SWR depends on the radio's detector, which has not been measured yet. Until bench
> procedure B0 ([`docs/bench/swr-scale.md`](../bench/swr-scale.md)) has passed, treat the
> SWR column as a shape (where the dip is), not as calibrated values.

## Install

```sh
uv sync --extra cat
```

Find the radio's Enhanced COM port as in
[`docs/bench/cat-conformance.md`](../bench/cat-conformance.md) section 4.

## Before you scan

The tool checks these by reading the radio, and refuses to start (exit status 2) if one
is not met. It never changes them for you.

| setting | required |
|---|---|
| transmitter | receiving; MOX off |
| VFO | VFO-A in VFO mode (not memory); split, RIT and XIT off; no repeater shift |
| internal tuner | off (a tuner would hide the antenna's SWR) |
| scan | off |
| Auto Information | off |
| menu 036 TX TOT | 1, 2 or 3 minutes |

Why the TOT: if the PC crashes, sleeps or loses the cable while the radio is keyed,
nothing on the PC can unkey it. The radio's TX time-out timer is then the only thing
that ends the carrier.

Also unplug the microphone, or make sure it is silent: in AM a live microphone modulates
the carrier.

## Run

```sh
uv run python -m ft991a.cat swr-scan --port COM5 --band 20m --start 14.0 --stop 14.35 \
    --power 5 --csv 20m.csv --i-have-a-dummy-load-or-antenna
```

| option | meaning |
|---|---|
| `--port PORT` | the Enhanced COM port. **Transmits.** |
| `--simulate` | instead of `--port`: run against the simulated radio and a model antenna, to try the tool |
| `--band` | the band you confirm you are scanning: 160m, 80m, 40m, 30m, 20m, 17m, 15m, 12m, 10m or 6m |
| `--start`, `--stop` | first and last frequency in MHz. Both must lie inside the band, at least 3 kHz from its edges; the span is at most 1 MHz |
| `--points` | 2-51, default 21, evenly spaced |
| `--power` | carrier power, 5-10 W (5 W is the radio's minimum) |
| `--mode` | `AM` (default) or `FM` carrier |
| `--po-min` | a point whose PO meter (`RM5`) is below this is invalid (default 20, provisional until B0) |
| `--min-settle` | seconds after key-up before a reading can count (default 0.15) |
| `--csv FILE` | also write the points to a CSV file |
| `--i-have-a-dummy-load-or-antenna` | required: you confirm a dummy load, or an antenna you may transmit into, is connected |
| `--baud`, `--rts` | as for the conformance suite: menu 031 CAT RATE, menu 033 CAT RTS |

The band table uses the edges that all three ITU regions share. Your own licence may be
narrower: checking it is your job.

## What it does

1. Reads the radio's state (the table above), and the frequency, mode and power to
   restore later.
2. Sets the carrier mode and power, and reads both back. If the radio does not accept
   the power you asked for, it stops before transmitting.
3. For each point, in receive: sets VFO-A, checks that the frequency, mode, power and
   VFO state are what it set, then keys (`TX1;`), polls the transmit state, PO, SWR and
   the HI-SWR flag until two readings agree, and unkeys (`TX0;`). The radio refuses a
   frequency change while transmitting, so the tool keys once per point; the T/R relay
   clicks twice per point.
4. Sends `TX0;` again, confirms the radio is receiving, and only then restores mode,
   power and frequency.

A scan stops at once (and still unkeys and restores) on: any unexpected or missing
answer, the radio leaving transmit or another source keying it (PTT, MOX), a change of
frequency, mode, power or VFO state, meters that do not settle within 2 s, a point that
does not return to receive within 1 s, the 60 s session cap, Ctrl-C, or a termination
signal. A second Ctrl-C while it is unkeying is ignored, so the unkey finishes.

## Reading the output

Each point is printed as it is measured, then a text plot:

```
Provisional SWR. SWR scale unverified until bench B0 (docs/bench/swr-scale.md): swr_provisional is provisional.
        MHz   SWR  1.0       2.0       3.0       4.0       5.0
                   |---------|---------|---------|---------|
  14.000000    --  INVALID: over range (>= about 5:1)
  14.017500  1.60  |######
  14.035000  1.08  |#
```

A point is **valid** only if the PO meter shows real output (at least `--po-min`) and
the SWR meter is inside its range. The radio's SWR meter reads 0, which it would show as
1.0:1, whenever there is too little forward power; so an invalid point is never given an
SWR:

| status | meaning |
|---|---|
| `valid` | PO at least the threshold, SWR reading inside the scale |
| `low-po` | PO below the threshold: the SWR reading means nothing |
| `over-range` | `RM6` at 255, or the HI-SWR flag set: at least about 5:1 |

The CSV has two `#` comment lines (the scale note and the settings), then one row per
point:

```
index,freq_hz,po_raw,swr_raw,hi_swr,status,swr_provisional,reads,settle_s
```

`swr_provisional` is empty for an invalid point. If the scan stopped early, the file
ends with a `# ABORTED: <reason>` line and holds the points measured so far.

## Exit status

| status | meaning |
|---|---|
| 0 | every point measured, radio in receive, mode, power and frequency restored |
| 1 | the scan stopped early, or the restore did not read back; see the message |
| 2 | refused before transmitting (a setting or a radio precondition), or an error |
| 3 | **the tool could not confirm the radio is in receive. Unkey it by hand now**: press and release MOX, and if it still transmits, switch it off |

## Limits

- One key-up per point costs two T/R relay operations; keep the number of points modest.
- The 60 s session cap usually allows the default 21 points; 51 points may hit the cap
  on a slow link, in which case the CSV holds the points measured so far.
- Readings are coarse (whole percent reflection, 8-bit forward power) and depend on the
  radio's alignment.
- On a real radio only the human operator runs this tool. The project's agents test it
  against the simulated radio only.

Design: ADR 0014 ([`docs/adr/0014-cat-client-keys-only-for-the-swr-scan.md`](../adr/0014-cat-client-keys-only-for-the-swr-scan.md)).
Source: `src/ft991a/cat/swr_scan.py`.
