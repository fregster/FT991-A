# Bench procedure template (interim)

**Interim template written by WS4, because `docs/bench/` had none yet.** WS9 owns the
bench format (WS9 D9.1) and may replace this file. Procedures written from it should then
be brought into line with WS9's format.

Agents write these procedures; only the human maintainer runs them (CLAUDE.md rules 2 and
3). Results come back as a committed log, `docs/bench/logs/<procedure>-<YYYY-MM-DD>.md`,
filled in from the procedure's results section.

## Sections every procedure has

1. **Purpose.** What the run decides, in one or two sentences, and which deliverable or
   gate it closes.
2. **Images under test.** Each image gets a short label, the patch sets that build it,
   the build command and the expected SHA-256. Built images stay local; never commit them.
3. **Equipment and setup.** Radio, PC, cables, signal sources, dummy load, and recording
   settings. List every radio setting that must be held fixed.
4. **Before you start.** Prerequisites, including a tested rollback path, before the first
   flash.
5. **Steps.** Numbered steps. Each says what to do, what to expect, and what to record.
6. **Stop conditions.** Explicit triggers. On any of them, stop, do not continue to the
   next image, and roll back.
7. **Rollback.** How to return to stock with the official updater, and how to confirm the
   radio is back to stock.
8. **Results log.** A table to copy into the log file: date, radio serial (last 3 digits
   only), firmware versions, every measurement, every stop condition hit, and free-text
   notes.

## Conventions

- One CPU is flashed at a time. Record which CPU each image targets.
- Note the hash of every file you flash before flashing it. Record the official files too.
- Receive-only procedures say so, and say "do not transmit".
- Personal data (call sign, full serial number, location) does not go in committed logs.
