# Bench procedure: CAT conformance and stock regression

| field | value |
|---|---|
| ID | cat-conformance |
| Version | 1 |
| Owner | WS9 D9.2 |
| Targets | none |
| Radio activity | receive only |
| Needs first | none on stock; on an image, the flash procedure that installed it and `smoke-test` |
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

Specific to this procedure:

- The suite sends **reads only** unless you add `--allow-set` (section 5.4, optional).
  The client refuses every service, calibration, identity, region and transmit command
  before it reaches the port, whatever is typed (`python -m ft991a.cat deny-list`).
- Use the **Enhanced** COM port only (`docs/bench/README.md`, "USB and COM ports").
  Opening the Standard port can key the transmitter if a menu routes PTT to RTS or DTR.
- Leave the antenna socket on a 50 Ω termination or a receive antenna.

## 1. Purpose

Record how the radio answers every documented CAT read, and compare two recordings:

- **on stock** (all three chips stock): the stock regression set, the reference for every
  later image. It closes the Phase 4 exit-gate item "the CAT conformance suite passes on
  the radio, including the stock regression set" for stock;
- **on an image under test**: the same suite, plus the project's own vendor reads (`YI;`,
  `YX;`) where the image has them. The diff against the stock recording must show no
  changed stock answer.

The run itself changes nothing on the radio (without `--allow-set`). Feature procedures
that use the suite (`cat-build-id`, `ext-tx`) name this procedure for how to run it.

## 2. Images under test

none. This procedure flashes nothing. On an image, the image and its hash are recorded by
the flash procedure that installed it; copy that hash into the log.

## 3. Equipment and setup

- FT-991A on a stable 13.8 V supply; USB cable to the PC.
- PC (Windows, macOS or Linux) with this repository and `uv`. Install the serial extra
  once: `uv sync --extra cat`.
- No other program holding either COM port (logging, digital modes, flrig, the updaters).

| setting | value |
|---|---|
| menu 031 CAT RATE | 38400 (or pass `--baud` with the menu value) |
| menu 032 CAT TOT | 10 ms or longer |
| menu 033 CAT RTS | as you normally use it; add `--rts` only if it is ON |
| Auto Information | off (the suite stops if `AI;` does not answer `AI0;`) |
| transmitter | receiving, TX power minimum, VOX off |

## 4. Before you start

1. Find the Enhanced port: on Windows, Device Manager ("… Enhanced COM Port (COMn)"); on
   macOS, `/dev/cu.SLAB_USBtoUART*` or `/dev/cu.usbserial-*`; on Linux, `/dev/ttyUSB<n>`.
   Where the name does not say which one it is, use the one that answers `ID;` with
   `ID0670;` in a serial terminal, then close the terminal.
2. Run the suite on the simulated radio, to check the PC side:
   `uv run python -m ft991a.cat simulate`.
   **Expect:** `summary: pass …, fail 0, …` and exit status 0.
3. On an image: the flash procedure and `smoke-test` have passed. **Prove the rollback
   with stock first** is part of that flash procedure; this procedure adds nothing to
   flash. Have the stock recording (step 5.1) from the same radio at hand, and its SHA-256.

## 5. Steps

### 5.1 Stock recording (all three chips stock)

1. Check the version screen (hold [A=B] + [A/B], press [POWER]): MAIN V02.07, DSP V01.12,
   TFT V02.00.
2. Run `uv run python -m ft991a.cat run --port <Enhanced port> --record stock.json --label S`.
   **Expect:** exit status 0. The summary line shows `fail 0`; `denied 2` (menu 039 and
   087, refused by the client, never sent); `skipped 5` (`YI;`, `YL;`, `YN;`, `YS;` and `YX;`: a stock radio
   answers `?;`, which means "not in this build"); `empty` only for memory channels you
   have not stored.
   **Record:** the summary line, the SHA-256 of `stock.json`, and every `fail` line.
3. Run the same command again with `--record stock-2.json --label S2`, then
   `uv run python -m ft991a.cat diff stock.json stock-2.json`.
   **Expect:** `0 difference(s)`. A difference here is something that changes by itself;
   note it, it is not a stop condition.
   **Record:** the diff output.

### 5.2 Image recording

1. With the image under test in the radio, run
   `uv run python -m ft991a.cat run --port <Enhanced port> --record <label>.json --label <label>`.
   **Expect:** exit status 0, `fail 0`. For each vendor read the image has, a `pass` line
   with `--verbose`: `YI;` answers `YI` + two digits + eight characters + `;` (for example
   `YI01CATID001;`); `YX;` answers `YX0;` (extended TX off) or `YX1;`; `YS;` answers `YS1100000;` (SWR PROTECT on, no cap, never tripped).
   **Record:** the summary line and the SHA-256 of `<label>.json`.

### 5.3 Diff against stock

1. Run `uv run python -m ft991a.cat diff stock.json <label>.json`.
   **Expect:** `0 difference(s)`, unless the image's own procedure lists an expected
   change. Make both recordings with the same menu settings: a MAIN update ends with a
   reset to defaults, so record stock after its own reset (the stock-to-stock drill), and
   change no setting in between. A difference in a setting you changed yourself is not a
   failure; note it. The vendor reads are left out of the diff (they always differ from stock); add
   `--include-vendor` to see them.
   **Record:** the diff output in full.

### 5.4 Set checks (optional)

Run these only on stock, or where the image's own procedure asks for them, and only after
5.1 has passed.

1. Note the radio's settings you care about (the suite restores what it changes, but a
   power cut mid-run would not).
2. Run `uv run python -m ft991a.cat run --port <Enhanced port> --allow-set`.
   **Expect:** exit status 0, no `ABORTED` line. Each set check sets the current value
   (and, for on/off commands, its opposite), reads it back and restores the original.
   **Record:** the summary line and every `fail` line.

## 6. Stop conditions

Stop, record it, and close the port if:

- the suite prints `ABORTED` (the radio is transmitting, Auto Information is on, or a
  value could not be restored). For a restore failure, set the named value back by hand
  from the menu before using the radio;
- the radio keys, resets, freezes or changes frequency, mode or a setting by itself;
- on stock, any `fail` line: record it. It means the catalogue or the client is wrong,
  not the radio; report it to WS9 and do not use the recording as the stock reference;
- on an image, any `fail` line, or a diff that shows a changed stock answer the image's
  procedure does not expect. Roll back that image with its own procedure's section 7.

## 7. Rollback

not applicable (nothing is flashed). Without `--allow-set` nothing on the radio changes.
After 5.4, check that the values the suite restored are as before (frequency, mode and the
menu items you noted).

## 8. Results log

Copy into `docs/bench/logs/cat-conformance-<YYYY-MM-DD>.md`, under the common header of
`logs/TEMPLATE.md`. Keep the JSON recordings off the repository unless the maintainer
decides otherwise; list their SHA-256.

| item | stock (S) | image (label) |
|---|---|---|
| firmware on the version screen (MAIN, DSP, TFT) | | |
| image SHA-256 (from its flash log) | n/a | |
| port, baud, OS | | |
| 4.2 simulated run summary | | n/a |
| 5.1 summary line; recording SHA-256 | | n/a |
| 5.1 repeat diff | | n/a |
| 5.2 summary line; vendor answers (`YI;`, `YX;`); recording SHA-256 | n/a | |
| 5.3 diff against stock | n/a | |
| 5.4 set checks summary (or "not run") | | |
| every `fail` line, in full | | |
