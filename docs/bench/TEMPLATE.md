# Bench procedure format

WS9 owns this format (D9.1). It replaces the interim template that WS4 wrote for D4.3.
Every file in `docs/bench/` except this one, `README.md` and `logs/` is a procedure and
follows it. `tests/test_bench_procedures.py` checks the structure (header fields, section
headings and the standard safety blocks), so a procedure that drifts from the format fails
CI.

Agents write procedures; **only the human maintainer runs them** (CLAUDE.md rules 2 and 3).
A procedure is written so that the person at the bench can follow it on paper, without
reading anything else first: everything safety-critical is in the procedure itself.

## Layout

A procedure is one Markdown file, `docs/bench/<id>.md`, where `<id>` is short and
lower-case (`flash-dsp`, `dnr-v2a`). It has, in this order:

1. A title line: `# Bench procedure: <what it tests>`.
2. A **header table** with exactly these fields:

   | field | value |
   |---|---|
   | ID | `<id>`, the same as the file name |
   | Version | an integer; raise it whenever a step, limit or stop condition changes |
   | Owner | the workstream and deliverable that wrote it, e.g. `WS4 D4.3` |
   | Targets | the CPUs whose firmware the run changes: `MAIN`, `DSP`, `TFT`, or `none` |
   | Radio activity | one or more of: `receive only`, `transmit into a dummy load`, `flash` |
   | Needs first | procedures that must have passed before this one, or `none` |
   | Status | `draft`, `reviewed (YYYY-MM-DD)` or `retired` |

3. A `## Safety` section (unnumbered, so it is read before anything else) made of the
   [standard safety blocks](#standard-safety-blocks) that apply, copied **verbatim**, plus
   anything specific to the procedure.
4. Eight numbered sections, with these exact headings:

   | heading | what goes in it |
   |---|---|
   | `## 1. Purpose` | What the run decides, in one or two sentences, and which deliverable or gate it closes. |
   | `## 2. Images under test` | A table: label, CPU, what it is, how to get or build it, expected SHA-256. Also the updater and its SHA-256. Built images stay local; never commit them. Write `none` if nothing is flashed. |
   | `## 3. Equipment and setup` | Radio, supply, PC and OS, cables, signal sources, dummy load, meters, recording settings. Every radio setting that must be held fixed, in a table. |
   | `## 4. Before you start` | Prerequisites, including the **hash checks** and **"prove the rollback with stock first"** step (below) when anything is flashed. |
   | `## 5. Steps` | Numbered steps. Each says what to do, what to **Expect**, and what to **Record**. |
   | `## 6. Stop conditions` | Explicit triggers. On any of them: stop, do not go on to the next image or step, record it, and roll back (section 7). |
   | `## 7. Rollback` | How to return to stock with the official updater, and how to confirm the radio is back to stock. Write `not applicable (nothing is flashed)` if so. |
   | `## 8. Results log` | Where the log goes and the procedure-specific tables to fill in, on top of the common header in `logs/TEMPLATE.md`. |

Sub-sections (`### 5.1 …`) are free. Do not renumber the eight sections; other procedures
and logs refer to them by number.

## Rules every procedure follows

- **One CPU at a time.** A run changes the firmware of one CPU. The other two stay stock
  and are recorded as stock (version screen and, where you have it, the hash of the file
  last flashed).
- **Hash checks.** Before flashing, check the SHA-256 of the image **and** of the
  updater against section 2. A mismatch is a stop condition, never a typo to work round.
  How to compute it:

  | OS | command |
  |---|---|
  | Windows (PowerShell) | `Get-FileHash -Algorithm SHA256 <file>` |
  | Windows (cmd) | `certutil -hashfile <file> SHA256` |
  | macOS | `shasum -a 256 <file>` |
  | Linux | `sha256sum <file>` |

  For stock files, `uv run ft991a identify <file>` names the file from its hash. For a
  built image, the expected hash is in the `manifest.json` that `ft991a build` writes,
  and in the procedure's section 2.
- **Prove the rollback with stock first.** Before the first modified image goes into a
  CPU, flash that CPU's **stock** file with the official updater (`flash-main`,
  `flash-dsp` or `flash-tft`, run as a stock-to-stock reflash) and pass `smoke-test`. This
  proves the updater, driver, cable and COM port on this PC before anything depends on
  them. It is valid for the rest of the bench session on the same PC, cable and radio.
