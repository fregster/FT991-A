# Results log template

Copy this file to `docs/bench/logs/<procedure-id>-<YYYY-MM-DD>.md` (add `-2`, `-3` … for
a second run on the same day), fill in the common header, then paste the
procedure-specific tables from the procedure's section 8 below it. Commit the log in a PR;
the PR is how a result reaches the project.

- Fill in every field. Write `n/a` for a field that does not apply, never leave it blank.
- Do not edit a committed log to change a result. Add a dated note at the end instead.
- No personal data: no call sign, full serial number, location or names. "Tester" is a
  role or a handle the maintainer chooses, not a name.
- Recordings and captures stay off the repository unless the maintainer decides
  otherwise; list them with their SHA-256.

```
# Results: <procedure-id> <YYYY-MM-DD>

## Common header

Procedure:                <id>, version <n>, at commit <git short hash of docs/bench/<id>.md>
Date:                     YYYY-MM-DD
Tester:                   <role or handle>
Radio:                    FT-991A, serial ending <last 3 digits>
PC and OS:                <e.g. Windows 11 23H2>; USB driver version <…>
COM port used:            Enhanced, COM<n> / <device>

Firmware before the run (version screen: hold [A=B] and [A/B], press [POWER]):
  MAIN:  <version>    file last flashed: <label>  SHA-256 <…>
  DSP:   <version>    file last flashed: <label>  SHA-256 <…>
  TFT:   <version>    file last flashed: <label>  SHA-256 <…>
  C4FM:  <version>

Images and updaters used in this run (label, file, SHA-256 expected, SHA-256 measured, match):
| label | file | expected | measured | match |
|---|---|---|---|---|

Rollback proven with stock first, this session (procedure and log): <flash-<cpu> log / n/a>
Safety blocks read and followed: yes / no
Settings held fixed as in section 3: yes / no (differences: …)

## Outcome

Result:                   PASS / FAIL / STOPPED
Stop conditions hit:      none / <section 6 item, step, what was seen>
Rolled back to stock:     yes (log …) / not needed
Firmware after the run:   MAIN <…>  DSP <…>  TFT <…>

## Procedure-specific results

<paste the tables from the procedure's section 8 here>

## Files (not committed unless the maintainer decides)

| file | SHA-256 | what |
|---|---|---|

## Notes

<free text; dated notes added later go here>
```
