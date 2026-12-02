# Results: dsp-noop-hook 2026-12-02

## Common header

Procedure:                dsp-noop-hook, at commit 9ce3593
Date:                     2026-12-02
Tester:                   maintainer
Radio:                    FT-991A, serial not recorded
PC and OS:                Windows (version not recorded); USB driver version not recorded
COM port used:            Enhanced (port number not recorded)

Firmware before the run (version screen):
  MAIN:  V02.07       file last flashed: S-MAIN (stock, after M1)                   SHA-256 17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd
  DSP:   V01.12       file last flashed: stock                                       SHA-256 56e9440031339a0d05711ce19a93df6eacc479592734be6da40e925d503dc2c5
  TFT:   V02.00       file last flashed: stock                                       SHA-256 7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4
  C4FM:  not recorded

Images and updaters used in this run (label, file, SHA-256 expected, SHA-256 measured, match):
| label | file | expected | measured | match |
|---|---|---|---|---|
| N | AH067_V0112.dat (bench-builds branch, D1/dsp-noop-hook-N, built from main b65d302) | 58956bb87205c7a08827ba827cbd64b279f1cedfc983d0ff1355373c1197cc99 | 58956bb87205c7a08827ba827cbd64b279f1cedfc983d0ff1355373c1197cc99 (at build) | yes |
| FW-DSP.exe | official Yaesu updater | per flash-dsp section 2 | not recorded | not recorded |

Rollback proven with stock first, this session: not recorded
Safety blocks read and followed: yes
Settings held fixed as in section 3: not recorded

## Outcome

Result:                   PASS
Stop conditions hit:      none
Rolled back to stock:     not recorded
Firmware after the run:   MAIN V02.07  DSP N (no-op hook)  TFT V02.00

**Scope of this PASS (maintainer decision, 2026-12-02).** Signed off by the maintainer on a quick
test: N flashed, boots, receive audio works, and DNR works. The 30-minute long run (5.4), the
per-level comparison with stock (5.3) and the recorded levels (5.2) are still to do. Any fault they
find is handled as a bug fix against this PASS, not a re-gate.

## Procedure-specific results

Rollback proven with S before testing (4.2): not recorded
N and FW-DSP.exe SHA-256 checked: N yes (at build); FW-DSP.exe not recorded
Settings as in section 3: not recorded

| step | S | N | same as S | notes |
|---|---|---|---|---|
| 5.1 boots / smoke-test | — | boots, receive audio | — | quick check only; full smoke-test not recorded |
| 5.2 DNR off, noise level | not measured | not measured | by ear: yes | |
| 5.2 DNR off, tone level | not measured | not measured | by ear: yes | |
| 5.3 level 1 | pending | pending | pending | |
| 5.3 level 5 (and fade-in s) | pending | DNR works (quick test) | by ear: yes | level not recorded |
| 5.3 level 8 | pending | pending | pending | |
| 5.3 level 12 | pending | pending | pending | |
| 5.3 level 15 | pending | pending | pending | |
| 5.4 30 min at level 8 | — | pending | — | follow-up; faults are bug fixes |

Stop condition hit (where): none
Rollback to S at the end: not recorded
Recordings (file, SHA-256): none
Notes: see Outcome.

## Files (not committed unless the maintainer decides)

| file | SHA-256 | what |
|---|---|---|
| none | n/a | n/a |

## Notes

2026-12-02: our compiled C runs in the DSP audio chain on hardware, and the boot loader
accepts the longer record (the two things D1 decides). The remaining steps are follow-ups.
