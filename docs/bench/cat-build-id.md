# Bench procedure: vendor CAT command YI (first new MAIN code)

| field | value |
|---|---|
| ID | cat-build-id |
| Version | 1 |
| Owner | WS7 D7.2 |
| Targets | MAIN |
| Radio activity | receive only, flash |
| Needs first | flash-main (stock-to-stock rollback drill), smoke-test |
| Status | draft |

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

Specific to this procedure:

- This is the **first image with bytes beyond the end of the stock MAIN records**: 48
  bytes at 0x3E000, in three new S-records. Whether the official updater programs them
  is [unverified] until this run. The image also changes 10 bytes inside stock records
  (`patches/cat-build-id/README.md`).
- The only CAT commands this procedure sends are reads (`YI;`, `ID;`, `BG;`, `YI0;`) and
  the read-only WS9 conformance suite. Type nothing else into the terminal.
- Use the **Enhanced** COM port only (`docs/bench/README.md`, "USB and COM ports").
  Opening the Standard port can key the transmitter if a menu routes PTT to RTS or DTR.

## 1. Purpose

Decide whether the D7.2 spike works on the radio:

- the official updater accepts and programs a MAIN image with new code in unused flash;
- the radio boots and behaves as stock;
- `YI;` answers `YI01CATID001;` on the CAT port;
- every stock command still gives its stock answer.

A pass closes the D7.2 bench gate. It also promotes "new MAIN records are programmed and
run" from [unverified] to verified, which D7.5 (extended TX) depends on.

## 2. Images under test

| label | CPU | what | how to get or build it | expected SHA-256 |
|---|---|---|---|---|
| **S-MAIN** | MAIN | stock V02.07, `AH067_V0207.SFL` | official Yaesu download | `17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd` |
| **B-MAIN** | MAIN | stock plus `patches/cat-build-id/cat-build-id.toml` | `uv run ft991a build <S-MAIN> patches/cat-build-id/cat-build-id.toml -o build-B` | `ba9be8c7b0ad57e8c92e2f2dad14f3efb2b9fe187c68d05c857a9ddf52f66be4` (also `build-B/manifest.json` → `output.sha256`) |

Updater: `YFSW024.exe`, SHA-256
`039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24`.

Built images stay local; never commit them. DSP stays stock V01.12 and TFT stock V02.00.

## 3. Equipment and setup

- Everything `flash-main` section 3 lists.
- The same PC also has:
  - the repository with `uv sync --extra cat` done, for the WS9 CAT client;
  - a serial terminal (for example PuTTY or Tera Term on Windows, or `screen` on macOS
    or Linux) that can send typed text without a line ending. Set it to local echo on,
    and to no CR/LF translation.
- Antenna socket: a 50 Ω termination or nothing.

| setting | value |
|---|---|
| menu 031 CAT RATE | 38400 bps (note it if different, and use that rate everywhere) |
| menu 032 CAT TOT | 100 ms or more |
| menu 033 CAT RTS | as it is now; note it |
| TX power | minimum |
| VOX | off |
| AI (auto-information) | off (the terminal shows only answers to what you type) |

## 4. Before you start

1. Read `flash-main` sections 4–7. This procedure uses its steps for every flash and
   rollback.
2. **Hash checks.** Check S-MAIN, B-MAIN and `YFSW024.exe` against section 2. Run
   `uv run ft991a verify` on S-MAIN and B-MAIN; both must pass. Record the hashes.
3. **Prove the rollback with stock first.** If this PC, cable and radio have not yet
   done the stock-to-stock MAIN reflash in this session, do `flash-main` with S-MAIN and
   pass `smoke-test` now.
4. **Stock CAT baseline**, on S-MAIN:
   - Run `uv run python -m ft991a.cat run --port <Enhanced port> --record stock.json
     --label S-MAIN`.
   - Open the terminal on the Enhanced port and type `YI;`, then `BG;`.
   - **Expect:** `?;` for each.
   - **Record:** both answers, and the suite's summary line.
   - Close the terminal.