- **Smoke test after every flash** (`smoke-test`), before the procedure's own steps.
- **Never interrupt a write.** No unplugging, no sleep, no switching the supply off until
  the updater says it has finished.
- **Stopping is always allowed.** A stop is a result, not a failure of the tester. Record
  it.
- **Personal data stays out of logs:** no call sign, full serial number, location or
  names. The last three digits of the serial number identify the radio.
- **Recordings and captures** are not committed unless the maintainer decides to; the log
  lists their file names and SHA-256.

## Standard safety blocks

Copy the blocks that apply into the procedure's `## Safety` section, word for word,
including the bold title. `tests/test_bench_procedures.py` checks that **General** is in
every procedure, that **Signal generator protection** is in every procedure that mentions
a signal generator, that **Transmit into a dummy load only** is in every procedure whose
radio activity includes transmitting, and that **Flashing** is in every procedure whose
radio activity includes flashing.

### General

**General.** Agents wrote this procedure; only the human maintainer runs it. Use a stable
13.8 V supply that can deliver at least 25 A. Stop at once if the radio gets hot, smells,
draws unusual current or behaves in a way you do not understand; stopping is always
allowed. Keep the official stock files and updaters, with their hashes checked, on the PC
before you start.

### Receive only

**Receive only.** Do not transmit at any point in this procedure. Turn VOX off, set TX
power to minimum, and close every PC program that can key the radio (logging, digital
modes, CAT tools) except the one the procedure names.

### Signal generator protection

**Signal generator protection.** An accidental transmit (PTT, VOX, a CAT `TX` or `MX`
command, or a data program keying the radio) puts up to 100 W into whatever is on the
antenna socket, which destroys most signal generators. Before connecting the generator:
set TX power to minimum (menu), turn VOX off, close any PC software that can key the radio,
and put a power attenuator or a TX-protected sampler rated for at least 100 W between the
radio and the generator's step attenuator.

### Transmit into a dummy load only

**Transmit into a dummy load only.** Every transmission in this procedure goes into a
50 Ω dummy load rated for at least 100 W continuous, through an in-line wattmeter. Never
transmit into an antenna in this procedure, and never into test equipment without a
power attenuator rated for the full output in front of it. Keep transmissions to the
length the step gives, and let the radio cool between long carriers. Check that every
frequency you transmit on is inside your licence; the procedure only uses amateur bands.

### Flashing

**Flashing.** Flash one CPU at a time, with the official Yaesu updater, on a Windows PC
with the FT-991A USB driver installed. Check the image and updater hashes first (section
2). Disable PC sleep and USB selective suspend, and do not touch the cable or the supply
while a write is running. If a write fails or stops part way, do not power-cycle in a
hurry: follow the procedure's stop conditions and section 7. A MAIN reset after a MAIN
update clears all memories and settings: save them before you start.

## Writing a new procedure

1. Copy the skeleton below to `docs/bench/<id>.md`.
2. Fill in every section. If a section does not apply, say so in one line; do not delete
   it.
3. List the procedure in `README.md`.
4. Run `uv run pytest tests/test_bench_procedures.py`.

```markdown
# Bench procedure: <what it tests>

| field | value |
|---|---|
| ID | <id> |
| Version | 1 |
| Owner | WS<N> D<N.n> |
| Targets | <MAIN / DSP / TFT / none> |
| Radio activity | <receive only / transmit into a dummy load / flash> |
| Needs first | <procedures, or none> |
| Status | draft |

## Safety

<standard blocks, verbatim>

## 1. Purpose
## 2. Images under test
## 3. Equipment and setup
## 4. Before you start
## 5. Steps
## 6. Stop conditions
## 7. Rollback
## 8. Results log
```
