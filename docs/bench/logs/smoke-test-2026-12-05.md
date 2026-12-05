# Results: smoke-test 2026-12-05

## Common header

Procedure:                smoke-test, version 1, at commit 5aa9b0a
Date:                     2026-12-05
Tester:                   maintainer
Radio:                    FT-991A, serial ending <TBD>
PC and OS:                Windows 11 Pro; USB driver version <TBD>
COM port used:            Enhanced, COM3 (from the updaters' saved settings)

Firmware before the run (version screen: hold [A=B] and [A/B], press [POWER]):
  MAIN:  <TBD>    file last flashed: C-MF (main-final)  SHA-256 53964b0c2633eea80423c0ec720dfc9e411abb2d4b5cfac1c47bd09961113318
  DSP:   <TBD>    file last flashed: DF (dsp-final, build/C-DF)  SHA-256 3d13a740bf3ae9e768c26b8223fef97317eccff37b32e1cc9e4ef0ec2e4fc4c9
  TFT:   <TBD>    file last flashed: TF (tft-final, build/C-TF)  SHA-256 040aee77b6cf21bf4fcacf333981bbe762bd7e01463fae2a6fdda27ea5fc6cc5
  C4FM:  <TBD>

Images and updaters used in this run (label, file, SHA-256 expected, SHA-256 measured, match):
| label | file | expected | measured | match |
|---|---|---|---|---|
| MF | `build/C-MF/AH067_V0207.SFL` (public `main` 1cf5a86) | `53964b0c2633eea80423c0ec720dfc9e411abb2d4b5cfac1c47bd09961113318` | `53964b0c2633eea80423c0ec720dfc9e411abb2d4b5cfac1c47bd09961113318` (build output; preflight PASS) | yes |
| YFSW024 | `YFSW024.exe` | `039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24` | `039f6b51e2ea71465a0e6be5346b867fa057450fed440a85110bc4b1075bbb24` | yes |

Rollback proven with stock first, this session (procedure and log): **no**. MF was flashed
without the round-A stock-to-stock drill; this run is smoke evidence only and replaces no
round-C check (`docs/bench/PLAN.md`).
Safety blocks read and followed: <TBD>
Settings held fixed as in section 3: n/a (smoke test)

Extended TX (menu 154): OFF throughout. No transmission in this run.

After: flash-main with MF (main-final)
| step | result | notes |
|---|---|---|
| 5.1 boot | pass | starts (reported before the run) |
| 5.2 versions (MAIN/DSP/TFT/C4FM) | | |
| 5.3 receive HF (USB/LSB/CW/AM/FM) | | |
| 5.4 receive VHF/UHF | | |
| 5.5 DSP functions (DNR/NB/DNF/NOTCH/CONTOUR/WIDTH/SHIFT) | | |
| 5.6 display, touch, scope, menu | **FAIL** | With DF and TF also flashed (all three chips final). CLASSIC: a tap on the spectrum/waterfall locks the display. Menu 159 = NEW: the display locks at once; after a restart it comes up in the New layout and the UI is still locked. |
| 5.7 CAT answers (ID/FA/MD0/IF/AG0/SM0) | | |
| 5.8 settings persist | | |
| 5.9 ten minutes running | | |
Result: FAIL (stop condition: display freezes, smoke-test 5.6; round-c-tft §6 "the display stays blank or freezes")

Likely cause (inferred): `docs/user/WHATS-NEW.md` lists Classic states 2-4 as "engine built; drawing still to land" and the New layout as "the drawing code is still to land". TF carries the tap engine and the 159 switch without those painters. Not yet confirmed whether MAIN stays alive (audio, dial) while the display is locked.

Note, 2026-12-05: after a hard power cycle the radio stayed on the `YAESU` start screen
(did not reach the normal display). Stop; rolling back TFT to S-TFT with `flash-tft` §7,
then DSP and MAIN as `round-c-tft` §7 requires if the radio does not boot normally.

Note, 2026-12-05: TFT reflashed with W (`tft-waterfall`, private bench folder
`T1/tft-waterfall-W`), SHA-256 363789e987ddcd6997ac68ff9a61712b1f096a4f726a1b79e4fc7ca5ff734c06,
the same image as release 1 `tft-bundle` (B-TB). The radio boots normally again. Radio now:
MAIN = MF, DSP = DF, TFT = W. Extended TX (154) stays OFF: W does not draw the `EXT TX`
label. A fresh smoke test is needed on this combination.