## 5. Steps

5.1. Flash **B-MAIN** with `flash-main` section 5 (steps 5.1–5.7), including the reset.
   **Expect:** YFSW024 reaches "OK?". The radio boots normally. The version screen shows
   MAIN V02.07, DSP V01.12 and TFT V02.00.
   **Record:** the YFSW024 result and messages, whether it boots, and the versions.

5.2. Run `smoke-test`.
   **Expect:** pass.
   **Record:** the result.

5.3. Open the terminal on the Enhanced port and type, one at a time, waiting for each
   answer:

   | type | expect |
   |---|---|
   | `ID;` | `ID0670;` (unchanged) |
   | `YI;` | `YI01CATID001;` |
   | `YI0;` | `?;` (YI is read-only, so a parameter is an error) |
   | `BG;` | `?;` (unchanged from stock) |
   | `yi;` | nothing, or `?;`. The radio ignores lower-case codes (ADR 0006) |

   **Record:** each answer exactly as shown.

5.4. Type `YI;` ten more times, about one per second.
   **Expect:** `YI01CATID001;` every time. The radio's display and audio do not change.
   **Record:** the count of correct answers.

5.5. Close the terminal. Run
   `uv run python -m ft991a.cat run --port <Enhanced port> --record b.json --label B-MAIN`,
   then `uv run python -m ft991a.cat diff stock.json b.json`.
   **Expect:** the suite passes, and the diff shows no difference in any stock answer.
   **Record:** the summary line and the diff output.

5.6. If the radio has a rear CAT jack connected to a PC (optional), repeat 5.3 on it.
   **Expect:** the same answers.
   **Record:** the answers, or "not done".

5.7. Leave the radio receiving for 10 minutes, with the band scope running.
   **Expect:** no reset, freeze or change in behaviour.
   **Record:** "stable 10 min" or what happened.

5.8. Roll back to **S-MAIN** with section 7.

## 6. Stop conditions

Stop, record it, and roll back (section 7) if:

- any hash does not match section 2, or `ft991a verify` fails. Stop before flashing; no
  rollback is needed;
- YFSW024 reports an error or does not reach "OK?";
- after the reset the radio does not boot, resets on its own, freezes, or shows a MAIN
  version other than V02.07;
- `smoke-test` fails;
- `ID;` does not answer `ID0670;`, or the CAT port stops answering;
- `YI;` answers anything other than `YI01CATID001;`. Record the exact answer first:
  `?;` most likely means the new records were not programmed;
- the suite fails, or the diff shows any changed stock answer;
- the radio resets, freezes or behaves differently from stock at any point.

## 7. Rollback

Do `flash-main` section 7 with **S-MAIN**: flash, reset, check the version screen (MAIN
V02.07, DSP V01.12, TFT V02.00) and pass `smoke-test`. Then type `YI;` in the terminal.
**Expect:** `?;`, which confirms that stock is back. Restore your saved memories and
settings.

## 8. Results log

Copy `logs/TEMPLATE.md` to `logs/cat-build-id-<YYYY-MM-DD>.md`, fill in the common header,
and add:

```
| image | SHA-256 checked | verify | YFSW024 result | boots | versions (MAIN/DSP/TFT) | smoke-test |
|---|---|---|---|---|---|---|
| S-MAIN (drill) | | | | | | |
| B-MAIN | | | | | | |
| S-MAIN (rollback) | | | | | | |

| command | S-MAIN answer | B-MAIN answer | expected on B-MAIN |
|---|---|---|---|
| ID; | | | ID0670; |
| YI; | | | YI01CATID001; |
| YI0; | | | ?; |
| BG; | | | ?; |
| yi; | | | nothing or ?; |

YI; repeated 10 times, correct answers: __ / 10
Conformance suite (S-MAIN / B-MAIN) summary:
Diff stock.json vs b.json:
Rear CAT jack (5.6):
10-minute stability (5.7):
YI; after rollback:
Stop condition (step), if any:
```
